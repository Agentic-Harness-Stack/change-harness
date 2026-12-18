from __future__ import annotations

import copy
import sys
import unittest
from datetime import UTC, datetime

try:
    from tests.paths import TESTS_ROOT
except ImportError:
    from paths import TESTS_ROOT

from change_harness.verification.attestation import SeatBinding
from change_harness.verification.permit import build_permit
from change_harness.verification.r1_pilot import (
    R1PilotError,
    build_r1_pilot_permit,
    r1_pilot_errors,
)

sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_bundle  # noqa: E402

NOW = datetime(2026, 12, 13, 1, 0, tzinfo=UTC)
CANDIDATE = "d" * 40
RECEIPT = "sha256:" + "9" * 64


class FakeRegistry:
    def __init__(self, *, verified: bool = True, key: bool = True) -> None:
        self.signature_verified = verified
        binding = SeatBinding(
            seat="r1-reviewer",
            principal="agent:reviewer",
            vendor="vendor-x",
            model_family="model-x",
            framework="framework-x",
            context="context-x",
            key_id="reviewer-key-1" if key else None,
        )
        self.bindings = {("r1-reviewer", "agent:reviewer"): binding}


class R1PilotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = FakeRegistry()

    def build(self, **overrides):
        values = dict(
            changed_paths=["tests/test_feature.py", "docs/guide/feature.md"],
            reviewer_seat="r1-reviewer",
            seat_registry=self.registry,
            reviewer_key_id="reviewer-key-1",
            candidate_tree_sha=CANDIDATE,
            decision_receipt_digest=RECEIPT,
            now=NOW,
        )
        values.update(overrides)
        return build_r1_pilot_permit(make_bundle(), **values)

    def test_r1_positive_permit_uses_candidate_tree_and_receipt(self) -> None:
        permit = self.build()
        self.assertEqual(permit["risk_class"], "R1")
        self.assertEqual(permit["schema"], "change-harness/merge-permit/v0.2")
        self.assertEqual(permit["candidate_tree_sha"], CANDIDATE)
        self.assertEqual(permit["result_tree_sha"], CANDIDATE)
        self.assertEqual(permit["decision_receipt_digest"], RECEIPT)
        self.assertEqual(
            r1_pilot_errors(
                permit,
                changed_paths=["tests/test_feature.py", "docs/guide/feature.md"],
                reviewer_seat="r1-reviewer",
                seat_registry=self.registry,
                reviewer_key_id="reviewer-key-1",
            ),
            [],
        )

    def test_r1_missing_seat_or_unverified_registry_is_denied(self) -> None:
        with self.assertRaises(R1PilotError):
            self.build(reviewer_seat="missing-seat")
        with self.assertRaises(R1PilotError):
            self.build(seat_registry=FakeRegistry(verified=False))
        with self.assertRaises(R1PilotError):
            self.build(reviewer_key_id="other-key")
        with self.assertRaises(R1PilotError):
            self.build(reviewer_seat=None)
        with self.assertRaises(R1PilotError):
            self.build(seat_registry=FakeRegistry(key=False))

    def test_head_tree_v01_permit_is_denied(self) -> None:
        permit = build_permit(make_bundle(), now=NOW)
        self.assertEqual(permit["schema"], "change-harness/merge-permit/v0.1")
        errors = r1_pilot_errors(
            permit,
            changed_paths=["tests/test_feature.py"],
            reviewer_seat="r1-reviewer",
            seat_registry=self.registry,
        )
        self.assertTrue(any("candidate_tree" in error for error in errors), errors)

    def test_missing_evidence_and_decision_receipt_are_denied(self) -> None:
        permit = self.build()
        stripped = copy.deepcopy(permit)
        stripped.pop("evidence_bundle_digest")
        errors = r1_pilot_errors(
            stripped,
            changed_paths=["tests/test_feature.py"],
            reviewer_seat="r1-reviewer",
            seat_registry=self.registry,
        )
        self.assertTrue(any("evidence" in error for error in errors), errors)
        stripped = copy.deepcopy(permit)
        stripped.pop("decision_receipt_digest")
        errors = r1_pilot_errors(
            stripped,
            changed_paths=["tests/test_feature.py"],
            reviewer_seat="r1-reviewer",
            seat_registry=self.registry,
        )
        self.assertTrue(any("DecisionReceipt" in error for error in errors), errors)
        with self.assertRaises(R1PilotError):
            self.build(decision_receipt_digest=None)
        with self.assertRaises(R1PilotError):
            self.build(candidate_tree_sha=None)

    def test_out_of_scope_paths_and_startup_hooks_are_denied(self) -> None:
        for paths in (
            ["src/change_harness/verifier.py"],
            ["README.md"],
            ["tests/conftest.py"],
            ["tests/sitecustomize.py"],
            ["docs/pytest.ini"],
            ["../tests/test_escape.py"],
        ):
            with self.subTest(paths=paths), self.assertRaises(R1PilotError):
                self.build(changed_paths=paths)

    def test_r2_and_c0_are_denied_in_this_phase(self) -> None:
        for risk in ("R2", "C0"):
            bundle = make_bundle()
            bundle["policy"]["risk_class"] = risk
            with self.subTest(risk=risk), self.assertRaises(R1PilotError):
                build_r1_pilot_permit(
                    bundle,
                    changed_paths=["tests/test_feature.py"],
                    reviewer_seat="r1-reviewer",
                    seat_registry=self.registry,
                    candidate_tree_sha=CANDIDATE,
                    decision_receipt_digest=RECEIPT,
                    now=NOW,
                )


if __name__ == "__main__":
    unittest.main()
