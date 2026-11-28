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

sys.path.insert(0, str(SRC))

from change_harness.verify import verify_documents  # noqa: E402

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

    def test_relative_pythonpath_entry_is_resolved_against_the_repository(self) -> None:
        # The workflow exports a relative entry (``PYTHONPATH=src``) from the
        # checkout root, while ``--test-cwd`` points at a *different* base-tree
        # checkout. A relative entry copied verbatim names nothing in that
        # second tree, so the source package stops importing and every import
        # error is reported as a failing pull request (#414/#418 evidence:
        # collected 2481 / passed 0 / failed 1 on a tree that runs green).
        # The entry must be resolved against --repo before it is inherited.
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        try:
            import ci_evidence
        finally:
            sys.path.pop(0)

        self.assertEqual(
            ci_evidence._absolutise_path_entry("src", self.repo),
            str((self.repo / "src").resolve()),
        )
        # An absolute entry keeps its meaning regardless of the child cwd.
        self.assertEqual(
            ci_evidence._absolutise_path_entry(str(SRC), self.repo),
            str(SRC),
        )
        # Empty stays empty so the caller can drop it instead of turning it
        # into "the working directory", which would silently re-trust whatever
        # directory the subprocess happens to run in.
        self.assertEqual(ci_evidence._absolutise_path_entry("", self.repo), "")

    def test_relative_pythonpath_entry_reaches_the_test_child_env(self) -> None:
        # Behavioural half, and it must fail without the fix. The child's cwd is
        # not on sys.path under -P, so the only way to reach the package is the
        # inherited relative entry. That entry points at a sibling of the child,
        # not at "" and not at the repo, so resolving it against the wrong base
        # (or dropping it) makes the import fail. Passing {"."} would prove
        # nothing: the child's cwd is the test-cwd and would be found anyway.
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        # The test-cwd is a *child* of the repository, the shape a consumer repo
        # uses when it runs the suite from a nested directory. The package the
        # child imports lives in a sibling of that cwd and nowhere else, so the
        # only way in is the inherited relative entry, resolved against --repo.
        child = self.repo / "consumer"
        (child / "tests").mkdir(parents=True)
        (child / "tests" / "test_sample.py").write_text(
            "import unittest\n"
            "import siblingpkg\n"
            "class SampleTests(unittest.TestCase):\n"
            "    def test_value(self):\n"
            "        self.assertEqual(siblingpkg.VALUE, 7)\n",
            encoding="utf-8",
        )
        sibling = self.repo / "vendor"
        (sibling / "siblingpkg").mkdir(parents=True)
        (sibling / "siblingpkg" / "__init__.py").write_text("VALUE = 7\n", encoding="utf-8")

        out_file = self.repo / "evidence.json"
        env = dict(os.environ)
        # The relative entry is the one under test; the harness src is appended
        # absolutely so `ci_evidence` itself can start in the child process.
        env["PYTHONPATH"] = os.pathsep.join(["vendor", str(SRC)])
        subprocess.run(
            [
                sys.executable,
                str(CI_EVIDENCE),
                "--repo",
                str(self.repo),
                "--slug",
                "owner/repo",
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
                str(child),
                "--test-command",
                f"{sys.executable} -P -m unittest discover -s tests",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertTrue(out_file.exists(), "ci_evidence did not write a bundle")
        evidence = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(evidence["tests"]["failed"], 0, msg=evidence)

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

    def test_c0_change_never_reports_pass(self) -> None:
        # A C0 change is a constitutional change: `verify_documents` refuses
        # every C0 permit ("C0 change requires root approval"). The preflight
        # must say so itself instead of uploading `verdict: PASS` for a change
        # the verdict job will refuse on policy grounds.
        (self.repo / "CI").mkdir()
        (self.repo / "CI" / "ci.yml").write_text("name: ci\n", encoding="utf-8")
        policy = dict(MINIMAL_POLICY)
        policy["c0"] = ["CI/**"]
        self.policy.write_text(json.dumps(policy), encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "c0 path")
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
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        evidence = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(evidence["policy"]["risk_class"], "C0")
        self.assertEqual(evidence["tests"]["failed"], 0)
        self.assertNotEqual(result.returncode, 0, msg=evidence)
        self.assertEqual(evidence["verdict"], "FAIL")
        self.assertEqual(evidence["gate_verdict"]["verdict"], "FAIL")
        self.assertIn(
            "C0 change requires root approval",
            evidence["gate_verdict"]["reasons"],
        )
        self.assertEqual(
            evidence["policy_block"],
            {"risk_class": "C0", "reason": "C0 change requires root approval"},
        )
        # The bundle must quote the same sentence the gate refuses with;
        # a reworded constant here would silently stop matching the gate.
        bundle = {
            "schema": "change-harness/evidence-bundle/v0.1",
            "policy": {"risk_class": "C0", "bundle_digest": "sha256:" + "0" * 64},
        }
        permit = {
            "schema": "change-harness/merge-permit/v0.1",
            "risk_class": "C0",
            "policy_digest": bundle["policy"]["bundle_digest"],
        }
        self.assertIn(
            evidence["policy_block"]["reason"],
            verify_documents(bundle, permit),
        )

    def test_c0_with_failing_tests_keeps_both_reasons(self) -> None:
        # A C0 change that also has a red suite must name both facts rather
        # than letting the policy block mask the failing test.
        (self.repo / "CI").mkdir()
        (self.repo / "CI" / "ci.yml").write_text("name: ci\n", encoding="utf-8")
        (self.repo / "tests" / "test_broken.py").write_text(
            "import unittest\n"
            "class BrokenTests(unittest.TestCase):\n"
            "    def test_break(self):\n"
            "        self.fail('intentional')\n",
            encoding="utf-8",
        )
        policy = dict(MINIMAL_POLICY)
        policy["c0"] = ["CI/**"]
        self.policy.write_text(json.dumps(policy), encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "c0 path with failing test")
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
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        evidence = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(evidence["verdict"], "FAIL")
        reasons = " ".join(evidence["gate_verdict"]["reasons"])
        self.assertIn("failed", reasons, "the failing test must stay visible")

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
