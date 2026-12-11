"""Provider-neutral serial merge queue and non-authoritative landing views.

The queue primitive is canonical in :mod:`change_harness.review.merge_queue`.
This module keeps the historical import path working and carries the L0/L1
landing slice from ``docs/design/admission/landing-authority.md``: a local
landing-object view derived from a permit or observation, capability flags, and
in-memory adapters for the serial queue, the forge port, and a GitHub
``merge_group`` fixture.

Nothing here signs, consumes a permit, calls a forge, or authorizes a merge.
Every shadow check document reports ``authorizes_merge: False``.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

from .evidence.canonical import digest
from .hosts.forge import ChangeRef, ForgePort
from .review.merge_queue import (
    CandidateTreeCheck,
    MergeQueuePort,
    QueueDecision,
    QueueEntry,
    SerialMergeQueue,
    verify_candidate_tree,
)

_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_REPO_RE = re.compile(r"^[^/\s]+(?:/[^/\s]+)+$")
_QUEUE_REF_RE = re.compile(
    r"^(?:refs/heads/)?gh-readonly-queue/(?P<base>.+)/"
    r"pr-(?P<number>[1-9][0-9]*)(?:-(?P<head>[0-9a-fA-F]{40}))?$"
)

LANDING_CHECK_SCHEMA = "change-harness/landing-check/v0.1"
LANDING_RECONCILE_SCHEMA = "change-harness/landing-reconcile/v0.1"
LANDING_STATES = (
    "LANDED",
    "MISMATCH",
    "EXPIRED",
    "SLOT_REPLAY",
    "NOT_LANDED",
    "INVALID",
)

__all__ = [
    "CandidateTreeCheck",
    "ForgeLandingPort",
    "GitHubMergeGroupFixture",
    "GitHubMergeGroupLandingPort",
    "LANDING_CHECK_SCHEMA",
    "LANDING_RECONCILE_SCHEMA",
    "LANDING_STATES",
    "LandingCapabilities",
    "LandingError",
    "LandingMismatch",
    "LandingObject",
    "LandingObservation",
    "LandingPort",
    "LandingReconciliation",
    "LandingReservation",
    "LandingResult",
    "MergeQueuePort",
    "QueueDecision",
    "QueueEntry",
    "SerialLandingPort",
    "SerialMergeQueue",
    "UnsupportedLandingOperation",
    "landing_check_document",
    "reconcile_landing",
    "verify_candidate_tree",
]


class LandingError(ValueError):
    """A landing view, adapter transition, or reconciliation is invalid."""


class LandingMismatch(LandingError):
    """The observed landed tree is not the reserved candidate tree."""


class UnsupportedLandingOperation(LandingError):
    """The adapter does not provide this landing operation."""


def _require_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LandingError(f"{name} must be a non-empty string")
    return value


def _optional_text(value: object, name: str) -> str | None:
    if value is None:
        return None
    return _require_text(value, name)


def _require_sha(value: object, name: str) -> str:
    if not isinstance(value, str) or _SHA_RE.fullmatch(value) is None:
        raise LandingError(
            f"{name} must be a 40-character hexadecimal SHA"
        )
    return value


def _optional_sha(value: object, name: str) -> str | None:
    if value is None:
        return None
    return _require_sha(value, name)


def _require_digest(value: object, name: str) -> str:
    if not isinstance(value, str) or _DIGEST_RE.fullmatch(value) is None:
        raise LandingError(f"{name} must be sha256:<64 lowercase hex>")
    return value


def _optional_digest(value: object, name: str) -> str | None:
    if value is None:
        return None
    return _require_digest(value, name)


def _require_repo(value: object, name: str) -> str:
    if not isinstance(value, str) or _REPO_RE.fullmatch(value) is None:
        raise LandingError(f"{name} must look like owner/name")
    return value


def _coerce_timestamp(value: object, name: str) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise LandingError(
                f"{name} must be an ISO-8601 timestamp"
            ) from exc
    if not isinstance(value, datetime):
        raise LandingError(f"{name} must be a datetime or ISO-8601 string")
    if value.tzinfo is None or value.utcoffset() is None:
        raise LandingError(f"{name} must be timezone-aware")
    return value.astimezone(UTC)


def _optional_timestamp(value: object, name: str) -> datetime | None:
    if value is None:
        return None
    return _coerce_timestamp(value, name)


def _as_mapping(value: object, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise LandingError(f"{name} must be a mapping")
    return value


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class LandingCapabilities:
    """What a landing adapter can honestly claim, never an authority grant."""

    serial: bool = True
    batch: bool = False
    reservation_supported: bool = False
    candidate_tree_computable: bool = False
    landing_observed: bool = False
    batch_atomic: bool = False
    batch_enumerable: bool = False
    revert_supported: bool = False

    def __post_init__(self) -> None:
        for name in (
            "serial",
            "batch",
            "reservation_supported",
            "candidate_tree_computable",
            "landing_observed",
            "batch_atomic",
            "batch_enumerable",
            "revert_supported",
        ):
            if not isinstance(getattr(self, name), bool):
                raise LandingError(f"{name} must be a boolean")
        if self.serial and self.batch:
            raise LandingError("serial and batch capabilities are mutually exclusive")
        if self.batch_atomic and not self.batch:
            raise LandingError("batch_atomic requires batch")
        if self.batch_enumerable and not self.batch:
            raise LandingError("batch_enumerable requires batch")

    def as_dict(self) -> dict[str, bool]:
        return {
            "serial": self.serial,
            "batch": self.batch,
            "reservation_supported": self.reservation_supported,
            "candidate_tree_computable": self.candidate_tree_computable,
            "landing_observed": self.landing_observed,
            "batch_atomic": self.batch_atomic,
            "batch_enumerable": self.batch_enumerable,
            "revert_supported": self.revert_supported,
        }


@dataclass(frozen=True)
class LandingObservation:
    """A provider-neutral observation of a change and its trees."""

    repo: str
    change_id: str
    base_sha: str
    head_sha: str
    head_tree: str
    candidate_tree: str | None = None
    entry_ref: str | None = None
    group_id: str | None = None
    strategy: str | None = None
    observed_at: datetime | None = None

    def __post_init__(self) -> None:
        _require_repo(self.repo, "observation repo")
        _require_text(self.change_id, "observation change_id")
        _require_sha(self.base_sha, "observation base_sha")
        _require_sha(self.head_sha, "observation head_sha")
        _require_sha(self.head_tree, "observation head_tree")
        _optional_sha(self.candidate_tree, "observation candidate_tree")
        _optional_text(self.entry_ref, "observation entry_ref")
        _optional_text(self.group_id, "observation group_id")
        _optional_text(self.strategy, "observation strategy")
        object.__setattr__(
            self,
            "observed_at",
            _optional_timestamp(self.observed_at, "observation observed_at"),
        )

    @classmethod
    def from_mapping(cls, document: Mapping[str, Any]) -> LandingObservation:
        document = _as_mapping(document, "observation")
        return cls(
            repo=_require_repo(document.get("repo"), "observation repo"),
            change_id=_require_text(
                document.get("change_id"), "observation change_id"
            ),
            base_sha=_require_sha(
                document.get("base_sha"), "observation base_sha"
            ),
            head_sha=_require_sha(
                document.get("head_sha"), "observation head_sha"
            ),
            head_tree=_require_sha(
                document.get("head_tree"), "observation head_tree"
            ),
            candidate_tree=_optional_sha(
                document.get("candidate_tree"),
                "observation candidate_tree",
            ),
            entry_ref=_optional_text(
                document.get("entry_ref"), "observation entry_ref"
            ),
            group_id=_optional_text(
                document.get("group_id"), "observation group_id"
            ),
            strategy=_optional_text(
                document.get("strategy"), "observation strategy"
            ),
            observed_at=document.get("observed_at"),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "repo": self.repo,
            "change_id": self.change_id,
            "base_sha": self.base_sha,
            "head_sha": self.head_sha,
            "head_tree": self.head_tree,
            "candidate_tree": self.candidate_tree,
            "entry_ref": self.entry_ref,
            "group_id": self.group_id,
            "strategy": self.strategy,
            "observed_at": _iso(self.observed_at) if self.observed_at else None,
        }

    @property
    def observation_digest(self) -> str:
        return digest(self.as_dict())


@dataclass(frozen=True)
class LandingObject:
    """A local view of the object a permit would authorize.

    The view is derived from caller-supplied permit material. It is not the
    normative landing-object schema, is not signed, and cannot authorize a
    merge by itself. ``landing_object_id`` is a deterministic identifier over
    the landing facts, deliberately excluding permit id/nonce/expiry/lease
    metadata that can change without changing the landing.
    """

    repo: str
    change_id: str
    base_sha: str
    head_sha: str
    head_tree: str
    candidate_tree: str
    policy_digest: str | None = None
    evidence_bundle_digest: str | None = None
    consumption_slot: str | None = None
    expires_at: datetime | None = None
    permit_digest: str | None = None
    explicit_candidate: bool = True

    def __post_init__(self) -> None:
        _require_repo(self.repo, "landing object repo")
        _require_text(self.change_id, "landing object change_id")
        _require_sha(self.base_sha, "landing object base_sha")
        _require_sha(self.head_sha, "landing object head_sha")
        _require_sha(self.head_tree, "landing object head_tree")
        _require_sha(self.candidate_tree, "landing object candidate_tree")
        _optional_digest(self.policy_digest, "landing object policy_digest")
        _optional_digest(
            self.evidence_bundle_digest,
            "landing object evidence_bundle_digest",
        )
        _optional_text(self.consumption_slot, "landing object consumption_slot")
        _optional_digest(self.permit_digest, "landing object permit_digest")
        if not isinstance(self.explicit_candidate, bool):
            raise LandingError("landing object explicit_candidate must be a boolean")
        object.__setattr__(
            self,
            "expires_at",
            _optional_timestamp(self.expires_at, "landing object expires_at"),
        )

    def _identity_material(self) -> dict[str, Any]:
        return {
            "repo": self.repo,
            "base_sha": self.base_sha,
            "head_sha": self.head_sha,
            "head_tree": self.head_tree,
            "candidate_tree": self.candidate_tree,
            "policy_digest": self.policy_digest,
            "evidence_bundle_digest": self.evidence_bundle_digest,
        }

    @property
    def landing_object_id(self) -> str:
        return digest(self._identity_material())

    @classmethod
    def from_permit(cls, permit: Mapping[str, Any]) -> LandingObject:
        permit = _as_mapping(permit, "permit")
        repo = _require_repo(permit.get("repo"), "permit repo")
        change_id = _require_text(permit.get("change_id"), "permit change_id")
        base_sha = _require_sha(permit.get("base_sha"), "permit base_sha")
        head_sha = _require_sha(permit.get("head_sha"), "permit head_sha")
        head_tree = _require_sha(
            permit.get("head_tree_sha"), "permit head_tree_sha"
        )

        candidate = permit.get("candidate_tree_sha")
        result_tree = permit.get("result_tree_sha")
        if candidate is not None:
            candidate_tree = _require_sha(
                candidate, "permit candidate_tree_sha"
            )
            if result_tree is not None and result_tree != candidate_tree:
                raise LandingError(
                    "permit result_tree_sha does not match candidate_tree_sha"
                )
            explicit_candidate = True
        else:
            if result_tree is None:
                raise LandingError(
                    "permit result_tree_sha is required when "
                    "candidate_tree_sha is absent"
                )
            candidate_tree = _require_sha(
                result_tree, "permit result_tree_sha"
            )
            explicit_candidate = False

        return cls(
            repo=repo,
            change_id=change_id,
            base_sha=base_sha,
            head_sha=head_sha,
            head_tree=head_tree,
            candidate_tree=candidate_tree,
            policy_digest=_optional_digest(
                permit.get("policy_digest"), "permit policy_digest"
            ),
            evidence_bundle_digest=_optional_digest(
                permit.get("evidence_bundle_digest"),
                "permit evidence_bundle_digest",
            ),
            consumption_slot=_optional_text(
                permit.get("consumption_slot"), "permit consumption_slot"
            ),
            expires_at=permit.get("expires_at"),
            permit_digest=digest(permit),
            explicit_candidate=explicit_candidate,
        )

    @classmethod
    def from_observation(
        cls, observation: LandingObservation
    ) -> LandingObject:
        if not isinstance(observation, LandingObservation):
            raise LandingError("observation must be a LandingObservation")
        if observation.candidate_tree is None:
            raise LandingError(
                "observation does not carry a candidate tree"
            )
        return cls(
            repo=observation.repo,
            change_id=observation.change_id,
            base_sha=observation.base_sha,
            head_sha=observation.head_sha,
            head_tree=observation.head_tree,
            candidate_tree=observation.candidate_tree,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "repo": self.repo,
            "change_id": self.change_id,
            "base_sha": self.base_sha,
            "head_sha": self.head_sha,
            "head_tree": self.head_tree,
            "candidate_tree": self.candidate_tree,
            "policy_digest": self.policy_digest,
            "evidence_bundle_digest": self.evidence_bundle_digest,
            "consumption_slot": self.consumption_slot,
            "expires_at": _iso(self.expires_at) if self.expires_at else None,
            "permit_digest": self.permit_digest,
            "explicit_candidate": self.explicit_candidate,
            "landing_object_id": self.landing_object_id,
        }


@dataclass(frozen=True)
class LandingReservation:
    """A queue entry and the candidate tree it reserved, not a permit."""

    entry_ref: str
    candidate_tree: str
    strategy: str
    group_id: str | None = None
    queue_epoch: int = 0

    def __post_init__(self) -> None:
        _require_text(self.entry_ref, "reservation entry_ref")
        _require_sha(self.candidate_tree, "reservation candidate_tree")
        _require_text(self.strategy, "reservation strategy")
        _optional_text(self.group_id, "reservation group_id")
        if (
            isinstance(self.queue_epoch, bool)
            or not isinstance(self.queue_epoch, int)
            or self.queue_epoch < 0
        ):
            raise LandingError(
                "reservation queue_epoch must be a non-negative integer"
            )

    @classmethod
    def from_queue_entry(
        cls, entry: QueueEntry, *, strategy: str
    ) -> LandingReservation:
        if not isinstance(entry, QueueEntry):
            raise LandingError("entry must be a QueueEntry")
        return cls(
            entry_ref=entry.entry_id,
            candidate_tree=entry.candidate_tree_sha,
            strategy=strategy,
            group_id=entry.batch_id,
            queue_epoch=entry.queue_epoch,
        )


@dataclass(frozen=True)
class LandingResult:
    """What a forge reported landed; never assumed to equal the candidate."""

    landed_commit: str
    landed_tree: str
    members: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_sha(self.landed_commit, "landed_commit")
        _require_sha(self.landed_tree, "landed_tree")
        members = tuple(self.members)
        for member in members:
            _require_text(member, "landed member")
        object.__setattr__(self, "members", members)


@runtime_checkable
class LandingPort(Protocol):
    """Provider-neutral landing operations; adapters are not authorities."""

    def capabilities(self) -> LandingCapabilities:
        ...

    def observe(self, change: ChangeRef) -> LandingObservation:
        ...

    def reserve(
        self,
        observation: LandingObservation,
        *,
        idempotency_key: str,
    ) -> LandingReservation:
        ...

    def activate(
        self,
        entry_ref: str,
        landing_object_id: str,
        permit_digest: str,
    ) -> str:
        ...

    def candidate(self, group_id: str) -> LandingReservation:
        ...

    def enqueue(
        self,
        landing_object_id: str,
        entry_ref: str,
        idempotency_key: str,
    ) -> str:
        ...

    def invalidate(self, entry_ref: str) -> None:
        ...

    def landing(self, entry_ref: str) -> LandingResult:
        ...

    def revert(self, landing_ref: str) -> str:
        ...


class SerialLandingPort:
    """Serial landing adapter over :class:`SerialMergeQueue`.

    ``reserve`` enqueues a candidate tree and returns its opaque entry ref;
    ``activate`` only records that a permit exists for the entry. Neither step
    merges, consumes a permit, or authorizes anything.
    """

    def __init__(
        self,
        queue: SerialMergeQueue | None = None,
        *,
        base_sha: str | None = None,
    ) -> None:
        if queue is not None and base_sha is not None:
            raise LandingError("pass a queue or a base_sha, not both")
        self._queue = queue if queue is not None else SerialMergeQueue(base_sha=base_sha)
        self._lock = threading.Lock()
        self._reservations: dict[str, LandingReservation] = {}
        self._observations: dict[str, LandingObservation] = {}
        self._idempotency: dict[tuple[str, str], str] = {}
        self._activations: dict[str, tuple[str, str]] = {}
        self._enqueue_keys: dict[str, str] = {}
        self._landed: dict[str, LandingResult] = {}

    @property
    def queue(self) -> SerialMergeQueue:
        return self._queue

    def capabilities(self) -> LandingCapabilities:
        return LandingCapabilities(
            serial=True,
            reservation_supported=True,
            candidate_tree_computable=True,
            landing_observed=True,
        )

    def observe(self, change: ChangeRef) -> LandingObservation:
        raise UnsupportedLandingOperation(
            "the serial port observes reservations, not forge changes"
        )

    def reserve(
        self,
        observation: LandingObservation,
        *,
        idempotency_key: str,
    ) -> LandingReservation:
        if not isinstance(observation, LandingObservation):
            raise LandingError("observation must be a LandingObservation")
        _require_text(idempotency_key, "idempotency_key")
        if observation.candidate_tree is None:
            raise UnsupportedLandingOperation(
                "reserve requires an explicit candidate tree"
            )
        with self._lock:
            key = (observation.repo, idempotency_key)
            existing_ref = self._idempotency.get(key)
            if existing_ref is not None:
                existing = self._reservations[existing_ref]
                if existing.queue_epoch != self._queue.epoch:
                    raise LandingError(
                        "reservation is stale after a base advance"
                    )
                if (
                    existing.candidate_tree != observation.candidate_tree
                    or self._observations.get(existing_ref) != observation
                ):
                    raise LandingError(
                        "idempotency key was reused for a different landing"
                    )
                return existing

            identity = {
                "repo": observation.repo,
                "change_id": observation.change_id,
                "base_sha": observation.base_sha,
                "head_sha": observation.head_sha,
                "candidate_tree": observation.candidate_tree,
                "idempotency_key": idempotency_key,
            }
            entry_id = "landing-" + digest(identity).split(":", 1)[1][:32]
            entry = QueueEntry(
                entry_id=entry_id,
                repo=observation.repo,
                base_sha=observation.base_sha,
                head_sha=observation.head_sha,
                candidate_tree_sha=observation.candidate_tree,
                queue_epoch=self._queue.epoch,
                batch_id=(
                    observation.group_id
                    or f"serial-{observation.change_id}"
                ),
                enqueued_at=(
                    observation.observed_at
                    or datetime.now(UTC)
                ),
            )
            decision = self._queue.enqueue(entry)
            if not decision.ok:
                raise LandingError(decision.reason)
            reservation = LandingReservation.from_queue_entry(
                entry, strategy=observation.strategy or "serial"
            )
            self._reservations[reservation.entry_ref] = reservation
            self._idempotency[key] = reservation.entry_ref
            self._observations[reservation.entry_ref] = observation
            return reservation

    def activate(
        self,
        entry_ref: str,
        landing_object_id: str,
        permit_digest: str,
    ) -> str:
        _require_text(entry_ref, "entry_ref")
        _require_digest(landing_object_id, "landing_object_id")
        _require_digest(permit_digest, "permit_digest")
        with self._lock:
            if entry_ref not in self._reservations:
                raise LandingError(f"unknown entry ref: {entry_ref}")
            reservation = self._reservations[entry_ref]
            if reservation.queue_epoch != self._queue.epoch:
                raise LandingError("reservation is stale after a base advance")
            if entry_ref in self._landed:
                raise LandingError("entry has already landed")
            existing = self._activations.get(entry_ref)
            if existing is not None:
                if existing != (landing_object_id, permit_digest):
                    raise LandingError(
                        "entry is already activated for another landing object"
                    )
                return entry_ref
            self._activations[entry_ref] = (landing_object_id, permit_digest)
            return entry_ref

    def candidate(self, group_id: str) -> LandingReservation:
        _require_text(group_id, "group_id")
        with self._lock:
            matches = [
                reservation
                for reservation in self._reservations.values()
                if reservation.group_id == group_id
                and reservation.queue_epoch == self._queue.epoch
            ]
            if not matches:
                raise LandingError(f"unknown landing group: {group_id}")
            if len(matches) > 1:
                raise LandingError(
                    f"landing group has multiple candidates: {group_id}"
                )
            return matches[0]

    def enqueue(
        self,
        landing_object_id: str,
        entry_ref: str,
        idempotency_key: str,
    ) -> str:
        _require_digest(landing_object_id, "landing_object_id")
        _require_text(entry_ref, "entry_ref")
        _require_text(idempotency_key, "idempotency_key")
        with self._lock:
            reservation = self._reservations.get(entry_ref)
            if reservation is None:
                raise LandingError("entry has not been reserved")
            if reservation.queue_epoch != self._queue.epoch:
                raise LandingError("reservation is stale after a base advance")
            if entry_ref in self._landed:
                raise LandingError("entry has already landed")
            activation = self._activations.get(entry_ref)
            if activation is None:
                raise LandingError("entry has not been activated")
            if activation[0] != landing_object_id:
                raise LandingError(
                    "entry is activated for another landing object"
                )
            previous = self._enqueue_keys.get(entry_ref)
            if previous is not None and previous != idempotency_key:
                raise LandingError("enqueue idempotency key mismatch")
            self._enqueue_keys[entry_ref] = idempotency_key
            return entry_ref

    def invalidate(self, entry_ref: str) -> None:
        _require_text(entry_ref, "entry_ref")
        raise UnsupportedLandingOperation(
            "the serial adapter cannot remove a queued entry; "
            "advance the base or open a new change"
        )

    def landing(self, entry_ref: str) -> LandingResult:
        _require_text(entry_ref, "entry_ref")
        with self._lock:
            result = self._landed.get(entry_ref)
            if result is None:
                raise LandingError(
                    f"no landing has been observed for {entry_ref}"
                )
            return result

    def revert(self, landing_ref: str) -> str:
        _require_text(landing_ref, "landing_ref")
        raise UnsupportedLandingOperation("revert is not supported")

    def record_landing(
        self,
        entry_ref: str,
        *,
        landed_commit: str,
        landed_tree: str,
        members: Sequence[str] = (),
    ) -> LandingResult:
        _require_text(entry_ref, "entry_ref")
        _require_sha(landed_commit, "landed_commit")
        _require_sha(landed_tree, "landed_tree")
        with self._lock:
            reservation = self._reservations.get(entry_ref)
            if reservation is None:
                raise LandingError(f"unknown entry ref: {entry_ref}")
            if reservation.queue_epoch != self._queue.epoch:
                raise LandingError("reservation is stale after a base advance")
            if entry_ref in self._landed:
                raise LandingError("landing already recorded")
            if entry_ref not in self._activations:
                raise LandingError("landing recorded before activation")
            check = verify_candidate_tree(
                reservation.candidate_tree, landed_tree
            )
            if not check.ok:
                raise LandingMismatch(check.reason)
            result = LandingResult(
                landed_commit=landed_commit,
                landed_tree=landed_tree,
                members=tuple(members),
            )
            self._landed[entry_ref] = result
            return result


class ForgeLandingPort:
    """Observation-only adapter over :class:`ForgePort`.

    It can observe a change's head tree. It cannot compute a candidate tree,
    reserve a queue entry, or observe a landing, and says so in capabilities.
    """

    def __init__(self, forge: ForgePort) -> None:
        if not isinstance(forge, ForgePort):
            raise LandingError("forge must satisfy ForgePort")
        self._forge = forge

    def capabilities(self) -> LandingCapabilities:
        return LandingCapabilities(
            serial=False,
            batch=False,
            reservation_supported=False,
            candidate_tree_computable=False,
            landing_observed=False,
        )

    def observe(self, change: ChangeRef) -> LandingObservation:
        if not isinstance(change, ChangeRef):
            raise LandingError("change must be a ChangeRef")
        reference = self._forge.get_change(change.change_id)
        if reference.change_id != change.change_id:
            raise LandingError("forge returned a different change")
        commits = self._forge.fetch_commits(reference)
        head = next(
            (commit for commit in commits if commit.sha == reference.head_sha),
            None,
        )
        if head is None:
            raise LandingError("forge did not supply the head commit tree")
        return LandingObservation(
            repo=reference.repository,
            change_id=reference.change_id,
            base_sha=reference.base_sha,
            head_sha=reference.head_sha,
            head_tree=head.tree_sha,
        )

    def reserve(
        self,
        observation: LandingObservation,
        *,
        idempotency_key: str,
    ) -> LandingReservation:
        raise UnsupportedLandingOperation("the forge port cannot reserve a queue entry")

    def activate(
        self,
        entry_ref: str,
        landing_object_id: str,
        permit_digest: str,
    ) -> str:
        raise UnsupportedLandingOperation("the forge port cannot activate a queue entry")

    def candidate(self, group_id: str) -> LandingReservation:
        raise UnsupportedLandingOperation("the forge port cannot expose a candidate tree")

    def enqueue(
        self,
        landing_object_id: str,
        entry_ref: str,
        idempotency_key: str,
    ) -> str:
        raise UnsupportedLandingOperation("the forge port cannot enqueue")

    def invalidate(self, entry_ref: str) -> None:
        raise UnsupportedLandingOperation("the forge port cannot invalidate")

    def landing(self, entry_ref: str) -> LandingResult:
        raise UnsupportedLandingOperation("the forge port cannot observe a landing")

    def revert(self, landing_ref: str) -> str:
        raise UnsupportedLandingOperation("revert is not supported")


@dataclass(frozen=True)
class GitHubMergeGroupFixture:
    """A synthetic GitHub ``merge_group`` event plus explicit tree data.

    Real GitHub events carry commits, not tree ids. The fixture therefore needs
    ``head_tree`` and ``candidate_tree`` either as arguments or as explicit
    fields in the synthetic event. It reuses ``verify_candidate_tree`` for the
    exact-tree comparison.
    """

    repo: str
    change_id: str
    base_sha: str
    head_sha: str
    head_ref: str
    base_ref: str
    head_tree: str
    candidate_tree: str
    entry_ref: str
    group_id: str

    def __post_init__(self) -> None:
        _require_repo(self.repo, "merge_group repo")
        _require_text(self.change_id, "merge_group change_id")
        _require_sha(self.base_sha, "merge_group base_sha")
        _require_sha(self.head_sha, "merge_group head_sha")
        _require_text(self.head_ref, "merge_group head_ref")
        _require_text(self.base_ref, "merge_group base_ref")
        _require_sha(self.head_tree, "merge_group head_tree")
        _require_sha(self.candidate_tree, "merge_group candidate_tree")
        _require_text(self.entry_ref, "merge_group entry_ref")
        _require_text(self.group_id, "merge_group group_id")

    @classmethod
    def from_event(
        cls,
        document: Mapping[str, Any],
        *,
        head_tree: str | None = None,
        candidate_tree: str | None = None,
    ) -> GitHubMergeGroupFixture:
        document = _as_mapping(document, "merge_group event")
        group = _as_mapping(document.get("merge_group"), "merge_group")
        repository = _as_mapping(document.get("repository"), "repository")
        repo = _require_text(repository.get("full_name"), "repository.full_name")
        head_ref = _require_text(group.get("head_ref"), "merge_group.head_ref")
        base_ref = _require_text(group.get("base_ref"), "merge_group.base_ref")
        match = _QUEUE_REF_RE.fullmatch(head_ref)
        if match is None:
            raise LandingError(
                "merge_group.head_ref is not a "
                "gh-readonly-queue/<base>/pr-<n>[-<sha>] ref"
            )
        base_branch = match.group("base")
        if any(part in {"", ".", ".."} for part in base_branch.split("/")):
            raise LandingError("merge_group.head_ref has an invalid queue base ref")
        if base_ref not in (f"refs/heads/{base_branch}", base_branch):
            raise LandingError(
                "merge_group.base_ref does not match the queue base ref"
            )
        observed_head_tree = (
            head_tree
            or group.get("head_tree_sha")
            or document.get("head_tree_sha")
        )
        observed_candidate_tree = (
            candidate_tree
            or group.get("candidate_tree_sha")
            or document.get("candidate_tree_sha")
        )
        if observed_head_tree is None or observed_candidate_tree is None:
            raise LandingError(
                "merge_group fixture requires head_tree and candidate_tree"
            )
        pr = match.group("number")
        return cls(
            repo=repo,
            change_id=pr,
            base_sha=_require_sha(
                group.get("base_sha"), "merge_group.base_sha"
            ),
            head_sha=_require_sha(
                group.get("head_sha"), "merge_group.head_sha"
            ),
            head_ref=head_ref,
            base_ref=base_ref,
            head_tree=_require_sha(observed_head_tree, "merge_group head_tree"),
            candidate_tree=_require_sha(
                observed_candidate_tree, "merge_group candidate_tree"
            ),
            entry_ref=head_ref,
            group_id=f"github-merge-group-{pr}",
        )

    def observation(self) -> LandingObservation:
        return LandingObservation(
            repo=self.repo,
            change_id=self.change_id,
            base_sha=self.base_sha,
            head_sha=self.head_sha,
            head_tree=self.head_tree,
            candidate_tree=self.candidate_tree,
            entry_ref=self.entry_ref,
            group_id=self.group_id,
            strategy="merge_group",
        )

    def verify_candidate(self, observed_tree: str) -> CandidateTreeCheck:
        return verify_candidate_tree(self.candidate_tree, observed_tree)


class GitHubMergeGroupLandingPort(SerialLandingPort):
    """Serial landing adapter over one GitHub ``merge_group`` fixture."""

    def __init__(self, fixture: GitHubMergeGroupFixture) -> None:
        if not isinstance(fixture, GitHubMergeGroupFixture):
            raise LandingError(
                "fixture must be a GitHubMergeGroupFixture"
            )
        super().__init__(base_sha=fixture.base_sha)
        self._fixture = fixture

    @property
    def fixture(self) -> GitHubMergeGroupFixture:
        return self._fixture

    def observe(self, change: ChangeRef) -> LandingObservation:
        if not isinstance(change, ChangeRef):
            raise LandingError("change must be a ChangeRef")
        if (
            change.repository != self._fixture.repo
            or change.change_id != self._fixture.change_id
            or change.base_sha != self._fixture.base_sha
            or change.head_sha != self._fixture.head_sha
        ):
            raise LandingError(
                "change does not match the merge_group fixture"
            )
        return self._fixture.observation()

    def capabilities(self) -> LandingCapabilities:
        return LandingCapabilities(
            serial=True,
            reservation_supported=True,
            candidate_tree_computable=True,
            landing_observed=True,
        )


@dataclass(frozen=True)
class LandingReconciliation:
    """The observed state of one landing; never an authorization."""

    state: str
    reason: str
    landing_object_id: str
    candidate_tree: str
    permit_digest: str | None = None
    landed_commit: str | None = None
    landed_tree: str | None = None
    consumption_slot: str | None = None
    checked_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if self.state not in LANDING_STATES:
            raise LandingError(f"unknown landing state: {self.state}")
        _require_text(self.reason, "reconciliation reason")
        _require_digest(self.landing_object_id, "landing_object_id")
        _require_sha(self.candidate_tree, "candidate_tree")
        _optional_digest(self.permit_digest, "permit_digest")
        _optional_sha(self.landed_commit, "landed_commit")
        _optional_sha(self.landed_tree, "landed_tree")
        _optional_text(self.consumption_slot, "consumption_slot")
        object.__setattr__(
            self,
            "checked_at",
            _coerce_timestamp(self.checked_at, "checked_at"),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": LANDING_RECONCILE_SCHEMA,
            "state": self.state,
            "ok": self.state == "LANDED",
            "reason": self.reason,
            "authorizes_merge": False,
            "authorizes_landing": False,
            "non_authoritative": True,
            "read_only": True,
            "executes_merge": False,
            "external_actions": False,
            "landing_object_id": self.landing_object_id,
            "permit_digest": self.permit_digest,
            "candidate_tree": self.candidate_tree,
            "landed_commit": self.landed_commit,
            "landed_tree": self.landed_tree,
            "consumption_slot": self.consumption_slot,
            "checked_at": _iso(self.checked_at),
        }


def _reconciliation(
    landing_object: LandingObject,
    state: str,
    reason: str,
    *,
    landed: LandingResult | None,
    checked_at: datetime,
) -> LandingReconciliation:
    return LandingReconciliation(
        state=state,
        reason=reason,
        landing_object_id=landing_object.landing_object_id,
        candidate_tree=landing_object.candidate_tree,
        permit_digest=landing_object.permit_digest,
        landed_commit=landed.landed_commit if landed else None,
        landed_tree=landed.landed_tree if landed else None,
        consumption_slot=landing_object.consumption_slot,
        checked_at=checked_at,
    )


def reconcile_landing(
    landing_object: LandingObject,
    *,
    landed: LandingResult | None = None,
    observed_at: datetime | str | None = None,
    now: datetime | str | None = None,
    consumed_slots: Sequence[Mapping[str, Any]] = (),
) -> LandingReconciliation:
    """Reconcile a landing object with a reported landing and lease history."""

    if not isinstance(landing_object, LandingObject):
        raise LandingError("landing_object must be a LandingObject")
    if landed is not None and not isinstance(landed, LandingResult):
        raise LandingError("landed must be a LandingResult or None")
    checked_at = (
        _coerce_timestamp(now, "now")
        if now is not None
        else datetime.now(UTC)
    )
    landing_time = (
        _coerce_timestamp(observed_at, "observed_at")
        if observed_at is not None
        else None
    )

    slot = landing_object.consumption_slot
    if slot is not None:
        for entry in consumed_slots:
            if not isinstance(entry, Mapping):
                raise LandingError("consumed slot entries must be mappings")
            if entry.get("consumption_slot") != slot:
                continue
            previous_id = entry.get("landing_object_id")
            if previous_id != landing_object.landing_object_id:
                return _reconciliation(
                    landing_object,
                    "SLOT_REPLAY",
                    f"consumption slot {slot!r} was used by another landing object",
                    landed=landed,
                    checked_at=checked_at,
                )

    if landed is not None:
        check = verify_candidate_tree(
            landing_object.candidate_tree, landed.landed_tree
        )
        if not check.ok:
            return _reconciliation(
                landing_object,
                "MISMATCH",
                check.reason,
                landed=landed,
                checked_at=checked_at,
            )
        if (
            landing_object.expires_at is not None
            and landing_time is not None
            and landing_time > landing_object.expires_at
        ):
            return _reconciliation(
                landing_object,
                "EXPIRED",
                "landing was observed after the permit expired",
                landed=landed,
                checked_at=checked_at,
            )
        return _reconciliation(
            landing_object,
            "LANDED",
            "landed tree matches the candidate tree",
            landed=landed,
            checked_at=checked_at,
        )

    if (
        landing_object.expires_at is not None
        and checked_at >= landing_object.expires_at
    ):
        return _reconciliation(
            landing_object,
            "EXPIRED",
            "permit expired before a landing was observed",
            landed=None,
            checked_at=checked_at,
        )
    return _reconciliation(
        landing_object,
        "NOT_LANDED",
        "no landed tree was observed",
        landed=None,
        checked_at=checked_at,
    )


def _observation_binding_errors(
    landing_object: LandingObject,
    observation: LandingObservation,
) -> tuple[list[str], list[str]]:
    identity_errors: list[str] = []
    tree_errors: list[str] = []
    for field_name in ("repo", "change_id", "base_sha", "head_sha"):
        if getattr(observation, field_name) != getattr(landing_object, field_name):
            identity_errors.append(
                f"observation {field_name} does not match the permit"
            )
    if observation.head_tree != landing_object.head_tree:
        tree_errors.append(
            "observation head_tree does not match the permit"
        )
    if (
        observation.candidate_tree is not None
        and observation.candidate_tree != landing_object.candidate_tree
    ):
        tree_errors.append(
            "observation candidate_tree does not match the permit"
        )
    return identity_errors, tree_errors


def _check_document(
    landing_object: LandingObject,
    observation: LandingObservation,
    *,
    state: str,
    reason: str,
    landed: LandingResult | None,
    checked_at: datetime,
) -> dict[str, Any]:
    document = _reconciliation(
        landing_object,
        state,
        reason,
        landed=landed,
        checked_at=checked_at,
    ).as_dict()
    document.update(
        {
            "schema": LANDING_CHECK_SCHEMA,
            "mode": "shadow",
            "repo": landing_object.repo,
            "change_id": landing_object.change_id,
            "base_sha": landing_object.base_sha,
            "head_sha": landing_object.head_sha,
            "head_tree": landing_object.head_tree,
            "observed_head_tree": observation.head_tree,
            "observed_candidate_tree": observation.candidate_tree,
            "observed_at": (
                _iso(observation.observed_at)
                if observation.observed_at
                else None
            ),
            "explicit_candidate": landing_object.explicit_candidate,
        }
    )
    return document


def landing_check_document(
    permit: Mapping[str, Any],
    observation: LandingObservation | Mapping[str, Any],
    *,
    landed_commit: str | None = None,
    landed_tree: str | None = None,
    consumed_slots: Sequence[Mapping[str, Any]] = (),
    now: datetime | str | None = None,
) -> dict[str, Any]:
    """Build a read-only shadow check document; never authorizes a merge."""

    landing_object = LandingObject.from_permit(permit)
    if isinstance(observation, LandingObservation):
        observed = observation
    else:
        observed = LandingObservation.from_mapping(observation)
    checked_at = (
        _coerce_timestamp(now, "now")
        if now is not None
        else datetime.now(UTC)
    )

    identity_errors, tree_errors = _observation_binding_errors(
        landing_object, observed
    )
    if identity_errors:
        return _check_document(
            landing_object,
            observed,
            state="INVALID",
            reason="; ".join(identity_errors),
            landed=None,
            checked_at=checked_at,
        )
    if tree_errors:
        return _check_document(
            landing_object,
            observed,
            state="MISMATCH",
            reason="; ".join(tree_errors),
            landed=None,
            checked_at=checked_at,
        )
    if (landed_commit is None) != (landed_tree is None):
        return _check_document(
            landing_object,
            observed,
            state="INVALID",
            reason="landed_commit and landed_tree must be supplied together",
            landed=None,
            checked_at=checked_at,
        )

    landed = None
    if landed_commit is not None and landed_tree is not None:
        landed = LandingResult(
            landed_commit=landed_commit,
            landed_tree=landed_tree,
        )
    reconciliation = reconcile_landing(
        landing_object,
        landed=landed,
        observed_at=observed.observed_at,
        now=checked_at,
        consumed_slots=consumed_slots,
    )
    document = _check_document(
        landing_object,
        observed,
        state=reconciliation.state,
        reason=reconciliation.reason,
        landed=landed,
        checked_at=checked_at,
    )
    return document
