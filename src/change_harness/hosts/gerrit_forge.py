"""Read-only Gerrit REST forge adapter and capability probe.

The adapter is pure: it only talks through an injected transport and never
opens a socket itself.  It normalizes Gerrit changes/patchsets onto the
provider-neutral forge ports, strips Gerrit's XSSI response prefix, and
inspects labels/Checks/submit requirements so a deployment can refuse to claim
enforcement before the server actually has it.

No method here submits, approves, votes, or mutates a change.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable
from urllib.parse import quote, urlencode, urlsplit

from .forge import ChangeRef, Commit
from .gerrit_remote import GerritRemoteError, normalize_project

DEFAULT_LABEL = "Verified"
CAPABILITIES_SCHEMA = "change-harness/gerrit-capabilities/v0.1"
_XSSI_PREFIX = ")]}'"
_SHA = re.compile(r"[0-9a-fA-F]{40}")
_LABEL = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,63}")
_CHECKER_UUID = re.compile(
    r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,99}:[A-Za-z0-9._-]{1,150}"
)
_BRANCH = re.compile(r"[A-Za-z0-9._/-]{1,255}")
_CHANGE_OPTIONS = (
    ("o", "CURRENT_REVISION"),
    ("o", "CURRENT_COMMIT"),
    ("o", "LABELS"),
    ("o", "SUBMIT_REQUIREMENTS"),
    ("o", "DETAILED_ACCOUNTS"),
)


class GerritForgeError(ValueError):
    """Raised when Gerrit data is malformed or a capability is not usable."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@runtime_checkable
class HttpTransport(Protocol):
    def get_json(
        self,
        url: str,
        username: str | None,
        http_password: str | None,
    ) -> Any:
        ...


@runtime_checkable
class HttpPostTransport(Protocol):
    def post_json(
        self,
        url: str,
        username: str | None,
        http_password: str | None,
        payload: Mapping[str, Any],
    ) -> Any:
        ...


@dataclass(frozen=True)
class GerritAccount:
    account_id: int
    username: str | None = None
    email: str | None = None
    name: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "account_id": self.account_id,
            "username": self.username,
            "email": self.email,
            "name": self.name,
        }


@dataclass(frozen=True)
class GerritCapabilityReport:
    project: str
    web_base_url: str
    account_id: int | None
    account_username: str | None
    server_version: str | None
    checks_plugin: bool | None
    label_name: str
    label_defined: bool | None
    submit_requirements: tuple[str, ...]
    recommended_surface: str
    checks_enforceable: bool
    label_enforceable: bool
    checker_uuid: str | None
    blockers: tuple[str, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": CAPABILITIES_SCHEMA,
            "project": self.project,
            "web_base_url": self.web_base_url,
            "account_id": self.account_id,
            "account_username": self.account_username,
            "server_version": self.server_version,
            "checks_plugin": self.checks_plugin,
            "label_name": self.label_name,
            "label_defined": self.label_defined,
            "submit_requirements": list(self.submit_requirements),
            "recommended_surface": self.recommended_surface,
            "checks_enforceable": self.checks_enforceable,
            "label_enforceable": self.label_enforceable,
            "checker_uuid": self.checker_uuid,
            "blockers": list(self.blockers),
            "warnings": list(self.warnings),
        }


