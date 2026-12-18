from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from change_harness.verification.lease import LeaseError, LeaseStore

NOW = datetime(2026, 12, 13, 1, 0, tzinfo=UTC)


class LeaseStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = LeaseStore(Path(self._tmp.name))

    def acquire(self, **overrides):
        values = dict(
            landing_object_id="obj-1",
            permit_id="permit-1",
            permit_digest="sha256:" + "a" * 64,
            permit_expires_at=NOW + timedelta(hours=1),
            owner="owner-a",
            now=NOW,
            lease_seconds=60,
        )
        values.update(overrides)
        return self.store.acquire(**values)

    def test_acquire_read_and_check(self) -> None:
        lease = self.acquire()
        self.assertEqual(lease.attempt, 1)
        self.assertEqual(lease.fence, 1)
        self.assertEqual(self.store.read("obj-1"), lease)
        self.assertEqual(
            self.store.check(landing_object_id="obj-1", owner="owner-a", fence=1, now=NOW),
            lease,
        )

    def test_same_owner_acquire_is_idempotent_but_other_owner_is_rejected(self) -> None:
        lease = self.acquire()
        self.assertEqual(self.acquire(now=NOW + timedelta(seconds=10)), lease)
        with self.assertRaises(LeaseError) as ctx:
            self.acquire(owner="owner-b", now=NOW + timedelta(seconds=10))
        self.assertEqual(ctx.exception.code, "LEASE_EXISTS")

    def test_takeover_requires_deadline_and_advances_attempt_and_fence(self) -> None:
        lease = self.acquire()
        with self.assertRaises(LeaseError) as ctx:
            self.store.takeover(
                landing_object_id="obj-1",
                permit_id="permit-1",
                permit_expires_at=NOW + timedelta(hours=1),
                owner="owner-b",
                now=NOW,
            )
        self.assertEqual(ctx.exception.code, "LEASE_NOT_EXPIRED")
        taken = self.store.takeover(
            landing_object_id="obj-1",
            permit_id="permit-1",
            permit_expires_at=NOW + timedelta(hours=1),
            owner="owner-b",
            now=NOW + timedelta(seconds=60),
        )
        self.assertEqual((taken.attempt, taken.fence), (2, 2))
        self.assertNotEqual(taken.owner, lease.owner)
        with self.assertRaises(LeaseError) as ctx:
            self.store.check(
                landing_object_id="obj-1",
                owner="owner-a",
                fence=1,
                now=NOW + timedelta(seconds=61),
            )
        self.assertEqual(ctx.exception.code, "STALE_FENCE")

    def test_deadline_is_capped_by_permit_expiry(self) -> None:
        expiry = NOW + timedelta(seconds=45)
        lease = self.acquire(permit_expires_at=expiry, lease_seconds=300)
        self.assertEqual(lease.deadline, expiry.isoformat().replace("+00:00", "Z"))

    def test_expired_lease_is_refused_at_check_and_can_be_reacquired(self) -> None:
        lease = self.acquire()
        with self.assertRaises(LeaseError) as ctx:
            self.store.check(
                landing_object_id="obj-1",
                owner="owner-a",
                fence=1,
                now=NOW + timedelta(seconds=61),
            )
        self.assertEqual(ctx.exception.code, "LEASE_EXPIRED")
        next_lease = self.acquire(owner="owner-b", now=NOW + timedelta(seconds=61))
        self.assertEqual(next_lease.attempt, lease.attempt + 1)
        self.assertEqual(next_lease.fence, lease.fence + 1)

    def test_release_marks_terminal_and_blocks_reacquire(self) -> None:
        self.acquire()
        released = self.store.release("obj-1", status="consumed")
        self.assertEqual(released.status, "consumed")
        with self.assertRaises(LeaseError) as ctx:
            self.acquire()
        self.assertEqual(ctx.exception.code, "LEASE_NOT_ACTIVE")

    def test_object_id_is_hashed_not_used_as_a_path(self) -> None:
        lease = self.acquire(landing_object_id="../../root/escape")
        self.assertEqual(lease.landing_object_id, "../../root/escape")
        self.assertNotIn("escape", next(self.store.directory.iterdir()).name)


    def test_same_permit_id_different_digest_is_rejected(self) -> None:
        self.acquire()
        with self.assertRaises(LeaseError) as ctx:
            self.acquire(permit_digest="sha256:" + "b" * 64, now=NOW + timedelta(seconds=10))
        self.assertEqual(ctx.exception.code, "LEASE_PERMIT_MISMATCH")

    def test_takeover_validates_ttl(self) -> None:
        self.acquire()
        with self.assertRaises(LeaseError) as ctx:
            self.store.takeover(
                landing_object_id="obj-1",
                permit_id="permit-1",
                permit_expires_at=NOW + timedelta(hours=1),
                owner="owner-b",
                now=NOW + timedelta(seconds=60),
                lease_seconds=0,
            )
        self.assertEqual(ctx.exception.code, "INVALID_TTL")

if __name__ == "__main__":
    unittest.main()
