from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from change_harness.verification.ledger import LocalLedger
from change_harness.verification.lease import LeaseError, landing_object_id_from_permit

NOW = datetime(2026, 12, 13, 1, 0, tzinfo=UTC)
TREE_A = "a" * 40
TREE_B = "b" * 40


def make_permit(**overrides):
    permit = {
        "schema": "change-harness/merge-permit/v0.2",
        "permit_id": "permit-1",
        "nonce": "n1",
        "repo": "org/repo",
        "base_sha": "1" * 40,
        "head_sha": "2" * 40,
        "head_tree_sha": "3" * 40,
        "candidate_tree_sha": TREE_A,
        "result_tree_sha": TREE_A,
        "policy_digest": "sha256:" + "4" * 64,
        "evidence_bundle_digest": "sha256:" + "5" * 64,
        "risk_class": "R1",
        "expires_at": (NOW + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
    }
    permit.update(overrides)
    return permit


class LeaseLedgerWiringTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ledger = LocalLedger(self.root)

    def test_acquire_lease_is_idempotent_for_same_owner(self) -> None:
        permit = make_permit()
        lease = self.ledger.acquire_lease(permit, owner="merger-a", now=NOW)
        self.assertEqual((lease.attempt, lease.fence), (1, 1))
        again = self.ledger.acquire_lease(
            permit, owner="merger-a", now=NOW + timedelta(seconds=10)
        )
        self.assertEqual(again, lease)
        with self.assertRaises(LeaseError) as ctx:
            self.ledger.acquire_lease(permit, owner="merger-b", now=NOW)
        self.assertEqual(ctx.exception.code, "LEASE_EXISTS")

    def test_consume_with_lease_happy_path_then_terminal(self) -> None:
        permit = make_permit()
        lease = self.ledger.acquire_lease(permit, owner="merger-a", now=NOW)
        result = self.ledger.consume_with_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE_A,
            now=NOW + timedelta(seconds=10),
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.state, "CONSUMED")
        self.assertTrue((self.root / "permits").glob("*.json"))
        stored = self.ledger.lease_store.read(lease.landing_object_id)
        self.assertIsNotNone(stored)
        self.assertEqual(stored.status, "consumed")
        retry = self.ledger.consume_with_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE_A,
            now=NOW + timedelta(seconds=20),
        )
        self.assertTrue(retry.ok)
        self.assertEqual(retry.state, "ALREADY_CONSUMED")
        replay = self.ledger.consume_with_lease(
            permit,
            "req-other",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE_A,
            now=NOW + timedelta(seconds=20),
        )
        self.assertFalse(replay.ok)
        self.assertEqual(replay.state, "REPLAY")

    def test_wrong_fence_is_refused_without_recording(self) -> None:
        permit = make_permit()
        self.ledger.acquire_lease(permit, owner="merger-a", now=NOW)
        result = self.ledger.consume_with_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=2,
            landed_tree=TREE_A,
            now=NOW + timedelta(seconds=10),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.state, "STALE_FENCE")
        self.assertEqual(list((self.root / "permits").glob("*.json")), [])

    def test_landed_tree_mismatch_is_incident_and_does_not_consume(self) -> None:
        permit = make_permit()
        lease = self.ledger.acquire_lease(permit, owner="merger-a", now=NOW)
        result = self.ledger.consume_with_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE_B,
            now=NOW + timedelta(seconds=10),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.state, "INCIDENT")
        self.assertEqual(list((self.root / "permits").glob("*.json")), [])
        stored = self.ledger.lease_store.read(lease.landing_object_id)
        self.assertEqual(stored.status, "active")

    def test_takeover_after_deadline_fences_out_old_owner(self) -> None:
        permit = make_permit()
        first = self.ledger.acquire_lease(
            permit, owner="merger-a", now=NOW, lease_seconds=60
        )
        with self.assertRaises(LeaseError) as ctx:
            self.ledger.takeover_lease(permit, owner="merger-b", now=NOW + timedelta(seconds=30))
        self.assertEqual(ctx.exception.code, "LEASE_NOT_EXPIRED")
        second = self.ledger.takeover_lease(
            permit, owner="merger-b", now=NOW + timedelta(seconds=61)
        )
        self.assertEqual((second.attempt, second.fence), (2, 2))
        stale = self.ledger.consume_with_lease(
            permit,
            "req-a",
            owner="merger-a",
            fence=first.fence,
            landed_tree=TREE_A,
            now=NOW + timedelta(seconds=62),
        )
        self.assertEqual(stale.state, "STALE_FENCE")
        result = self.ledger.consume_with_lease(
            permit,
            "req-b",
            owner="merger-b",
            fence=second.fence,
            landed_tree=TREE_A,
            now=NOW + timedelta(seconds=63),
        )
        self.assertTrue(result.ok)

    def test_different_permit_revision_for_same_object_is_rejected(self) -> None:
        permit = make_permit()
        lease = self.ledger.acquire_lease(permit, owner="merger-a", now=NOW)
        revised = make_permit(nonce="n2")
        self.assertEqual(
            landing_object_id_from_permit(permit), landing_object_id_from_permit(revised)
        )
        result = self.ledger.consume_with_lease(
            revised,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE_A,
            now=NOW + timedelta(seconds=10),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.state, "LEASE_PERMIT_MISMATCH")

    def test_expired_permit_cannot_acquire_lease(self) -> None:
        permit = make_permit(
            expires_at=(NOW - timedelta(seconds=1)).isoformat().replace("+00:00", "Z")
        )
        with self.assertRaises(LeaseError) as ctx:
            self.ledger.acquire_lease(permit, owner="merger-a", now=NOW)
        self.assertEqual(ctx.exception.code, "PERMIT_EXPIRED")

    def test_crash_before_lease_reconcile_reports_no_lease(self) -> None:
        permit = make_permit()
        result = self.ledger.reconcile_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=1,
            landed_tree=TREE_A,
            forge_confirmed=True,
            now=NOW,
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.state, "NO_LEASE")

    def test_crash_after_lease_before_landing_reconcile_is_not_landed(self) -> None:
        permit = make_permit()
        lease = self.ledger.acquire_lease(permit, owner="merger-a", now=NOW)
        result = self.ledger.reconcile_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=None,
            forge_confirmed=False,
            now=NOW + timedelta(seconds=10),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.state, "NOT_LANDED")
        self.assertEqual(list((self.root / "permits").glob("*.json")), [])

    def test_crash_after_landing_reconciles_consumed_after_deadline(self) -> None:
        permit = make_permit()
        lease = self.ledger.acquire_lease(
            permit, owner="merger-a", now=NOW, lease_seconds=10
        )
        result = self.ledger.reconcile_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE_A,
            forge_confirmed=True,
            now=NOW + timedelta(seconds=30),
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.state, "CONSUMED")
        stored = self.ledger.lease_store.read(lease.landing_object_id)
        self.assertEqual(stored.status, "consumed")

    def test_crash_after_consumption_reconcile_is_idempotent(self) -> None:
        permit = make_permit()
        lease = self.ledger.acquire_lease(permit, owner="merger-a", now=NOW)
        first = self.ledger.consume_with_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE_A,
            now=NOW + timedelta(seconds=5),
        )
        self.assertTrue(first.ok)
        second = self.ledger.reconcile_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE_A,
            forge_confirmed=True,
            now=NOW + timedelta(seconds=10),
        )
        self.assertTrue(second.ok)
        self.assertEqual(second.state, "ALREADY_CONSUMED")

    def test_reconcile_rejects_stale_fence_and_landed_mismatch(self) -> None:
        permit = make_permit()
        lease = self.ledger.acquire_lease(permit, owner="merger-a", now=NOW)
        stale = self.ledger.reconcile_lease(
            permit,
            "req-1",
            owner="merger-b",
            fence=lease.fence,
            landed_tree=TREE_A,
            forge_confirmed=True,
            now=NOW + timedelta(seconds=5),
        )
        self.assertEqual(stale.state, "STALE_FENCE")
        mismatch = self.ledger.reconcile_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE_B,
            forge_confirmed=True,
            now=NOW + timedelta(seconds=5),
        )
        self.assertEqual(mismatch.state, "INCIDENT")
        self.assertEqual(list((self.root / "permits").glob("*.json")), [])

    def test_lease_expiry_before_merge_reports_lease_expired(self) -> None:
        permit = make_permit()
        lease = self.ledger.acquire_lease(
            permit, owner="merger-a", now=NOW, lease_seconds=10
        )
        result = self.ledger.reconcile_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=None,
            forge_confirmed=False,
            now=NOW + timedelta(seconds=11),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.state, "LEASE_EXPIRED")
        taken = self.ledger.takeover_lease(
            permit, owner="merger-b", now=NOW + timedelta(seconds=12)
        )
        self.assertEqual((taken.attempt, taken.fence), (2, 2))

    def test_ledger_record_binds_decision_and_c0_approval_digests(self) -> None:
        receipt = "sha256:" + "7" * 64
        approval = "sha256:" + "8" * 64
        permit = make_permit(
            decision_receipt_digest=receipt,
            c0_approval={"payload_digest": approval},
        )
        lease = self.ledger.acquire_lease(permit, owner="merger-a", now=NOW)
        result = self.ledger.consume_with_lease(
            permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE_A,
            now=NOW + timedelta(seconds=5),
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.record["decision_receipt_digest"], receipt)
        self.assertEqual(result.record["c0_approval_digest"], approval)
        record_path = next((self.root / "permits").glob("*.json"))
        record = json.loads(record_path.read_text(encoding="utf-8"))
        record["decision_receipt_digest"] = "sha256:" + "9" * 64
        record_path.write_text(json.dumps(record), encoding="utf-8")
        lookup = self.ledger.lookup(permit, "req-1")
        self.assertFalse(lookup.ok)
        self.assertEqual(lookup.state, "BINDING_MISMATCH")
        self.assertIn("decision_receipt_digest", lookup.reason)


if __name__ == "__main__":
    unittest.main()
