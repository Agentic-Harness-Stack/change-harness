"""Verified status publisher for the hosted Change Harness service.

The publisher is a separate identity from the control plane and from the
merger. It consumes gate-signed evidence, asks the pinned core verifier whether
the exact host change may be reported, re-reads the host head immediately
before writing, records an audit event, and publishes at most one status. It
never creates a merge permit and never merges.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

from change_harness.verification.publisher import (
    STATUS_ACTION_REQUIRED,
    STATUS_BLOCKING,
    STATUS_SUCCESS,
    PublisherResult,
    verify_publisher_input,
)

_SHA = re.compile(r"^[0-9a-f]{40}$")
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_REPO = re.compile(r"^[^/\s]+/[^/\s]+$")
_CHANGE = re.compile(r"^[^\s]{1,128}$")
_CHECK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
_PROVIDERS = frozenset({"github", "gitlab", "gerrit"})
_STATUSES = frozenset({STATUS_SUCCESS, STATUS_ACTION_REQUIRED, STATUS_BLOCKING})


class PublisherError(RuntimeError):
    """The publication request is invalid or the publisher is misconfigured."""


def _text(value: object, name: str, limit: int = 256) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PublisherError(f"{name} must be a non-empty string")
    text = value.strip()
    if len(text) > limit:
        raise PublisherError(f"{name} is too long")
    return text


def _sha(value: object, name: str) -> str:
    text = _text(value, name, 40)
    if _SHA.fullmatch(text) is None:
        raise PublisherError(f"{name} must be a 40-character hexadecimal SHA")
    return text


def _digest(value: object, name: str) -> str:
    text = _text(value, name, 71)
    if _DIGEST.fullmatch(text) is None:
        raise PublisherError(f"{name} must be a sha256 digest")
    return text


@dataclass(frozen=True)
class PublicationTarget:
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
            raise PublisherError("provider must be github, gitlab, or gerrit")
        object.__setattr__(self, "provider", provider)
        repo = _text(self.repo, "repo", 200)
        if _REPO.fullmatch(repo) is None:
            raise PublisherError("repo must be owner/name")
        object.__setattr__(self, "repo", repo)
        object.__setattr__(
            self, "change_id", _text(self.change_id, "change_id", 128)
        )
        if _CHANGE.fullmatch(self.change_id) is None:
            raise PublisherError("change_id contains invalid characters")
        object.__setattr__(self, "base_sha", _sha(self.base_sha, "base_sha"))
        object.__setattr__(self, "head_sha", _sha(self.head_sha, "head_sha"))
        object.__setattr__(self, "tree_sha", _sha(self.tree_sha, "tree_sha"))
        object.__setattr__(
            self, "policy_digest", _digest(self.policy_digest, "policy_digest")
        )
        check = _text(self.check_name, "check_name", 128)
        if _CHECK.fullmatch(check) is None:
            raise PublisherError("check_name contains invalid characters")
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
class PublicationRequest:
    target: PublicationTarget
    bundle: object
    permit: object
    evidence: object
    delivery_id: str | None = None
    now: datetime | str | None = None
    expected_app_id: int | None = None
    expected_installation_id: int | None = None
    verifier: object | None = None
    public_key: object | None = None
    trust_policy: object | None = None
    trust_policy_source: object | None = None
    trust_policy_root_public_key: object | None = None
    tenant: object | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.target, PublicationTarget):
            raise PublisherError("target must be a PublicationTarget")
        if self.delivery_id is not None:
            object.__setattr__(
                self, "delivery_id", _text(self.delivery_id, "delivery_id", 200)
            )


@dataclass(frozen=True)
class PublicationOutcome:
    published: bool
    status: str
    reasons: tuple[str, ...]
    result: Mapping[str, Any] | None = None
    idempotency_key: str = ""
    idempotent_replay: bool = False
    error: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.published, bool):
            raise PublisherError("published must be a bool")
        if self.status not in _STATUSES:
            raise PublisherError("status must be success, action_required, or blocking")
        reasons = tuple(self.reasons)
        if not all(isinstance(reason, str) and reason for reason in reasons):
            raise PublisherError("reasons must contain non-empty strings")
        object.__setattr__(self, "reasons", reasons)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.published and self.status == STATUS_SUCCESS,
            "published": self.published,
            "status": self.status,
            "reasons": list(self.reasons),
            "idempotency_key": self.idempotency_key,
            "idempotent_replay": self.idempotent_replay,
            "error": self.error,
            "result": dict(self.result) if self.result is not None else None,
            "authorizes_merge": False,
            "merge": "not_performed",
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> PublicationOutcome:
        result = value.get("result")
        return cls(
            published=bool(value.get("published")),
            status=str(value.get("status")),
            reasons=tuple(str(item) for item in value.get("reasons") or ()),
            result=result if isinstance(result, Mapping) else None,
            idempotency_key=str(value.get("idempotency_key") or ""),
            idempotent_replay=bool(value.get("idempotent_replay")),
            error=(
                str(value["error"]) if value.get("error") is not None else None
            ),
        )


@runtime_checkable
class HostPublisher(Protocol):
    def current_change(self, target: PublicationTarget) -> HostChange: ...

    def publish_status(
        self, target: PublicationTarget, decision: Mapping[str, Any]
    ) -> object: ...


@runtime_checkable
class AuditSink(Protocol):
    def record(self, event: Mapping[str, Any]) -> None: ...


@runtime_checkable
class IdempotencyStore(Protocol):
    def get(self, key: str) -> Mapping[str, Any] | None: ...

    def put(self, key: str, value: Mapping[str, Any]) -> None: ...


class InMemoryIdempotencyStore:
    def __init__(self) -> None:
        self._values: dict[str, dict[str, Any]] = {}

    def get(self, key: str) -> Mapping[str, Any] | None:
        value = self._values.get(key)
        return dict(value) if value is not None else None

    def put(self, key: str, value: Mapping[str, Any]) -> None:
        self._values[key] = dict(value)


def _now(value: datetime | str | None) -> datetime:
    if value is None:
        return datetime.now(tz=UTC)
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise PublisherError("now must be an ISO-8601 timestamp") from None
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise PublisherError("now must be a timezone-aware datetime")
    return value.astimezone(UTC)


class Publisher:
    """Verify then publish at most one status for an exact host change."""

    def __init__(
        self,
        host: HostPublisher,
        *,
        audit: AuditSink | None = None,
        idempotency: IdempotencyStore | None = None,
        verify: Callable[..., PublisherResult] = verify_publisher_input,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not callable(getattr(host, "current_change", None)) or not callable(
            getattr(host, "publish_status", None)
        ):
            raise PublisherError(
                "host must provide current_change() and publish_status()"
            )
        if not callable(verify):
            raise PublisherError("verify must be callable")
        self._host = host
        self._audit = audit
        self._idempotency = (
            InMemoryIdempotencyStore() if idempotency is None else idempotency
        )
        self._verify = verify
        self._clock = clock or (lambda: datetime.now(tz=UTC))

    def verify_only(self, request: PublicationRequest) -> PublisherResult:
        if not isinstance(request, PublicationRequest):
            raise PublisherError("request must be a PublicationRequest")
        target = request.target
        return self._verify(
            request.bundle,
            request.permit,
            request.evidence,
            repo=target.repo,
            base_sha=target.base_sha,
            head_sha=target.head_sha,
            tree_sha=target.tree_sha,
            policy_digest=target.policy_digest,
            check_name=target.check_name,
            expected_app_id=request.expected_app_id,
            expected_installation_id=request.expected_installation_id,
            now=request.now if request.now is not None else _now(None),
            delivery_id=request.delivery_id,
            verifier=request.verifier,
            public_key=request.public_key,
            trust_policy=request.trust_policy,
            trust_policy_source=request.trust_policy_source,
            trust_policy_root_public_key=request.trust_policy_root_public_key,
            tenant=request.tenant,
        )

    def publish(self, request: PublicationRequest) -> PublicationOutcome:
        if not isinstance(request, PublicationRequest):
            raise PublisherError("request must be a PublicationRequest")
        target = request.target
        try:
            result = self.verify_only(request)
        except Exception:
            return self._finish(
                request,
                published=False,
                status=STATUS_BLOCKING,
                reasons=("publisher verification failed",),
                error="verification_failed",
            )
        if not isinstance(result, PublisherResult):
            return self._finish(
                request,
                published=False,
                status=STATUS_BLOCKING,
                reasons=("publisher verification returned no result",),
                error="verification_failed",
            )

        status = result.status
        reasons = list(result.reasons)
        if status == STATUS_SUCCESS and not result.cryptographic_trust:
            status = STATUS_ACTION_REQUIRED
            reasons.append("cryptographic trust is not verified")
        if (
            result.repo != target.repo
            or result.base_sha != target.base_sha
            or result.head_sha != target.head_sha
            or result.tree_sha != target.tree_sha
            or result.policy_digest != target.policy_digest
            or result.check_name != target.check_name
        ):
            status = STATUS_BLOCKING
            reasons.append("verified binding does not match the host target")

        if status == STATUS_SUCCESS:
            try:
                current = self._host.current_change(target)
            except Exception:
                return self._finish(
                    request,
                    published=False,
                    status=STATUS_ACTION_REQUIRED,
                    reasons=reasons + ["host state is unavailable"],
                    result=result,
                    error="host_unavailable",
                )
            if not isinstance(current, HostChange):
                return self._finish(
                    request,
                    published=False,
                    status=STATUS_BLOCKING,
                    reasons=reasons + ["host state is malformed"],
                    result=result,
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
                return self._finish(
                    request,
                    published=False,
                    status=STATUS_ACTION_REQUIRED,
                    reasons=reasons + ["host state changed before publication"],
                    result=result,
                    error="host_state_changed",
                )

        key = result.idempotency_key or request.delivery_id or _fallback_key(
            target, result
        )
        existing = _safe_get(self._idempotency, key)
        if existing is not None and existing.get("state") != "in_progress":
            try:
                previous = PublicationOutcome.from_dict(existing)
            except Exception:
                previous = None
            if previous is not None:
                return replace(previous, idempotent_replay=True)

        try:
            self._idempotency.put(
                key,
                {
                    "state": "in_progress",
                    "status": status,
                    "target": target.to_dict(),
                    "evidence_digest": result.evidence_bundle_digest,
                },
            )
        except Exception:
            return self._finish(
                request,
                published=False,
                status=STATUS_BLOCKING,
                reasons=reasons + ["idempotency store is unavailable"],
                result=result,
                error="idempotency_unavailable",
            )

        decision = {
            "status": status,
            "reasons": list(reasons),
            "check_name": target.check_name,
            "repo": target.repo,
            "base_sha": target.base_sha,
            "head_sha": target.head_sha,
            "tree_sha": target.tree_sha,
            "policy_digest": target.policy_digest,
            "evidence_digest": result.evidence_bundle_digest,
            "permit_digest": result.permit_digest,
            "authorizes_merge": False,
        }

        if self._audit is not None:
            try:
                self._audit.record(
                    {
                        "action": "publish_status",
                        "target": target.to_dict(),
                        "status": status,
                        "evidence_digest": result.evidence_bundle_digest,
                        "permit_digest": result.permit_digest,
                    }
                )
            except Exception:
                return self._finish(
                    request,
                    published=False,
                    status=STATUS_BLOCKING,
                    reasons=reasons + ["audit sink is unavailable"],
                    result=result,
                    error="audit_unavailable",
                )
        elif status == STATUS_SUCCESS:
            return self._finish(
                request,
                published=False,
                status=STATUS_ACTION_REQUIRED,
                reasons=reasons + ["audit sink is not configured"],
                result=result,
                error="audit_unavailable",
            )

        try:
            self._host.publish_status(target, decision)
        except Exception:
            return self._finish(
                request,
                published=False,
                status=STATUS_ACTION_REQUIRED,
                reasons=reasons + ["host publication failed"],
                result=result,
                error="publish_failed",
            )
        return self._finish(
            request,
            published=True,
            status=status,
            reasons=reasons,
            result=result,
        )

    def _finish(
        self,
        request: PublicationRequest,
        *,
        published: bool,
        status: str,
        reasons: list[str] | tuple[str, ...],
        result: PublisherResult | None = None,
        error: str | None = None,
    ) -> PublicationOutcome:
        target = request.target
        key = ""
        if result is not None:
            key = result.idempotency_key or request.delivery_id or _fallback_key(
                target, result
            )
        elif request.delivery_id:
            key = request.delivery_id
        outcome = PublicationOutcome(
            published=published,
            status=status,
            reasons=tuple(reasons),
            result=result.to_dict() if result is not None else None,
            idempotency_key=key,
            error=error,
        )
        if key:
            try:
                self._idempotency.put(
                    key,
                    {
                        "state": "complete",
                        **outcome.to_dict(),
                    },
                )
            except Exception:
                pass
        return outcome


def _safe_get(
    store: IdempotencyStore, key: str
) -> Mapping[str, Any] | None:
    try:
        return store.get(key)
    except Exception:
        return None


def _fallback_key(
    target: PublicationTarget, result: PublisherResult
) -> str:
    material = "|".join(
        (
            target.repo,
            target.change_id,
            target.base_sha,
            target.head_sha,
            target.tree_sha,
            target.policy_digest,
            result.evidence_bundle_digest,
            result.permit_digest,
        )
    )
    return "sha256:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


__all__ = [
    "AuditSink",
    "HostChange",
    "HostPublisher",
    "IdempotencyStore",
    "InMemoryIdempotencyStore",
    "PublicationOutcome",
    "PublicationRequest",
    "PublicationTarget",
    "Publisher",
    "PublisherError",
]
