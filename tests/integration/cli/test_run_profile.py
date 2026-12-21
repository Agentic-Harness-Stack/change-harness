"""Tests for the generic non-test profile executor."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import io
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness import cli

REPO = repo_root()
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
            '<testsuite tests="2" failures="0" errors="0" skipped="0"><testcase classname="tests.test_sample" name="test_one"/><testcase classname="tests.test_sample" name="test_two"/></testsuite>',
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

    def test_tests_only_writes_trusted_counts(self) -> None:
        (self.root / ".junit.xml").write_text(
            '<testsuite tests="2" failures="0" errors="0" skipped="0"><testcase classname="tests.test_sample" name="test_one"/><testcase classname="tests.test_sample" name="test_two"/></testsuite>',
            encoding="utf-8",
        )
        self.profile.write_text(
            json.dumps(
                profile(
                    f'"{sys.executable}" -c "pass"',
                    risk="tests",
                    junit=".junit.xml",
                )
            ),
            encoding="utf-8",
        )
        out = self.root / "trusted.json"
        passed = run_profile_module.run_tests_only(
            root=self.root,
            profile_path=self.profile,
            base="a" * 40,
            head="b" * 40,
            trusted_tests_out=out,
        )
        self.assertTrue(passed)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["collected"], 2)
        self.assertEqual(payload["failed"], 0)
        tests = payload["tests"]
        self.assertTrue(tests["ran_on_head"])
        self.assertTrue(tests["trusted_test_set"])
        self.assertEqual(
            tests["expected_ids"],
            ["tests.test_sample.test_one", "tests.test_sample.test_two"],
        )
        self.assertEqual(tests["actual_ids"], tests["expected_ids"])
        self.assertEqual(tests["missing_ids"], [])
        self.assertEqual(tests["unexpected_ids"], [])
        self.assertTrue(tests["expected_digest"].startswith("sha256:"))
        self.assertEqual(tests["removed_test_ids"], [])
        self.assertEqual(tests["weakened_test_ids"], [])
        self.assertEqual(tests["skipped_ids"], [])

    def test_tests_only_compares_base_test_ids_and_assertion_counts(self) -> None:
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_sample.py").write_text(
            "def test_one():\n    assert 1 == 1\n\n"
            "def test_two():\n    assert 1 == 1\n    assert 2 == 2\n",
            encoding="utf-8",
        )
        (self.root / "make_junit.py").write_text(
            "import ast\n"
            "import pathlib\n"
            "import xml.etree.ElementTree as ET\n"
            "root = pathlib.Path(__file__).parent\n"
            "suite = ET.Element('testsuite')\n"
            "count = 0\n"
            "for path in sorted((root / 'tests').glob('test_*.py')):\n"
            "    module = path.relative_to(root).with_suffix('').as_posix().replace('/', '.')\n"
            "    tree = ast.parse(path.read_bytes())\n"
            "    for node in tree.body:\n"
            "        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test_'):\n"
            "            ET.SubElement(suite, 'testcase', classname=module, name=node.name)\n"
            "            count += 1\n"
            "suite.set('tests', str(count))\n"
            "suite.set('failures', '0')\n"
            "suite.set('errors', '0')\n"
            "suite.set('skipped', '0')\n"
            "ET.ElementTree(suite).write(root / '.junit.xml')\n",
            encoding="utf-8",
        )

        def git(*args: str) -> str:
            completed = subprocess.run(
                ["git", "-C", str(self.root), *args],
                check=True,
                capture_output=True,
                text=True,
            )
            return completed.stdout.strip()

        git("init")
        git("config", "user.name", "fixture")
        git("config", "user.email", "fixture@example.invalid")
        git("add", "tests/test_sample.py", "make_junit.py")
        git("commit", "-m", "base")
        base_sha = git("rev-parse", "HEAD")
        (self.root / "tests" / "test_sample.py").write_text(
            "def test_two():\n    assert 1 == 1\n",
            encoding="utf-8",
        )
        git("add", "tests/test_sample.py")
        git("commit", "-m", "head")
        head_sha = git("rev-parse", "HEAD")
        self.profile.write_text(
            json.dumps(
                profile(
                    f'"{sys.executable}" make_junit.py',
                    risk="tests",
                    junit=".junit.xml",
                )
            ),
            encoding="utf-8",
        )
        out = self.root / "trusted.json"
        passed = run_profile_module.run_tests_only(
            root=self.root,
            profile_path=self.profile,
            base=base_sha,
            head=head_sha,
            trusted_tests_out=out,
            require_base=True,
        )
        self.assertFalse(passed)
        payload = json.loads(out.read_text(encoding="utf-8"))
        tests = payload["tests"]
        self.assertEqual(tests["removed_test_ids"], ["tests.test_sample.test_one"])
        self.assertEqual(tests["weakened_test_ids"], ["tests.test_sample.test_two"])

    def test_tests_only_print_summary_is_unittest_parseable(self) -> None:
        (self.root / ".junit.xml").write_text(
            '<testsuite tests="2" failures="0" errors="0" skipped="0"><testcase classname="tests.test_sample" name="test_one"/><testcase classname="tests.test_sample" name="test_two"/></testsuite>',
            encoding="utf-8",
        )
        self.profile.write_text(
            json.dumps(
                profile(
                    f'"{sys.executable}" -c "pass"',
                    risk="tests",
                    junit=".junit.xml",
                )
            ),
            encoding="utf-8",
        )
        out = self.root / "trusted.json"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = run_profile_module.main(
                [
                    "--root",
                    str(self.root),
                    "--profile",
                    str(self.profile),
                    "--base",
                    "a" * 40,
                    "--head",
                    "b" * 40,
                    "--tests-only",
                    "--trusted-tests-out",
                    str(out),
                    "--print-summary",
                ]
            )
        self.assertEqual(code, 0)
        self.assertIn("Ran 2 tests", stdout.getvalue())
        self.assertIn("OK", stdout.getvalue())

    def test_child_env_carries_deps_and_uv_tool_paths(self) -> None:
        deps = self.root / "deps"
        uv_bin = self.root / "runner" / "uv-tool" / "bin"
        deps.mkdir()
        uv_bin.mkdir(parents=True)
        with mock.patch.dict(
            os.environ,
            {
                "DEPS_DIR": str(deps),
                "RUNNER_TEMP": str(self.root / "runner"),
                "PATH": "base-path",
                "SECRET_TOKEN": "must-not-pass",
            },
        ):
            env = run_profile_module._child_env()
        self.assertIn(str(deps), env["PYTHONPATH"])
        self.assertTrue(env["PATH"].startswith(str(uv_bin) + os.pathsep))
        self.assertNotIn("SECRET_TOKEN", env)

    def test_tests_phase_without_junit_declaration_is_refused(self) -> None:
        self.profile.write_text(
            json.dumps(profile(f'"{sys.executable}" -c "print(1)"', risk="tests")),
            encoding="utf-8",
        )
        with self.assertRaises(run_profile_module.ProfileRunError):
            self._run("R1")


class PlaceholderIsRefusedBeforeExecutionTests(unittest.TestCase):
    """LegacyPilot P0-F: an unfilled placeholder must fail closed, not be executed.

    ``REPLACE_WITH_STATIC_COMMAND`` was passed to the shell as-is, so a first
    verify always went red with a meaningless exit=1 and never said what to fix.
    """

    PLACEHOLDER = "REPLACE_WITH_STATIC_COMMAND"

    def test_mixed_real_and_placeholder_phases_execute_nothing(self) -> None:
        """A real phase before a placeholder phase must not run at all.

        The guard used to sit inside the loop, so a real ``static`` command ran,
        created its output, and ``tests`` (a placeholder) was only rejected
        afterwards -- while the error text claimed "Nothing was executed".
        The filesystem is the assertion: no marker file may exist, because
        "one command ran" and "no command ran" must not look the same.
        """
        static_out = self.root / "static_proof.txt"
        data = {
            "schema": "change-harness/verification-profile/v0.1",
            "project": "probe",
            "phases": {
                "static": {
                    "command": f'"{sys.executable}" -c "open(r\'{static_out}\',\'w\').write(\'x\')"',
                    "timeout": 60,
                },
                "tests": {"command": self.PLACEHOLDER, "timeout": 60, "junit": ".junit.xml"},
            },
            "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
            "risks": {"R0": ["static"], "R1": ["static", "tests"]},
            "capability": {},
            "autonomy_ceiling": "R2",
        }
        self.profile.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(run_profile_module.ProfileRunError) as caught:
            run_profile_module.run_profile(
                root=self.root,
                profile_path=self.profile,
                cadence="merge",
                risk="R1",
                base="a" * 40,
                head="b" * 40,
                tree="c" * 40,
                phase_results_out=self.root / "phases.json",
                report_out=self.root / "report.json",
            )
        self.assertIn("tests", str(caught.exception))
        self.assertIn(self.PLACEHOLDER, str(caught.exception))
        self.assertFalse(
            static_out.exists(),
            "the real static phase ran before the placeholder tests phase was "
            "rejected; no phase may execute once any selected phase is unfilled",
        )

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.profile = self.root / "profile.json"
        self.phases = self.root / "phases.json"
        self.report = self.root / "report.json"
        self.marker = self.root / "was_run.txt"
        junit = self.root / "junit.xml"
        junit.write_text(
            '<testsuite tests="1" failures="0" errors="0" skipped="0"/>',
            encoding="utf-8",
        )
        data = profile("true", risk="tests", junit=str(junit))
        # A command that would leave evidence if it were ever executed.
        data["phases"]["docs"]["command"] = f"echo RAN > {self.marker}; true"
        self.profile.write_text(json.dumps(data), encoding="utf-8")

    def test_placeholder_phase_is_refused_and_nothing_runs(self) -> None:
        data = json.loads(self.profile.read_text(encoding="utf-8"))
        data["phases"]["docs"]["command"] = self.PLACEHOLDER
        self.profile.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(run_profile_module.ProfileRunError) as caught:
            run_profile_module.run_profile(
                root=self.root,
                profile_path=self.profile,
                cadence="verify",
                risk="R0",
                base="a" * 40,
                head="b" * 40,
                tree="c" * 40,
                phase_results_out=self.phases,
                report_out=self.report,
            )
        message = str(caught.exception)
        # Actionable: names the phase, the value, the file, and the field.
        self.assertIn("docs", message)
        self.assertIn(self.PLACEHOLDER, message)
        self.assertIn(str(self.profile), message)
        self.assertIn("phases.docs.command", message)
        # The earlier phase must not have run either.
        self.assertFalse(self.marker.exists(), "a phase ran before the refusal")
        self.assertTrue(run_profile_module.is_placeholder_command(self.PLACEHOLDER))

    def test_executing_the_placeholder_itself_fails(self) -> None:
        """Belt and braces: the guard also rejects it at the phase level."""
        module = run_profile_module
        self.assertTrue(module.is_placeholder_command(self.PLACEHOLDER))
        self.assertFalse(module.is_placeholder_command("python -m compileall -q ."))


class VerifyProfilePlaceholderTests(unittest.TestCase):
    """The CLI path (``ch verify-profile``) LegacyPilot ran by hand."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.profile = self.root / "profiles/change-harness.json"
        self.profile.parent.mkdir(parents=True)
        self.marker = self.root / "was_run.txt"
        data = {
            "schema": "change-harness/verification-profile/v0.1",
            "project": "probe",
            "phases": {
                "static": {"command": "REPLACE_WITH_STATIC_COMMAND", "timeout": 60},
                "tests": {
                    "command": f"echo RAN > {self.marker}; true",
                    "timeout": 60,
                },
            },
            "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
            "risks": {"R0": ["static"], "R1": ["static", "tests"]},
            "capability": {},
            "autonomy_ceiling": "R0",
        }
        self.profile.write_text(json.dumps(data), encoding="utf-8")
        self.out = self.root / "r0-report.json"

    def test_run_profile_refuses_placeholder_and_names_the_file(self) -> None:
        from change_harness.verification import load_profile
        from change_harness.verification.verify_profile import run_profile as run_verify_profile

        with self.assertRaises(ValueError) as caught:
            run_verify_profile(
                load_profile(self.profile),
                cadence="verify",
                risk="R0",
                workdir=self.root,
                out=self.out,
                profile_path=self.profile,
            )
        message = str(caught.exception)
        self.assertIn("REPLACE_WITH_STATIC_COMMAND", message)
        self.assertIn(str(self.profile), message)
        self.assertIn("phases.static.command", message)
        self.assertFalse(self.marker.exists(), "a phase ran despite the placeholder")

    def test_cli_reports_the_reason_instead_of_a_bare_ok_false(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = cli.main(
                [
                    "verify-profile",
                    "--file",
                    str(self.profile),
                    "--cadence",
                    "verify",
                    "--risk",
                    "R0",
                    "--workdir",
                    str(self.root),
                    "--out",
                    str(self.out),
                ]
            )
        self.assertEqual(code, 2)
        printed = json.loads(stdout.getvalue())
        self.assertIn("REPLACE_WITH_STATIC_COMMAND", printed["error"])
        self.assertIn(str(self.profile), printed["error"])
        self.assertFalse(self.marker.exists())


class PlaceholderDetectionContractTests(unittest.TestCase):
    """The marker every generator writes must be the one the guards know."""

    def test_generator_prefixes_are_all_guarded(self) -> None:
        from change_harness.verification import runtime

        for prefix in ("REPLACE_WITH_",):
            self.assertTrue(
                runtime.is_placeholder_command(f"{prefix}STATIC_COMMAND")
            )
        # Real commands never trip the guard, including ones mentioning it later.
        for command in (
            "python -m compileall -q .",
            "npm test",
            "echo REPLACE_WITH_X_is_done",
        ):
            self.assertFalse(runtime.is_placeholder_command(command), command)


if __name__ == "__main__":
    unittest.main()
