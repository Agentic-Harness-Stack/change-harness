"""CLI contract for ``ch policy calibrate``.

The command is plan/apply: it previews by default, writes only with ``--write``,
and reports validation failures without creating the target. These tests drive
the real parser and dispatch so a missing flag or a stdout-shape regression
fails here.
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from change_harness.cli import main
from change_harness.cli.main import build_parser


def run_cli(*argv: str) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            code = main(list(argv))
        except SystemExit as exc:  # argparse usage errors
            code = int(exc.code or 0)
    return code, stdout.getvalue(), stderr.getvalue()


class PolicyCalibrateCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.plan = self.dir / "plan.json"
        self.out = self.dir / "policies" / "consumer.policy.json"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_plan(self, document: dict) -> None:
        self.plan.write_text(json.dumps(document), encoding="utf-8")

    def test_help_lists_the_calibrate_command(self) -> None:
        parser = build_parser()
        help_text = parser.format_help()
        self.assertIn("policy", help_text)
        policy = parser._subparsers._group_actions[0].choices["policy"]
        calibrate_help = policy.format_help()
        self.assertIn("calibrate", calibrate_help)

    def test_preview_by_default_does_not_write(self) -> None:
        self.write_plan(
            {
                "profile": "payments",
                "risk_overrides": {"src/**": "R2", "tests/**": "R1"},
            }
        )
        code, stdout, stderr = run_cli(
            "policy", "calibrate", "--plan", str(self.plan), "--out", str(self.out), "--json"
        )
        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["written"])
        self.assertEqual(payload["schema"], "change-harness/policy-calibration/v0.1")
        self.assertFalse(self.out.exists())
        paths = {row["path"] for row in payload["preview"]}
        for expected in (
            "README.md",
            "docs/guide.md",
            "src/app.py",
            "tests/test_app.py",
            ".github/workflows/ci.yml",
            "policies/consumer.policy.json",
            "unknown/area/file.xyz",
        ):
            self.assertIn(expected, paths)

    def test_write_emits_the_overlay(self) -> None:
        self.write_plan({"risk_overrides": {"src/**": "R2"}})
        code, stdout, stderr = run_cli(
            "policy",
            "calibrate",
            "--plan",
            str(self.plan),
            "--out",
            str(self.out),
            "--write",
            "--json",
        )
        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertTrue(payload["written"])
        document = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(document["schema"], "change-harness/policy-overlay/v0.1")
        self.assertEqual(document["extends"], "universal")
        self.assertEqual(document["risk_overrides"], {"src/**": "R2"})

    def test_invalid_risk_value_fails_closed_without_writing(self) -> None:
        self.write_plan({"risk_overrides": {"src/**": "R9"}})
        code, stdout, stderr = run_cli(
            "policy",
            "calibrate",
            "--plan",
            str(self.plan),
            "--out",
            str(self.out),
            "--write",
            "--json",
        )
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("R0, R1, R2, R3", stderr)
        self.assertFalse(self.out.exists())

    def test_existing_overlay_is_not_replaced_without_force(self) -> None:
        self.out.parent.mkdir(parents=True)
        self.out.write_text("sentinel\n", encoding="utf-8")
        self.write_plan({"risk_overrides": {"src/**": "R2"}})
        code, _stdout, stderr = run_cli(
            "policy",
            "calibrate",
            "--plan",
            str(self.plan),
            "--out",
            str(self.out),
            "--write",
        )
        self.assertEqual(code, 2)
        self.assertIn("--force", stderr)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "sentinel\n")

    def test_human_preview_reports_the_target_and_changes(self) -> None:
        self.write_plan({"risk_overrides": {"src/**": "R2"}})
        code, stdout, stderr = run_cli(
            "policy", "calibrate", "--plan", str(self.plan), "--out", str(self.out)
        )
        self.assertEqual(code, 0, stderr)
        self.assertIn("policy calibration preview", stdout)
        self.assertIn("src/app.py", stdout)
        self.assertIn("C0 -> R2", stdout)
        self.assertIn("plan only; nothing written", stdout)


if __name__ == "__main__":
    unittest.main()
