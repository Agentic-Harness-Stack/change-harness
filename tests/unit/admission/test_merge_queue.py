from __future__ import annotations

import threading
import unittest
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta

from change_harness.review.merge_queue import (
    CandidateTreeCheck,
    MergeQueuePort,
    QueueDecision,
    QueueEntry,
    SerialMergeQueue,
    verify_candidate_tree,
)

BASE = "a" * 40
BASE2 = "1" * 40
HEAD = "b" * 40
HEAD2 = "2" * 40
TREE = "c" * 40
TREE2 = "3" * 40
OTHER_TREE = "d" * 40
REPO = "example/change-harness"
NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(seconds=1)
LATER2 = NOW + timedelta(seconds=2)


def make_entry(**overrides: object) -> QueueEntry:
    values: dict[str, object] = {
        "entry_id": "entry-1",
        "repo": REPO,
        "base_sha": BASE,
        "head_sha": HEAD,
        "candidate_tree_sha": TREE,
        "queue_epoch": 0,
        "batch_id": "batch-1",
        "enqueued_at": NOW,
    }
    values.update(overrides)
    return QueueEntry(**values)


def make_queue() -> SerialMergeQueue:
    return SerialMergeQueue(base_sha=BASE, queue_epoch=0)


class QueueEntryTests(unittest.TestCase):
    def test_round_trips_fields(self) -> None:
        entry = make_entry()
        self.assertEqual(entry.entry_id, "entry-1")
        self.assertEqual(entry.repo, REPO)
        self.assertEqual(entry.base_sha, BASE)
        self.assertEqual(entry.head_sha, HEAD)
        self.assertEqual(entry.candidate_tree_sha, TREE)
        self.assertEqual(entry.queue_epoch, 0)
        self.assertEqual(entry.batch_id, "batch-1")
        self.assertEqual(entry.enqueued_at, NOW)

    def test_accepts_iso_timestamp_and_normalizes_to_utc(self) -> None:
        entry = make_entry(enqueued_at="2026-11-23T13:00:00+01:00")
        self.assertEqual(entry.enqueued_at, NOW)
        self.assertEqual(entry.enqueued_at.tzinfo, UTC)

    def test_rejects_invalid_fields(self) -> None:
        cases = (
            {"ok": 1, "reason": "x"},
            {"ok": True, "reason": ""},
            {"ok": True, "reason": "x", "entry": "entry"},
            {"ok": True, "reason": "x", "candidate_tree_sha": "bad"},
            {"ok": True, "reason": "x", "invalidated": "entry-1"},
            {"ok": True, "reason": "x", "invalidated": ("",)},
        )
        for overrides in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    QueueDecision(**overrides)

