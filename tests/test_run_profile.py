"""Tests for the generic non-test profile executor."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "run_profile.py"


def load_module():
    spec = importlib.util.spec_from_file_location("run_profile_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


run_profile_module = load_module()


def profile(command: str, *, risk: str = "docs", junit: str | None = None) -> dict:
    tests = {"command": command, "timeout": 60}
    if junit is not None:
        tests["junit"] = junit
    return {
        "schema": "change-harness/verification-profile/v0.1",
        "project": "fixture",
        "phases": {
            "docs": {"command": command, "timeout": 60},
            "tests": tests,
        },
        "cadences": {"verify": ["docs", "tests"], "merge": ["docs", "tests"]},
        "risks": {"R0": ["docs"], "R1": ["tests"]},
        "capability": {},
        "autonomy_ceiling": "R0" if risk == "docs" else "R1",
    }


class RunProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.profile = self.root / "profile.json"
        self.phases = self.root / "phases.json"
        self.report = self.root / "report.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, risk: str) -> dict:
        return run_profile_module.run_profile(
            root=self.root,
            profile_path=self.profile,
            cadence="verify",
            risk=risk,
            base="a" * 40,
            head="b" * 40,
            tree="c" * 40,
            phase_results_out=self.phases,
            report_out=self.report,
        )

    def test_r0_runs_non_test_phases_and_writes_a_non_authorizing_report(self) -> None:
        self.profile.write_text(
            json.dumps(
                profile(f'"{sys.executable}" -c "print(\'ok\')"'),
                indent=2,
            ),
            encoding="utf-8",
        )
        report = self._run("R0")
        self.assertTrue(report["passed"])
        self.assertFalse(report["authorizes_merge"])
        self.assertTrue(self.report.is_file())
        phases = json.loads(self.phases.read_text(encoding="utf-8"))
        self.assertTrue(phases["phases"]["docs"]["passed"])

    def test_r0_ignores_tests_in_the_verify_cadence(self) -> None:
        payload = profile(f'"{sys.executable}" -c "print(\'ok\')"')
        payload["cadences"]["verify"] = ["docs", "tests"]
        self.profile.write_text(json.dumps(payload), encoding="utf-8")
        self._run("R0")
        phases = json.loads(self.phases.read_text(encoding="utf-8"))
        self.assertIn("docs", phases["phases"])
        self.assertNotIn("tests", phases["phases"])

    def test_r1_parses_junit_and_binds_test_counts(self) -> None:
        (self.root / ".junit.xml").write_text(
            '<testsuite tests="2" failures="0" errors="0" skipped="0"></testsuite>',
            encoding="utf-8",
        )
        self.profile.write_text(
            json.dumps(
                profile(
                    f'"{sys.executable}" -c "pass"',
                    risk="tests",
                    junit=".junit.xml",
                ),
                indent=2,
            ),
            encoding="utf-8",
        )
        report = self._run("R1")
        self.assertTrue(report["passed"])
        phases = json.loads(self.phases.read_text(encoding="utf-8"))
        self.assertTrue(phases["phases"]["tests"]["passed"])

    def test_tests_phase_without_junit_declaration_is_refused(self) -> None:
        self.profile.write_text(
            json.dumps(profile(f'"{sys.executable}" -c "print(1)"', risk="tests")),
            encoding="utf-8",
        )
        with self.assertRaises(run_profile_module.ProfileRunError):
            self._run("R1")


if __name__ == "__main__":
    unittest.main()
