from __future__ import annotations

import hashlib
import unittest

from change_harness.verification.receipts import (
    DECISION_PAYLOAD_TYPE,
    LANDING_PAYLOAD_TYPE,
    ReceiptError,
    build_decision_envelope,
    build_landing_envelope,
    payload_digest,
    validate_decision_payload,
    validate_landing_payload,
    verify_envelope,
)

D = "sha256:" + "a" * 64


def signer(pae: bytes) -> tuple[str, bytes]:
    return "key-1", hashlib.sha256(pae).digest()


def verifier(keyid: str, pae: bytes, sig: bytes) -> bool:
    return keyid == "key-1" and sig == hashlib.sha256(pae).digest()


def decision() -> dict:
    return {
        "schema": "change-harness/decision-receipt/v1",
        "decision_id": "decision-1",
        "landing_object_id": D,
        "policy_digest": D,
        "evidence_collection_digest": D,
        "evidence_summary_digest": D,
        "verifier_provenance_digest": D,
        "root_manifest_digest": D,
        "epoch": 7,
        "root_checkpoint_seq": 1,
        "root_checkpoint_digest": D,
        "root_checkpoint_state": "active",
        "freeze_seq": 1,
        "freeze_record_digest": D,
        "ledger_checkpoint_seq": 2,
        "ledger_checkpoint_digest": D,
        "seat_registry_digest": D,
        "seat_registry_version": 1,
        "seat_registry_epoch": 7,
        "independence_class": "verified",
        "verdict": "ALLOW",
        "coverage": {"activity": {}, "authority": {}, "incomplete_reasons": []},
        "issued_at": "2026-12-13T00:00:00Z",
        "expires_at": "2026-12-13T01:00:00Z",
        "nonce": "nonce-1",
    }


def landing() -> dict:
    return {
        "schema": "change-harness/landing-receipt/v1",
        "receipt_id": "receipt-1",
        "decision_receipt_digest": D,
        "permit_digest": D,
        "landing_object_id": D,
        "landed_tree": "c" * 40,
        "landed_members": ["m1"],
        "consumption_seq": 3,
        "ledger_checkpoint_seq": 4,
        "ledger_checkpoint_digest": D,
        "coverage": {"activity": {}},
        "issued_at": "2026-12-13T00:05:00Z",
        "nonce": "nonce-2",
    }


class ReceiptTests(unittest.TestCase):
    def test_decision_receipt_round_trip_and_tamper_rejection(self) -> None:
        envelope = build_decision_envelope(decision(), signer)
        self.assertEqual(envelope["payloadType"], DECISION_PAYLOAD_TYPE)
        payload = verify_envelope(envelope, DECISION_PAYLOAD_TYPE, verifier)
        self.assertEqual(payload["decision_id"], "decision-1")
        tampered = dict(envelope)
        tampered["payload"] = envelope["payload"][:-2] + "AA"
        with self.assertRaises(ReceiptError):
            verify_envelope(tampered, DECISION_PAYLOAD_TYPE, verifier)

    def test_decision_receipt_cannot_bind_permit_or_landing(self) -> None:
        payload = decision()
        payload["permit_digest"] = D
        with self.assertRaises(ReceiptError):
            validate_decision_payload(payload)
        payload = decision()
        payload["landed_tree"] = "c" * 40
        with self.assertRaises(ReceiptError):
            validate_decision_payload(payload)

    def test_decision_requires_verdict_and_independence(self) -> None:
        payload = decision()
        payload["verdict"] = "PASS"
        with self.assertRaises(ReceiptError):
            validate_decision_payload(payload)
        payload = decision()
        payload["independence_class"] = "maybe"
        with self.assertRaises(ReceiptError):
            validate_decision_payload(payload)

    def test_landing_receipt_round_trip_and_required_fields(self) -> None:
        envelope = build_landing_envelope(landing(), signer)
        self.assertEqual(envelope["payloadType"], LANDING_PAYLOAD_TYPE)
        verify_envelope(envelope, LANDING_PAYLOAD_TYPE, verifier)
        payload = landing()
        del payload["permit_digest"]
        with self.assertRaises(ReceiptError):
            validate_landing_payload(payload)
        payload = landing()
        payload["landed_members"] = []
        with self.assertRaises(ReceiptError):
            validate_landing_payload(payload)

    def test_digest_is_deterministic(self) -> None:
        self.assertEqual(payload_digest(decision()), payload_digest(decision()))
        self.assertNotEqual(payload_digest(decision()), payload_digest(landing()))


if __name__ == "__main__":
    unittest.main()
