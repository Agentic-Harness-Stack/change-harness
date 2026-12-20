"""Explicit refusal-shape coverage for admission and verification paths.

Each case pins a refusal that was previously covered only by a broad
``assertRaises`` or a substring match, or not covered at all. The assertions
name the exact message or report field so a fail-closed branch cannot regress
into a different refusal while a loose test still passes.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

try:
    from tests.paths import TESTS_ROOT
except ImportError:
    from paths import TESTS_ROOT

sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_admission, make_bundle, make_permit, make_verification  # noqa: E402

from change_harness.verification import hidden_evidence, hidden_tests  # noqa: E402
from change_harness.verification.hidden_evidence import (  # noqa: E402
    binding_digest,
    verify_evidence,
)
from change_harness.verification.ledger import (  # noqa: E402
    LocalLedger,
    verify_ledger_record,
)
from change_harness.verification.permit import build_permit  # noqa: E402
from change_harness.verification.publisher import _permit_structure_errors  # noqa: E402
from change_harness.verification.verify import (  # noqa: E402
    epoch_floor_errors,
    live_binding_errors,
    load_live_bindings,
    verify_documents,
)

NOW = datetime(2026, 11, 22, 0, 5, tzinfo=UTC)
AUTHORITY = "sha256:" + "a" * 64
REVOCATION = "sha256:" + "6" * 64
GATE = "sha256:" + "4" * 64
HIDDEN_IDS = [
    "hidden.suite.Alpha.test_one",
    "hidden.suite.Beta.test_two",
]


def hidden_binding() -> dict:
    return {
        "schema": hidden_tests.SCHEMA,
        "repo": "acme/private-hidden-tests",
        "ref": "a" * 40,
        "test_ids": list(HIDDEN_IDS),
    }


def hidden_pin() -> str:
    return binding_digest(hidden_binding())


def runner_document(**overrides: object) -> dict:
    document: dict = {
        "schema": hidden_evidence.RESULTS_SCHEMA,
        "ids": list(HIDDEN_IDS),
        "succeeded": list(HIDDEN_IDS),
        "skipped": [],
        "failures": [],
        "errors": [],
        "deleted": [],
        "tampered": [],
        "path_additions": [],
        "foreign_modules": [],
        "isolated": True,
    }
    document.update(overrides)
    return document


class MalformedPermitRefusalShapeTests(unittest.TestCase):
    def test_v02_candidate_tree_must_be_a_tree_sha(self) -> None:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "R0"
        permit = make_permit(bundle)
        permit["risk_class"] = "R0"
        permit["schema"] = "change-harness/merge-permit/v0.2"
        permit["candidate_tree_sha"] = "deadbeef"
        permit["result_tree_sha"] = permit["head_tree_sha"]
        self.assertEqual(
            verify_documents(bundle, permit, now=NOW),
            ["permit candidate_tree_sha is malformed"],
        )

    def test_bundle_verification_must_be_an_object(self) -> None:
        bundle = make_bundle()
        bundle["verification"] = "not-an-object"
        with self.assertRaises(ValueError) as caught:
            build_permit(bundle, now=NOW)
        self.assertEqual(str(caught.exception), "bundle verification must be an object")

    def test_bundle_admission_must_be_an_object(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = "not-an-object"
        with self.assertRaises(ValueError) as caught:
            build_permit(bundle, now=NOW)
        self.assertEqual(str(caught.exception), "bundle admission must be an object")

    def test_audit_required_permit_names_every_missing_field(self) -> None:
        with self.assertRaises(ValueError) as caught:
            build_permit(make_bundle(), now=NOW, audit_required=True)
        self.assertEqual(
            str(caught.exception),
            "non-R0 permits require explicit "
            "app_id, installation_id, gate_digest, epoch",
        )

    def test_decision_receipt_digest_and_c0_approval_region_are_validated(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        permit["decision_receipt_digest"] = "not-a-digest"
        errors = _permit_structure_errors(permit)
        self.assertIn("permit decision_receipt_digest is malformed", errors)
        permit = make_permit(bundle)
        permit["c0_approval"] = "not-an-object"
        self.assertIn("permit c0_approval is malformed", _permit_structure_errors(permit))
        permit = make_permit(bundle)
        permit["c0_approval"] = {
            "path": "per-change-root-plus-seats",
            "root_threshold": 1,
            "seat_threshold": 2,
            "payload_digest": "sha256:" + "a" * 64,
            "seat_registry_digest": "bad",
            "seat_registry_version": 0,
            "seat_registry_epoch": -1,
            "verifier_provenance_digest": "sha256:" + "b" * 64,
        }
        errors = _permit_structure_errors(permit)
        self.assertIn("permit c0_approval root_threshold is malformed", errors)
        self.assertIn("permit c0_approval seat_registry_digest is malformed", errors)
        self.assertIn("permit c0_approval seat_registry_version is malformed", errors)
        self.assertIn("permit c0_approval seat_registry_epoch is malformed", errors)


class AdmissionEvidenceRefusalShapeTests(unittest.TestCase):
    def equivalent_gate_admission(
        self, accepted: list[str], required: int
    ) -> tuple[dict, dict]:
        bundle = make_bundle()
        bundle["verification"] = make_verification(risk="R1")
        bundle["admission"] = make_admission(
            ok=True, risk="R1", authority=AUTHORITY
        )
        bundle["admission"]["accepted_principals"] = accepted
        bundle["admission"]["required_seats"] = required
        permit = make_permit(bundle)
        permit["authority_set_hash"] = AUTHORITY
        return bundle, permit

    def test_duplicate_principals_are_refused_by_name(self) -> None:
        bundle, permit = self.equivalent_gate_admission(
            ["agent:alpha", "agent:alpha"], 1
        )
        self.assertEqual(
            verify_documents(bundle, permit, now=NOW),
            ["R1 change admission has duplicate accepted principals"],
        )

    def test_seat_shortfall_reports_the_exact_counts(self) -> None:
        bundle, permit = self.equivalent_gate_admission(["agent:alpha"], 2)
        self.assertEqual(
            verify_documents(bundle, permit, now=NOW),
            ["R1 change admission accepted 1 principals for 2 required seats"],
        )


class LiveBindingRefusalShapeTests(unittest.TestCase):
    def permit(self) -> dict:
        return {
            "epoch": 1,
            "revocation_digest": REVOCATION,
            "gate_digest": GATE,
            "root_key_id": "root-key",
            "signatures": [{"key_id": "signer-key"}],
        }

    def test_stale_epoch_is_a_single_named_refusal(self) -> None:
        bindings = {
            "epoch": 2,
            "revocation_digest": REVOCATION,
            "gate_digest": GATE,
        }
        self.assertEqual(
            live_binding_errors(self.permit(), bindings),
            ["permit epoch does not match the live trust anchor"],
        )

    def test_root_and_signature_revocation_are_reported_in_order(self) -> None:
        bindings = {
            "epoch": 1,
            "revocation_digest": REVOCATION,
            "gate_digest": GATE,
            "revoked_key_ids": ("root-key", "signer-key"),
        }
        self.assertEqual(
            live_binding_errors(self.permit(), bindings),
            [
                "permit root_key_id is revoked",
                "permit signature key is revoked",
            ],
        )

    def test_ledger_floor_names_both_rolled_back_epochs(self) -> None:
        self.assertEqual(
            epoch_floor_errors({"epoch": 1}, {"epoch": 1}, 2),
            [
                "permit epoch 1 is below the ledger floor 2",
                "live epoch 1 is below the ledger floor 2",
            ],
        )

    def test_non_integer_permit_epoch_is_unavailable(self) -> None:
        self.assertEqual(
            epoch_floor_errors({"epoch": "1"}, {}, 1),
            ["permit epoch is unavailable"],
        )

    def test_malformed_revocation_documents_are_exact_value_errors(self) -> None:
        cases = {
            "[]": "live revocation list must be a JSON object",
            '{"revoked": "not-a-list"}': (
                "live revocation list must carry a revoked array"
            ),
            '{"revoked": [1]}': "live revocation 0 must be an object",
            '{"revoked": [{}]}': "live revocation 0 is missing key_id",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gates = root / "gates.lock"
            gates.write_text("epoch: 1\n", encoding="utf-8")
            revocations = root / "revocations.json"
            for text, expected in cases.items():
                with self.subTest(text=text):
                    revocations.write_text(text, encoding="utf-8")
                    with self.assertRaises(ValueError) as caught:
                        load_live_bindings(gates, revocations)
                    self.assertEqual(str(caught.exception), expected)


class LedgerSignatureRefusalShapeTests(unittest.TestCase):
    def test_unsigned_record_is_refused_by_name(self) -> None:
        self.assertEqual(
            verify_ledger_record({}, {"key": "unused"}),
            ["ledger record is unsigned"],
        )

    def test_non_object_signature_is_malformed(self) -> None:
        self.assertEqual(
            verify_ledger_record(
                {"signature": ["not", "an", "object"]}, {"key": "unused"}
            ),
            ["ledger record signature is malformed"],
        )

    def test_non_ed25519_algorithm_is_refused_after_shape_validation(self) -> None:
        signature = {"key_id": "key", "alg": "ecdsa-sha256", "sig": "sig"}
        self.assertEqual(
            verify_ledger_record({"signature": signature}, {"key": "unused"}),
            ["ledger record signature algorithm is not ed25519"],
        )

    def test_missing_signature_bytes_name_the_field(self) -> None:
        signature = {"key_id": "key", "alg": "ed25519"}
        self.assertEqual(
            verify_ledger_record({"signature": signature}, {"key": "unused"}),
            ["signature.sig is missing or not a non-empty string"],
        )


class LedgerSequenceRefusalShapeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_checkpoint_sequence_below_floor_names_the_floor(self) -> None:
        from change_harness.root.root_custody import HAVE_NACL, generate_root_key

        if not HAVE_NACL:
            self.skipTest("PyNaCl is required for ledger signatures")
        key = generate_root_key()
        ledger = LocalLedger(
            self.root,
            signing_key=key,
            trusted_keys={key.key_id: key.public_key_b64},
        )
        permit = {
            "schema": "change-harness/merge-permit/v0.1",
            "permit_id": "permit-1",
            "epoch": 1,
            "expires_at": "2026-11-22T00:10:00Z",
            "epoch": 1,
        }
        self.assertTrue(ledger.consume(permit, "request-1", now=NOW).ok)
        checkpoint = self.root / "checkpoint.json"
        ledger.write_checkpoint(checkpoint, now=NOW)
        self.assertEqual(
            ledger.verify_checkpoint(checkpoint, now=NOW, min_seq=2),
            ["checkpoint sequence is below the required floor"],
        )


class HiddenEvidenceRefusalShapeTests(unittest.TestCase):
    def test_missing_results_document_is_refused_by_name(self) -> None:
        report = verify_evidence(hidden_binding(), None, pinned_digest=hidden_pin())
        self.assertFalse(report["ok"])
        self.assertEqual(
            report["errors"], ["hidden evidence results are missing or unreadable"]
        )
        self.assertEqual(report["missing"], HIDDEN_IDS)
        self.assertEqual(report["results_digest"], "")

    def test_absent_expected_test_is_missing_without_a_generic_error(self) -> None:
        report = verify_evidence(
            hidden_binding(),
            {HIDDEN_IDS[0]: {"status": "pass"}},
            pinned_digest=hidden_pin(),
        )
        self.assertFalse(report["ok"])
        self.assertEqual(report["missing"], [HIDDEN_IDS[1]])
        self.assertEqual(report["failed"], [])
        self.assertNotIn("errors", report)

    def test_results_field_must_be_a_mapping(self) -> None:
        report = verify_evidence(
            hidden_binding(),
            {"schema": hidden_evidence.RESULTS_SCHEMA, "results": []},
            pinned_digest=hidden_pin(),
        )
        self.assertFalse(report["ok"])
        self.assertEqual(
            report["errors"],
            ["hidden evidence results field must be a mapping of test ids"],
        )

    def test_runner_outcome_list_must_be_a_list_of_ids(self) -> None:
        report = verify_evidence(
            hidden_binding(),
            runner_document(succeeded=HIDDEN_IDS[0]),
            pinned_digest=hidden_pin(),
        )
        self.assertFalse(report["ok"])
        self.assertEqual(
            report["errors"],
            ["hidden evidence results succeeded must be a list of test ids"],
        )

    def test_duplicate_runner_ids_are_refused_by_name(self) -> None:
        report = verify_evidence(
            hidden_binding(),
            runner_document(ids=[HIDDEN_IDS[0], HIDDEN_IDS[0]]),
            pinned_digest=hidden_pin(),
        )
        self.assertFalse(report["ok"])
        self.assertEqual(
            report["errors"],
            ["hidden evidence results ids must not contain duplicate test ids"],
        )

    def test_contradictory_outcomes_are_refused_and_split(self) -> None:
        report = verify_evidence(
            hidden_binding(),
            runner_document(
                succeeded=[HIDDEN_IDS[0]],
                failures=[HIDDEN_IDS[0]],
            ),
            pinned_digest=hidden_pin(),
        )
        self.assertFalse(report["ok"])
        self.assertEqual(
            report["errors"],
            [
                "hidden evidence results classify a test as both passed "
                "and not passed"
            ],
        )
        self.assertEqual(report["missing"], [HIDDEN_IDS[0]])
        self.assertEqual(report["failed"], [HIDDEN_IDS[1]])


if __name__ == "__main__":
    unittest.main()
