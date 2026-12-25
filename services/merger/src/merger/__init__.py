"""Consumed-permit merger identity for the hosted Change Harness service.

The merger is separate from the publisher and the control plane. It has no
check-run permission and cannot create a verdict. It requires a consumed permit
bound to the exact repository, base, head, result tree, and policy digest, and
re-reads the host head immediately before the merge write.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

_SHA = re.compile(r"^[0-9a-f]{40}$")
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_REPO = re.compile(r"^[^/\s]+/[^/\s]+$")
_CHECK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
_PROVIDERS = frozenset({"github", "gitlab", "gerrit"})
_VERDICTS = frozenset({"PASS", "FAIL", "INCOMPLETE"})
_PRINCIPAL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,199}$")


class MergerError(RuntimeError):
    """The merge request is invalid or a precondition failed."""


def _text(value: object, name: str, limit: int = 256) -> str:
    if not isinstance(value, str) or not value.strip():
        raise MergerError(f"{name} must be a non-empty string")
    text = value.strip()
    if len(text) > limit:
        raise MergerError(f"{name} is too long")
    return text


def _sha(value: object, name: str) -> str:
    text = _text(value, name, 40)
    if _SHA.fullmatch(text) is None:
        raise MergerError(f"{name} must be a 40-character hexadecimal SHA")
    return text


def _digest(value: object, name: str) -> str:
    text = _text(value, name, 71)
    if _DIGEST.fullmatch(text) is None:
        raise MergerError(f"{name} must be a sha256 digest")
    return text


def _positive_id(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise MergerError(f"{name} must be a positive integer")
    return value


def _non_negative_id(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise MergerError(f"{name} must be a non-negative integer")
    return value


def _principal(value: object, name: str) -> str:
    text = _text(value, name, 200)
    if _PRINCIPAL.fullmatch(text) is None:
        raise MergerError(f"{name} contains invalid characters")
    return text


def _timestamp(value: object, name: str) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise MergerError(f"{name} must be an ISO-8601 timestamp") from None
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise MergerError(f"{name} must be a timezone-aware datetime")
    return value.astimezone(UTC)


@dataclass(frozen=True)
class MergeTarget:
    provider: str
    repo: str
    change_id: str
    base_sha: str
    head_sha: str
    tree_sha: str
    policy_digest: str
    check_name: str

    def __post_init__(self) -> None:
        provider = _text(self.provider, "provider", 16).casefold()
        if provider not in _PROVIDERS:
            raise MergerError("provider must be github, gitlab, or gerrit")
        object.__setattr__(self, "provider", provider)
        repo = _text(self.repo, "repo", 200)
        if _REPO.fullmatch(repo) is None:
            raise MergerError("repo must be owner/name")
        object.__setattr__(self, "repo", repo)
        object.__setattr__(
            self, "change_id", _text(self.change_id, "change_id", 128)
        )
        object.__setattr__(self, "base_sha", _sha(self.base_sha, "base_sha"))
        object.__setattr__(self, "head_sha", _sha(self.head_sha, "head_sha"))
        object.__setattr__(self, "tree_sha", _sha(self.tree_sha, "tree_sha"))
        object.__setattr__(
            self, "policy_digest", _digest(self.policy_digest, "policy_digest")
        )
        check = _text(self.check_name, "check_name", 128)
        if _CHECK.fullmatch(check) is None:
            raise MergerError("check_name contains invalid characters")
        object.__setattr__(self, "check_name", check)

    def to_dict(self) -> dict[str, str]:
        return {
            "provider": self.provider,
            "repo": self.repo,
            "change_id": self.change_id,
            "base_sha": self.base_sha,
            "head_sha": self.head_sha,
            "tree_sha": self.tree_sha,
            "policy_digest": self.policy_digest,
            "check_name": self.check_name,
        }


@dataclass(frozen=True)
class HostChange:
    base_sha: str
    head_sha: str
    tree_sha: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "base_sha", _sha(self.base_sha, "base_sha"))
        object.__setattr__(self, "head_sha", _sha(self.head_sha, "head_sha"))
        if self.tree_sha is not None:
            object.__setattr__(
                self, "tree_sha", _sha(self.tree_sha, "tree_sha")
            )


@dataclass(frozen=True)
class PermitState:
    consumed: bool
    verdict: str
    repo: str
    change_id: str
    base_sha: str
    head_sha: str
    result_tree_sha: str
    policy_digest: str
    expires_at: datetime | str
    permit_digest: str
    permit_id: str = ""
    app_id: int = 0
    installation_id: int = 0
    verdict_check_run_id: int = 0
    signature_verified: bool = False
    adjudicator_principal: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.consumed, bool):
            raise MergerError("consumed must be a bool")
        verdict = _text(self.verdict, "verdict", 16).upper()
        if verdict not in _VERDICTS:
            raise MergerError("verdict must be PASS, FAIL, or INCOMPLETE")
        object.__setattr__(self, "verdict", verdict)
        object.__setattr__(
            self, "repo", _text(self.repo, "repo", 200)
        )
        if _REPO.fullmatch(self.repo) is None:
            raise MergerError("repo must be owner/name")
        object.__setattr__(
            self, "change_id", _text(self.change_id, "change_id", 128)
        )
        object.__setattr__(self, "base_sha", _sha(self.base_sha, "base_sha"))
        object.__setattr__(self, "head_sha", _sha(self.head_sha, "head_sha"))
        object.__setattr__(
            self,
            "result_tree_sha",
            _sha(self.result_tree_sha, "result_tree_sha"),
        )
        object.__setattr__(
            self, "policy_digest", _digest(self.policy_digest, "policy_digest")
        )
        object.__setattr__(
            self, "expires_at", _timestamp(self.expires_at, "expires_at")
        )
        object.__setattr__(
            self, "permit_digest", _digest(self.permit_digest, "permit_digest")
        )
        if self.permit_id:
            object.__setattr__(
                self, "permit_id", _text(self.permit_id, "permit_id", 200)
            )
        object.__setattr__(
            self, "app_id", _non_negative_id(self.app_id, "app_id")
        )
        object.__setattr__(
            self,
            "installation_id",
            _non_negative_id(self.installation_id, "installation_id"),
        )
        object.__setattr__(
            self,
            "verdict_check_run_id",
            _non_negative_id(
                self.verdict_check_run_id, "verdict_check_run_id"
            ),
        )
        if not isinstance(self.signature_verified, bool):
            raise MergerError("signature_verified must be a bool")
        if self.adjudicator_principal:
            object.__setattr__(
                self,
                "adjudicator_principal",
                _principal(
                    self.adjudicator_principal, "adjudicator_principal"
                ),
            )


@dataclass(frozen=True)
class MergeRequest:
    target: MergeTarget
    permit: object
    now: datetime | str | None = None
    expected_app_id: int | None = None
    expected_installation_id: int | None = None
    expected_adjudicator_principal: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.target, MergeTarget):
            raise MergerError("target must be a MergeTarget")
        if self.expected_app_id is not None:
            _positive_id(self.expected_app_id, "expected_app_id")
        if self.expected_installation_id is not None:
            _positive_id(
                self.expected_installation_id, "expected_installation_id"
            )
        if self.expected_adjudicator_principal is not None:
            object.__setattr__(
                self,
                "expected_adjudicator_principal",
                _principal(
                    self.expected_adjudicator_principal,
                    "expected_adjudicator_principal",
                ),
            )


@dataclass(frozen=True)
class MergeOutcome:
    merged: bool
    reasons: tuple[str, ...]
    merge_commit_sha: str | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.merged, bool):
            raise MergerError("merged must be a bool")
        reasons = tuple(self.reasons)
        if not all(isinstance(reason, str) and reason for reason in reasons):
            raise MergerError("reasons must contain non-empty strings")
        object.__setattr__(self, "reasons", reasons)
        if self.merge_commit_sha is not None:
            object.__setattr__(
                self,
                "merge_commit_sha",
                _sha(self.merge_commit_sha, "merge_commit_sha"),
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.merged,
            "merged": self.merged,
            "reasons": list(self.reasons),
            "merge_commit_sha": self.merge_commit_sha,
            "error": self.error,
            "creates_check_run": False,
            "authorizes_merge": self.merged,
        }


@runtime_checkable
class PermitVerifier(Protocol):
    def verify(
        self, permit: object, target: MergeTarget, now: datetime
    ) -> PermitState: ...


@runtime_checkable
class HostMerger(Protocol):
    def current_change(self, target: MergeTarget) -> HostChange: ...

    def merge(self, target: MergeTarget, *, expected_head: str) -> object: ...


@runtime_checkable
class AuditSink(Protocol):
    def record(self, event: Mapping[str, Any]) -> None: ...


def merge_precondition_errors(
    target: MergeTarget,
    state: PermitState,
    *,
    expected_app_id: int | None,
    expected_installation_id: int | None = None,
    expected_adjudicator_principal: str | None = None,
    require_signed_permit: bool = True,
) -> list[tuple[str, str]]:
    """Return ``(error, reason)`` pairs for missing/untrusted permit provenance.

    The permit verifier is the only component allowed to return ``PermitState``;
    this check makes its trust claims explicit so a fake or context-only success
    cannot reach the host merge call.
    """

    failures: list[tuple[str, str]] = []
    if require_signed_permit and not state.signature_verified:
        failures.append(
            ("permit_signature_not_verified", "permit signature is not verified")
        )
    if target.provider in {"gerrit", "gitlab"}:
        if expected_adjudicator_principal is None:
            failures.append(
                (
                    "adjudicator_principal_missing",
                    "configured adjudicator principal is required for "
                    f"{target.provider}",
                )
            )
        else:
            expected_principal = _principal(
                expected_adjudicator_principal,
                "expected_adjudicator_principal",
            )
            if not state.adjudicator_principal:
                failures.append(
                    (
                        "permit_adjudicator_principal_missing",
                        "permit is missing adjudicator principal",
                    )
                )
            elif state.adjudicator_principal != expected_principal:
                failures.append(
                    (
                        "permit_adjudicator_principal_mismatch",
                        "permit adjudicator principal does not match the "
                        "configured adjudicator",
                    )
                )
        return failures
    if target.provider != "github":
        failures.append(
            (
                "adjudicator_app_binding_unsupported",
                f"adjudicator App provenance is unsupported for {target.provider}",
            )
        )
        return failures
    if expected_app_id is None:
        failures.append(
            (
                "adjudicator_app_id_missing",
                "configured adjudicator app id is required",
            )
        )
    elif _positive_id(expected_app_id, "expected_app_id") != state.app_id:
        if state.app_id <= 0:
            failures.append(
                ("permit_app_id_missing", "permit is missing adjudicator app id")
            )
        else:
            failures.append(
                (
                    "permit_app_id_mismatch",
                    "permit app id does not match the configured adjudicator App",
                )
            )
    if expected_installation_id is not None:
        expected = _positive_id(
            expected_installation_id, "expected_installation_id"
        )
        if state.installation_id <= 0:
            failures.append(
                (
                    "permit_installation_id_missing",
                    "permit is missing adjudicator installation id",
                )
            )
        elif state.installation_id != expected:
            failures.append(
                (
                    "permit_installation_id_mismatch",
                    "permit installation id does not match the configured "
                    "adjudicator installation",
                )
            )
    return failures


class Merger:
    """Merge only a consumed permit bound to the exact host change."""

    def __init__(
        self,
        host: HostMerger,
        verifier: PermitVerifier,
        *,
        audit: AuditSink | None = None,
        clock: Callable[[], datetime] | None = None,
        expected_app_id: int | None = None,
        expected_installation_id: int | None = None,
        expected_adjudicator_principal: str | None = None,
        require_signed_permit: bool = True,
    ) -> None:
        if not callable(getattr(host, "current_change", None)) or not callable(
            getattr(host, "merge", None)
        ):
            raise MergerError("host must provide current_change() and merge()")
        if not callable(getattr(verifier, "verify", None)):
            raise MergerError("verifier must provide verify()")
        if expected_app_id is not None:
            _positive_id(expected_app_id, "expected_app_id")
        if expected_installation_id is not None:
            _positive_id(expected_installation_id, "expected_installation_id")
        if expected_adjudicator_principal is not None:
            _principal(
                expected_adjudicator_principal,
                "expected_adjudicator_principal",
            )
        self._host = host
        self._verifier = verifier
        self._audit = audit
        self._clock = clock or (lambda: datetime.now(tz=UTC))
        self._expected_app_id = expected_app_id
        self._expected_installation_id = expected_installation_id
        self._expected_adjudicator_principal = expected_adjudicator_principal
        self._require_signed_permit = require_signed_permit

    def _identity(
        self, request: MergeRequest
    ) -> tuple[int | None, int | None, str | None]:
        expected_app = (
            request.expected_app_id
            if request.expected_app_id is not None
            else self._expected_app_id
        )
        expected_installation = (
            request.expected_installation_id
            if request.expected_installation_id is not None
            else self._expected_installation_id
        )
        expected_principal = (
            request.expected_adjudicator_principal
            if request.expected_adjudicator_principal is not None
            else self._expected_adjudicator_principal
        )
        return expected_app, expected_installation, expected_principal

    def _record_refusal(
        self,
        target: MergeTarget,
        reason: str,
        error: str,
        state: PermitState | None = None,
    ) -> None:
        if self._audit is None:
            return
        event: dict[str, Any] = {
            "action": "merge_refused",
            "target": target.to_dict(),
            "reason": reason,
            "error": error,
        }
        if state is not None:
            event["permit_digest"] = state.permit_digest
            event["permit_id"] = state.permit_id
            event["app_id"] = state.app_id
            event["installation_id"] = state.installation_id
            if state.adjudicator_principal:
                event["adjudicator_principal"] = state.adjudicator_principal
        try:
            self._audit.record(event)
        except Exception:
            # The refusal stands even when the audit sink is down.
            pass

    def verify_only(self, request: MergeRequest) -> PermitState:
        if not isinstance(request, MergeRequest):
            raise MergerError("request must be a MergeRequest")
        now = _timestamp(
            request.now if request.now is not None else self._clock(),
            "now",
        )
        return self._verifier.verify(request.permit, request.target, now)

    def merge(self, request: MergeRequest) -> MergeOutcome:
        if not isinstance(request, MergeRequest):
            raise MergerError("request must be a MergeRequest")
        target = request.target
        now = _timestamp(
            request.now if request.now is not None else self._clock(),
            "now",
        )
        try:
            state = self._verifier.verify(request.permit, target, now)
        except Exception:
            return MergeOutcome(
                merged=False,
                reasons=("permit verification failed",),
                error="permit_verification_failed",
            )
        if not isinstance(state, PermitState):
            return MergeOutcome(
                merged=False,
                reasons=("permit verification returned no state",),
                error="permit_verification_failed",
            )

        expected_app, expected_installation, expected_principal = self._identity(
            request
        )
        provenance_failures = merge_precondition_errors(
            target,
            state,
            expected_app_id=expected_app,
            expected_installation_id=expected_installation,
            expected_adjudicator_principal=expected_principal,
            require_signed_permit=self._require_signed_permit,
        )
        if provenance_failures:
            error, reason = provenance_failures[0]
            self._record_refusal(target, reason, error, state)
            return MergeOutcome(
                merged=False,
                reasons=(reason,),
                error=error,
            )

        reasons = ["consumed permit verified"]
        if not state.consumed:
            self._record_refusal(
                target, "permit is not consumed", "permit_not_consumed", state
            )
            return MergeOutcome(
                merged=False,
                reasons=("permit is not consumed",),
                error="permit_not_consumed",
            )
        if state.verdict != "PASS":
            reason = f"permit verdict is {state.verdict}"
            self._record_refusal(
                target, reason, "permit_not_pass", state
            )
            return MergeOutcome(
                merged=False,
                reasons=(reason,),
                error="permit_not_pass",
            )
        if state.expires_at <= now:
            self._record_refusal(
                target, "permit is expired", "permit_expired", state
            )
            return MergeOutcome(
                merged=False,
                reasons=("permit is expired",),
                error="permit_expired",
            )
        if (
            state.repo != target.repo
            or state.change_id != target.change_id
            or state.base_sha != target.base_sha
            or state.head_sha != target.head_sha
            or state.result_tree_sha != target.tree_sha
            or state.policy_digest != target.policy_digest
        ):
            self._record_refusal(
                target,
                "consumed permit does not match the host target",
                "permit_binding_mismatch",
                state,
            )
            return MergeOutcome(
                merged=False,
                reasons=("consumed permit does not match the host target",),
                error="permit_binding_mismatch",
            )

        try:
            current = self._host.current_change(target)
        except Exception:
            return MergeOutcome(
                merged=False,
                reasons=tuple(reasons) + ("host state is unavailable",),
                error="host_unavailable",
            )
        if not isinstance(current, HostChange):
            return MergeOutcome(
                merged=False,
                reasons=tuple(reasons) + ("host state is malformed",),
                error="host_state_invalid",
            )
        if (
            current.base_sha != target.base_sha
            or current.head_sha != target.head_sha
            or (
                current.tree_sha is not None
                and current.tree_sha != target.tree_sha
            )
        ):
            return MergeOutcome(
                merged=False,
                reasons=tuple(reasons) + ("host state changed before merge",),
                error="host_state_changed",
            )

        if self._audit is not None:
            try:
                self._audit.record(
                    {
                        "action": "merge",
                        "target": target.to_dict(),
                        "permit_digest": state.permit_digest,
                        "permit_id": state.permit_id,
                    }
                )
            except Exception:
                return MergeOutcome(
                    merged=False,
                    reasons=tuple(reasons) + ("audit sink is unavailable",),
                    error="audit_unavailable",
                )

        try:
            response = self._host.merge(
                target, expected_head=target.head_sha
            )
        except Exception:
            return MergeOutcome(
                merged=False,
                reasons=tuple(reasons) + ("host merge failed",),
                error="merge_failed",
            )
        commit = _merge_sha(response)
        return MergeOutcome(
            merged=True,
            reasons=tuple(reasons),
            merge_commit_sha=commit,
        )


def _merge_sha(response: object) -> str | None:
    if isinstance(response, str):
        candidate = response
    elif isinstance(response, Mapping):
        candidate = response.get("sha")
    else:
        candidate = getattr(response, "sha", None)
    if isinstance(candidate, str) and _SHA.fullmatch(candidate.strip()):
        return candidate.strip()
    return None


__all__ = [
    "AuditSink",
    "HostChange",
    "HostMerger",
    "MergeOutcome",
    "MergeRequest",
    "MergeTarget",
    "Merger",
    "MergerError",
    "PermitState",
    "PermitVerifier",
    "merge_precondition_errors",
]
