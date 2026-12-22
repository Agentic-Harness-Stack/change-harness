"""Host-neutral CI binding and read-only provider check-run observation.

A CI binding records the exact repository, protected branch, workflow/job and
expected check names the operator confirmed.  It is only a local statement of
intent: it never enables branch protection, required checks, or merge
authority.  Observed evidence is added only after a provider check-run is read
for a specific head SHA, with the exact check names, repository, head SHA and
authoring App identity verified.  A context name without an App identity is
never accepted as proof.

GitHub is the only host with a live read-only check-run observer here, and it
uses an injected transport and token provider.  GitLab is contract-only
(commit statuses/pipelines are not GitHub check-runs); Gerrit is unsupported
(labels/comments are not check-runs).  Neither host fakes check-run data.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from .github_settings import (
    DEFAULT_API_BASE,
    HttpResponse,
    TransportError,
    UrllibHttpTransport,
)

SCHEMA = "change-harness/ci-binding/v0.1"
GATE_CHECK = "change-harness/verdict"
STATUSES = ("unbound", "awaiting_auth", "bound", "observed", "mismatch", "error")
EVIDENCE_OBS_STATES = ("unobserved", "observed", "mismatch", "error")

_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
_SHA = re.compile(r"[0-9a-fA-F]{40}")
_APP_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_MAX_CHECK_NAMES = 50
_MAX_CHECK_NAME_LENGTH = 200
_MAX_CHECK_RUNS = 1000
_SECRET_MARKERS = (
    "PRIVATE KEY",
    "-----BEGIN ",
    "GHP_",
    "GITHUB_PAT_",
    "GHO_",
    "GHS_",
    "GHU_",
    "XOXB-",
    "XOXP-",
    "AKIA",
    "GLPAT-",
)
_SECRET_ASSIGNMENT = re.compile(
    r"\b(?:password|passwd|token|secret|api[_-]?key)\s*[:=]\s*\S+",
    re.IGNORECASE,
)
_CHECK_NAME_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class CiBindingError(ValueError):
    """A safe, caller-facing CI binding validation or state failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class TokenProviderError(RuntimeError):
    """A token provider failed; the message never includes token material."""


@runtime_checkable
class TokenProvider(Protocol):
    def token(self) -> str | None:
        ...


@runtime_checkable
class CheckRunObserver(Protocol):
    provider: str

    def observe(
        self,
        *,
        repo: str,
        head_sha: str,
        expected_check_names: Sequence[str],
        **kwargs: Any,
    ) -> "CheckRunObservationResult":
        ...


@dataclass(frozen=True)
class CiBindingTarget:
    repo: str
    branch: str
    workflow: str
    job: str
    expected_check_names: tuple[str, ...]
    expected_app_id: int | None = None
    expected_installation_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "repo": self.repo,
            "branch": self.branch,
            "protected_branch": self.branch,
            "workflow": self.workflow,
            "job": self.job,
            "expected_check_names": list(self.expected_check_names),
            "expected_app_id": self.expected_app_id,
            "expected_installation_id": self.expected_installation_id,
        }


@dataclass(frozen=True)
class CheckRunRecord:
    name: str
    head_sha: str | None
    status: str | None
    conclusion: str | None
    app_id: int | None
    app_slug: str | None = None
    installation_id: int | None = None
    check_run_id: int | None = None
    repo: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "head_sha": self.head_sha,
            "status": self.status,
            "conclusion": self.conclusion,
            "app_id": self.app_id,
            "app_slug": self.app_slug,
            "installation_id": self.installation_id,
            "check_run_id": self.check_run_id,
            "repo": self.repo,
        }