class SerialMergeQueueTests(unittest.TestCase):
    def test_enqueue_and_plan(self) -> None:
        queue = make_queue()
        entry = make_entry()
        enqueued = queue.enqueue(entry)
        self.assertTrue(enqueued.ok)
        self.assertEqual(enqueued.reason, "enqueued")
        self.assertIs(enqueued.entry, entry)
        self.assertEqual(enqueued.candidate_tree_sha, TREE)
        planned = queue.plan()
        self.assertTrue(planned.ok)
        self.assertEqual(planned.reason, "next entry")
        self.assertIs(planned.entry, entry)
        self.assertEqual(planned.candidate_tree_sha, TREE)
        self.assertEqual(queue.base_sha, BASE)
        self.assertEqual(queue.epoch, 0)

    def test_plan_on_empty_queue_fails_closed(self) -> None:
        decision = make_queue().plan()
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, "queue empty")
        self.assertIsNone(decision.entry)
        self.assertIsNone(decision.candidate_tree_sha)

    def test_constructor_can_learn_base_from_first_entry(self) -> None:
        queue = SerialMergeQueue()
        self.assertIsNone(queue.base_sha)
        self.assertTrue(queue.enqueue(make_entry()).ok)
        self.assertEqual(queue.base_sha, BASE)
        self.assertEqual(queue.queue_epoch, 0)

    def test_merge_requires_exact_candidate_tree(self) -> None:
        queue = make_queue()
        entry = make_entry()
        self.assertTrue(queue.enqueue(entry).ok)
        rejected = queue.merge(entry, OTHER_TREE)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "candidate tree mismatch")
        self.assertIs(queue.plan().entry, entry)
        self.assertTrue(queue.merge(entry, TREE).ok)

    def test_merge_requires_exact_queued_entry(self) -> None:
        queue = make_queue()
        entry = make_entry()
        self.assertTrue(queue.enqueue(entry).ok)
        tampered = make_entry(candidate_tree_sha=TREE2)
        rejected = queue.merge(tampered, TREE2)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "entry does not match queued entry")
        self.assertIs(queue.plan().entry, entry)

    def test_merge_rejects_malformed_candidate_tree(self) -> None:
        queue = make_queue()
        entry = make_entry()
        self.assertTrue(queue.enqueue(entry).ok)
        rejected = queue.merge(entry, "not-a-sha")
        self.assertFalse(rejected.ok)
        self.assertIsNone(rejected.candidate_tree_sha)
        self.assertIs(queue.plan().entry, entry)

    def test_out_of_order_merge_fails_closed(self) -> None:
        queue = make_queue()
        first = make_entry(entry_id="first", enqueued_at=NOW)
        second = make_entry(entry_id="second", enqueued_at=LATER)
        self.assertTrue(queue.enqueue(first).ok)
        self.assertTrue(queue.enqueue(second).ok)
        rejected = queue.merge(second, TREE)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "out of order")
        self.assertIs(queue.plan().entry, first)
        self.assertTrue(queue.merge(first, TREE).ok)

    def test_base_advance_invalidates_all_pending(self) -> None:
        queue = make_queue()
        first = make_entry(entry_id="first", enqueued_at=NOW)
        second = make_entry(entry_id="second", enqueued_at=LATER)
        self.assertTrue(queue.enqueue(first).ok)
        self.assertTrue(queue.enqueue(second).ok)
        decision = queue.advance_base(BASE2)
        self.assertTrue(decision.ok)
        self.assertEqual(decision.reason, "base advanced")
        self.assertEqual(decision.invalidated, ("first", "second"))
        self.assertEqual(queue.base_sha, BASE2)
        self.assertEqual(queue.epoch, 1)
        self.assertFalse(queue.plan().ok)
        rejected = queue.merge(first, TREE)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "entry invalidated")
        self.assertEqual(rejected.invalidated, ("first",))
        fresh = make_entry(
            entry_id="fresh",
            base_sha=BASE2,
            queue_epoch=1,
            enqueued_at=LATER2,
        )
        self.assertTrue(queue.enqueue(fresh).ok)
        self.assertIs(queue.plan().entry, fresh)

    def test_advance_base_rejects_same_base(self) -> None:
        queue = make_queue()
        decision = queue.advance_base(BASE)
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, "base unchanged")
        self.assertEqual(queue.epoch, 0)

    def test_enqueue_rejects_old_epoch(self) -> None:
        queue = make_queue()
        rejected = queue.enqueue(make_entry(queue_epoch=1))
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "queue epoch mismatch")
        self.assertFalse(queue.plan().ok)
        self.assertTrue(queue.enqueue(make_entry()).ok)
        self.assertTrue(queue.advance_base(BASE2).ok)
        stale = make_entry(base_sha=BASE2, queue_epoch=0, enqueued_at=LATER)
        rejected = queue.enqueue(stale)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "queue epoch mismatch")

    def test_head_change_replaces_pending_entry(self) -> None:
        queue = make_queue()
        original = make_entry()
        self.assertTrue(queue.enqueue(original).ok)
        replacement = make_entry(
            head_sha=HEAD2,
            candidate_tree_sha=TREE2,
            enqueued_at=LATER,
        )
        decision = queue.enqueue(replacement)
        self.assertTrue(decision.ok)
        self.assertEqual(decision.reason, "enqueued after head change")
        self.assertEqual(decision.invalidated, ("entry-1",))
        self.assertIs(queue.plan().entry, replacement)
        rejected = queue.merge(original, TREE)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "entry invalidated")
        self.assertTrue(queue.merge(replacement, TREE2).ok)

    def test_new_head_after_merge_requires_base_advance(self) -> None:
        queue = make_queue()
        entry = make_entry()
        self.assertTrue(queue.enqueue(entry).ok)
        self.assertTrue(queue.merge(entry, TREE).ok)
        newer = make_entry(entry_id="entry-2", head_sha=HEAD2, candidate_tree_sha=TREE2)
        decision = queue.enqueue(newer)
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, "base advance required")

    def test_stale_head_change_cannot_displace_newer_entry(self) -> None:
        queue = make_queue()
        original = make_entry()
        self.assertTrue(queue.enqueue(original).ok)
        newer = make_entry(
            head_sha=HEAD2,
            candidate_tree_sha=TREE2,
            enqueued_at=LATER,
        )
        self.assertTrue(queue.enqueue(newer).ok)
        stale = make_entry(
            head_sha=HEAD,
            candidate_tree_sha=OTHER_TREE,
            enqueued_at=NOW,
        )
        rejected = queue.enqueue(stale)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "stale head change")
        self.assertIs(queue.plan().entry, newer)
        self.assertTrue(queue.merge(newer, TREE2).ok)

    def test_merge_with_changed_head_fails_closed(self) -> None:
        queue = make_queue()
        entry = make_entry()
        self.assertTrue(queue.enqueue(entry).ok)
        stale = make_entry(head_sha=HEAD2, candidate_tree_sha=TREE2)
        rejected = queue.merge(stale, TREE2)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "head mismatch")
        self.assertIs(queue.plan().entry, entry)
        self.assertTrue(queue.merge(entry, TREE).ok)

    def test_duplicate_enqueue_fails_closed(self) -> None:
        queue = make_queue()
        entry = make_entry()
        self.assertTrue(queue.enqueue(entry).ok)
        rejected = queue.enqueue(entry)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "duplicate entry")
        self.assertIs(queue.plan().entry, entry)

    def test_double_merge_is_rejected(self) -> None:
        queue = make_queue()
        entry = make_entry()
        self.assertTrue(queue.enqueue(entry).ok)
        self.assertTrue(queue.merge(entry, TREE).ok)
        rejected = queue.merge(entry, TREE)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "entry already merged")
        self.assertEqual(rejected.invalidated, ())

    def test_merged_entry_cannot_be_replayed_or_reenqueued(self) -> None:
        queue = make_queue()
        entry = make_entry()
        self.assertTrue(queue.enqueue(entry).ok)
        self.assertTrue(queue.merge(entry, TREE).ok)
        self.assertEqual(queue.enqueue(entry).reason, "entry already merged")
        newer = make_entry(
            head_sha=HEAD2,
            candidate_tree_sha=TREE2,
            enqueued_at=LATER,
        )
        rejected = queue.enqueue(newer)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "entry already merged")

    def test_unknown_entry_fails_closed(self) -> None:
        queue = make_queue()
        unknown = make_entry(entry_id="missing")
        rejected = queue.merge(unknown, TREE)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "unknown entry")
        self.assertEqual(rejected.invalidated, ())
        self.assertFalse(queue.plan().ok)

    def test_merge_requires_base_advance_after_success(self) -> None:
        queue = make_queue()
        first = make_entry(entry_id="first", enqueued_at=NOW)
        second = make_entry(entry_id="second", enqueued_at=LATER)
        self.assertTrue(queue.enqueue(first).ok)
        self.assertTrue(queue.enqueue(second).ok)
        self.assertTrue(queue.merge(first, TREE).ok)
        planned = queue.plan()
        self.assertFalse(planned.ok)
        self.assertEqual(planned.reason, "base advance required")
        rejected = queue.merge(second, TREE)
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "base advance required")
        advanced = queue.advance_base(BASE2)
        self.assertEqual(advanced.invalidated, ("second",))
        self.assertEqual(queue.merge(second, TREE).reason, "entry invalidated")

    def test_plan_and_invalidation_order_is_deterministic(self) -> None:
        queue = make_queue()
        entries = (
            make_entry(entry_id="b", enqueued_at=NOW),
            make_entry(entry_id="a", enqueued_at=NOW),
            make_entry(entry_id="c", enqueued_at=LATER),
        )
        for entry in entries:
            self.assertTrue(queue.enqueue(entry).ok)
        planned = queue.plan()
        self.assertTrue(planned.ok)
        self.assertEqual(planned.entry.entry_id, "a")
        decision = queue.advance_base(BASE2)
        self.assertTrue(decision.ok)
        self.assertEqual(decision.invalidated, ("a", "b", "c"))

    def test_plan_ok_is_not_a_merge_permit(self) -> None:
        queue = make_queue()
        entry = make_entry()
        self.assertTrue(queue.enqueue(entry).ok)
        planned = queue.plan()
        self.assertTrue(planned.ok)
        rejected = queue.merge(planned.entry, OTHER_TREE)
        self.assertFalse(rejected.ok)
        self.assertIs(queue.plan().entry, entry)
        self.assertTrue(queue.merge(planned.entry, TREE).ok)

    def test_satisfies_merge_queue_port(self) -> None:
        self.assertIsInstance(make_queue(), MergeQueuePort)

    def test_concurrent_merge_only_one_succeeds(self) -> None:
        queue = make_queue()
        entry = make_entry()
        self.assertTrue(queue.enqueue(entry).ok)
        barrier = threading.Barrier(2)
        results: list[QueueDecision] = []
        results_lock = threading.Lock()

        def attempt() -> None:
            barrier.wait(timeout=5)
            decision = queue.merge(entry, TREE)
            with results_lock:
                results.append(decision)

        threads = [threading.Thread(target=attempt) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(len(results), 2)
        self.assertEqual(sum(1 for decision in results if decision.ok), 1)
        self.assertTrue(
            any(decision.reason == "entry already merged" for decision in results)
        )


class CandidateTreeGateTests(unittest.TestCase):
    def test_matching_candidate_tree_passes_without_authorizing(self) -> None:
        decision = verify_candidate_tree(TREE, TREE)
        self.assertIsInstance(decision, CandidateTreeCheck)
        self.assertTrue(decision.ok)
        self.assertEqual(decision.reason, "candidate tree matches")
        self.assertEqual(decision.expected_tree_sha, TREE)
        self.assertEqual(decision.observed_tree_sha, TREE)

    def test_tree_mismatch_fails_closed(self) -> None:
        decision = verify_candidate_tree(TREE, OTHER_TREE)
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, "candidate tree mismatch")
        self.assertEqual(decision.expected_tree_sha, TREE)
        self.assertEqual(decision.observed_tree_sha, OTHER_TREE)

    def test_malformed_expected_tree_fails_closed(self) -> None:
        decision = verify_candidate_tree("not-a-sha", TREE)
        self.assertFalse(decision.ok)
        self.assertEqual(
            decision.reason,
            "expected candidate tree must be a 40-character hexadecimal SHA",
        )
        self.assertIsNone(decision.expected_tree_sha)
        self.assertIsNone(decision.observed_tree_sha)

    def test_malformed_observed_tree_fails_closed(self) -> None:
        decision = verify_candidate_tree(TREE, "not-a-sha")
        self.assertFalse(decision.ok)
        self.assertEqual(
            decision.reason,
            "observed candidate tree must be a 40-character hexadecimal SHA",
        )
        self.assertEqual(decision.expected_tree_sha, TREE)
        self.assertIsNone(decision.observed_tree_sha)


if __name__ == "__main__":
    unittest.main()

