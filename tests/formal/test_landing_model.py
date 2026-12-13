"""Tests for the bounded landing design model."""

from __future__ import annotations

import unittest

from tests.formal.landing_model import ActionError, State, Subject, explore


def subject(candidate: str = "c" * 40) -> Subject:
    return Subject("owner/repo", "a" * 40, "b" * 40, candidate, "sha256:" + "1" * 64)


class LandingModelTests(unittest.TestCase):
    def test_bounded_state_space_has_no_invariant_violation(self) -> None:
        states, seen = explore(max_depth=5)
        self.assertGreater(seen, 0)
        for state in states:
            self.assertEqual(state.invariant_errors(), [])

    def test_authorization_before_merge_and_consumed_after_land(self) -> None:
        state = State()
        permit = state.issue(subject())
        with self.assertRaises(ActionError) as ctx:
            state.consume(permit.permit_id, "owner-a")
        self.assertEqual(ctx.exception.code, "NOT_LANDED")
        state.acquire(permit.permit_id, "owner-a")
        state.land(permit.permit_id, "owner-a", subject().candidate)
        self.assertEqual(state.consume(permit.permit_id, "owner-a"), "CONSUMED")
        self.assertEqual(state.consume(permit.permit_id, "owner-a"), "IDEMPOTENT")
        self.assertEqual(state.invariant_errors(), [])

    def test_wrong_candidate_is_refused(self) -> None:
        state = State()
        permit = state.issue(subject())
        state.acquire(permit.permit_id, "owner-a")
        with self.assertRaises(ActionError) as ctx:
            state.land(permit.permit_id, "owner-a", "f" * 40)
        self.assertEqual(ctx.exception.code, "WRONG_TREE")

    def test_takeover_requires_deadline_and_higher_fence(self) -> None:
        state = State()
        permit = state.issue(subject(), ttl=20)
        lease = state.acquire(permit.permit_id, "owner-a", lease_seconds=5)
        with self.assertRaises(ActionError) as ctx:
            state.takeover(permit.permit_id, "owner-b")
        self.assertEqual(ctx.exception.code, "LEASE_NOT_EXPIRED")
        state.now = lease.deadline
        taken = state.takeover(permit.permit_id, "owner-b")
        self.assertEqual(taken.attempt, 2)
        self.assertGreater(taken.fence, lease.fence)

    def test_freeze_invalidates_old_permits_and_blocks_work(self) -> None:
        state = State()
        permit = state.issue(subject())
        state.freeze()
        self.assertEqual(state.permits[permit.permit_id].status, "invalidated")
        with self.assertRaises(ActionError) as ctx:
            state.issue(subject("d" * 40))
        self.assertEqual(ctx.exception.code, "FROZEN")
        state.unfreeze()
        with self.assertRaises(ActionError) as ctx:
            state.acquire(permit.permit_id, "owner-a")
        self.assertEqual(ctx.exception.code, "PERMIT_NOT_ACTIVE")

    def test_reissue_supersedes_only_unchanged_unexpired_subject(self) -> None:
        state = State()
        permit = state.issue(subject(), ttl=10)
        replacement = state.reissue(permit.permit_id)
        self.assertEqual(replacement.object_id, permit.object_id)
        self.assertEqual(state.permits[permit.permit_id].status, "superseded")
        self.assertNotEqual(replacement.permit_id, permit.permit_id)
        old = state.issue(subject("d" * 40))
        state.now = old.expires_at
        with self.assertRaises(ActionError) as ctx:
            state.reissue(old.permit_id)
        self.assertEqual(ctx.exception.code, "PERMIT_EXPIRED")

    def test_object_id_ignores_freshness_envelope(self) -> None:
        base = subject()
        state = State()
        permit = state.issue(base)
        before = permit.object_id
        state.checkpoint()
        state.freeze()
        state.unfreeze()
        self.assertEqual(permit.object_id, before)
        self.assertEqual(base.object_id(), before)

    def test_checkpoint_cannot_roll_back(self) -> None:
        state = State()
        state.checkpoint()
        state.checkpoint()
        with self.assertRaises(ActionError) as ctx:
            state.truncate(1)
        self.assertEqual(ctx.exception.code, "CHECKPOINT_ROLLBACK")

    def test_ledger_anchor_requires_matching_digest_and_no_rollback(self) -> None:
        state = State()
        state.advance_ledger_checkpoint("sha256:cp1")
        state.set_root_anchor(1, "sha256:cp1")
        with self.assertRaises(ActionError) as ctx:
            state.set_root_anchor(1, "sha256:wrong")
        self.assertEqual(ctx.exception.code, "ANCHOR_DIGEST_MISMATCH")
        with self.assertRaises(ActionError) as ctx:
            state.truncate(0)
        self.assertEqual(ctx.exception.code, "TRUNCATE_BELOW_ANCHOR")
        state.advance_ledger_checkpoint("sha256:cp2")
        with self.assertRaises(ActionError) as ctx:
            state.set_root_anchor(3, "sha256:cp2")
        self.assertEqual(ctx.exception.code, "ANCHOR_AHEAD")

    def test_root_rotation_invalidates_old_permits(self) -> None:
        state = State()
        permit = state.issue(subject())
        state.rotate_root()
        self.assertEqual(state.permits[permit.permit_id].status, "invalidated")
        self.assertEqual(state.epoch, 2)


if __name__ == "__main__":
    unittest.main()