@dataclass(frozen=True)
class CheckRunObservationResult:
    provider: str
    status: str
    evidence_obs: str
    head_sha: str | None = None
    observed_check_names: tuple[str, ...] = ()
    observed_checks: tuple[CheckRunRecord, ...] = ()
    missing_check_names: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    reason_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "status": self.status,
            "evidence_obs": self.evidence_obs,
            "head_sha": self.head_sha,
            "observed_check_names": list(self.observed_check_names),
            "observed_checks": [check.to_dict() for check in self.observed_checks],
            "missing_check_names": list(self.missing_check_names),
            "reasons": list(self.reasons),
            "reason_code": self.reason_code,
        }


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        text = value.strip()
        # Non-ASCII decimal digits (Arabic-Indic "١٢٣", fullwidth "１５３６８")
        # satisfy isdigit()/isdecimal() and are silently coerced by int(), so
        # a malformed identity string could bind the wrong App. Only ASCII
        # decimals are valid GitHub ids; non-decimal numerals (e.g. "²", "③")
        # are excluded too, and the bounded try/except contains Python 3.11+'s
        # integer-string conversion limit. Malformed input never crashes or
        # coerces.
        if text.isascii() and text.isdecimal():
            try:
                parsed = int(text)
            except ValueError:
                return None
            return parsed if parsed > 0 else None
    return None


