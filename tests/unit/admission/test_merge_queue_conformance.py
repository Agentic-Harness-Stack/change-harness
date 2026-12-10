"""Conformance tests for the provider-neutral serial merge queue.

These tests pin the candidate-tree gating semantics that Bors, Zuul, Prow, and
GitHub merge queues share against ``SerialMergeQueue``, using only the public
API and synthetic SHAs. A queue decision is a local transition; none of them is
a merge permit.
"""

from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

from change_harness.review.merge_queue import (
    MergeQueuePort,
    QueueDecision,
    QueueEntry,
    SerialMergeQueue,
)

BASE = "a" * 40
BASE_ADVANCED = "b" * 40
LANDED_A = "9" * 40

HEAD_A = "1" * 40
HEAD_B = "2" * 40
HEAD_C = "3" * 40
HEAD_D = "4" * 40
HEAD_FORCE_PUSHED = "5" * 40
HEAD_STALE = "6" * 40

TREE_A = "c" * 40
TREE_B = "d" * 40
TREE_C = "e" * 40
TREE_REBUILT = "f" * 40
TREE_FORCE_PUSHED = "7" * 40
TREE_STALE = "8" * 40
WRONG_TREE = "0" * 40
NEAR_MISS_TREE = "c" * 39 + "d"

REPO = "example/change-harness"
NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(seconds=1)
LATER2 = NOW + timedelta(seconds=2)
LATER3 = NOW + timedelta(seconds=3)


def make_entry(
    entry_id: str,
    *,
    head_sha: str,
    candidate_tree_sha: str,
    enqueued_at: datetime,
    base_sha: str = BASE,
    queue_epoch: int = 0,
    repo: str = REPO,
) -> QueueEntry:
    return QueueEntry(
        entry_id=entry_id,
        repo=repo,
        base_sha=base_sha,
        head_sha=head_sha,
        candidate_tree_sha=candidate_tree_sha,
        queue_epoch=queue_epoch,
        batch_id=f"batch-{entry_id}",
        enqueued_at=enqueued_at,
    )


def make_queue() -> SerialMergeQueue:
    return SerialMergeQueue(base_sha=BASE, queue_epoch=0)


def candidate_a(enqueued_at: datetime = NOW) -> QueueEntry:
    return make_entry(
        "A",
        head_sha=HEAD_A,
        candidate_tree_sha=TREE_A,
        enqueued_at=enqueued_at,
    )


def candidate_b(enqueued_at: datetime = LATER) -> QueueEntry:
    return make_entry(
        "B",
        head_sha=HEAD_B,
        candidate_tree_sha=TREE_B,
        enqueued_at=enqueued_at,
    )


def candidate_c(enqueued_at: datetime = LATER2) -> QueueEntry:
    return make_entry(
        "C",
        head_sha=HEAD_C,
        candidate_tree_sha=TREE_C,
        enqueued_at=enqueued_at,
    )


