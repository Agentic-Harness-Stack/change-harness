from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from change_harness import consumer_config, verification

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "base_ref_sandbox.py"
EXAMPLES = REPO / "examples" / "pptforge"
PILOT = REPO / "docs" / "operations" / "pptforge-pilot.md"
OPS_README = REPO / "docs" / "operations" / "README.md"
COMMIT_DATE = "2026-01-02T03:04:05+00:00"
SECRET_MARKERS = (
    "-----BEGIN",
    "PRIVATE KEY",
    "ghp_",
    "AKIA",
    "REPLACE_WITH",
)


def load_module():
    spec = importlib.util.spec_from_file_location("base_ref_sandbox_under_test", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    files: dict[str, tuple[int, int, str]] = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(root)
        if relative.parts and relative.parts[0] in {".git", "__pycache__"}:
            continue
        data = path.read_bytes()
        stat_result = path.stat()
        files[str(relative)] = (
            stat_result.st_mtime_ns,
            stat_result.st_size,
            hashlib.sha256(data).hexdigest(),
        )
    return files


def git(
    root: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )


class BaseRefSandboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.workspace = Path(self._tmp.name)
        self.base = self.workspace / "base"
        self.head = self.workspace / "head"
        self.base.mkdir()
        self.head.mkdir()
        self._write_base_fixture()
        self._write_head_fixture()

    def write(self, root: Path, relative: str, text: str) -> None:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _write_base_fixture(self) -> None:
        self.write(
            self.base,
            "tests/contract.py",
            (
                "import os\n"
                "import sys\n"
                "from pathlib import Path\n"
                "from sample import value\n"
                "\n"
                "if os.environ.get('SANDBOX_SECRET_TEST'):\n"
                "    print('secret leaked')\n"
                "    sys.exit(2)\n"
                "if Path('change-harness.yaml').read_text() != 'mode: enforce\\n':\n"
                "    print('config was not overlaid')\n"
                "    sys.exit(3)\n"
                "if value() != 7:\n"
                "    print('contract failed')\n"
                "    sys.exit(1)\n"
                "print('base contract ok')\n"
            ),
        )
        self.write(self.base, "src/sample.py", "def value():\n    return 0\n")
        self.write(
            self.base,
            "profiles/r3.json",
            json.dumps({"schema": "change-harness/verification-profile/v0.1"}),
        )
        self.write(self.base, "change-harness.yaml", "mode: enforce\n")

    def _write_head_fixture(self) -> None:
        self.write(self.head, "src/sample.py", "def value():\n    return 7\n")
        self.write(self.head, "tests/contract.py", "print('head test weakened')\n")
        self.write(self.head, "tests/test_extra.py", "print('head extra')\n")
        self.write(self.head, "change-harness.yaml", "mode: shadow\n")

    def set_head_value(self, value: int) -> None:
        self.write(self.head, "src/sample.py", f"def value():\n    return {value}\n")

    def run_sandbox(self, **kwargs):
        options = {"test_command": "python tests/contract.py"}
        options.update(kwargs)
        return self.module.run_sandbox(
            options.pop("base", self.base),
            options.pop("head", self.head),
            options.pop("test_command"),
            **options,
        )

    def test_base_tests_pass_against_head_code(self) -> None:
        report = self.run_sandbox()
        self.assertTrue(report["passed"])
        self.assertTrue(report["ran"])
        self.assertEqual(report["exit_code"], 0)
        self.assertEqual(report["provider"], "base-ref")
        self.assertEqual(report["hidden_suite"], "disabled")
        self.assertIn("tests", report["overlay"]["from_base"])
        self.assertEqual(
            report["output"]["stdout_sha256"],
            hashlib.sha256(b"base contract ok\n").hexdigest(),
        )
        self.assertEqual(report["output"]["stdout_bytes"], len(b"base contract ok\n"))

    def test_head_test_tampering_does_not_replace_base_test(self) -> None:
        report = self.run_sandbox()
        self.assertTrue(report["passed"])
        self.assertEqual(
            report["output"]["stdout_sha256"],
            hashlib.sha256(b"base contract ok\n").hexdigest(),
        )

    def test_head_test_removal_does_not_remove_base_test(self) -> None:
        shutil.rmtree(self.head / "tests")
        report = self.run_sandbox()
        self.assertTrue(report["passed"])
        self.assertIn("tests", report["overlay"]["from_base"])
        self.assertEqual(
            report["output"]["stdout_sha256"],
            hashlib.sha256(b"base contract ok\n").hexdigest(),
        )

    def test_failing_head_blocks(self) -> None:
        self.set_head_value(8)
        report = self.run_sandbox()
        self.assertFalse(report["passed"])
        self.assertTrue(report["ran"])
        self.assertEqual(report["exit_code"], 1)
        self.assertIn("code 1", report["failure_reason"] or "")
        self.assertEqual(
            report["output"]["stdout_sha256"],
            hashlib.sha256(b"contract failed\n").hexdigest(),
        )

    def test_missing_base_tests_fails_closed(self) -> None:
        empty = self.workspace / "empty-base"
        empty.mkdir()
        report = self.run_sandbox(base=empty)
        self.assertFalse(report["passed"])
        self.assertFalse(report["ran"])
        self.assertIsNone(report["exit_code"])
        self.assertIn("tests", report["failure_reason"] or "")
        self.assertIn("tests", report["overlay"]["absent_in_base"])

    def test_absolute_and_traversal_overlay_paths_are_refused(self) -> None:
        for value in ("/etc", "../outside", "C:\\outside", "~/outside"):
            with self.subTest(value=value):
                with self.assertRaises(self.module.SandboxError):
                    self.run_sandbox(overlay_paths=[value])

    def test_symlink_in_base_tree_is_refused(self) -> None:
        if not hasattr(os, "symlink"):
            self.skipTest("symlinks are unavailable")
        outside = self.workspace / "outside"
        outside.mkdir()
        (self.base / "tests" / "link").symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(self.module.SandboxError, "symlink"):
            self.run_sandbox()

    def test_policy_supplies_the_command_and_records_provider(self) -> None:
        policy = self.workspace / "verification.json"
        document = {
            "schema": "change-harness/verification-provider/v0.1",
            "provider": "base-ref",
            "command": "python tests/contract.py",
            "workflow": ".github/workflows/base-ref.yml",
            "hidden_suite": "disabled",
        }
        policy.write_text(json.dumps(document), encoding="utf-8")
        report = self.run_sandbox(test_command=None, policy=policy)
        self.assertTrue(report["passed"])
        self.assertEqual(report["policy"]["name"], "verification.json")
        self.assertEqual(
            report["policy"]["sha256"],
            hashlib.sha256(policy.read_bytes()).hexdigest(),
        )
        self.assertEqual(report["policy"]["provider"], "base-ref")
        self.assertEqual(report["policy"]["hidden_suite"], "disabled")

    def test_policy_from_base_is_discovered(self) -> None:
        document = {
            "schema": "change-harness/verification-provider/v0.1",
            "provider": "base-ref",
            "command": "python tests/contract.py",
            "workflow": ".github/workflows/base-ref.yml",
            "hidden_suite": "disabled",
        }
        self.write(self.base, "root/verification.json", json.dumps(document))
        report = self.run_sandbox(test_command=None)
        self.assertTrue(report["passed"])
        self.assertEqual(report["policy"]["name"], "root/verification.json")

        explicit = self.run_sandbox(
            test_command=None, policy="root/verification.json"
        )
        self.assertTrue(explicit["passed"])
        self.assertEqual(explicit["policy"]["name"], "root/verification.json")

    def test_policy_hidden_suite_enabled_is_refused(self) -> None:
        policy = self.workspace / "verification.json"
        policy.write_text(
            json.dumps(
                {
                    "schema": "change-harness/verification-provider/v0.1",
                    "provider": "base-ref",
                    "command": "python tests/contract.py",
                    "hidden_suite": "enabled",
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(self.module.SandboxError, "hidden"):
            self.run_sandbox(test_command=None, policy=policy)

    def test_policy_hidden_tests_provider_is_refused(self) -> None:
        policy = self.workspace / "verification.json"
        policy.write_text(
            json.dumps(
                {
                    "schema": "change-harness/verification-provider/v0.1",
                    "provider": "hidden-tests",
                    "hidden_suite": "disabled",
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(self.module.SandboxError, "base-ref"):
            self.run_sandbox(test_command=None, policy=policy)

    def test_explicit_hidden_tests_provider_is_refused(self) -> None:
        with self.assertRaisesRegex(self.module.SandboxError, "base-ref"):
            self.run_sandbox(provider="hidden-tests")

    def test_policy_missing_hidden_suite_is_refused(self) -> None:
        policy = self.workspace / "verification.json"
        policy.write_text(
            json.dumps(
                {
                    "schema": "change-harness/verification-provider/v0.1",
                    "provider": "base-ref",
                    "command": "python tests/contract.py",
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(self.module.SandboxError, "hidden_suite"):
            self.run_sandbox(test_command=None, policy=policy)

    def test_policy_command_mismatch_is_refused(self) -> None:
        policy = self.workspace / "verification.json"
        policy.write_text(
            json.dumps(
                {
                    "provider": "base-ref",
                    "command": "python tests/other.py",
                    "hidden_suite": "disabled",
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(self.module.SandboxError, "conflicts"):
            self.run_sandbox(policy=policy)

    def test_trivial_command_is_refused(self) -> None:
        with self.assertRaisesRegex(self.module.SandboxError, "test suite"):
            self.run_sandbox(test_command="true")

    def test_shell_failures_are_not_masked(self) -> None:
        report = self.run_sandbox(test_command="false; echo masked")
        self.assertFalse(report["passed"])
        self.assertNotEqual(report["exit_code"], 0)
        self.assertEqual(
            report["output"]["stdout_sha256"],
            hashlib.sha256(b"").hexdigest(),
        )

    def test_report_is_deterministic_without_temp_paths(self) -> None:
        first = self.run_sandbox()
        second = self.run_sandbox()
        self.assertEqual(
            json.dumps(first, sort_keys=True),
            json.dumps(second, sort_keys=True),
        )
        serialized = json.dumps(first)
        self.assertNotIn(str(self.workspace), serialized)
        self.assertNotIn("generated_at", serialized)
        self.assertNotIn("duration", serialized)
        self.assertEqual(len(first["base"]["digest"]), 64)
        self.assertEqual(len(first["head"]["digest"]), 64)

    def test_does_not_write_outside_the_temporary_workspace(self) -> None:
        before_base = snapshot(self.base)
        before_head = snapshot(self.head)
        created: list[str] = []
        real_mkdtemp = tempfile.mkdtemp

        def tracking_mkdtemp(*args, **kwargs):
            path = real_mkdtemp(*args, **kwargs)
            created.append(path)
            return path

        with mock.patch.object(
            self.module.tempfile, "mkdtemp", side_effect=tracking_mkdtemp
        ):
            report = self.run_sandbox()
        self.assertTrue(report["passed"])
        self.assertEqual(snapshot(self.base), before_base)
        self.assertEqual(snapshot(self.head), before_head)
        self.assertTrue(created)
        for path in created:
            self.assertFalse(Path(path).exists())

    def test_secret_environment_is_not_forwarded(self) -> None:
        with mock.patch.dict(os.environ, {"SANDBOX_SECRET_TEST": "do-not-forward"}):
            report = self.run_sandbox()
        self.assertTrue(report["passed"])
        self.assertFalse(report["secrets"])

    def test_harness_makes_no_network_calls(self) -> None:
        with (
            mock.patch.object(
                socket,
                "create_connection",
                side_effect=AssertionError("network call attempted"),
            ),
            mock.patch.object(
                urllib.request,
                "urlopen",
                side_effect=AssertionError("network call attempted"),
            ),
        ):
            report = self.run_sandbox()
        self.assertTrue(report["passed"])
        self.assertFalse(report["network"])

    def test_cli_json_and_require_pass_exit_codes(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.module.main(
                [
                    "--base",
                    str(self.base),
                    "--head",
                    str(self.head),
                    "--test-command",
                    "python tests/contract.py",
                    "--json",
                    "--require-pass",
                ]
            )
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(stdout.getvalue())["passed"])

        self.set_head_value(8)
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.module.main(
                [
                    "--base",
                    str(self.base),
                    "--head",
                    str(self.head),
                    "--test-command",
                    "python tests/contract.py",
                    "--json",
                ]
            )
        self.assertEqual(code, 0)
        self.assertFalse(json.loads(stdout.getvalue())["passed"])

        with contextlib.redirect_stdout(io.StringIO()):
            code = self.module.main(
                [
                    "--base",
                    str(self.base),
                    "--head",
                    str(self.head),
                    "--test-command",
                    "python tests/contract.py",
                    "--json",
                    "--require-pass",
                ]
            )
        self.assertEqual(code, 1)

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.module.main(
                [
                    "--base",
                    str(self.base),
                    "--head",
                    str(self.head),
                    "--test-command",
                    "python tests/contract.py",
                    "--overlay-path",
                    "/etc",
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("relative", stderr.getvalue())

    def test_local_commit_shas_are_supported(self) -> None:
        if shutil.which("git") is None:
            self.skipTest("git is unavailable")
        repo = self.workspace / "local-repo"
        repo.mkdir()
        git(repo, "init", "-q")
        git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
        env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "Base Ref Fixture",
            "GIT_AUTHOR_EMAIL": "base-ref@example.invalid",
            "GIT_COMMITTER_NAME": "Base Ref Fixture",
            "GIT_COMMITTER_EMAIL": "base-ref@example.invalid",
            "GIT_AUTHOR_DATE": COMMIT_DATE,
            "GIT_COMMITTER_DATE": COMMIT_DATE,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.write(
            repo,
            "tests/contract.py",
            (self.base / "tests" / "contract.py").read_text(),
        )
        self.write(repo, "change-harness.yaml", "mode: enforce\n")
        self.write(repo, "src/sample.py", "def value():\n    return 7\n")
        git(repo, "add", "-A")
        git(
            repo,
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-q",
            "--no-verify",
            "-m",
            "base",
            env=env,
        )
        base_sha = git(repo, "rev-parse", "HEAD").stdout.strip()
        self.write(repo, "src/sample.py", "def value():\n    return 8\n")
        self.write(repo, "tests/contract.py", "print('head test weakened')\n")
        git(repo, "add", "-A")
        git(
            repo,
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-q",
            "--no-verify",
            "-m",
            "head",
            env=env,
        )
        head_sha = git(repo, "rev-parse", "HEAD").stdout.strip()

        report = self.module.run_sandbox(
            base_sha[:12],
            head_sha[:12],
            "python tests/contract.py",
            repo=repo,
        )
        self.assertEqual(report["base"]["kind"], "commit")
        self.assertEqual(report["base"]["sha"], base_sha)
        self.assertEqual(report["head"]["kind"], "commit")
        self.assertEqual(report["head"]["sha"], head_sha)
        self.assertFalse(report["passed"])
        self.assertEqual(report["exit_code"], 1)
        self.assertEqual(
            report["output"]["stdout_sha256"],
            hashlib.sha256(b"contract failed\n").hexdigest(),
        )

        with self.assertRaises(self.module.SandboxError):
            self.module.run_sandbox(
                "f" * 40, head_sha, "python tests/contract.py", repo=repo
            )


class PPTForgeExampleTests(unittest.TestCase):
    def test_consumer_config_validates_and_keeps_the_quality_matrix(self) -> None:
        config = consumer_config.load_config(
            EXAMPLES / "change-harness.yaml", require_repository=False
        )
        self.assertEqual(config.autonomy, "R3")
        self.assertEqual(config.mode, "enforce")
        self.assertGreaterEqual(len(config.reviewers), 2)
        self.assertTrue((EXAMPLES / config.profile).is_file())
        checks = set(config.required_checks)
        for expected in (
            "quality (3.11)",
            "quality (3.12)",
            "quality (3.13)",
            "base-ref",
            "change-harness/verdict",
        ):
            self.assertIn(expected, checks)

    def test_profile_loads_with_r3_and_base_ref_phases(self) -> None:
        profile = verification.load_profile(EXAMPLES / "profiles" / "r3.json")
        self.assertEqual(profile.autonomy_ceiling, "R3")
        self.assertTrue(profile.risks["R3"])
        self.assertIn("tests", profile.risks["R3"])
        for name in profile.risks["R3"]:
            self.assertTrue(profile.phases[name].command)

    def test_examples_contain_no_secrets_or_placeholders(self) -> None:
        for path in sorted(EXAMPLES.rglob("*")):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8").upper()
            for marker in SECRET_MARKERS:
                with self.subTest(file=path.name, marker=marker):
                    self.assertNotIn(marker.upper(), text)

    def test_pilot_document_is_not_live_and_covers_rollback(self) -> None:
        text = PILOT.read_text(encoding="utf-8")
        lowered = text.lower()
        for phrase in (
            "not live",
            "base-ref",
            "required checks",
            "auto-merge",
            "first r0",
            "r1",
            "r2",
            "c1",
            "c0",
            "break-glass",
            "evidence",
            "rollback",
            "hidden_suite",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, lowered)
        self.assertIn("pptforge-pilot.md", OPS_README.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
