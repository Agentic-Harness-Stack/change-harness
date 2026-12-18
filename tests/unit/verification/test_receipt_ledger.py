from __future__ import annotations

import hashlib
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from change_harness.verification.ledger import LocalLedger
from change_harness.verification.receipts import (
    build_landing_envelope,
    envelope_digest,
)

NOW = datetime(2026, 12, 13, 1, 0, tzinfo=UTC)
D = "sha256:" + "a" * 64


def make_permit(**overrides):
    permit = {
        "schema": "change-harness/merge-permit/v0.2",
        "permit_id": "permit-1",
        "nonce": "n1",
        "repo": "org/repo",
        "base_sha": "1" * 40,
        "head_sha": "2" * 40,
        "head_tree_sha": "3" * 40,
        "candidate_tree_sha": "c" * 40,
        "result_tree_sha": "c" * 40,
        "policy_digest": "sha256:" + "4" * 64,
        "evidence_bundle_digest": "sha256:" + "5" * 64,
        "risk_class": "R1",
        "expires_at": (NOW + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
    }
    permit.update(overrides)
    return permit


def signer(pae: bytes) -> tuple[str, bytes]:
    return "key-1", hashlib.sha256(pae).digest()


def landing_payload(permit_digest: str = D) -> dict:
    return {
        "schema": "change-harness/landing-receipt/v1",
        "receipt_id": "receipt-1",
        "decision_receipt_digest": D,
        "permit_digest": permit_digest,
        "landing_object_id": D,
        "landed_tree": "c" * 40,
        "landed_members": ["m1"],
        "consumption_seq": 1,
        "ledger_checkpoint_seq": 1,
        "ledger_checkpoint_digest": D,
        "coverage": {"activity": {}},
        "issued_at": "2026-12-13T01:00:00Z",
        "nonce": "receipt-nonce-1",
    }


class ReceiptLedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ledger = LocalLedger(self.root)
        self.permit = make_permit()

    def test_landing_receipt_is_pending_until_recorded(self) -> None:
        self.assertEqual(self.ledger.receipt_state(self.permit), "NOT_CONSUMED")
        lease = self.ledger.acquire_lease(self.permit, owner="merger-a", now=NOW)
        result = self.ledger.consume_with_lease(
            self.permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree="c" * 40,
            now=NOW + timedelta(seconds=5),
        )
        self.assertTrue(result.ok)
        self.assertEqual(self.ledger.receipt_state(self.permit), "RECEIPT_PENDING")
        envelope = build_landing_envelope(landing_payload(), signer)
        path = self.ledger.record_landing_receipt("permit-1", envelope)
        self.assertTrue(path.is_file())
        self.assertEqual(self.ledger.receipt_state(self.permit), "RECEIPTED")
        self.ledger.record_landing_receipt("permit-1", envelope)
        other = landing_payload()
        other["receipt_id"] = "receipt-2"
        with self.assertRaises(ValueError):
            self.ledger.record_landing_receipt(
                "permit-1", build_landing_envelope(other, signer)
            )

    def test_landing_receipt_requires_consumed_permit_and_valid_envelope(self) -> None:
        envelope = build_landing_envelope(landing_payload(), signer)
        with self.assertRaises(ValueError):
            self.ledger.record_landing_receipt("permit-1", envelope)
        lease = self.ledger.acquire_lease(self.permit, owner="merger-a", now=NOW)
        self.ledger.consume_with_lease(
            self.permit,
            "req-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree="c" * 40,
            now=NOW + timedelta(seconds=5),
        )
        bad = dict(envelope)
        bad["payloadType"] = "application/other"
        with self.assertRaises(ValueError):
            self.ledger.record_landing_receipt("permit-1", bad)
        self.assertEqual(self.ledger.receipt_state(self.permit), "RECEIPT_PENDING")

    def test_envelope_digest_is_jcs_canonical(self) -> None:
        envelope = build_landing_envelope(landing_payload(), signer)
        self.assertEqual(envelope_digest(envelope), envelope_digest(dict(reversed(list(envelope.items())))))


if __name__ == "__main__":
    unittest.main()
