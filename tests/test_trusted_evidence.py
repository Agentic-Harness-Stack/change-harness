from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from change_harness.policy import load_policy
from trusted_evidence import (
    ADMISSION_SCHEMA,
    DEFAULT_ADMISSION_PROFILE,
    admission_shadow,
    parse_tests,
)

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
NOW = datetime(2026, 11, 23, 12, 0, 0, tzinfo=UTC)
REPO = "Agentic-Harness-Stack/change-harness"
CHANGE = "42"


class TrustedEvidenceTests(unittest.TestCase):
    def test_parse_success(self) -> None:
        self.assertEqual(
            parse_tests("Ran 12 tests in 0.1s\n\nOK\n", 0),
            {"collected": 12, "passed": 12, "failed": 0, "skipped": 0},
        )

    def test_parse_all_skipped_is_failure(self) -> None:
        parsed = parse_tests("Ran 3 tests in 0.1s\n\nOK (skipped=3)\n", 0)
        self.assertEqual(parsed["collected"], 3)
        self.assertEqual(parsed["skipped"], 3)
        self.assertEqual(parsed["failed"], 1)

    def test_parse_failure(self) -> None:
        self.assertEqual(
            parse_tests("Ran 12 tests in 0.1s\n\nFAILED (failures=1)\n", 1),
            {"collected": 12, "passed": 0, "failed": 1, "skipped": 0},
        )


class AdmissionShadowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(REPO_ROOT / "policies" / "change-harness.policy.json")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def run_shadow(
        self,
        *,
        risk: str = "R0",
        paths: list[str] | None = None,
        profile_path: Path | str = DEFAULT_ADMISSION_PROFILE,
    ) -> dict:
        return admission_shadow(
            profile_path=profile_path,
            risk=risk,
            repo=REPO,
            change_id=CHANGE,
            base=BASE,
            head=HEAD,
            tree=TREE,
            paths=paths if paths is not None else ["docs/guide.md"],
            policy=self.policy,
            now=NOW,
        )

    def write_profile(self, **overrides: object) -> Path:
        data = json.loads(DEFAULT_ADMISSION_PROFILE.read_text(encoding="utf-8"))
        data.update(overrides)
        path = self.tmp / "profile.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_r0_docs_shadow_passes_without_authority(self) -> None:
        shadow = self.run_shadow()

        self.assertEqual(shadow["schema"], ADMISSION_SCHEMA)
        self.assertTrue(shadow["ok"])
        self.assertEqual(shadow["risk"], "R0")
        self.assertIn("docs", shadow["selected"])
        self.assertEqual(shadow["required"], ["docs"])
        self.assertEqual(shadow["missing"], [])
        self.assertEqual(shadow["reasons"], [])
        self.assertFalse(shadow["authorizes_merge"])
        self.assertEqual(shadow["authority_set_hash"], "")
        self.assertFalse(shadow["verification_passed"])

    def test_verify_cadence_missing_required_phase_fails_closed(self) -> None:
        profile_path = self.write_profile(cadences={"verify": ["static"], "merge": ["static"]})

        shadow = self.run_shadow(profile_path=profile_path)

        self.assertFalse(shadow["ok"])
        self.assertEqual(shadow["risk"], "R0")
        self.assertEqual(shadow["required"], ["docs"])
        self.assertEqual(shadow["missing"], ["docs"])
        self.assertTrue(
            any("missing required phase: docs" in reason for reason in shadow["reasons"])
        )
        self.assertFalse(shadow["authorizes_merge"])

    def test_non_r0_shadow_is_not_ok(self) -> None:
        shadow = self.run_shadow(risk="R1", paths=["tests/test_trusted_evidence.py"])

        self.assertFalse(shadow["ok"])
        self.assertEqual(shadow["risk"], "R1")
        self.assertTrue(
            any("does not define risk R1" in reason for reason in shadow["reasons"])
        )
        self.assertFalse(shadow["authorizes_merge"])

    def test_missing_profile_fails_closed(self) -> None:
        shadow = self.run_shadow(profile_path=self.tmp / "missing-profile.json")

        self.assertFalse(shadow["ok"])
        self.assertEqual(shadow["risk"], "R0")
        self.assertTrue(
            any("could not be computed" in reason for reason in shadow["reasons"])
        )
        self.assertFalse(shadow["authorizes_merge"])
        self.assertEqual(shadow["authority_set_hash"], "")
        self.assertFalse(shadow["verification_passed"])


if __name__ == "__main__":
    unittest.main()
