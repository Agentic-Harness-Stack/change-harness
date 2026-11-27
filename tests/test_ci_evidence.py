from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CI_EVIDENCE = REPO_ROOT / "scripts" / "ci_evidence.py"
SRC = REPO_ROOT / "src"

MINIMAL_POLICY = {
    "schema": "change-harness/policy/v0.1",
    "default_risk": "C0",
    "c0": [],
    "r3": [],
    "r2": [],
    "r1": [],
    "r0": ["docs/**"],
}


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


class CiEvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "test")
        # An in-repo package the tests import, mirroring `import zeren`.
        (self.repo / "samplepkg").mkdir()
        (self.repo / "samplepkg" / "__init__.py").write_text(
            "VALUE = 7\n", encoding="utf-8"
        )
        (self.repo / "tests").mkdir()
        (self.repo / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.repo / "tests" / "test_sample.py").write_text(
            "import unittest\n"
            "import samplepkg\n"
            "class SampleTests(unittest.TestCase):\n"
            "    def test_value(self):\n"
            "        self.assertEqual(samplepkg.VALUE, 7)\n",
            encoding="utf-8",
        )
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "note.md").write_text("base\n", encoding="utf-8")
        self.policy = self.repo / "policy.json"
        self.policy.write_text(json.dumps(MINIMAL_POLICY), encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        # Head change: docs only, so the diff is non-empty.
        (self.repo / "docs" / "note.md").write_text("base\nhead\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "head")
        self.head = git(self.repo, "rev-parse", "HEAD")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, test_command: str) -> tuple[int, dict]:
        out_file = self.repo / "evidence.json"
        env = dict(os.environ)
        # The harness src must be importable, but the repository cwd is
        # deliberately absent, reproducing the CI preflight environment.
        env["PYTHONPATH"] = str(SRC)
        result = subprocess.run(
            [
                sys.executable,
                str(CI_EVIDENCE),
                "--repo",
                str(self.repo),
                "--slug",
                "Agentic-Harness-Stack/example",
                "--pr",
                "1",
                "--base",
                self.base,
                "--head",
                self.head,
                "--policy",
                str(self.policy),
                "--out",
                str(out_file),
                "--test-cwd",
                str(self.repo),
                "--test-command",
                test_command,
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        evidence = json.loads(out_file.read_text(encoding="utf-8"))
        return result.returncode, evidence

    def test_p_mode_repo_root_added_to_pythonpath(self) -> None:
        # Under -P the cwd is not implicitly trusted; ci_evidence must inject
        # it explicitly so the in-repo package imports and the verdict is PASS.
        returncode, evidence = self._run(
            f"{sys.executable} -P -m unittest discover -s tests"
        )
        self.assertEqual(returncode, 0, msg=evidence)
        self.assertEqual(evidence["verdict"], "PASS")
        self.assertEqual(evidence["tests"]["failed"], 0)
        self.assertGreaterEqual(evidence["tests"]["collected"], 1)

    def test_failing_tests_produce_fail_verdict(self) -> None:
        (self.repo / "tests" / "test_broken.py").write_text(
            "import unittest\n"
            "class BrokenTests(unittest.TestCase):\n"
            "    def test_break(self):\n"
            "        self.fail('intentional')\n",
            encoding="utf-8",
        )
        returncode, evidence = self._run(
            f"{sys.executable} -P -m unittest discover -s tests"
        )
        self.assertNotEqual(returncode, 0)
        self.assertEqual(evidence["verdict"], "FAIL")
        self.assertEqual(evidence["tests"]["failed"], 1)

    def test_external_tests_are_filtered_from_core_set(self) -> None:
        # A module that cannot run in the gate is declared external; the
        # preflight must run only the core ids and still reach zero skips.
        (self.repo / "tests" / "test_external.py").write_text(
            "import unittest\n"
            "class ExternalTests(unittest.TestCase):\n"
            "    def test_external(self):\n"
            "        self.assertEqual(1, 1)\n",
            encoding="utf-8",
        )
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "add external")
        head = git(self.repo, "rev-parse", "HEAD")
        out_file = self.repo / "evidence.json"
        env = dict(os.environ)
        env["PYTHONPATH"] = str(SRC)
        result = subprocess.run(
            [
                sys.executable,
                str(CI_EVIDENCE),
                "--repo",
                str(self.repo),
                "--slug",
                "Agentic-Harness-Stack/example",
                "--pr",
                "1",
                "--base",
                self.base,
                "--head",
                head,
                "--policy",
                str(self.policy),
                "--out",
                str(out_file),
                "--test-cwd",
                str(self.repo),
                "--test-command",
                f"{sys.executable} -P -m unittest discover -s tests",
                "--external-tests",
                "test_external",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        evidence = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual(evidence["verdict"], "PASS")
        self.assertEqual(evidence["tests"]["skipped"], 0)
        # Only the core SampleTests.test_value remains; the external module is gone.
        self.assertEqual(evidence["tests"]["collected"], 1)
        self.assertEqual(evidence["tests"]["passed"], 1)

    def test_unknown_external_entry_fails_closed(self) -> None:
        out_file = self.repo / "evidence.json"
        env = dict(os.environ)
        env["PYTHONPATH"] = str(SRC)
        result = subprocess.run(
            [
                sys.executable,
                str(CI_EVIDENCE),
                "--repo",
                str(self.repo),
                "--slug",
                "Agentic-Harness-Stack/example",
                "--pr",
                "1",
                "--base",
                self.base,
                "--head",
                self.head,
                "--policy",
                str(self.policy),
                "--out",
                str(out_file),
                "--test-cwd",
                str(self.repo),
                "--test-command",
                f"{sys.executable} -P -m unittest discover -s tests",
                "--external-tests",
                "test_does_not_exist",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unknown", result.stderr)


if __name__ == "__main__":
    unittest.main()
