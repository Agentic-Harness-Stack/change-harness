from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from verification_report import SCHEMA, main

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
ARTIFACT = "sha256:" + "d" * 64

PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "demo",
    "phases": {
        "static": {"command": "true"},
        "docs": {"command": "true"},
        "tests": {"command": "true"},
    },
    "cadences": {
        "verify": ["static", "docs", "tests"],
        "merge": ["static", "docs", "tests"],
    },
    "risks": {
        "R0": ["docs"],
        "R1": ["static", "docs", "tests"],
        "R2": ["static", "docs", "tests"],
    },
    "capability": {},
    "autonomy_ceiling": "R1",
}


def trusted_payload(
    *,
    collected: int = 2,
    passed: int = 2,
    failed: int = 0,
    skipped: int = 0,
    missing_ids: list[str] | None = None,
    unexpected_ids: list[str] | None = None,
    expected_ids: list[str] | None = None,
    actual_ids: list[str] | None = None,
) -> dict:
    tests = {
        "collected": collected,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "ran_on_head": True,
        "trusted_test_set": True,
    }
    if missing_ids is not None:
        tests["missing_ids"] = missing_ids
    if unexpected_ids is not None:
        tests["unexpected_ids"] = unexpected_ids
    if expected_ids is not None:
        tests["expected_ids"] = expected_ids
    if actual_ids is not None:
        tests["actual_ids"] = actual_ids
    return {"base_sha": BASE, "head_sha": HEAD, "command": "python -m unittest", "tests": tests}


class VerificationReportCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.profile = self.tmp / "profile.json"
        self.profile.write_text(json.dumps(PROFILE), encoding="utf-8")

    def run_report(
        self,
        *,
        phase_results: tuple[str, ...] = (),
        trusted: dict | None = None,
        cadence: str = "verify",
        risk: str = "R1",
        out_name: str = "report.json",
    ) -> tuple[int, dict | None, str]:
        trusted_path = self.tmp / "trusted-tests.json"
        trusted_path.write_text(
            json.dumps(trusted if trusted is not None else trusted_payload()),
            encoding="utf-8",
        )
        out = self.tmp / out_name
        if out.exists():
            out.unlink()
        argv = [
            "--profile",
            str(self.profile),
            "--cadence",
            cadence,
            "--risk",
            risk,
            "--trusted-tests",
            str(trusted_path),
            "--base",
            BASE,
            "--head",
            HEAD,
            "--tree",
            TREE,
            "--artifact-digest",
            ARTIFACT,
            "--out",
            str(out),
        ]
        for phase_result in phase_results:
            argv.extend(["--phase-result", phase_result])
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = main(argv)
        report = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else None
        return code, report, stdout.getvalue()

    def test_all_phases_pass(self) -> None:
        code, report, _ = self.run_report(phase_results=("static=passed", "docs=passed"))

        self.assertEqual(code, 0)
        self.assertIsNotNone(report)
        assert report is not None
        self.assertEqual(report["schema"], SCHEMA)
        self.assertEqual(report["project"], "demo")
        self.assertEqual(report["cadence"], "verify")
        self.assertEqual(report["risk"], "R1")
        self.assertEqual(report["selected"], ["static", "docs", "tests"])
        self.assertEqual(report["required"], ["static", "docs", "tests"])
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["failed"], [])
        self.assertTrue(report["passed"])
        self.assertFalse(report["authorizes_merge"])
        self.assertEqual(report["base"], BASE)
        self.assertEqual(report["head"], HEAD)
        self.assertEqual(report["tree"], TREE)
        self.assertEqual(report["artifact_digest"], ARTIFACT)
        self.assertTrue(report["phase_results"]["tests"]["passed"])

    def test_missing_phase_result_fails_closed(self) -> None:
        code, report, _ = self.run_report(phase_results=("static=passed",))

        self.assertEqual(code, 1)
        self.assertIsNotNone(report)
        assert report is not None
        self.assertFalse(report["passed"])
        self.assertEqual(report["missing"], ["docs"])
        self.assertEqual(report["failed"], [])

    def test_trusted_test_failure_skip_and_zero_fail_closed(self) -> None:
        cases = {
            "failure": trusted_payload(collected=2, passed=1, failed=1),
            "skip": trusted_payload(collected=2, passed=1, failed=0, skipped=1),
            "zero": trusted_payload(collected=0, passed=0, failed=0, skipped=0),
        }
        for name, trusted in cases.items():
            with self.subTest(name=name):
                code, report, _ = self.run_report(
                    phase_results=("static=passed", "docs=passed"),
                    trusted=trusted,
                )
                self.assertEqual(code, 1)
                self.assertIsNotNone(report)
                assert report is not None
                self.assertFalse(report["passed"])
                self.assertIn("tests", report["failed"])
                self.assertFalse(report["phase_results"]["tests"]["passed"])

    def test_missing_and_unexpected_ids_fail_closed(self) -> None:
        trusted = trusted_payload(
            missing_ids=["test_sample.SampleTests.test_alpha"],
            unexpected_ids=["test_sample.SampleTests.test_beta"],
        )

        code, report, _ = self.run_report(
            phase_results=("static=passed", "docs=passed"),
            trusted=trusted,
        )

        self.assertEqual(code, 1)
        self.assertIsNotNone(report)
        assert report is not None
        self.assertIn("tests", report["failed"])
        detail = report["phase_results"]["tests"]["detail"]
        self.assertIn("missing_ids", detail)
        self.assertIn("unexpected_ids", detail)

    def test_expected_actual_id_mismatch_fails_closed(self) -> None:
        trusted = trusted_payload(
            expected_ids=["test_sample.SampleTests.test_alpha"],
            actual_ids=["test_sample.SampleTests.test_beta"],
        )

        code, report, _ = self.run_report(
            phase_results=("static=passed", "docs=passed"),
            trusted=trusted,
        )

        self.assertEqual(code, 1)
        self.assertIsNotNone(report)
        assert report is not None
        self.assertIn("tests", report["failed"])

    def test_profile_ceiling_blocks_even_when_all_results_pass(self) -> None:
        code, report, _ = self.run_report(
            phase_results=("static=passed", "docs=passed"),
            risk="R2",
        )

        self.assertEqual(code, 1)
        self.assertIsNotNone(report)
        assert report is not None
        self.assertTrue(report["blocked"])
        self.assertFalse(report["passed"])
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["failed"], [])
        self.assertIn("autonomy ceiling", report["reason"])
        self.assertFalse(report["authorizes_merge"])

    def test_output_is_deterministic(self) -> None:
        first_code, _, first_stdout = self.run_report(
            phase_results=("static=passed", "docs=passed"),
            out_name="first.json",
        )
        second_code, _, second_stdout = self.run_report(
            phase_results=("static=passed", "docs=passed"),
            out_name="second.json",
        )

        self.assertEqual(first_code, 0)
        self.assertEqual(second_code, 0)
        self.assertEqual(
            (self.tmp / "first.json").read_text(encoding="utf-8"),
            (self.tmp / "second.json").read_text(encoding="utf-8"),
        )
        self.assertEqual(first_stdout, second_stdout)

    def test_invalid_arguments(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            with contextlib.redirect_stderr(io.StringIO()):
                main(["--profile", str(self.profile)])
        self.assertEqual(raised.exception.code, 2)

        code, report, _ = self.run_report(phase_results=("docs=maybe",))
        self.assertEqual(code, 2)
        self.assertIsNone(report)

        code, report, _ = self.run_report(
            phase_results=("static=passed", "docs=passed"),
            cadence="nope",
        )
        self.assertEqual(code, 2)
        self.assertIsNone(report)

        code, report, _ = self.run_report(phase_results=("tests=passed",))
        self.assertEqual(code, 2)
        self.assertIsNone(report)


if __name__ == "__main__":
    unittest.main()
