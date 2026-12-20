"""Hermetic R1 pilot vertical slice: permit -> receipts -> lease/ledger events.

This does not replace live root ceremony or external keys. It proves the
already-merged primitives compose: an R1 pilot permit binds a DecisionReceipt,
the permit is leased and consumed exactly once, a LandingReceipt is verified and
recorded, and the merge-event chain links LEASE_ACQUIRED -> CONSUMED -> MERGED.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

try:
    from tests.paths import TESTS_ROOT
except ImportError:
    from paths import TESTS_ROOT

sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_bundle  # noqa: E402

from change_harness.evidence.canonical import digest  # noqa: E402
from change_harness.verification.attestation import SeatBinding  # noqa: E402
from change_harness.verification.lease import landing_object_id_from_permit  # noqa: E402
from change_harness.verification.ledger import LocalLedger, check_ledger_text  # noqa: E402
from change_harness.verification.r1_pilot import build_r1_pilot_permit  # noqa: E402
from change_harness.verification.receipts import (  # noqa: E402
    ReceiptError,
    build_decision_envelope,
    build_landing_envelope,
    envelope_digest,
    verify_decision_receipt,
    verify_landing_receipt,
)

NOW = datetime(2026, 12, 13, 1, 0, tzinfo=UTC)
TREE = "c" * 40
D = "sha256:" + "a" * 64


def signer(pae: bytes) -> tuple[str, bytes]:
    return "reviewer-key-1", hashlib.sha256(pae).digest()


def verifier(key_id: str, pae: bytes, signature: bytes) -> bool:
    return key_id == "reviewer-key-1" and signature == hashlib.sha256(pae).digest()


def decision_payload() -> dict:
    return {
        "schema": "change-harness/decision-receipt/v1",
        "decision_id": "decision-r1-1",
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
        "nonce": "decision-nonce-1",
    }


def registry() -> object:
    binding = SeatBinding(
        seat="r1-reviewer",
        principal="agent:reviewer",
        vendor="vendor-x",
        model_family="model-x",
        framework="framework-x",
        context="context-x",
        key_id="reviewer-key-1",
    )
    return SimpleNamespace(
        signature_verified=True,
        bindings={("r1-reviewer", "agent:reviewer"): binding},
    )


def event_line(text: str, seq: int, event_type: str, permit: dict, **extra: object) -> str:
    permit_digest = digest(permit)
    event: dict[str, object] = {
        "schema": "change-harness/ledger-event/v0.1",
        "seq": seq,
        "prev": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "type": event_type,
        "state": event_type,
        "repo": permit["repo"],
        "pr": 42,
        "permit_id": permit["permit_id"],
        "permit_digest": permit_digest,
        "base_sha": permit["base_sha"],
        "head_sha": permit["head_sha"],
        "result_tree_sha": permit["result_tree_sha"],
        "report_digest": D,
        "evidence_bundle_digest": permit["evidence_bundle_digest"],
        "decision_receipt_digest": permit["decision_receipt_digest"],
        "at": "2026-12-13T01:00:10Z",
    }
    event.update(extra)
    return text + json.dumps(event) + "\n"


class R1PilotVerticalSliceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_permit_receipts_lease_and_ledger_chain_compose(self) -> None:
        decision_envelope = build_decision_envelope(decision_payload(), signer)
        decision_digest = envelope_digest(decision_envelope)
        permit = build_r1_pilot_permit(
            make_bundle(),
            changed_paths=["tests/test_feature.py", "docs/guide/feature.md"],
            reviewer_seat="r1-reviewer",
            seat_registry=registry(),
            reviewer_key_id="reviewer-key-1",
            candidate_tree_sha=TREE,
            decision_receipt_digest=decision_digest,
            now=NOW,
        )
        decision = verify_decision_receipt(decision_envelope, verifier, permit=permit)
        self.assertEqual(decision["verdict"], "ALLOW")
        self.assertEqual(permit["candidate_tree_sha"], TREE)

        ledger = LocalLedger(self.root)
        lease = ledger.acquire_lease(permit, owner="merger-a", now=NOW)
        consumed = ledger.consume_with_lease(
            permit,
            "request-r1-1",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE,
            now=NOW + timedelta(seconds=5),
        )
        self.assertTrue(consumed.ok, consumed.reason)
        self.assertEqual(consumed.record["decision_receipt_digest"], decision_digest)

        replay = ledger.consume_with_lease(
            permit,
            "request-r1-other",
            owner="merger-a",
            fence=lease.fence,
            landed_tree=TREE,
            now=NOW + timedelta(seconds=6),
        )
        self.assertFalse(replay.ok)
        self.assertEqual(replay.state, "REPLAY")

        permit_digest = digest(permit)
        landing_payload = {
            "schema": "change-harness/landing-receipt/v1",
            "receipt_id": "landing-r1-1",
            "decision_receipt_digest": decision_digest,
            "permit_digest": permit_digest,
            "landing_object_id": landing_object_id_from_permit(permit),
            "landed_tree": TREE,
            "landed_members": ["m1"],
            "consumption_seq": 1,
            "ledger_checkpoint_seq": 2,
            "ledger_checkpoint_digest": D,
            "coverage": {"activity": {}},
            "issued_at": "2026-12-13T01:00:10Z",
            "nonce": "landing-nonce-1",
        }
        landing_envelope = build_landing_envelope(landing_payload, signer)
        verify_landing_receipt(
            landing_envelope, verifier, permit=permit, landed_tree=TREE
        )
        ledger.record_landing_receipt(permit["permit_id"], landing_envelope)
        self.assertEqual(ledger.receipt_state(permit), "RECEIPTED")

        bad_landing = dict(landing_payload)
        bad_landing["landed_tree"] = "d" * 40
        with self.assertRaises(ReceiptError):
            verify_landing_receipt(
                build_landing_envelope(bad_landing, signer),
                verifier,
                permit=permit,
            )

        events = ""
        events = event_line(
            events,
            1,
            "LEASE_ACQUIRED",
            permit,
            lease_owner="merger-a",
            lease_attempt=lease.attempt,
            lease_fence=lease.fence,
            lease_deadline=(NOW + timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
        )
        events = event_line(events, 2, "CONSUMED", permit, lease_seq=1)
        events = event_line(
            events,
            3,
            "MERGED",
            permit,
            consumed_seq=2,
            lease_seq=1,
            merge_commit_sha="f" * 40,
            merge_style="squash",
        )
        errors, _legacy = check_ledger_text(events)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
