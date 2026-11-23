from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.verification import PhaseResult, evaluate, load_profile, plan

PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "demo",
    "phases": {
        "static": {"command": "make lint"},
        "build": {"command": "make build"},
        "unit": {"command": "make test"},
        "runtime": {"command": "make smoke", "junit": "junit.xml"},
        "e2e": {"command": "make e2e", "timeout": 900},
    },
    "cadences": {
        "verify": ["static", "build", "unit", "runtime"],
        "merge": ["static", "build", "unit", "runtime", "e2e"],
        "daily": ["merge"],
        "weekly": ["daily"],
    },
    "risks": {
        "R0": ["static"],
        "R1": ["static", "build", "unit"],
        "R2": ["static", "build", "unit", "runtime", "e2e"],
        "R3": ["static", "build", "unit", "runtime", "e2e"],
        "C0": ["static"],
    },
    "capability": {"build": True, "unit": True, "runtime": True},
    "autonomy_ceiling": "R2",
}


def load() -> object:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "profile.json"
        path.write_text(json.dumps(PROFILE), encoding="utf-8")
        return load_profile(path)


class VerificationProfileTests(unittest.TestCase):
    def test_load_and_plan(self) -> None:
        profile = load()
        planned = plan(profile, "verify", "R1")
        self.assertTrue(planned.ok)
        self.assertEqual(planned.selected, ("static", "build", "unit", "runtime"))
        self.assertEqual(planned.required, ("static", "build", "unit"))

    def test_missing_required_phase_is_blocked(self) -> None:
        profile = load()
        planned = plan(profile, "verify", "R2")
        self.assertFalse(planned.ok)
        self.assertEqual(planned.missing, ("e2e",))

    def test_evaluate_pass_and_fail(self) -> None:
        profile = load()
        planned = plan(profile, "verify", "R1")
        results = {
            "static": PhaseResult("static", True),
            "build": PhaseResult("build", True),
            "unit": PhaseResult("unit", True),
            "runtime": PhaseResult("runtime", True),
        }
        passed = evaluate(profile, planned, results)
        self.assertTrue(passed["passed"])
        self.assertFalse(passed["authorizes_merge"])
        results["unit"] = PhaseResult("unit", False, "unit failure")
        failed = evaluate(profile, planned, results)
        self.assertFalse(failed["passed"])
        self.assertEqual(failed["failed"], ["unit"])

    def test_missing_result_is_blocked(self) -> None:
        profile = load()
        planned = plan(profile, "verify", "R1")
        result = evaluate(profile, planned, {"static": PhaseResult("static", True)})
        self.assertFalse(result["passed"])
        self.assertIn("build", result["missing"])

    def test_unknown_phase_is_rejected(self) -> None:
        profile = load()
        with self.assertRaises(ValueError):
            plan(profile, "nope", "R1")
        with self.assertRaises(ValueError):
            plan(profile, "verify", "R9")


if __name__ == "__main__":
    unittest.main()
