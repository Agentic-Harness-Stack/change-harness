"""Provider-neutral serial merge queue primitive.

The queue adapts candidate-tree gating semantics from Bors, Zuul, Prow, and
GitHub merge queues without vendor API code. A :class:`QueueDecision` reports a
queue-local transition only; it is not a merge permit and must not authorize an
external write by itself.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol, runtime_checkable

_SHA_PATTERN = re.compile(r"[0-9a-fA-F]{40}")


def _require_text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _require_sha(value: object, name: str) -> None:
    if not isinstance(value, str) or _SHA_PATTERN.fullmatch(value) is None:
        raise ValueError(f"{name} must be a 40-character hexadecimal SHA")


def _require_epoch(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _coerce_timestamp(value: object, name: str) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{name} must be an ISO-8601 timestamp") from exc
    if not isinstance(value, datetime):
        raise ValueError(f"{name} must be a datetime or ISO-8601 string")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(UTC)


@dataclass(frozen=True)
class QueueEntry:
    """A provider-neutral request to merge a tested candidate tree."""

    entry_id: str
    repo: str
    base_sha: str
    head_sha: str
    candidate_tree_sha: str
    queue_epoch: int
    batch_id: str
    enqueued_at: datetime | str

    def __post_init__(self) -> None:
        _require_text(self.entry_id, "entry_id")
        _require_text(self.repo, "repo")
        _require_sha(self.base_sha, "base_sha")
        _require_sha(self.head_sha, "head_sha")
        _require_sha(self.candidate_tree_sha, "candidate_tree_sha")
        _require_epoch(self.queue_epoch, "queue_epoch")
        _require_text(self.batch_id, "batch_id")
        object.__setattr__(
            self,
            "enqueued_at",
            _coerce_timestamp(self.enqueued_at, "enqueued_at"),
        )


@dataclass(frozen=True)
class QueueDecision:
    """Result of a queue transition; never a merge permit."""

    ok: bool
    reason: str
    entry: QueueEntry | None = None
    candidate_tree_sha: str | None = None
    invalidated: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.ok, bool):
            raise ValueError("ok must be a boolean")
        _require_text(self.reason, "reason")
        if self.entry is not None and not isinstance(self.entry, QueueEntry):
            raise ValueError("entry must be a QueueEntry or None")
        if self.candidate_tree_sha is not None:
            _require_sha(self.candidate_tree_sha, "candidate_tree_sha")
        if isinstance(self.invalidated, (str, bytes)):
            raise ValueError("invalidated must be a sequence of entry ids")
        invalidated = tuple(self.invalidated)
        for entry_id in invalidated:
            _require_text(entry_id, "invalidated entry id")
        object.__setattr__(self, "invalidated", invalidated)


@dataclass(frozen=True)
class CandidateTreeCheck:
    """Result of the exact candidate-tree pre-merge gate.

    A matching result is a gate outcome, not a merge permit; callers still need
    separate authorization bound to the entry, epoch, batch, and tree.
    """

    ok: bool
    reason: str
    expected_tree_sha: str | None = None
    observed_tree_sha: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.ok, bool):
            raise ValueError("ok must be a boolean")
        _require_text(self.reason, "reason")
        for name in ("expected_tree_sha", "observed_tree_sha"):
            value = getattr(self, name)
            if value is not None and (
                not isinstance(value, str) or _SHA_PATTERN.fullmatch(value) is None
            ):
                raise ValueError(
                    f"{name} must be a 40-character hexadecimal SHA or None"
                )


def verify_candidate_tree(
    expected_tree_sha: object,
    observed_tree_sha: object,
) -> CandidateTreeCheck:
    """Compare the tested candidate tree with the tree about to be merged.

    Fail-closed: malformed SHAs and any exact mismatch are rejected. This is the
    pre-merge gate a provider adapter should call before an external write; it
    does not mutate queue state and does not authorize the write.
    """

    if (
        not isinstance(expected_tree_sha, str)
        or _SHA_PATTERN.fullmatch(expected_tree_sha) is None
    ):
        return CandidateTreeCheck(
            False,
            "expected candidate tree must be a 40-character hexadecimal SHA",
        )
    if (
        not isinstance(observed_tree_sha, str)
        or _SHA_PATTERN.fullmatch(observed_tree_sha) is None
    ):
        return CandidateTreeCheck(
            False,
            "observed candidate tree must be a 40-character hexadecimal SHA",
            expected_tree_sha=expected_tree_sha,
        )
    if expected_tree_sha != observed_tree_sha:
        return CandidateTreeCheck(
            False,
            "candidate tree mismatch",
            expected_tree_sha=expected_tree_sha,
            observed_tree_sha=observed_tree_sha,
        )
    return CandidateTreeCheck(
        True,
        "candidate tree matches",
        expected_tree_sha=expected_tree_sha,
        observed_tree_sha=observed_tree_sha,
    )


@runtime_checkable
class MergeQueuePort(Protocol):
    def enqueue(self, entry: QueueEntry) -> QueueDecision:
        ...

    def plan(self) -> QueueDecision:
        ...

    def merge(self, entry: QueueEntry, candidate_tree_sha: str) -> QueueDecision:
        ...

    def advance_base(self, new_base_sha: str) -> QueueDecision:
        ...


def _order_key(entry: QueueEntry) -> tuple[datetime, str]:
    return (_coerce_timestamp(entry.enqueued_at, "enqueued_at"), entry.entry_id)


def _decision(
    ok: bool,
    reason: str,
    *,
    entry: QueueEntry | None = None,
    candidate_tree_sha: str | None = None,
    invalidated: tuple[str, ...] = (),
) -> QueueDecision:
    return QueueDecision(
        ok=ok,
        reason=reason,
        entry=entry,
        candidate_tree_sha=candidate_tree_sha,
        invalidated=invalidated,
    )


class SerialMergeQueue:
    """Deterministic in-memory serial adapter for :class:`MergeQueuePort`.

    ``QueueDecision.ok`` means the queue accepted or performed a local
    transition. It is not a permit; callers still need a separate authorization
    bound to the candidate tree, entry, epoch, and batch.
    """

    def __init__(self, base_sha: str | None = None, *, queue_epoch: int = 0) -> None:
        if base_sha is not None:
            _require_sha(base_sha, "base_sha")
        self._base_sha = base_sha
        self._epoch = _require_epoch(queue_epoch, "queue_epoch")
        self._pending: dict[str, QueueEntry] = {}
        self._merged: set[QueueEntry] = set()
        self._merged_ids: set[str] = set()
        self._invalidated: set[QueueEntry] = set()
        self._invalidated_ids: set[str] = set()
        self._awaiting_base_advance = False
        self._lock = threading.Lock()

    @property
    def base_sha(self) -> str | None:
        with self._lock:
            return self._base_sha

    @property
    def epoch(self) -> int:
        with self._lock:
            return self._epoch

    @property
    def queue_epoch(self) -> int:
        with self._lock:
            return self._epoch

    def enqueue(self, entry: QueueEntry) -> QueueDecision:
        if not isinstance(entry, QueueEntry):
            raise ValueError("entry must be a QueueEntry")
        with self._lock:
            return self._enqueue_locked(entry)

    def plan(self) -> QueueDecision:
        with self._lock:
            if self._awaiting_base_advance:
                return _decision(False, "base advance required")
            if not self._pending:
                return _decision(False, "queue empty")
            entry = self._next_entry()
            return _decision(
                True,
                "next entry",
                entry=entry,
                candidate_tree_sha=entry.candidate_tree_sha,
            )

    def merge(self, entry: QueueEntry, candidate_tree_sha: str) -> QueueDecision:
        if not isinstance(entry, QueueEntry):
            raise ValueError("entry must be a QueueEntry")
        if (
            not isinstance(candidate_tree_sha, str)
            or _SHA_PATTERN.fullmatch(candidate_tree_sha) is None
        ):
            return _decision(
                False,
                "candidate tree must be a 40-character hexadecimal SHA",
                entry=entry,
            )
        with self._lock:
            return self._merge_locked(entry, candidate_tree_sha)

    def advance_base(self, new_base_sha: str) -> QueueDecision:
        if (
            not isinstance(new_base_sha, str)
            or _SHA_PATTERN.fullmatch(new_base_sha) is None
        ):
            return _decision(False, "new base must be a 40-character hexadecimal SHA")
        with self._lock:
            if new_base_sha == self._base_sha:
                return _decision(False, "base unchanged")
            invalidated = self._invalidate_all_pending()
            self._base_sha = new_base_sha
            self._epoch += 1
            self._awaiting_base_advance = False
            return _decision(True, "base advanced", invalidated=invalidated)

    def _enqueue_locked(self, entry: QueueEntry) -> QueueDecision:
        candidate = entry.candidate_tree_sha
        if entry.queue_epoch != self._epoch:
            return _decision(
                False,
                "queue epoch mismatch",
                entry=entry,
                candidate_tree_sha=candidate,
            )
        if self._base_sha is None:
            self._base_sha = entry.base_sha
        elif entry.base_sha != self._base_sha:
            return _decision(
                False,
                "base mismatch",
                entry=entry,
                candidate_tree_sha=candidate,
            )
        if entry.entry_id in self._merged_ids:
            return _decision(
                False,
                "entry already merged",
                entry=entry,
                candidate_tree_sha=candidate,
            )
        if entry in self._invalidated:
            return _decision(
                False,
                "entry invalidated",
                entry=entry,
                candidate_tree_sha=candidate,
                invalidated=(entry.entry_id,),
            )
        existing = self._pending.get(entry.entry_id)
        if existing == entry:
            return _decision(
                False,
                "duplicate entry",
                entry=entry,
                candidate_tree_sha=candidate,
            )
        if self._awaiting_base_advance:
            return _decision(
                False,
                "base advance required",
                entry=entry,
                candidate_tree_sha=candidate,
            )
        invalidated: tuple[str, ...] = ()
        if existing is not None:
            if existing.repo != entry.repo or existing.head_sha == entry.head_sha:
                return _decision(
                    False,
                    "conflicting entry",
                    entry=entry,
                    candidate_tree_sha=candidate,
                )
            if _order_key(entry)[0] <= _order_key(existing)[0]:
                return _decision(
                    False,
                    "stale head change",
                    entry=entry,
                    candidate_tree_sha=candidate,
                )
            self._invalidate_pending(existing)
            invalidated = (existing.entry_id,)
        self._pending[entry.entry_id] = entry
        reason = "enqueued after head change" if invalidated else "enqueued"
        return _decision(
            True,
            reason,
            entry=entry,
            candidate_tree_sha=candidate,
            invalidated=invalidated,
        )

    def _merge_locked(
        self,
        entry: QueueEntry,
        candidate_tree_sha: str,
    ) -> QueueDecision:
        candidate = candidate_tree_sha
        if entry in self._merged or entry.entry_id in self._merged_ids:
            return _decision(
                False,
                "entry already merged",
                entry=entry,
                candidate_tree_sha=candidate,
            )
        if entry in self._invalidated:
            return _decision(
                False,
                "entry invalidated",
                entry=entry,
                candidate_tree_sha=candidate,
                invalidated=(entry.entry_id,),
            )
        stored = self._pending.get(entry.entry_id)
        if stored is None:
            if entry.entry_id in self._invalidated_ids:
                return _decision(
                    False,
                    "entry invalidated",
                    entry=entry,
                    candidate_tree_sha=candidate,
                    invalidated=(entry.entry_id,),
                )
            return _decision(
                False,
                "unknown entry",
                entry=entry,
                candidate_tree_sha=candidate,
            )
        if entry != stored:
            if entry.head_sha != stored.head_sha:
                return _decision(
                    False,
                    "head mismatch",
                    entry=entry,
                    candidate_tree_sha=candidate,
                )
            return _decision(
                False,
                "entry does not match queued entry",
                entry=entry,
                candidate_tree_sha=candidate,
            )
        if stored.queue_epoch != self._epoch:
            self._invalidate_pending(stored)
            return _decision(
                False,
                "queue epoch mismatch",
                entry=stored,
                candidate_tree_sha=candidate,
                invalidated=(stored.entry_id,),
            )
        if self._base_sha is not None and stored.base_sha != self._base_sha:
            self._invalidate_pending(stored)
            return _decision(
                False,
                "base advanced",
                entry=stored,
                candidate_tree_sha=candidate,
                invalidated=(stored.entry_id,),
            )
        if self._awaiting_base_advance:
            return _decision(
                False,
                "base advance required",
                entry=stored,
                candidate_tree_sha=candidate,
            )
        if self._next_entry().entry_id != stored.entry_id:
            return _decision(
                False,
                "out of order",
                entry=stored,
                candidate_tree_sha=candidate,
            )
        tree_check = verify_candidate_tree(
            stored.candidate_tree_sha,
            candidate_tree_sha,
        )
        if not tree_check.ok:
            return _decision(
                False,
                tree_check.reason,
                entry=stored,
                candidate_tree_sha=candidate,
            )
        del self._pending[stored.entry_id]
        self._merged.add(stored)
        self._merged_ids.add(stored.entry_id)
        self._awaiting_base_advance = True
        return _decision(
            True,
            "merged",
            entry=stored,
            candidate_tree_sha=stored.candidate_tree_sha,
        )

    def _next_entry(self) -> QueueEntry:
        return min(self._pending.values(), key=_order_key)

    def _invalidate_pending(self, entry: QueueEntry) -> None:
        if self._pending.get(entry.entry_id) is entry:
            del self._pending[entry.entry_id]
        self._invalidated.add(entry)
        self._invalidated_ids.add(entry.entry_id)

    def _invalidate_all_pending(self) -> tuple[str, ...]:
        entries = sorted(self._pending.values(), key=_order_key)
        for entry in entries:
            self._invalidated.add(entry)
            self._invalidated_ids.add(entry.entry_id)
        self._pending.clear()
        return tuple(entry.entry_id for entry in entries)