class MergeQueueConformanceTests(unittest.TestCase):
    def test_serial_queue_satisfies_public_port(self) -> None:
        self.assertIsInstance(make_queue(), MergeQueuePort)

    def test_serial_candidates_merge_only_one_at_a_time(self) -> None:
        queue = make_queue()
        first = candidate_a()
        second = candidate_b()
        third = candidate_c()
        for entry in (first, second, third):
            self.assertTrue(queue.enqueue(entry).ok)

        self.assertIs(queue.plan().entry, first)
        self.assertEqual(queue.merge(second, TREE_B).reason, "out of order")
        self.assertEqual(queue.merge(third, TREE_C).reason, "out of order")

        merged = queue.merge(first, TREE_A)
        self.assertTrue(merged.ok)
        self.assertEqual(merged.reason, "merged")

        self.assertEqual(queue.plan().reason, "base advance required")
        self.assertEqual(queue.merge(second, TREE_B).reason, "base advance required")
        self.assertEqual(queue.merge(third, TREE_C).reason, "base advance required")
        self.assertEqual(queue.merge(first, TREE_A).reason, "entry already merged")

        self.assertEqual(queue.base_sha, BASE)
        self.assertEqual(queue.epoch, 0)

    def test_base_advance_invalidates_all_pending(self) -> None:
        queue = make_queue()
        first = candidate_a()
        second = candidate_b()
        third = candidate_c()
        for entry in (first, second, third):
            self.assertTrue(queue.enqueue(entry).ok)
        self.assertTrue(queue.merge(first, TREE_A).ok)

        decision = queue.advance_base(BASE_ADVANCED)
        self.assertTrue(decision.ok)
        self.assertEqual(decision.reason, "base advanced")
        self.assertEqual(decision.invalidated, ("B", "C"))
        self.assertEqual(queue.base_sha, BASE_ADVANCED)
        self.assertEqual(queue.epoch, 1)
        self.assertEqual(queue.queue_epoch, 1)

        self.assertFalse(queue.plan().ok)
        self.assertEqual(queue.plan().reason, "queue empty")
        for entry in (second, third):
            rejected = queue.merge(entry, entry.candidate_tree_sha)
            self.assertFalse(rejected.ok)
            self.assertEqual(rejected.reason, "entry invalidated")
            self.assertEqual(rejected.invalidated, (entry.entry_id,))
        self.assertEqual(queue.enqueue(second).reason, "queue epoch mismatch")

        fresh = make_entry(
            "D",
            head_sha=HEAD_D,
            candidate_tree_sha=TREE_B,
            enqueued_at=LATER3,
            base_sha=BASE_ADVANCED,
            queue_epoch=1,
        )
        self.assertTrue(queue.enqueue(fresh).ok)
        self.assertIs(queue.plan().entry, fresh)
        self.assertTrue(queue.merge(fresh, TREE_B).ok)

    def test_suffix_rebuild_after_failed_candidate(self) -> None:
        queue = make_queue()
        first = candidate_a()
        failed = candidate_b()
        suffix = candidate_c()
        for entry in (first, failed, suffix):
            self.assertTrue(queue.enqueue(entry).ok)
        self.assertTrue(queue.merge(first, TREE_A).ok)

        advanced = queue.advance_base(LANDED_A)
        self.assertTrue(advanced.ok)
        self.assertEqual(advanced.invalidated, ("B", "C"))
        self.assertEqual(queue.merge(failed, TREE_B).reason, "entry invalidated")
        self.assertEqual(queue.merge(suffix, TREE_C).reason, "entry invalidated")

        rebuilt = make_entry(
            "C-rebuilt",
            head_sha=HEAD_C,
            candidate_tree_sha=TREE_REBUILT,
            enqueued_at=LATER3,
            base_sha=LANDED_A,
            queue_epoch=1,
        )
        enqueued = queue.enqueue(rebuilt)
        self.assertTrue(enqueued.ok)
        self.assertEqual(enqueued.reason, "enqueued")
        self.assertIs(queue.plan().entry, rebuilt)

        merged = queue.merge(rebuilt, TREE_REBUILT)
        self.assertTrue(merged.ok)
        self.assertEqual(merged.reason, "merged")
        self.assertEqual(merged.candidate_tree_sha, TREE_REBUILT)

    def test_head_force_push_invalidates_old_entry(self) -> None:
        queue = make_queue()
        original = candidate_a()
        self.assertTrue(queue.enqueue(original).ok)
        pushed = make_entry(
            "A",
            head_sha=HEAD_FORCE_PUSHED,
            candidate_tree_sha=TREE_FORCE_PUSHED,
            enqueued_at=LATER,
        )
        decision = queue.enqueue(pushed)
        self.assertTrue(decision.ok)
        self.assertEqual(decision.reason, "enqueued after head change")
        self.assertEqual(decision.invalidated, ("A",))
        self.assertIs(queue.plan().entry, pushed)
        self.assertEqual(queue.merge(original, TREE_A).reason, "entry invalidated")
        self.assertTrue(queue.merge(pushed, TREE_FORCE_PUSHED).ok)

        stale_queue = make_queue()
        original = candidate_a()
        pushed = make_entry(
            "A",
            head_sha=HEAD_FORCE_PUSHED,
            candidate_tree_sha=TREE_FORCE_PUSHED,
            enqueued_at=LATER,
        )
        for entry in (original, pushed):
            self.assertTrue(stale_queue.enqueue(entry).ok)
        stale = make_entry(
            "A",
            head_sha=HEAD_STALE,
            candidate_tree_sha=TREE_STALE,
            enqueued_at=NOW,
        )
        rejected = stale_queue.enqueue(stale)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "stale head change")
        self.assertIs(stale_queue.plan().entry, pushed)
        self.assertTrue(stale_queue.merge(pushed, TREE_FORCE_PUSHED).ok)

    def test_queue_reorder_refused(self) -> None:
        queue = make_queue()
        first = candidate_a()
        second = candidate_b()
        for entry in (first, second):
            self.assertTrue(queue.enqueue(entry).ok)

        self.assertEqual(queue.merge(second, TREE_B).reason, "out of order")
        self.assertIs(queue.plan().entry, first)

        conflicting = make_entry(
            "A",
            head_sha=HEAD_A,
            candidate_tree_sha=WRONG_TREE,
            enqueued_at=LATER2,
        )
        rejected = queue.enqueue(conflicting)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "conflicting entry")

        stale = make_entry(
            "A",
            head_sha=HEAD_STALE,
            candidate_tree_sha=TREE_STALE,
            enqueued_at=NOW,
        )
        rejected = queue.enqueue(stale)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "stale head change")
        self.assertIs(queue.plan().entry, first)
        self.assertTrue(queue.merge(first, TREE_A).ok)

    def test_duplicate_entry_refused(self) -> None:
        queue = make_queue()
        entry = candidate_a()
        self.assertTrue(queue.enqueue(entry).ok)

        duplicate = queue.enqueue(entry)
        self.assertFalse(duplicate.ok)
        self.assertEqual(duplicate.reason, "duplicate entry")
        self.assertIs(queue.plan().entry, entry)
        self.assertTrue(queue.merge(entry, TREE_A).ok)
        self.assertEqual(queue.enqueue(entry).reason, "entry already merged")

    def test_replay_refused(self) -> None:
        queue = make_queue()
        entry = candidate_a()
        self.assertTrue(queue.enqueue(entry).ok)
        self.assertTrue(queue.merge(entry, TREE_A).ok)

        replay = queue.merge(entry, TREE_A)
        self.assertFalse(replay.ok)
        self.assertEqual(replay.reason, "entry already merged")
        self.assertEqual(replay.invalidated, ())
        self.assertEqual(queue.enqueue(entry).reason, "entry already merged")

        mutated = make_entry(
            "A",
            head_sha=HEAD_D,
            candidate_tree_sha=TREE_REBUILT,
            enqueued_at=LATER2,
        )
        replayed = queue.enqueue(mutated)
        self.assertFalse(replayed.ok)
        self.assertEqual(replayed.reason, "entry already merged")

    def test_exact_candidate_tree_mismatch_refused(self) -> None:
        queue = make_queue()
        entry = candidate_a()
        self.assertTrue(queue.enqueue(entry).ok)

        wrong = queue.merge(entry, WRONG_TREE)
        self.assertFalse(wrong.ok)
        self.assertEqual(wrong.reason, "candidate tree mismatch")
        self.assertEqual(wrong.candidate_tree_sha, WRONG_TREE)

        near_miss = queue.merge(entry, NEAR_MISS_TREE)
        self.assertFalse(near_miss.ok)
        self.assertEqual(near_miss.reason, "candidate tree mismatch")

        malformed = queue.merge(entry, "not-a-sha")
        self.assertFalse(malformed.ok)
        self.assertEqual(
            malformed.reason,
            "candidate tree must be a 40-character hexadecimal SHA",
        )
        self.assertIsNone(malformed.candidate_tree_sha)

        self.assertIs(queue.plan().entry, entry)
        self.assertTrue(queue.merge(entry, TREE_A).ok)

    def test_merged_landed_tree_equals_candidate_tree(self) -> None:
        queue = make_queue()
        entry = candidate_a()
        self.assertTrue(queue.enqueue(entry).ok)
        self.assertEqual(queue.merge(entry, WRONG_TREE).reason, "candidate tree mismatch")

        merged = queue.merge(entry, TREE_A)
        self.assertTrue(merged.ok)
        self.assertIs(merged.entry, entry)
        self.assertEqual(merged.candidate_tree_sha, TREE_A)
        self.assertEqual(merged.candidate_tree_sha, entry.candidate_tree_sha)
        self.assertNotEqual(merged.candidate_tree_sha, WRONG_TREE)

    def test_no_queue_decision_authorizes_merge_by_itself(self) -> None:
        self.assertEqual(
            set(QueueDecision.__dataclass_fields__),
            {"ok", "reason", "entry", "candidate_tree_sha", "invalidated"},
        )
        for forbidden in ("permit", "authoriz", "grant", "token", "external"):
            self.assertFalse(
                any(
                    forbidden in field.lower()
                    for field in QueueDecision.__dataclass_fields__
                )
            )
        for attribute in ("authorize", "permit", "execute", "authorizes_merge"):
            self.assertFalse(hasattr(QueueDecision, attribute))

        queue = make_queue()
        first = candidate_a()
        second = candidate_b()
        self.assertTrue(queue.enqueue(first).ok)
        self.assertTrue(queue.enqueue(second).ok)

        self.assertEqual(queue.merge(second, TREE_B).reason, "out of order")
        planned = queue.plan()
        self.assertTrue(planned.ok)
        self.assertEqual(
            queue.merge(planned.entry, WRONG_TREE).reason,
            "candidate tree mismatch",
        )
        merged = queue.merge(first, TREE_A)
        self.assertTrue(merged.ok)
        self.assertEqual(queue.merge(second, TREE_B).reason, "base advance required")


if __name__ == "__main__":
    unittest.main()