def _repository(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.startswith("https://github.com/"):
        text = text[len("https://github.com/") :]
    if text.endswith(".git"):
        text = text[:-4]
    text = text.strip("/")
    if _REPOSITORY.fullmatch(text) is None:
        return None
    return text


def safe_check_name(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > _MAX_CHECK_NAME_LENGTH:
        return None
    if _CHECK_NAME_CONTROL.search(text):
        return None
    if text.startswith("/") or "://" in text:
        return None
    upper = text.upper()
    if any(marker in upper for marker in _SECRET_MARKERS):
        return None
    if _SECRET_ASSIGNMENT.search(text):
        return None
    return text


def _sha(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if _SHA.fullmatch(text) is None:
        return None
    return text.lower()


def _safe_label(value: Any, limit: int = 100) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > limit:
        return None
    if _CHECK_NAME_CONTROL.search(text):
        return None
    upper = text.upper()
    if any(marker in upper for marker in _SECRET_MARKERS):
        return None
    if _SECRET_ASSIGNMENT.search(text):
        return None
    return text


def _resolve_token(token_provider: Any) -> str | None:
    if token_provider is None:
        return None
    try:
        if isinstance(token_provider, str):
            value: Any = token_provider
        elif isinstance(token_provider, Mapping):
            value = token_provider.get("token") or token_provider.get("access_token")
        elif callable(getattr(token_provider, "token", None)):
            value = token_provider.token()
        elif callable(getattr(token_provider, "get_token", None)):
            value = token_provider.get_token()
        elif callable(getattr(token_provider, "get_access_token", None)):
            value = token_provider.get_access_token()
        elif callable(token_provider):
            value = token_provider()
        elif hasattr(token_provider, "token"):
            value = token_provider.token
        else:
            value = getattr(token_provider, "access_token", None)
    except Exception:  # noqa: BLE001 - never surface provider exception details
        raise TokenProviderError("token provider failed") from None
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _check_run_installation_id(run: Mapping[str, Any]) -> int | None:
    for direct in (
        run.get("installation_id"),
        _mapping_value(run, "installation", "id"),
        _mapping_value(run, "app", "installation_id"),
        _mapping_value(run, "check_suite", "app", "installation_id"),
    ):
        parsed = _positive_int(direct)
        if parsed is not None:
            return parsed
    return None


def _mapping_value(value: Any, *keys: str) -> Any:
    current: Any = value
    for key in keys:
        if not isinstance(current, Mapping):
            return None
        current = current.get(key)
    return current


def _check_run_repository(run: Mapping[str, Any]) -> str | None:
    for candidate in (
        _mapping_value(run, "repository", "full_name"),
        _mapping_value(run, "repo", "full_name"),
        _mapping_value(run, "check_suite", "repository", "full_name"),
    ):
        parsed = _repository(candidate)
        if parsed is not None:
            return parsed
    return None


def _parse_check_run(run: Mapping[str, Any]) -> tuple[CheckRunRecord | None, str | None]:
    name = safe_check_name(run.get("name"))
    if name is None:
        return None, "check run has no safe name"
    app = run.get("app")
    app_id = _positive_int(app.get("id")) if isinstance(app, Mapping) else None
    if app_id is None:
        app_id = _positive_int(run.get("app_id"))
    raw_slug = app.get("slug") if isinstance(app, Mapping) else run.get("app_slug")
    app_slug = _safe_label(raw_slug) if isinstance(raw_slug, str) else None
    slug_valid = app_slug is not None and _APP_SLUG.fullmatch(app_slug) is not None
    raw_status = run.get("status")
    status_text = (
        _safe_label(raw_status, 40) if isinstance(raw_status, str) else None
    )
    status_value = status_text.lower() if status_text is not None else None
    raw_conclusion = run.get("conclusion")
    conclusion_text = (
        _safe_label(raw_conclusion, 60)
        if isinstance(raw_conclusion, str)
        else None
    )
    conclusion = (
        conclusion_text.lower() if conclusion_text is not None else None
    )
    record = CheckRunRecord(
        name=name,
        head_sha=_sha(run.get("head_sha")),
        status=status_value,
        conclusion=conclusion,
        app_id=app_id,
        app_slug=app_slug if slug_valid else None,
        installation_id=_check_run_installation_id(run),
        check_run_id=_positive_int(run.get("id")),
        repo=_check_run_repository(run),
    )
    return record, None


def _result(
    status: str,
    evidence_obs: str,
    *,
    head_sha: str | None = None,
    observed_check_names: Sequence[str] = (),
    observed_checks: Sequence[CheckRunRecord] = (),
    missing_check_names: Sequence[str] = (),
    reasons: Sequence[str] = (),
    reason_code: str | None = None,
) -> CheckRunObservationResult:
    return CheckRunObservationResult(
        provider="github",
        status=status if status in STATUSES else "error",
        evidence_obs=(
            evidence_obs if evidence_obs in EVIDENCE_OBS_STATES else "unobserved"
        ),
        head_sha=head_sha,
        observed_check_names=tuple(observed_check_names),
        observed_checks=tuple(observed_checks),
        missing_check_names=tuple(missing_check_names),
        reasons=tuple(reasons),
        reason_code=reason_code,
    )


class GitHubCheckRunObserver:
    """Read-only GitHub check-run observation for one exact head SHA.

    Only ``GET /repos/{owner}/{name}/commits/{sha}/check-runs`` is issued.  The
    token comes from the injected provider and is never returned, logged, or
    embedded in an error.  Check-run output text is never retained.
    """

    provider = "github"

    def __init__(
        self,
        transport: Any = None,
        token_provider: Any = None,
        *,
        api_base: str = DEFAULT_API_BASE,
    ) -> None:
        base = str(api_base or DEFAULT_API_BASE).rstrip("/")
        if not base.startswith("https://"):
            raise ValueError("GitHub API base must use HTTPS")
        self._transport: Any = transport
        self._token_provider = token_provider
        self._api_base = base

    def observe(
        self,
        *,
        repo: str,
        head_sha: str,
        expected_check_names: Sequence[str],
        expected_app_id: int | None = None,
        expected_installation_id: int | None = None,
        adjudicator_app_id: int | None = None,
        adjudicator_installation_id: int | None = None,
        adjudicator_check: str = GATE_CHECK,
    ) -> CheckRunObservationResult:
        canonical_repo = _repository(repo)
        if canonical_repo is None:
            return _result(
                "error",
                "error",
                reasons=("repository must be an exact owner/name slug",),
                reason_code="invalid_repository",
            )
        canonical_head = _sha(head_sha)
        if canonical_head is None:
            return _result(
                "error",
                "error",
                reasons=("head_sha must be a 40-character commit SHA",),
                reason_code="invalid_head_sha",
            )
        names: list[str] = []
        for raw in expected_check_names:
            name = safe_check_name(raw)
            if name is None:
                return _result(
                    "error",
                    "error",
                    head_sha=canonical_head,
                    reasons=("expected check name is malformed or unsafe",),
                    reason_code="invalid_check_name",
                )
            if name not in names:
                names.append(name)
        if not names or len(names) > _MAX_CHECK_NAMES:
            return _result(
                "error",
                "error",
                head_sha=canonical_head,
                reasons=("at least one expected check name is required",),
                reason_code="invalid_check_names",
            )
        if expected_app_id is not None and _positive_int(expected_app_id) is None:
            return _result(
                "error",
                "error",
                head_sha=canonical_head,
                reasons=("expected app_id must be a positive integer",),
                reason_code="invalid_expected_app",
            )
        if (
            expected_installation_id is not None
            and _positive_int(expected_installation_id) is None
        ):
            return _result(
                "error",
                "error",
                head_sha=canonical_head,
                reasons=("expected installation_id must be a positive integer",),
                reason_code="invalid_expected_installation",
            )
        if adjudicator_app_id is not None and _positive_int(adjudicator_app_id) is None:
            adjudicator_app_id = None
        if (
            adjudicator_installation_id is not None
            and _positive_int(adjudicator_installation_id) is None
        ):
            adjudicator_installation_id = None

        try:
            token = _resolve_token(self._token_provider)
        except TokenProviderError:
            return _result(
                "error",
                "error",
                head_sha=canonical_head,
                reasons=("the check-run token provider failed",),
                reason_code="token_provider_failed",
            )
        if token is None:
            return _result(
                "awaiting_auth",
                "unobserved",
                head_sha=canonical_head,
                reasons=("a read-only token provider is required to observe check-runs",),
                reason_code="auth_required",
            )

        url = (
            f"{self._api_base}/repos/{canonical_repo}/commits/"
            f"{canonical_head}/check-runs?per_page=100"
        )
        transport = self._transport if self._transport is not None else UrllibHttpTransport()
        try:
            response = transport.request("GET", url, token)
        except TransportError:
            return _result(
                "error",
                "error",
                head_sha=canonical_head,
                reasons=("GitHub check-run API request failed",),
                reason_code="api_request_failed",
            )
        except Exception as exc:  # noqa: BLE001 - never include token or raw text
            return _result(
                "error",
                "error",
                head_sha=canonical_head,
                reasons=(f"GitHub check-run API request failed ({exc.__class__.__name__})",),
                reason_code="api_request_failed",
            )
        status_code, payload = self._response_parts(response)
        if status_code is None:
            return _result(
                "error",
                "error",
                head_sha=canonical_head,
                reasons=("GitHub check-run API returned an unreadable response",),
                reason_code="api_response_invalid",
            )
        if status_code in (401, 403):
            return _result(
                "awaiting_auth",
                "unobserved",
                head_sha=canonical_head,
                reasons=("check-run observation was rejected for missing or insufficient auth",),
                reason_code="auth_rejected",
            )
        if status_code < 200 or status_code >= 300:
            return _result(
                "error",
                "error",
                head_sha=canonical_head,
                reasons=(f"GitHub check-run API returned HTTP {status_code}",),
                reason_code="api_http_error",
            )
        raw_runs: Any
        if isinstance(payload, list):
            raw_runs = payload
        elif isinstance(payload, Mapping):
            raw_runs = payload.get("check_runs")
        else:
            return _result(
                "error",
                "error",
                head_sha=canonical_head,
                reasons=("GitHub check-run response is not an object",),
                reason_code="api_response_invalid",
            )
        if not isinstance(raw_runs, list):
            return _result(
                "error",
                "error",
                head_sha=canonical_head,
                reasons=("GitHub check-run response is missing a check_runs list",),
                reason_code="api_response_invalid",
            )
        runs = [item for item in raw_runs[:_MAX_CHECK_RUNS] if isinstance(item, Mapping)]

        explicit_app = _positive_int(expected_app_id)
        explicit_installation = _positive_int(expected_installation_id)
        adjudicator = _positive_int(adjudicator_app_id)
        adjudicator_installation = _positive_int(adjudicator_installation_id)

        observed_names: list[str] = []
        observed_checks: list[CheckRunRecord] = []
        missing: list[str] = []
        rejected: list[str] = []
        pending: list[str] = []
        unresolved_gate_identity = False

        for name in names:
            required_app = explicit_app
            required_installation = explicit_installation
            if name == adjudicator_check and required_app is None:
                if adjudicator is None:
                    unresolved_gate_identity = True
                    rejected.append(
                        f"check run {name!r} requires the configured adjudicator App identity"
                    )
                    continue
                required_app = adjudicator
                required_installation = adjudicator_installation
            candidates = [run for run in runs if run.get("name") == name]
            if not candidates:
                missing.append(name)
                continue
            selected: CheckRunRecord | None = None
            name_pending = False
            name_reasons: list[str] = []
            for run in candidates:
                record, parse_error = _parse_check_run(run)
                if record is None:
                    name_reasons.append(parse_error or "check run is malformed")
                    continue
                if record.name != name:
                    continue
                if record.app_id is None:
                    name_reasons.append(
                        f"check run {name!r} has no App identity; context-name-only is not proof"
                    )
                    continue
                if required_app is not None and record.app_id != required_app:
                    name_reasons.append(
                        f"check run {name!r} was authored by App {record.app_id}, "
                        f"not the required App {required_app}"
                    )
                    continue
                if required_installation is not None:
                    if record.installation_id is None:
                        # A configured installation binding is a floor, not an
                        # optional hint. Mirroring adjudicator_identity_errors
                        # (verification/verify.py), a missing installation must
                        # fail closed with a named reason; only a present and
                        # matching id may count as observed evidence.
                        name_reasons.append(
                            f"check run {name!r} has no App installation identity; "
                            f"the configured installation {required_installation} is required"
                        )
                        continue
                    if record.installation_id != required_installation:
                        name_reasons.append(
                            f"check run {name!r} belongs to installation "
                            f"{record.installation_id}, not the required installation "
                            f"{required_installation}"
                        )
                        continue
                if record.head_sha is None:
                    name_reasons.append(
                        f"check run {name!r} is missing its head SHA"
                    )
                    continue
                if record.head_sha != canonical_head:
                    name_reasons.append(
                        f"check run {name!r} head SHA does not match the requested head"
                    )
                    continue
                if (
                    record.repo is not None
                    and record.repo.casefold() != canonical_repo.casefold()
                ):
                    name_reasons.append(
                        f"check run {name!r} repository does not match the bound repository"
                    )
                    continue
                if record.status is not None and record.status != "completed":
                    name_pending = True
                    name_reasons.append(
                        f"check run {name!r} is not completed yet ({record.status})"
                    )
                    continue
                if record.conclusion is None:
                    if record.status is None:
                        name_pending = True
                        name_reasons.append(
                            f"check run {name!r} has no status or conclusion yet"
                        )
                    else:
                        name_reasons.append(
                            f"check run {name!r} is completed without a conclusion"
                        )
                    continue
                if record.conclusion != "success":
                    name_reasons.append(
                        f"check run {name!r} conclusion is {record.conclusion!r}, not 'success'"
                    )
                    continue
                selected = record
                break
            if selected is not None:
                observed_names.append(name)
                observed_checks.append(selected)
                continue
            if name_pending and not name_reasons:
                pending.append(name)
            elif name_pending and all("not completed yet" in reason for reason in name_reasons):
                pending.append(name)
            else:
                if any("not completed yet" in reason for reason in name_reasons):
                    pending.append(name)
                rejected.extend(name_reasons)
                if not name_reasons:
                    rejected.append(f"check run {name!r} did not satisfy binding requirements")

        if rejected or missing:
            reasons = list(dict.fromkeys(rejected))
            if missing:
                reasons.append("missing expected check run(s): " + ", ".join(missing))
            return _result(
                "mismatch",
                "mismatch",
                head_sha=canonical_head,
                observed_check_names=observed_names,
                observed_checks=observed_checks,
                missing_check_names=missing,
                reasons=reasons,
                reason_code="evidence_mismatch",
            )
        if pending or unresolved_gate_identity:
            reasons = ["expected check run(s) are not completed with a success conclusion"]
            if pending:
                reasons.append("pending check run(s): " + ", ".join(pending))
            return _result(
                "bound",
                "unobserved",
                head_sha=canonical_head,
                observed_check_names=observed_names,
                observed_checks=observed_checks,
                reasons=reasons,
                reason_code="evidence_pending",
            )
        if len(observed_names) != len(names):
            return _result(
                "mismatch",
                "mismatch",
                head_sha=canonical_head,
                observed_check_names=observed_names,
                observed_checks=observed_checks,
                missing_check_names=[name for name in names if name not in observed_names],
                reasons=("not all expected check runs were observed",),
                reason_code="evidence_mismatch",
            )
        return _result(
            "observed",
            "observed",
            head_sha=canonical_head,
            observed_check_names=observed_names,
            observed_checks=observed_checks,
        )

    @staticmethod
    def _response_parts(response: Any) -> tuple[int | None, Any]:
        if isinstance(response, HttpResponse):
            return response.status, response.payload
        if isinstance(response, Mapping):
            raw_status = response.get("status")
            if "payload" in response:
                payload = response.get("payload")
            elif "body" in response:
                payload = response.get("body")
            elif "data" in response:
                payload = response.get("data")
            else:
                payload = response
            return (raw_status if isinstance(raw_status, int) else None), payload
        if isinstance(response, tuple) and len(response) == 2:
            raw_status, payload = response
            return (raw_status if isinstance(raw_status, int) else None), payload
        status = getattr(response, "status", None)
        if not isinstance(status, int):
            status = getattr(response, "status_code", None)
        payload = getattr(response, "payload", None)
        return (status if isinstance(status, int) else None), payload


def host_ci_support(host: str | None) -> dict[str, Any]:
    key = str(host or "").strip().lower()
    if key == "github":
        return {
            "host": "github",
            "status": "supported",
            "supported": True,
            "binding_supported": True,
            "check_run_observation_supported": True,
            "live_support": "implemented_unverified",
            "kind": "github_check_runs",
            "reason": None,
            "contract": {
                "endpoint": "GET /repos/{owner}/{name}/commits/{sha}/check-runs",
                "read_only": True,
                "requires_injected_token_provider": True,
                "requires_app_identity": True,
                "never_context_name_only": True,
            },
        }
    if key == "gitlab":
        return {
            "host": "gitlab",
            "status": "contract_only",
            "supported": False,
            "binding_supported": False,
            "check_run_observation_supported": False,
            "live_support": "contract_only",
            "kind": "gitlab_commit_statuses_not_check_runs",
            "reason": (
                "GitLab CI exposes pipelines and commit statuses, not GitHub "
                "check-runs; binding/observation is contract-only here and no "
                "check-run evidence is faked."
            ),
            "contract": {
                "expected_identity": "dedicated status bot or pipeline identity",
                "observed_surface": "commit status/pipeline status",
                "live_observation": "not_implemented",
            },
        }
    if key == "gerrit":
        return {
            "host": "gerrit",
            "status": "unsupported",
            "supported": False,
            "binding_supported": False,
            "check_run_observation_supported": False,
            "live_support": "unsupported",
            "kind": "gerrit_labels_not_check_runs",
            "reason": (
                "Gerrit has no check-run API; labels and comments are not "
                "check-runs, so CI binding/check-run observation is unsupported."
            ),
            "contract": {
                "expected_identity": "service account",
                "observed_surface": "label/comment",
                "live_observation": "unsupported",
            },
        }
    return {
        "host": "unknown",
        "status": "unsupported",
        "supported": False,
        "binding_supported": False,
        "check_run_observation_supported": False,
        "live_support": "unsupported",
        "kind": "host_unknown",
        "reason": (
            "no supported host repository remote was detected; CI binding and "
            "check-run observation require a GitHub repository."
        ),
        "contract": {},
    }


__all__ = [
    "CheckRunObservationResult",
    "CheckRunObserver",
    "CheckRunRecord",
    "CiBindingError",
    "CiBindingTarget",
    "EVIDENCE_OBS_STATES",
    "GATE_CHECK",
    "GitHubCheckRunObserver",
    "SCHEMA",
    "STATUSES",
    "TokenProvider",
    "TokenProviderError",
    "host_ci_support",
    "safe_check_name",
]
