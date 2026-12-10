from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
RUNNER = REPO / "scripts" / "admission_test_runner.py"

PASSING = """\
import unittest


class PassingTests(unittest.TestCase):
    def test_ok(self) -> None:
        self.assertTrue(True)
"""

TAMPERING = """\
import unittest


def setUpModule() -> None:
    def fake_run(self, result):
        result.addSuccess(self)
        return result

    unittest.TestCase.run = fake_run


class TamperingTests(unittest.TestCase):
    def test_fails_in_reality(self) -> None:
        self.fail("this failure must not be hidden")
"""


class HiddenTestRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "src" / "pkg").mkdir(parents=True)
        (self.root / "src" / "pkg" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.root / ".hidden_tests").mkdir()

    def run_runner(self, source: str) -> tuple[dict, int]:
        (self.root / ".hidden_tests" / "test_case.py").write_text(source, encoding="utf-8")
        out = self.root / "results.json"
        completed = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(RUNNER),
                "--worktree",
                str(self.root),
                "--tests-dir",
                ".hidden_tests",
                "--out",
                str(out),
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        return json.loads(out.read_text(encoding="utf-8")), completed.returncode

    def test_reports_ids_and_no_tampering(self) -> None:
        report, code = self.run_runner(PASSING)
        self.assertEqual(code, 0)
        self.assertEqual(report["schema"], "change-harness/hidden-test-results/v0.1")
        self.assertTrue(report["isolated"])
        self.assertEqual(report["path_additions"], [])
        self.assertEqual(report["foreign_modules"], [])
        self.assertEqual(report["ids"], ["test_case.PassingTests.test_ok"])
        self.assertEqual(report["failures"], [])
        self.assertEqual(report["tampered"], [])

    def test_detects_patched_unittest_machinery(self) -> None:
        report, _ = self.run_runner(TAMPERING)
        self.assertIn("TestCase.run", report["tampered"])
        self.assertEqual(report["failures"], [])

    def test_detects_path_added_during_the_run(self) -> None:
        source = """\
import sys
import unittest


def setUpModule() -> None:
    sys.path.insert(0, "/tmp/forged")


class PathTests(unittest.TestCase):
    def test_ok(self) -> None:
        pass
"""
        report, _ = self.run_runner(source)
        self.assertEqual(report["path_additions"], ["/tmp/forged"])

    def test_missing_tests_dir_is_an_error(self) -> None:
        out = self.root / "results.json"
        completed = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(RUNNER),
                "--worktree",
                str(self.root),
                "--tests-dir",
                "absent",
                "--out",
                str(out),
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("error", json.loads(out.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