class GerritForge:
    """Map Gerrit change semantics onto the neutral forge ports (read-only)."""

    def __init__(
        self,
        transport: HttpTransport,
        project: str,
        web_base_url: str,
        *,
        username: str | None = None,
        http_password: str | None = None,
        label: str = DEFAULT_LABEL,
        checker_uuid: str | None = None,
    ) -> None:
        if not callable(getattr(transport, "get_json", None)):
            raise TypeError("transport must provide get_json()")
        try:
            self._project = normalize_project(project)
        except GerritRemoteError as exc:
            raise ValueError(str(exc)) from None
        self._base_url = _validated_base_url(web_base_url)
        self._api_base = self._base_url + "/a"
        if (username is None) != (http_password is None):
            raise ValueError(
                "Gerrit username and HTTP password must be configured together"
            )
        if username is not None and (
            not isinstance(username, str) or not username.strip() or ":" in username
        ):
            raise ValueError("username must be a non-empty string without ':'")
        if http_password is not None and (
            not isinstance(http_password, str) or not http_password
        ):
            raise ValueError("http_password must be a non-empty string")
        if not isinstance(label, str) or _LABEL.fullmatch(label) is None:
            raise ValueError("label must be a URL-safe Gerrit label name")
        self._transport = transport
        self._username = username.strip() if isinstance(username, str) else None
        self._http_password = http_password
        self._label = label
        self._checker_uuid = (
            None
            if checker_uuid is None
            else _validated_checker_uuid(checker_uuid)
        )

    @property
    def project(self) -> str:
        return self._project

    @property
    def web_base_url(self) -> str:
        return self._base_url

    @property
    def checker_uuid(self) -> str | None:
        return self._checker_uuid

    def get_change(self, change_id: str) -> ChangeRef:
        payload = self.get_change_info(change_id)
        return self._change_ref(payload, expected_number=_change_number(change_id))

    def get_change_info(self, change_id: str) -> Mapping[str, Any]:
        number = _change_number(change_id)
        query = urlencode(_CHANGE_OPTIONS)
        payload = self._get_mapping(
            f"{self._api_base}/changes/{number}?{query}",
            "Gerrit change response must be a JSON object",
        )
        response_number = _positive_int(
            payload.get("number", payload.get("_number")), "change.number"
        )
        if response_number != number:
            raise GerritForgeError(
                f"change number {response_number} does not match requested {number}"
            )
        project = _text(payload.get("project"), "change.project")
        if project != self._project:
            raise GerritForgeError(
                "change.project does not match the configured project"
            )
        return payload

    def query_open_changes(self, *, limit: int = 100) -> Sequence[ChangeRef]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        params: list[tuple[str, str]] = [
            ("q", f"project:{self._project} status:open"),
            ("n", str(limit)),
        ]
        params.extend(_CHANGE_OPTIONS)
        url = f"{self._api_base}/changes/?{urlencode(params)}"
        payload = self._get(url)
        if not isinstance(payload, list):
            raise GerritForgeError("Gerrit change query must be a JSON array")
        changes: list[ChangeRef] = []
        for index, item in enumerate(payload):
            if not isinstance(item, Mapping):
                raise GerritForgeError(
                    f"change query item {index} must be a JSON object"
                )
            changes.append(self._change_ref(item))
        return tuple(changes)

    def get_branch_head(self, branch: str) -> str:
        branch_name = _validated_branch(branch)
        payload = self._get_mapping(
            f"{self._api_base}/projects/{_encoded_project(self._project)}"
            f"/branches/{quote(branch_name, safe='')}",
            "Gerrit branch response must be a JSON object",
        )
        return _sha(payload.get("revision"), "branch.revision")

    def get_project_config(self) -> Mapping[str, Any]:
        return self._get_mapping(
            f"{self._api_base}/projects/{_encoded_project(self._project)}/config",
            "Gerrit project config must be a JSON object",
        )

    def get_project_info(self) -> Mapping[str, Any]:
        return self._get_mapping(
            f"{self._api_base}/projects/{_encoded_project(self._project)}",
            "Gerrit project info must be a JSON object",
        )

    def get_account(self) -> GerritAccount:
        payload = self._get_mapping(
            f"{self._api_base}/accounts/self",
            "Gerrit account response must be a JSON object",
        )
        account_id = _positive_int(payload.get("_account_id"), "account._account_id")
        return GerritAccount(
            account_id=account_id,
            username=_optional_text(payload.get("username"), "account.username"),
            email=_optional_text(payload.get("email"), "account.email"),
            name=_optional_text(payload.get("name"), "account.name"),
        )

    def get_server_version(self) -> str:
        payload = self._get(f"{self._api_base}/config/server/version")
        if not isinstance(payload, str) or not payload.strip():
            raise GerritForgeError("Gerrit server version must be a non-empty string")
        return payload.strip()

    def get_labels(self) -> Mapping[str, Any]:
        return self._get_mapping(
            f"{self._api_base}/projects/{_encoded_project(self._project)}/labels/",
            "Gerrit labels response must be a JSON object",
        )

    def get_checks(self, change_id: str, revision: str) -> Any:
        number = _change_number(change_id)
        rev = _sha(revision, "revision")
        return self._get(
            f"{self._api_base}/changes/{number}/revisions/{rev}/checks"
        )

    def get_related_change_numbers(
        self, change_id: str, revision: str
    ) -> tuple[int, ...]:
        """Return related change numbers for a revision, excluding itself."""

        number = _change_number(change_id)
        rev = _sha(revision, "revision")
        payload = self._get_mapping(
            f"{self._api_base}/changes/{number}/revisions/{rev}/related",
            "Gerrit related changes response must be a JSON object",
        )
        changes = payload.get("changes")
        if not isinstance(changes, list):
            raise GerritForgeError("Gerrit related changes response is missing changes")
        related: list[int] = []
        for item in changes:
            if not isinstance(item, Mapping):
                continue
            project = item.get("project")
            if project is not None and project != self._project:
                continue
            raw_number = item.get("_change_number")
            if (
                isinstance(raw_number, int)
                and not isinstance(raw_number, bool)
                and raw_number > 0
                and raw_number != number
                and raw_number not in related
            ):
                related.append(raw_number)
        return tuple(related)

    def fetch_commits(self, ref: ChangeRef) -> Sequence[Commit]:
        if ref.provider != "gerrit":
            raise GerritForgeError("change_ref provider must be 'gerrit'")
        if ref.repository != self._project:
            raise GerritForgeError("change_ref repository does not match project")
        payload = self._get_mapping(
            f"{self._api_base}/projects/{_encoded_project(self._project)}"
            f"/commits/{quote(ref.head_sha.lower(), safe='')}",
            "Gerrit commit response must be a JSON object",
        )
        commit_sha = _sha(payload.get("commit", ref.head_sha), "commit.commit")
        if commit_sha.lower() != ref.head_sha.lower():
            raise GerritForgeError("commit response does not match requested head")
        tree = payload.get("tree")
        if isinstance(tree, Mapping):
            tree_sha = _sha(tree.get("sha"), "commit.tree.sha")
        else:
            tree_sha = _sha(payload.get("tree_sha"), "commit.tree_sha")
        parents = _commit_parents(payload)
        return (Commit(sha=commit_sha, tree_sha=tree_sha, parents=parents),)

    def merge_ref(self, change_ref: ChangeRef) -> str:
        if change_ref.provider != "gerrit":
            raise GerritForgeError("change_ref provider must be 'gerrit'")
        metadata_ref = change_ref.metadata.get("ref")
        if isinstance(metadata_ref, str) and metadata_ref:
            return metadata_ref
        number = _change_number(change_ref.change_id)
        patchset = _metadata_patchset(change_ref.metadata.get("patchset"))
        return f"refs/changes/{number % 100:02d}/{number}/{patchset}"

    def probe_capabilities(
        self, *, change_id: str | None = None
    ) -> GerritCapabilityReport:
        """Inspect read-only server facts and choose an enforceable surface."""

        blockers: list[str] = []
        warnings: list[str] = []
        account: GerritAccount | None = None
        try:
            account = self.get_account()
        except Exception as exc:  # noqa: BLE001 - capability probe reports safe reasons
            blockers.append(f"authenticated Gerrit account is unavailable: {_safe_error(exc)}")
        server_version: str | None = None
        try:
            server_version = self.get_server_version()
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"server version probe failed: {_safe_error(exc)}")
        try:
            self.get_project_config()
        except Exception as exc:  # noqa: BLE001
            blockers.append(f"project config is unreadable: {_safe_error(exc)}")
        label_defined: bool | None = None
        try:
            labels = self.get_labels()
            label_defined = any(
                str(name).casefold() == self._label.casefold() for name in labels
            )
        except Exception as exc:  # noqa: BLE001
            # Some deployments grant the adjudicator change read access without
            # refs/meta/config read; project info still exposes label names.
            try:
                project_info = self.get_project_info()
                project_labels = project_info.get("labels")
                if isinstance(project_labels, Mapping):
                    label_defined = any(
                        str(name).casefold() == self._label.casefold()
                        for name in project_labels
                    )
                else:
                    warnings.append(
                        f"label definition probe failed: {_safe_error(exc)}"
                    )
            except Exception as fallback_exc:  # noqa: BLE001
                warnings.append(
                    "label definition probe failed: "
                    + _safe_error(fallback_exc)
                )
        inspected_change: Mapping[str, Any] | None = None
        inspected_id: str | None = None
        if change_id is not None:
            try:
                inspected_change = self.get_change_info(change_id)
                inspected_id = str(_change_number(change_id))
            except Exception as exc:  # noqa: BLE001
                blockers.append(f"change probe failed: {_safe_error(exc)}")
        else:
            try:
                open_changes = self.query_open_changes(limit=1)
                if open_changes:
                    inspected_id = open_changes[0].change_id
                    inspected_change = self.get_change_info(inspected_id)
                else:
                    warnings.append(
                        "no open change was available to inspect submit requirements"
                    )
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"open-change probe failed: {_safe_error(exc)}")
        requirements: tuple[str, ...] = ()
        if inspected_change is not None:
            requirements = _submit_requirement_names(inspected_change)
            if not requirements:
                warnings.append(
                    "change response did not expose submit requirements; server may be old"
                )
        checks_plugin: bool | None = None
        if inspected_change is not None and inspected_id is not None:
            current = _current_revision(inspected_change)
            try:
                self.get_checks(inspected_id, current)
                checks_plugin = True
            except GerritForgeError as exc:
                if exc.status == 404:
                    checks_plugin = False
                else:
                    warnings.append(f"checks plugin probe failed: {_safe_error(exc)}")
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"checks plugin probe failed: {_safe_error(exc)}")
        checks_requirement = any(
            name.startswith("checks~") for name in requirements
        )
        label_enforceable = bool(
            label_defined
            and any(name.casefold() == self._label.casefold() for name in requirements)
        )
        checks_enforceable = bool(
            checks_plugin and checks_requirement and self._checker_uuid
        )
        if not label_enforceable and label_defined is False:
            blockers.append(f"project does not define the {self._label} label")
        if checks_requirement and self._checker_uuid is None:
            if label_enforceable:
                warnings.append(
                    "Checks submit requirement is present but checker UUID is not configured; falling back to the label surface"
                )
            else:
                blockers.append(
                    "Checks submit requirement is present but checker UUID is not configured"
                )
        if not requirements:
            blockers.append(
                "no submit requirement was observed; verdict enforcement is not proven"
            )
        elif not checks_enforceable and not label_enforceable:
            blockers.append(
                "submit requirements do not reference the configured Gerrit label or checks surface"
            )
        if checks_enforceable:
            recommended = "checks"
        elif label_enforceable:
            recommended = "verified_label"
        else:
            recommended = "none"
        if recommended in {"verified_label", "checks"}:
            warnings.append(
                "Verified/check results are revision-scoped; they do not bind the target branch HEAD"
            )
        return GerritCapabilityReport(
            project=self._project,
            web_base_url=self._base_url,
            account_id=account.account_id if account is not None else None,
            account_username=account.username if account is not None else None,
            server_version=server_version,
            checks_plugin=checks_plugin,
            label_name=self._label,
            label_defined=label_defined,
            submit_requirements=requirements,
            recommended_surface=recommended,
            checks_enforceable=checks_enforceable,
            label_enforceable=label_enforceable,
            checker_uuid=self._checker_uuid,
            blockers=tuple(blockers),
            warnings=tuple(warnings),
        )

    def _change_ref(
        self, payload: Mapping[str, Any], *, expected_number: int | None = None
    ) -> ChangeRef:
        number = _positive_int(
            payload.get("number", payload.get("_number")), "change.number"
        )
        if expected_number is not None and number != expected_number:
            raise GerritForgeError(
                f"change number {number} does not match requested {expected_number}"
            )
        project = _text(payload.get("project"), "change.project")
        if project != self._project:
            raise GerritForgeError(
                "change.project does not match the configured project"
            )
        branch = _optional_text(payload.get("branch"), "change.branch")
        if branch is not None:
            branch = _validated_branch(branch)
        current_revision = _sha(payload.get("current_revision"), "change.current_revision")
        revisions = payload.get("revisions")
        if not isinstance(revisions, Mapping):
            raise GerritForgeError("change response is missing revisions")
        revision_info = revisions.get(current_revision)
        if not isinstance(revision_info, Mapping):
            raise GerritForgeError(
                "change response is missing the current revision info"
            )
        patchset = _patchset_number(revision_info)
        ref = revision_info.get("ref")
        if not isinstance(ref, str) or not ref:
            ref = f"refs/changes/{number % 100:02d}/{number}/{patchset}"
        commit = revision_info.get("commit")
        if not isinstance(commit, Mapping):
            raise GerritForgeError(
                "current revision response is missing commit data"
            )
        base_sha = _commit_base(commit)
        metadata: dict[str, Any] = {
            "number": number,
            "branch": branch,
            "status": _optional_text(payload.get("status"), "change.status"),
            "subject": _optional_text(payload.get("subject"), "change.subject"),
            "title": _optional_text(payload.get("subject"), "change.subject"),
            "current_revision": current_revision,
            "patchset": patchset,
            "ref": ref,
            "change_id": _optional_text(payload.get("change_id"), "change.change_id"),
            "labels": payload.get("labels", {}),
            "submit_requirements": payload.get("submit_requirements", []),
            "topic": _optional_text(payload.get("topic"), "change.topic"),
            "owner": _account_label(payload.get("owner")),
            "work_in_progress": payload.get("work_in_progress"),
            "is_private": payload.get("is_private"),
            "submittable": payload.get("submittable"),
        }
        return ChangeRef(
            provider="gerrit",
            repository=self._project,
            change_id=str(number),
            base_sha=base_sha,
            head_sha=current_revision,
            merge_ref=ref,
            metadata=metadata,
        )

    def _get(self, url: str) -> Any:
        try:
            return self._transport.get_json(
                url, self._username, self._http_password
            )
        except GerritForgeError:
            raise
        except Exception:
            raise GerritForgeError("Gerrit request failed safely") from None

    def _get_mapping(self, url: str, message: str) -> Mapping[str, Any]:
        payload = self._get(url)
        if not isinstance(payload, Mapping):
            raise GerritForgeError(message)
        return payload


