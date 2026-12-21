from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
CI_EVIDENCE = REPO_ROOT / "scripts" / "ci_evidence.py"
SRC = REPO_ROOT / "src"

sys.path.insert(0, str(SRC))

from change_harness.verification.verify import verify_documents  # noqa: E402

MINIMAL_POLICY = {
    "schema": "change-harness/policy/v0.1",
    "default_risk": "C0",
    "c0": [],
    "r3": [],
    "r2": [],
    # Test code is an explicit R1 tier (mirrors the real policies), so a
    # tests-only change is admissible without root approval. Leaving this empty
    # made new test files fall back to the fail-closed default C0, which only
    # stayed hidden because the old classifier silently dropped unmatched paths.
    "r1": ["tests/**"],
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


class DepsDirTests(unittest.TestCase):
    """The evidence run and the verdict run must measure the same suite.

    Measured 2026-11-29 (PR #436, evidence run 46272567510): the suite reported
    ``skipped: 3`` on GitHub although every other check was green, because the
    evidence workflow installed the declared extras into an interpreter the
    suite does not inherit. Its child environment is rebuilt from an allowlist
    and ``--deps-dir`` is the only channel it honours, so a PR whose tests need
    an optional dependency could not be green for its own reasons (#414/#419
    measured the same shape: the fix they carried was exactly the skip).
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "test")
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "note.md").write_text("base\n", encoding="utf-8")
        self.policy = self.repo / "policy.json"
        self.policy.write_text(json.dumps(MINIMAL_POLICY), encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        (self.repo / "docs" / "note.md").write_text("base\nhead\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "head")
        self.head = git(self.repo, "rev-parse", "HEAD")
        self.deps = Path(self._tmp.name + "-deps")
        import shutil as _shutil

        self.addCleanup(lambda: _shutil.rmtree(self.deps, ignore_errors=True))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _prefix(self) -> Path:
        """A directory shaped like `pip install --target`."""

        (self.deps / "bin").mkdir(parents=True, exist_ok=True)
        (self.deps / "onlyindeps.py").write_text("VALUE = 41\n", encoding="utf-8")
        # `shutil.which` on Windows honours PATHEXT, so the probe needs an
        # executable extension there; the directory is what is under test.
        suffix = ".bat" if os.name == "nt" else ""
        probe = self.deps / "bin" / ("probe-tool" + suffix)
        probe.write_text("", encoding="utf-8")
        if os.name != "nt":
            # A real pip-generated console script carries an executable bit;
            # shutil.which requires X_OK on POSIX, so a 0644 probe would miss
            # for reasons unrelated to the PATH wiring under test.
            probe.chmod(probe.stat().st_mode | 0o755)
        return self.deps

    def _suite(self, body: str) -> None:
        (self.repo / "tests").mkdir(exist_ok=True)
        (self.repo / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.repo / "tests" / "test_sample.py").write_text(body, encoding="utf-8")

    def _run(self, deps_dir: Path | None) -> tuple[int, dict]:
        out_file = self.repo / "evidence.json"
        env = dict(os.environ)
        env["PYTHONPATH"] = str(SRC)
        argv = [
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
        ]
        if deps_dir is not None:
            argv += ["--deps-dir", str(deps_dir)]
        result = subprocess.run(argv, env=env, capture_output=True, text=True)
        if not out_file.is_file():
            # A refused run writes nothing; the caller asserts on stderr.
            raise subprocess.CalledProcessError(result.returncode, argv, result.stdout, result.stderr)
        evidence = json.loads(out_file.read_text(encoding="utf-8"))
        return result.returncode, evidence

    def test_package_only_in_deps_dir_is_importable(self) -> None:
        self._suite(
            "import unittest\n"
            "import onlyindeps\n"
            "class SampleTests(unittest.TestCase):\n"
            "    def test_value(self):\n"
            "        self.assertEqual(onlyindeps.VALUE, 41)\n"
        )
        returncode, evidence = self._run(self._prefix())
        self.assertEqual(returncode, 0, msg=evidence)
        self.assertEqual(evidence["verdict"], "PASS", msg=evidence["gate_verdict"])
        self.assertEqual(evidence["tests"]["failed"], 0)
        self.assertEqual(evidence["tests"]["skipped"], 0)

    def test_without_deps_dir_the_same_suite_is_not_green(self) -> None:
        # The revert experiment: the identical suite must fail when the prefix
        # is not handed over. Otherwise the test above proves nothing.
        self._suite(
            "import unittest\n"
            "import onlyindeps\n"
            "class SampleTests(unittest.TestCase):\n"
            "    def test_value(self):\n"
            "        self.assertEqual(onlyindeps.VALUE, 41)\n"
        )
        returncode, evidence = self._run(None)
        self.assertNotEqual(evidence["verdict"], "PASS")
        self.assertNotEqual(returncode, 0)

    def test_console_scripts_of_the_deps_dir_are_on_path(self) -> None:
        # `pip install --target` puts console scripts in `<dir>/bin`, which the
        # runner PATH does not contain. The suite shells out to `ruff` by name;
        # without this the probe misses and a skip fails the zero-skip rule.
        probe = "probe-tool" + (".bat" if os.name == "nt" else "")
        self._prefix()
        self._suite(
            "import os, shutil, unittest\n"
            "class SampleTests(unittest.TestCase):\n"
            "    def test_value(self):\n"
            f"        self.assertIsNotNone(shutil.which({probe!r}))\n"
        )
        returncode, evidence = self._run(self.deps)
        self.assertEqual(returncode, 0, msg=evidence)
        self.assertEqual(evidence["tests"]["failed"], 0)

    def test_missing_deps_dir_fails_closed(self) -> None:
        # A prefix that does not exist is an installer bug to surface, never a
        # silent fall back to whatever the runner image happens to ship (#295).
        self._suite(
            "import unittest\n"
            "class OkTests(unittest.TestCase):\n"
            "    def test_ok(self):\n"
            "        pass\n"
        )
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            self._run(Path(self._tmp.name + "-absent"))
        self.assertIn("deps dir does not exist", caught.exception.stderr)

    def test_library_only_deps_dir_is_accepted_like_the_verdict_path(self) -> None:
        # The verdict path (trusted_tests._validate_deps_dir) accepts any
        # existing prefix. A consumer whose dependencies are libraries only has
        # no console script to put on PATH; refusing that prefix here made the
        # two measurements of one tree differ by the installer's output shape.
        (self.deps).mkdir(parents=True, exist_ok=True)
        (self.deps / "onlyindeps.py").write_text("VALUE = 41\n", encoding="utf-8")
        self._suite(
            "import unittest\n"
            "import onlyindeps\n"
            "class OkTests(unittest.TestCase):\n"
            "    def test_ok(self):\n"
            "        self.assertEqual(onlyindeps.VALUE, 41)\n"
        )
        returncode, evidence = self._run(self.deps)
        self.assertEqual(returncode, 0, msg=evidence)
        self.assertEqual(evidence["verdict"], "PASS")


class TestOutputDiagnosticsTests(unittest.TestCase):
    """A FAIL must leave the test output where a person can read it.

    LegacyPilot #271/#292: the raw evidence recorded ``Ran 1131 tests`` with no
    result line and exit 1, and the captured output was dropped, so neither
    the artifact nor the job log could tell a crash from a lost summary line.
    The tail goes to stderr (the job log) and the full output to --test-log;
    the bundle is untouched.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "test")
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "note.md").write_text("base\n", encoding="utf-8")
        (self.repo / "tests").mkdir()
        (self.repo / "tests" / "__init__.py").write_text("", encoding="utf-8")
        self.policy = self.repo / "policy.json"
        self.policy.write_text(json.dumps(MINIMAL_POLICY), encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        (self.repo / "docs" / "note.md").write_text("base\nhead\n", encoding="utf-8")
        (self.repo / "tests" / "test_sample.py").write_text(self._suite, encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "head")
        self.head = git(self.repo, "rev-parse", "HEAD")

    _suite = (
        "import unittest\n"
        "import sys\n"
        "class SampleTests(unittest.TestCase):\n"
        "    def test_break(self):\n"
        "        print('MARKER-FROM-TEST-OUTPUT')\n"
        "        sys.stderr.flush()\n"
        "        sys.exit(3)\n"
    )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self) -> tuple[int, str, str, Path]:
        out_file = self.repo / "evidence.json"
        log_file = self.repo / "evidence-test.log"
        env = dict(os.environ)
        env["PYTHONPATH"] = str(SRC)
        result = subprocess.run(
            [
                sys.executable,
                str(CI_EVIDENCE),
                "--repo", str(self.repo),
                "--slug", "Agentic-Harness-Stack/example",
                "--pr", "1",
                "--base", self.base,
                "--head", self.head,
                "--policy", str(self.policy),
                "--out", str(out_file),
                "--test-cwd", str(self.repo),
                "--test-log", str(log_file),
                "--test-command", f"{sys.executable} -P -m unittest discover -s tests",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        return result.returncode, result.stdout, result.stderr, log_file

    def test_fail_prints_the_tail_and_writes_the_log(self) -> None:
        # The suite dies after printing its marker and before any result line:
        # the #271 shape. The marker must reach the job log and the log file.
        returncode, _, stderr, log_file = self._run()
        self.assertNotEqual(returncode, 0)
        self.assertIn("raw evidence is not PASS", stderr)
        self.assertIn("test runner exit 1", stderr)
        self.assertIn("MARKER-FROM-TEST-OUTPUT", stderr)
        self.assertIn("MARKER-FROM-TEST-OUTPUT", log_file.read_text(encoding="utf-8"))

    def test_pass_prints_no_tail(self) -> None:
        (self.repo / "tests" / "test_sample.py").write_text(
            "import unittest\n"
            "class SampleTests(unittest.TestCase):\n"
            "    def test_ok(self):\n"
            "        print('MARKER-FROM-TEST-OUTPUT')\n",
            encoding="utf-8",
        )
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "head2")
        self.head = git(self.repo, "rev-parse", "HEAD")
        returncode, _, stderr, log_file = self._run()
        self.assertEqual(returncode, 0)
        self.assertNotIn("raw evidence is not PASS", stderr)
        self.assertIn("MARKER-FROM-TEST-OUTPUT", log_file.read_text(encoding="utf-8"))

    def test_tail_is_bounded(self) -> None:
        (self.repo / "tests" / "test_sample.py").write_text(
            "import unittest\n"
            "import sys\n"
            "class SampleTests(unittest.TestCase):\n"
            "    def test_break(self):\n"
            "        for i in range(500):\n"
            "            print(f'LINE-{i}')\n"
            "        sys.exit(3)\n",
            encoding="utf-8",
        )
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "head2")
        self.head = git(self.repo, "rev-parse", "HEAD")
        _, _, stderr, _ = self._run()
        self.assertIn("last 60 of", stderr)
        self.assertNotIn("LINE-0\n", stderr)
        self.assertIn("LINE-499", stderr)

    def test_log_keeps_the_end_of_an_unbounded_output(self) -> None:
        # A runaway suite can print without limit; the log keeps the last
        # megabyte, which is where the result line is.
        (self.repo / "tests" / "test_sample.py").write_text(
            "import unittest\n"
            "import sys\n"
            "class SampleTests(unittest.TestCase):\n"
            "    def test_break(self):\n"
            "        sys.stdout.write('x' * (3 * 1024 * 1024))\n"
            "        print('THE-END-MARKER')\n"
            "        sys.exit(3)\n",
            encoding="utf-8",
        )
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "head2")
        self.head = git(self.repo, "rev-parse", "HEAD")
        _, _, _, log_file = self._run()
        data = log_file.read_bytes()
        self.assertLessEqual(len(data), 1024 * 1024)
        self.assertIn(b"THE-END-MARKER", data)

    def test_credential_variables_do_not_reach_the_raw_suite(self) -> None:
        # The consumer job carries the onboarding App's private key in its
        # environment, and the raw suite runs pull request code whose output is
        # now written to a log. A variable that names a credential is not
        # inherited; an ordinary one still is.
        (self.repo / "tests" / "test_sample.py").write_text(
            "import unittest\n"
            "import os\n"
            "class SampleTests(unittest.TestCase):\n"
            "    def test_env(self):\n"
            "        print('HAS_KEY=' + str('ONBOARD_APP_PRIVATE_KEY' in os.environ))\n"
            "        print('HAS_TOKEN=' + str('MECHANISM_TOKEN' in os.environ))\n"
            "        print('PLAIN=' + os.environ.get('PLAIN_SETTING', 'unset'))\n",
            encoding="utf-8",
        )
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "head2")
        self.head = git(self.repo, "rev-parse", "HEAD")
        out_file = self.repo / "evidence.json"
        log_file = self.repo / "evidence-test.log"
        env = dict(os.environ)
        env["PYTHONPATH"] = str(SRC)
        env["ONBOARD_APP_PRIVATE_KEY"] = "not-a-real-key"
        env["MECHANISM_TOKEN"] = "not-a-real-token"
        env["PLAIN_SETTING"] = "kept"
        result = subprocess.run(
            [
                sys.executable, str(CI_EVIDENCE),
                "--repo", str(self.repo),
                "--slug", "Agentic-Harness-Stack/example",
                "--pr", "1",
                "--base", self.base, "--head", self.head,
                "--policy", str(self.policy),
                "--out", str(out_file),
                "--test-cwd", str(self.repo),
                "--test-log", str(log_file),
                "--test-command", f"{sys.executable} -P -m unittest discover -s tests",
            ],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        log = log_file.read_text(encoding="utf-8")
        self.assertIn("HAS_KEY=False", log)
        self.assertIn("HAS_TOKEN=False", log)
        self.assertIn("PLAIN=kept", log)


class BinaryFileEvidenceTests(unittest.TestCase):
    """A PR that adds a real binary file must stay admissible.

    Regression for the patch_digest drift: ci_evidence previously ran a plain
    ``git diff`` while subject evidence ran ``git diff --binary``, so a binary
    file produced two different patch digests and the verdict failed closed on
    a low-risk docs change even though the change was perfectly valid.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "test")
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
        # Head change: a real binary asset under docs (non-text bytes that git
        # classifies as binary, not a diffable text file).
        (self.repo / "docs" / "logo.bin").write_bytes(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x01\x00\x00\x00\xff\xfe"
        )
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "head")
        self.head = git(self.repo, "rev-parse", "HEAD")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_binary_file_change_is_admitted_and_patches_agree(self) -> None:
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
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        evidence = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual(evidence["verdict"], "PASS", msg=evidence)
        self.assertEqual(evidence["policy"]["risk_class"], "R0")

        # Independent subject evidence computed without checking out the PR.
        # The two independent measurements of one tree must agree on both the
        # patch digest and the tree id.
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        try:
            from subject_evidence import build_subject_evidence
        finally:
            sys.path.remove(str(REPO_ROOT / "scripts"))
        subject = build_subject_evidence(self.repo, self.base, self.head)
        self.assertEqual(
            evidence["subject"]["patch_digest"], subject["patch_digest"]
        )
        self.assertEqual(evidence["subject"]["tree_sha"], subject["tree_sha"])


if __name__ == "__main__":
    unittest.main()
