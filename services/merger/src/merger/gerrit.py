"""Gerrit host adapter for the separate consumed-permit merger (Phase B).

This adapter is intentionally opt-in groundwork: the core Merger still requires
a signed permit plus an explicit configured adjudicator principal before any
Gerrit submit call.  The host uses its own merger credentials, re-reads the
exact patchset before submit, submits with ``wait_for_merge`` and no
``on_behalf_of``, then re-reads the change status and target branch head.  It
returns the landed commit SHA for the merger outcome; it never creates checks
or votes and never receives the adjudicator credential.

The deployment must inject an authenticated transport implementing
``get_json``/``post_json``; this module opens no sockets itself.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any, Protocol, runtime_checkable
from urllib.parse import quote, urlencode, urlsplit

from . import HostChange, MergeTarget, MergerError

_SHA = re.compile(r"^[0-9a-fA-F]{40}$")
_PROJECT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*$")
_BRANCH = re.compile(r"^[A-Za-z0-9._/-]{1,255}$")
_CHANGE_ID = re.compile(r"^[1-9][0-9]{0,18}$")
_CHANGE_OPTIONS = (
    ("o", "CURRENT_REVISION"),
    ("o", "CURRENT_COMMIT"),
)


class GerritMergerHostError(MergerError):
    """The Gerrit host response is invalid or could not be submitted safely."""


@runtime_checkable
class GerritMergerTransport(Protocol):
    def get_json(
        self, url: str, username: str | None, http_password: str | None
    ) -> Any: ...

    def post_json(
        self,
        url: str,
        username: str | None,
        http_password: str | None,
        payload: Mapping[str, Any],
    ) -> Any: ...


class GerritSubmitHost:
    """HostMerger implementation for an explicitly gated Gerrit submit."""

    def __init__(
        self,
        transport: GerritMergerTransport,
        project: str,
        web_base_url: str,
        *,
        username: str,
        http_password: str,
        tree_resolver: Callable[[str], str] | None = None,
    ) -> None:
        if not callable(getattr(transport, "get_json", None)) or not callable(
            getattr(transport, "post_json", None)
        ):
            raise GerritMergerHostError(
                "transport must provide get_json() and post_json()"
            )
        if not isinstance(project, str) or _PROJECT.fullmatch(project.strip()) is None:
            raise GerritMergerHostError("Gerrit project is invalid")
        if not isinstance(web_base_url, str) or not web_base_url.strip():
            raise GerritMergerHostError("Gerrit web base URL is required")
        try:
            parts = urlsplit(web_base_url.strip())
            port = parts.port
        except ValueError:
            raise GerritMergerHostError("Gerrit web base URL is invalid") from None
        if parts.scheme.lower() not in {"http", "https"}:
            raise GerritMergerHostError("Gerrit web base URL must use http or https")
        if not parts.hostname or parts.username is not None or parts.password is not None:
            raise GerritMergerHostError(
                "Gerrit web base URL must identify a host without credentials"
            )
        if parts.query or parts.fragment or parts.path.rstrip("/") not in {"", "/a"}:
            raise GerritMergerHostError(
                "Gerrit web base URL must be an origin without a path"
            )
        host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
        suffix = f":{port}" if port is not None else ""
        if not isinstance(username, str) or not username.strip() or ":" in username:
            raise GerritMergerHostError("Gerrit merger username is invalid")
        if not isinstance(http_password, str) or not http_password:
            raise GerritMergerHostError("Gerrit merger HTTP password is required")
        self._transport = transport
        self._project = project.strip()
        self._api_base = f"{parts.scheme.lower()}://{host}{suffix}/a"
        self._username = username.strip()
        self._http_password = http_password
        if tree_resolver is not None and not callable(tree_resolver):
            raise GerritMergerHostError("tree_resolver must be callable")
        self._tree_resolver = tree_resolver

    @property
    def project(self) -> str:
        return self._project

    def current_change(self, target: MergeTarget) -> HostChange:
        number = self._validated_target(target)
        change = self._change(number)
        if _text(change.get("status"), "change.status") != "NEW":
            raise GerritMergerHostError("Gerrit change is not open for submit")
        head = _sha(change.get("current_revision"), "change.current_revision")
        revisions = change.get("revisions")
        if not isinstance(revisions, Mapping):
            raise GerritMergerHostError("Gerrit change is missing revisions")
        revision = revisions.get(head)
        if not isinstance(revision, Mapping):
            raise GerritMergerHostError(
                "Gerrit change is missing current revision info"
            )
        commit = revision.get("commit")
        if not isinstance(commit, Mapping):
            raise GerritMergerHostError("Gerrit revision is missing commit data")
        parents = _parent_shas(commit)
        if not parents:
            raise GerritMergerHostError("Gerrit revision commit has no parent")
        tree = self._commit_tree(head)
        return HostChange(base_sha=parents[0], head_sha=head, tree_sha=tree)

    def merge(self, target: MergeTarget, *, expected_head: str) -> dict[str, Any]:
        number = self._validated_target(target)
        if not isinstance(expected_head, str) or _SHA.fullmatch(expected_head) is None:
            raise GerritMergerHostError("expected_head must be a 40-character SHA")
        current = self.current_change(target)
        if current.head_sha.lower() != expected_head.lower():
            raise GerritMergerHostError(
                "Gerrit current patchset no longer matches expected head"
            )
        submit_url = f"{self._api_base}/changes/{number}/submit"
        self._post(submit_url, {"wait_for_merge": True})
        submitted = self._change(number)
        status = _text(submitted.get("status"), "change.status")
        if status != "MERGED":
            raise GerritMergerHostError(
                f"Gerrit change is {status}, not MERGED after submit"
            )
        branch = _text(submitted.get("branch"), "change.branch")
        if _BRANCH.fullmatch(branch) is None:
            raise GerritMergerHostError("Gerrit submitted change branch is invalid")
        branch_url = (
            f"{self._api_base}/projects/{quote(self._project, safe='')}"
            f"/branches/{quote(branch, safe='')}"
        )
        branch_info = self._get_mapping(branch_url, "Gerrit branch response must be an object")
        landed = _sha(branch_info.get("revision"), "branch.revision")
        landed_tree = self._commit_tree(landed)
        return {
            "sha": landed,
            "tree_sha": landed_tree,
            "status": "MERGED",
            "branch": branch,
            "change": number,
        }

    def _validated_target(self, target: MergeTarget) -> str:
        if not isinstance(target, MergeTarget):
            raise GerritMergerHostError("target must be a MergeTarget")
        if target.provider != "gerrit":
            raise GerritMergerHostError("target provider must be gerrit")
        if target.repo != self._project:
            raise GerritMergerHostError("target repo does not match Gerrit project")
        if not isinstance(target.change_id, str) or _CHANGE_ID.fullmatch(target.change_id) is None:
            raise GerritMergerHostError(
                "target change_id must be a numeric Gerrit change number"
            )
        return target.change_id

    def _change(self, number: str) -> Mapping[str, Any]:
        url = (
            f"{self._api_base}/changes/{number}?"
            + urlencode(_CHANGE_OPTIONS)
        )
        change = self._get_mapping(url, "Gerrit change response must be an object")
        if change.get("project") != self._project:
            raise GerritMergerHostError(
                "Gerrit change project does not match the configured project"
            )
        if str(change.get("number", change.get("_number"))) != number:
            raise GerritMergerHostError(
                "Gerrit change number does not match the requested change"
            )
        return change

    def _commit_tree(self, commit_sha: str) -> str:
        url = (
            f"{self._api_base}/projects/{quote(self._project, safe='')}"
            f"/commits/{quote(commit_sha.lower(), safe='')}"
        )
        payload = self._get_mapping(url, "Gerrit commit response must be an object")
        commit = payload.get("commit", commit_sha)
        if not isinstance(commit, str) or commit.lower() != commit_sha.lower():
            raise GerritMergerHostError("Gerrit commit response does not match request")
        tree = payload.get("tree")
        if isinstance(tree, Mapping) and tree.get("sha") is not None:
            return _sha(tree.get("sha"), "commit.tree.sha")
        if payload.get("tree_sha") is not None:
            return _sha(payload.get("tree_sha"), "commit.tree_sha")
        if self._tree_resolver is not None:
            return _sha(self._tree_resolver(commit_sha), "commit.tree_sha")
        raise GerritMergerHostError(
            "Gerrit commit response is missing tree and no tree_resolver is configured"
        )

    def _get_mapping(self, url: str, message: str) -> Mapping[str, Any]:
        try:
            payload = self._transport.get_json(
                url, self._username, self._http_password
            )
        except Exception:
            raise GerritMergerHostError("Gerrit GET request failed safely") from None
        if not isinstance(payload, Mapping):
            raise GerritMergerHostError(message)
        return payload

    def _post(self, url: str, payload: Mapping[str, Any]) -> None:
        try:
            self._transport.post_json(
                url, self._username, self._http_password, payload
            )
        except Exception:
            raise GerritMergerHostError("Gerrit submit request failed safely") from None


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise GerritMergerHostError(f"{name} must be a non-empty string")
    text = value.strip()
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        raise GerritMergerHostError(f"{name} must not contain control characters")
    return text


def _sha(value: object, name: str) -> str:
    if not isinstance(value, str) or _SHA.fullmatch(value.strip()) is None:
        raise GerritMergerHostError(f"{name} must be a 40-character hexadecimal SHA")
    return value.strip().lower()


def _parent_shas(commit: Mapping[str, Any]) -> tuple[str, ...]:
    raw = commit.get("parents")
    if raw is None:
        return ()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, list):
        raise GerritMergerHostError("commit.parents must be a list")
    parents: list[str] = []
    for item in raw:
        if isinstance(item, Mapping):
            item = item.get("commit")
        parents.append(_sha(item, "commit.parents[]"))
    return tuple(parents)


__all__ = [
    "GerritMergerHostError",
    "GerritMergerTransport",
    "GerritSubmitHost",
]
