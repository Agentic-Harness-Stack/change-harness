"""Product R3 capability is not the same as a consumer's R3 policy.

The 2026-12-10 owner decision keeps R3 as a product capability while allowing a
consumer such as PPTForge to truthfully have no effective R3 path and deploy at
R2. The release freeze remains until PPTForge has a real R3 change live. These
tests pin the distinction in the documents and examples that drifted into an
R3-first rollout claim.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import re
import unittest
from pathlib import Path

from change_harness import consumer_config, verification
from change_harness.policy import classify, load_policy

REPO = repo_root()
ADR_0041 = REPO / "docs" / "adr" / "0041-final-state-managed-control-plane.md"
ADR_0042 = REPO / "docs" / "adr" / "0042-final-state-authority-and-rollout.md"
PILOT = REPO / "docs" / "operations" / "pilots" / "pptforge-pilot.md"
FINAL_SANDBOX = REPO / "docs" / "operations" / "pilots" / "final-sandbox.md"
FINAL_E2E = REPO / "docs" / "operations" / "final-e2e.md"
RELEASE_CHANNELS = REPO / "docs" / "operations" / "release-channels.md"
PROGRAM_STATUS = REPO / "docs" / "program-status.md"
COVERAGE_MATRIX = REPO / "docs" / "design" / "coverage-matrix.md"
SERVICE_SPEC = REPO / "docs" / "design" / "control-plane" / "final-control-plane-service.md"
EXAMPLES = REPO / "examples" / "pptforge"
R2_CONFIG = EXAMPLES / "change-harness.r2.yaml"
R2_PROFILE = EXAMPLES / "profiles" / "r2.json"
R3_CONFIG = EXAMPLES / "change-harness.yaml"
R3_PROFILE = EXAMPLES / "profiles" / "r3.json"
PHASE_B = EXAMPLES / "phase-b"
PHASE_B_POLICY = PHASE_B / "consumer.policy.json"

UNIVERSAL_R3_PATHS = (
    "README.md",
    "docs/design/example.md",
    "docs/reviews/example.md",
    "docs/status.md",
    "docs/plan.json",
    "docs/roadmap.md",
)


def _reflowed(path: Path) -> str:
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8")).lower()


class ProductR3VersusConsumerPolicyTests(unittest.TestCase):
    def test_adr_0041_keeps_product_r3_and_allows_a_consumer_r2_policy(self) -> None:
        text = _reflowed(ADR_0041)
        self.assertIn("product supports", text)
        self.assertIn("r2 ceiling", text)
        self.assertIn("release-freeze condition", text)

    def test_adr_0042_records_the_owner_clarification_and_release_condition(self) -> None:
        text = _reflowed(ADR_0042)
        self.assertIn("product capability from consumer policy", text)
        self.assertIn("r2 ceiling", text)
        self.assertIn("real r3 change live", text)

    def test_pilot_document_separates_the_r3_track_from_the_r2_phase_b_track(self) -> None:
        text = _reflowed(PILOT)
        for phrase in (
            "r3 final-state track",
            "phase b r2 track",
            "no effective r3 path",
            "does not claim r3",
            "release freeze",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)
        # The R3 activation checklist still has to exist for a real R3 change.
        self.assertIn("first live r3", text)

    def test_sandbox_and_e2e_docs_do_not_treat_r2_as_r3_evidence(self) -> None:
        for path in (FINAL_SANDBOX, FINAL_E2E):
            text = _reflowed(path)
            with self.subTest(document=path.name):
                self.assertIn("r3 track", text)
                self.assertIn("r2", text)
                self.assertIn("r3 claim", text)

    def test_release_freeze_and_dev0_exception_are_preserved(self) -> None:
        text = _reflowed(RELEASE_CHANNELS)
        self.assertIn("real r3 change live", text)
        self.assertIn("an r2 phase b deployment is allowed as consumer policy", text)
        self.assertIn("does not lift this freeze", text)
        self.assertIn("v0.1.0.dev0", text)

    def test_status_and_coverage_keep_the_product_consumer_split(self) -> None:
        for path in (PROGRAM_STATUS, COVERAGE_MATRIX, SERVICE_SPEC):
            text = _reflowed(path)
            with self.subTest(document=path.name):
                self.assertIn("r3", text)
                self.assertIn("r2", text)

    def test_phase_b_policy_has_no_effective_r3_path(self) -> None:
        overlay = json.loads(PHASE_B_POLICY.read_text(encoding="utf-8"))
        self.assertEqual(overlay["risk_ceiling"], "R2")
        self.assertNotIn("r3", overlay)
        merged = load_policy(PHASE_B_POLICY)
        self.assertEqual(merged["risk_ceiling"], "R2")
        for path in UNIVERSAL_R3_PATHS:
            with self.subTest(path=path):
                self.assertNotEqual(classify([path], merged)["risk"], "R3")

    def test_r2_templates_are_a_truthful_consumer_policy(self) -> None:
        config = consumer_config.load_config(R2_CONFIG, require_repository=False)
        self.assertEqual(config.mode, "enforce")
        self.assertEqual(config.autonomy, "R2")
        self.assertEqual(config.profile, "profiles/r2.json")
        self.assertNotIn("render-preview", config.required_checks)
        for check in (
            "quality (3.11)",
            "quality (3.12)",
            "quality (3.13)",
            "change-harness/verdict",
            "change-harness/root-approval",
        ):
            self.assertIn(check, config.required_checks)
        profile = verification.load_profile(R2_PROFILE)
        self.assertEqual(profile.autonomy_ceiling, "R2")
        self.assertNotIn("R3", profile.risks)
        self.assertTrue(verification.plan(profile, "merge", "R2").ok)

    def test_r3_examples_remain_the_product_r3_templates(self) -> None:
        config = consumer_config.load_config(R3_CONFIG, require_repository=False)
        self.assertEqual(config.autonomy, "R3")
        self.assertEqual(config.profile, "profiles/r3.json")
        profile = verification.load_profile(R3_PROFILE)
        self.assertEqual(profile.autonomy_ceiling, "R3")
        self.assertIn("tests", profile.risks["R3"])
        self.assertTrue(verification.plan(profile, "merge", "R3").ok)


if __name__ == "__main__":
    unittest.main()
