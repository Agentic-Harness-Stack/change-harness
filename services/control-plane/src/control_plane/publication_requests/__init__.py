"""Tenant-scoped publication request intake for the control plane.

The control plane records what it was asked to publish, not whether the change
is authorized. The publisher verifies the gate-signed artifacts and performs
the host write. A request row therefore carries identities and digests only:
no source, no raw webhook body, no token, and no private key.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

from change_harness.host_contract import CHECK_NAME

_SHA = re.compile(r"^[0-9a-f]{40}$")
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_REPO = re.compile(r"^[^/\s]+/[^/\s]+$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_CHECK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
_PROVIDERS = frozenset({"github", "gitlab", "gerrit"})
_STATES = frozenset({"pending", "published", "failed"})


class PublicationRequestError(ValueError):
    """A publication request row is malformed or violates tenant scope."""


def _text(value: object, name: str, limit: int = 200) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PublicationRequestError(f"{name} must be a non-empty string")
    text = value.strip()
    if len(text) > limit:
        raise PublicationRequestError(f"{name} is too long")
    return text


def _sha(value: object, name: str) -> str:
    text = _text(value, name, 40)
    if _SHA.fullmatch(text) is None:
        raise PublicationRequestError(
            f"{name} must be a 40-character hexadecimal SHA"
        )
    return text


def _digest(value: object, name: str) -> str:
    text = _text(value, name, 71)
    if _DIGEST.fullmatch(text) is None:
        raise PublicationRequestError(f"{name} must be a sha256 digest")
    return text


def _timestamp(value: object) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise PublicationRequestError(
                "created_at must be an ISO-8601 timestamp"
            ) from None
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise PublicationRequestError(
            "created_at must be a timezone-aware datetime"
        )
    return value.astimezone(UTC)


@dataclass(frozen=True)
class PublicationRequest:
    tenant_id: str
    provider: str
    repo: str
    change_id: str
    base_sha: str
    head_sha: str
    tree_sha: str
    policy_digest: str
    delivery_id: str
    evidence_digest: str
    permit_digest: str
    check_name: str = CHECK_NAME
    created_at: datetime | str | None = None
    state: str = "pending"

    def __post_init__(self) -> None:
        tenant = _text(self.tenant_id, "tenant_id", 128)
        if _ID.fullmatch(tenant) is None:
            raise PublicationRequestError(
                "tenant_id contains invalid characters"
            )
        object.__setattr__(self, "tenant_id", tenant)
        provider = _text(self.provider, "provider", 16).casefold()
        if provider not in _PROVIDERS:
            raise PublicationRequestError(
                "provider must be github, gitlab, or gerrit"
            )
        object.__setattr__(self, "provider", provider)
        repo = _text(self.repo, "repo")
        if _REPO.fullmatch(repo) is None:
            raise PublicationRequestError("repo must be owner/name")
        object.__setattr__(self, "repo", repo)
        change = _text(self.change_id, "change_id", 128)
        if _ID.fullmatch(change) is None:
            raise PublicationRequestError(
                "change_id contains invalid characters"
            )
        object.__setattr__(self, "change_id", change)
        object.__setattr__(self, "base_sha", _sha(self.base_sha, "base_sha"))
        object.__setattr__(self, "head_sha", _sha(self.head_sha, "head_sha"))
        object.__setattr__(self, "tree_sha", _sha(self.tree_sha, "tree_sha"))
        object.__setattr__(
            self, "policy_digest", _digest(self.policy_digest, "policy_digest")
        )
        delivery = _text(self.delivery_id, "delivery_id", 200)
        object.__setattr__(self, "delivery_id", delivery)
        object.__setattr__(
            self,
            "evidence_digest",
            _digest(self.evidence_digest, "evidence_digest"),
        )
        object.__setattr__(
            self, "permit_digest", _digest(self.permit_digest, "permit_digest")
        )
        check = _text(self.check_name, "check_name", 128)
        if _CHECK.fullmatch(check) is None:
            raise PublicationRequestError(
                "check_name contains invalid characters"
            )
        object.__setattr__(self, "check_name", check)
        created = (
            datetime.now(tz=UTC)
            if self.created_at is None
            else _timestamp(self.created_at)
        )
        object.__setattr__(self, "created_at", created)
        state = _text(self.state, "state", 16).casefold()
        if state not in _STATES:
            raise PublicationRequestError(
                "state must be pending, published, or failed"
            )
        object.__setattr__(self, "state", state)

    @property
    def idempotency_key(self) -> str:
        return self.delivery_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "provider": self.provider,
            "repo": self.repo,
            "change_id": self.change_id,
            "base_sha": self.base_sha,
            "head_sha": self.head_sha,
            "tree_sha": self.tree_sha,
            "policy_digest": self.policy_digest,
            "delivery_id": self.delivery_id,
            "evidence_digest": self.evidence_digest,
            "permit_digest": self.permit_digest,
            "check_name": self.check_name,
            "created_at": self.created_at.isoformat(),
            "state": self.state,
            "authorizes_merge": False,
        }


@runtime_checkable
class PublicationRequestStore(Protocol):
    def submit(self, request: PublicationRequest) -> PublicationRequest: ...

    def get(
        self, tenant_id: str, delivery_id: str
    ) -> PublicationRequest | None: ...

    def mark(
        self, tenant_id: str, delivery_id: str, state: str
    ) -> PublicationRequest: ...


class InMemoryPublicationRequestStore:
    """Process-local store for tests and the single-tenant skeleton."""

    def __init__(self) -> None:
        self._rows: dict[tuple[str, str], PublicationRequest] = {}

    def submit(self, request: PublicationRequest) -> PublicationRequest:
        if not isinstance(request, PublicationRequest):
            raise PublicationRequestError(
                "request must be a PublicationRequest"
            )
        key = (request.tenant_id, request.delivery_id)
        existing = self._rows.get(key)
        if existing is not None:
            if (
                existing.repo != request.repo
                or existing.base_sha != request.base_sha
                or existing.head_sha != request.head_sha
                or existing.tree_sha != request.tree_sha
                or existing.policy_digest != request.policy_digest
                or existing.check_name != request.check_name
            ):
                raise PublicationRequestError(
                    "delivery_id was reused with a different request"
                )
            return existing
        self._rows[key] = request
        return request

    def get(
        self, tenant_id: str, delivery_id: str
    ) -> PublicationRequest | None:
        return self._rows.get((str(tenant_id), str(delivery_id)))

    def mark(
        self, tenant_id: str, delivery_id: str, state: str
    ) -> PublicationRequest:
        key = (str(tenant_id), str(delivery_id))
        existing = self._rows.get(key)
        if existing is None:
            raise PublicationRequestError("publication request is not found")
        updated = PublicationRequest(
            tenant_id=existing.tenant_id,
            provider=existing.provider,
            repo=existing.repo,
            change_id=existing.change_id,
            base_sha=existing.base_sha,
            head_sha=existing.head_sha,
            tree_sha=existing.tree_sha,
            policy_digest=existing.policy_digest,
            delivery_id=existing.delivery_id,
            evidence_digest=existing.evidence_digest,
            permit_digest=existing.permit_digest,
            check_name=existing.check_name,
            created_at=existing.created_at,
            state=state,
        )
        self._rows[key] = updated
        return updated

    def pending(self, tenant_id: str) -> tuple[PublicationRequest, ...]:
        rows = [
            row
            for (row_tenant, _), row in self._rows.items()
            if row_tenant == str(tenant_id) and row.state == "pending"
        ]
        return tuple(
            sorted(rows, key=lambda row: (row.created_at, row.delivery_id))
        )


def request_fingerprint(request: PublicationRequest) -> str:
    """Return a stable digest for logs and idempotency checks."""

    if not isinstance(request, PublicationRequest):
        raise PublicationRequestError("request must be a PublicationRequest")
    material = "\0".join(
        str(value)
        for value in (
            request.tenant_id,
            request.provider,
            request.repo,
            request.change_id,
            request.base_sha,
            request.head_sha,
            request.tree_sha,
            request.policy_digest,
            request.delivery_id,
            request.evidence_digest,
            request.permit_digest,
            request.check_name,
        )
    )
    return "sha256:" + hashlib.sha256(
        material.encode("utf-8")
    ).hexdigest()


def row_from_mapping(document: Mapping[str, Any]) -> PublicationRequest:
    if not isinstance(document, Mapping):
        raise PublicationRequestError("request must be an object")
    return PublicationRequest(**dict(document))


from .coordinator import (  # noqa: E402
    MergeCoordinator,
    MergeRun,
    MergerPort,
    MergerWire,
    PublicationArtifacts,
    PublicationCoordinator,
    PublicationRun,
    PublicationWireError,
    PublisherPort,
    PublisherWire,
)

from .sqlite import SQLitePublicationRequestStore  # noqa: E402

__all__ = [
    "InMemoryPublicationRequestStore",
    "SQLitePublicationRequestStore",
    "MergeCoordinator",
    "MergeRun",
    "MergerPort",
    "MergerWire",
    "PublicationArtifacts",
    "PublicationCoordinator",
    "PublicationRequest",
    "PublicationRequestError",
    "PublicationRequestStore",
    "PublicationRun",
    "PublicationWireError",
    "PublisherPort",
    "PublisherWire",
    "request_fingerprint",
    "row_from_mapping",
]