def strip_xssi(value: str) -> str:
    """Strip Gerrit's anti-XSSI prefix from a JSON response body."""

    if not isinstance(value, str):
        raise GerritForgeError("response must be text")
    text = value.lstrip("\ufeff")
    if text.startswith(_XSSI_PREFIX):
        newline = text.find("\n")
        return "" if newline < 0 else text[newline + 1 :]
    return text


def decode_json_response(body: bytes | str) -> Any:
    """Decode one Gerrit JSON response, tolerating the XSSI prefix."""

    if isinstance(body, (bytes, bytearray, memoryview)):
        try:
            text = bytes(body).decode("utf-8")
        except UnicodeDecodeError:
            raise GerritForgeError("Gerrit response is not valid UTF-8") from None
    elif isinstance(body, str):
        text = body
    else:
        raise GerritForgeError("Gerrit response must be bytes or text")
    try:
        return json.loads(strip_xssi(text))
    except json.JSONDecodeError:
        raise GerritForgeError("Gerrit response is not valid JSON") from None


def _validated_base_url(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("web_base_url must be a non-empty string")
    text = value.strip()
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise ValueError("web_base_url is invalid") from None
    if parts.scheme.lower() not in {"http", "https"}:
        raise ValueError("web_base_url must be an http(s) URL")
    if not parts.hostname or parts.username is not None or parts.password is not None:
        raise ValueError("web_base_url must identify a host without credentials")
    if parts.query or parts.fragment:
        raise ValueError("web_base_url must not contain a query or fragment")
    if parts.path.rstrip("/") not in {"", "/a"}:
        raise ValueError("web_base_url must be a Gerrit origin without a path")
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    suffix = f":{port}" if port is not None else ""
    return f"{parts.scheme.lower()}://{host}{suffix}"


def _encoded_project(project: str) -> str:
    return quote(project, safe="")


def _change_number(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    if (
        isinstance(value, str)
        and value.strip().isascii()
        and value.strip().isdigit()
        and int(value.strip()) > 0
    ):
        return int(value.strip())
    raise GerritForgeError("change_id must be a positive numeric Gerrit change number")


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    raise GerritForgeError(f"{name} must be a positive integer")


def _sha(value: object, name: str) -> str:
    if not isinstance(value, str) or _SHA.fullmatch(value) is None:
        raise GerritForgeError(f"{name} must be a 40-character hexadecimal SHA")
    return value.lower()


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise GerritForgeError(f"{name} must be a non-empty string")
    text = value.strip()
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        raise GerritForgeError(f"{name} must not contain control characters")
    return text


def _optional_text(value: object, name: str) -> str | None:
    if value is None:
        return None
    return _text(value, name)


def _validated_checker_uuid(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("checker_uuid must be a non-empty string")
    text = value.strip()
    if _CHECKER_UUID.fullmatch(text) is None:
        raise ValueError("checker_uuid must be a Gerrit SCHEME:ID checker UUID")
    scheme = text.split(":", 1)[0]
    if scheme.startswith(".") or scheme.endswith("."):
        raise ValueError("checker_uuid scheme must not start or end with a period")
    return text


def _validated_branch(value: object) -> str:
    text = _text(value, "branch")
    if _BRANCH.fullmatch(text) is None:
        raise GerritForgeError("branch name is invalid")
    return text


def _patchset_number(revision_info: Mapping[str, Any]) -> int:
    for key in ("_number", "number"):
        value = revision_info.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    ref = revision_info.get("ref")
    if isinstance(ref, str):
        parts = ref.strip("/").split("/")
        if parts and parts[-1].isdigit() and int(parts[-1]) > 0:
            return int(parts[-1])
    raise GerritForgeError("revision info is missing a positive patchset number")


def _commit_parents(commit: Mapping[str, Any]) -> tuple[str, ...]:
    raw = commit.get("parents")
    if raw is None:
        return ()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise GerritForgeError("commit.parents must be a sequence")
    parents: list[str] = []
    for item in raw:
        if isinstance(item, Mapping):
            item = item.get("commit")
        parents.append(_sha(item, "commit.parents[]"))
    return tuple(parents)


def _account_label(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        return None
    for key in ("username", "email", "name"):
        candidate = value.get(key)
        if isinstance(candidate, str) and candidate.strip():
            text = candidate.strip()
            if not any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
                return text
    return None


def _commit_base(commit: Mapping[str, Any]) -> str:
    parents = _commit_parents(commit)
    if not parents:
        raise GerritForgeError("current revision commit has no parent")
    return parents[0]


def _current_revision(payload: Mapping[str, Any]) -> str:
    return _sha(payload.get("current_revision"), "change.current_revision")


def _submit_requirement_names(payload: Mapping[str, Any]) -> tuple[str, ...]:
    raw = payload.get("submit_requirements")
    if raw is None:
        return ()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise GerritForgeError("submit_requirements must be a sequence")
    names: list[str] = []
    for item in raw:
        if isinstance(item, Mapping):
            value = item.get("name")
        else:
            value = item
        if isinstance(value, str) and value.strip() and value.strip() not in names:
            names.append(value.strip())
    return tuple(names)


def _metadata_patchset(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise GerritForgeError("change_ref metadata patchset is invalid")
    return value


def _safe_error(exc: Exception) -> str:
    if isinstance(exc, GerritForgeError):
        return str(exc)
    return type(exc).__name__


__all__ = [
    "CAPABILITIES_SCHEMA",
    "DEFAULT_LABEL",
    "GerritAccount",
    "GerritCapabilityReport",
    "GerritForge",
    "GerritForgeError",
    "HttpPostTransport",
    "HttpTransport",
    "decode_json_response",
    "strip_xssi",
]
