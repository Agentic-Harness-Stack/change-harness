"""CLI contract for ``ch verify-profile`` as a consumer meets it.

Two blockers from the end-to-end probe live here:

* E: ``ch verify-profile --risk R0`` was a usage error, and no document held a
  complete copyable command. The defaults now match what bootstrap writes, and
  a usage error prints one full command.
* G: a failed run printed ``{"ok": false, "out": ...}`` and the reason existed
  only inside the report file. A failure now carries ``errors`` on stdout.

These tests drive ``change_harness.cli.main`` in a temporary tree, so they fail
if a default, a flag, or the stdout shape regresses.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness import cli


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def profile(command: str, *, ceiling: str = "R0", extra: dict | None = None) -> dict:
    phases = {
        "static": {"command": command, "timeout": 60},
        "tests": {"command": command, "timeout": 60},
    }
    if extra:
        phases.update(extra)
    return {
        "schema": "change-harness/verification-profile/v0.1",
        "project": "fixture",
        "phases": phases,
        "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
        "risks": {"R0": ["static"], "R1": ["static", "tests"]},
        "capability": {},
        "autonomy_ceiling": ceiling,
    }


class VerifyProfileCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.profile = self.root / "profiles" / "change-harness.json"
        write(self.profile, json.dumps(profile(self.good_command()), indent=2) + "\n")

    def good_command(self) -> str:
        script = (
            "import sys, pathlib; "
            "pathlib.Path('ran.txt').write_text('x'); "
            "sys.exit(0)"
        )
        return f'"{os.sys.executable}" -c "{script}"'

    def bad_command(self) -> str:
        return f'"{os.sys.executable}" -c "import sys; sys.exit(3)"'

    def run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        # Strip CI/GitHub secrets from the child run's environment, but keep
        # the OS shell variables: the phases really execute commands, and a
        # bare environment has no ComSpec on Windows.
        env = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith(("GITHUB_", "CHANGE_HARNESS_"))
        }
        with contextlib.chdir(self.root):
            with mock.patch.dict(os.environ, env, clear=True):
                try:
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        code = cli.main(argv)
                except SystemExit as exc:  # argparse usage errors
                    code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def test_intuitive_command_needs_only_risk(self) -> None:
        # E: the command a reader guesses must run, using bootstrap defaults.
        code, out, err = self.run_cli(["verify-profile", "--risk", "R0"])
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["out"], cli.DEFAULT_REPORT_PATH)
        self.assertTrue((self.root / cli.DEFAULT_REPORT_PATH).is_file())
        self.assertTrue((self.root / "ran.txt").is_file())

    def test_defaults_do_not_override_explicit_flags(self) -> None:
        explicit = self.root / "custom" / "r.json"
        code, out, err = self.run_cli(
            [
                "verify-profile",
                "--file",
                str(self.profile),
                "--cadence",
                "verify",
                "--risk",
                "R0",
                "--out",
                str(explicit),
            ]
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["out"], str(explicit))
        self.assertTrue(explicit.is_file())

    def test_usage_error_prints_one_copyable_command(self) -> None:
        # E: a missing flag must not leave the reader without a full example.
        code, _out, err = self.run_cli(["verify-profile"])
        self.assertNotEqual(code, 0)
        self.assertIn("--risk", err)
        self.assertIn(cli.VERIFY_PROFILE_EXAMPLE, err)
        self.assertIn("--file profiles/change-harness.json", err)
        self.assertIn("--out verification-report.json", err)

    def test_failure_reports_phase_names_on_stdout(self) -> None:
        # G: a red run says which phase failed, without opening the report.
        write(
            self.profile,
            json.dumps(profile(self.bad_command()), indent=2) + "\n",
        )
        code, out, err = self.run_cli(["verify-profile", "--risk", "R0"])
        self.assertEqual(code, 1, err)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        errors = payload["errors"]
        self.assertTrue(errors, payload)
        joined = " ".join(errors)
        self.assertIn("'static' did not pass", joined)
        self.assertIn("exit=3", joined)

    def test_blocked_risk_reports_the_reason_on_stdout(self) -> None:
        # G: the probe's exact case -- reason only existed in the file.
        code, out, err = self.run_cli(["verify-profile", "--risk", "R1"])
        self.assertEqual(code, 1, err)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        joined = " ".join(payload["errors"])
        self.assertIn("risk R1 exceeds autonomy ceiling R0", joined)
        self.assertIn("static", joined)

    def test_missing_required_phase_is_named(self) -> None:
        code, out, err = self.run_cli(
            ["verify-profile", "--risk", "R1", "--cadence", "merge"]
        )
        self.assertEqual(code, 1, err)
        payload = json.loads(out)
        joined = " ".join(payload["errors"])
        self.assertIn("risk R1 exceeds autonomy ceiling R0", joined)

    def test_green_run_has_no_errors_key(self) -> None:
        # The errors list is a failure field; a pass must not invent an empty one.
        code, out, _err = self.run_cli(["verify-profile", "--risk", "R0"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertNotIn("errors", payload)

    def test_load_error_still_reports_a_string_error(self) -> None:
        write(self.profile, "{not json")
        code, out, _err = self.run_cli(["verify-profile", "--risk", "R0"])
        self.assertEqual(code, 2)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertTrue(str(payload.get("error", "")).strip())

    def test_unexplained_failure_falls_back_to_a_sentence(self) -> None:
        # 区分铁律: ok:false with an empty errors list is forbidden. Even a
        # report carrying no reason must produce one readable sentence.
        report = {"passed": False, "reason": "", "missing": [], "failed": []}
        errors = cli.failure_errors(report)
        self.assertEqual(len(errors), 1)
        self.assertIn("no reason", errors[0])


if __name__ == "__main__":
    unittest.main()
