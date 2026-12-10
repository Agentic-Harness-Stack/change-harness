from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import copy
import importlib.util
import io
import json
import re
import socket
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from typing import Any
from unittest import mock

REPO = repo_root()
TOOL = REPO / "tools" / "final_state_e2e.py"
DOC = REPO / "docs" / "operations" / "final-e2e.md"
SECRET_MARKERS = (
    "-----BEGIN",
    "PRIVATE KEY",
    "OPENSSH PRIVATE",
    "SSH-RSA ",
    "SSH-ED25519 ",
    "GHP_",
    "GHO_",
    "GHS_",
    "GITHUB_PAT_",
    "XOXB-",
    "XOXP-",
    "AKIA",
    "REPLACE_WITH",
)
ABSOLUTE_MARKERS = (
    "/tmp/",
    "/var/folders/",
    "/private/var/",
    "/home/",
    "/users/",
    "appdata\\",
    "file://",
)


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def iter_strings(value: Any):
    if isinstance(value, str):
        yield value
        return
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from iter_strings(item)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            yield from iter_strings(item)


class FinalStateE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.module = load_module("final_state_e2e_under_test", TOOL)
        cls.report = cls.module.run_final_state_e2e()

    def stage(self, report: dict[str, Any], stage_id: str) -> dict[str, Any]:
        return next(
            stage for stage in report["stages"] if stage["id"] == stage_id
        )

    def run_inputs(self, **overrides: Any) -> dict[str, Any]:
        return self.module.run_final_state_e2e(
            self.module.default_inputs(**overrides)
        )

    def test_full_pass_reports_every_stage(self) -> None:
        report = self.report
        self.assertTrue(report["ok"])
        self.assertEqual(report["result"], "passed")
        self.assertFalse(report["network"])
        self.assertFalse(report["secrets"])
        self.assertFalse(report["live_writes"])
        self.assertFalse(report["private_keys"])
        self.assertEqual(report["summary"]["total"], 6)
        self.assertEqual(report["summary"]["passed"], 6)
        self.assertEqual(report["summary"]["failed"], 0)
        self.assertEqual(report["reasons"], [])
        self.assertEqual(
            [stage["id"] for stage in report["stages"]],
            list(self.module.STAGE_IDS),
        )
        for stage in report["stages"]:
            with self.subTest(stage=stage["id"]):
                self.assertEqual(stage["status"], "pass")
                self.assertTrue(stage["ok"])
                self.assertEqual(stage["reasons"], [])
                self.assertRegex(stage["digest"], r"^[0-9a-f]{64}$")
                self.assertTrue(stage["digests"])
        for key in (*self.module.STAGE_IDS, "result"):
            with self.subTest(digest=key):
                self.assertRegex(report["digests"][key], r"^[0-9a-f]{64}$")
        self.assertEqual(
            self.stage(report, "publisher")["evidence"]["signature_verification"],
            "verified",
        )
        self.assertTrue(
            self.stage(report, "publisher")["evidence"]["fake_verifier"]
        )
        self.assertEqual(
            self.stage(report, "verdict")["evidence"]["check_name"],
            "change-harness/verdict",
        )
        self.assertTrue(
            self.stage(report, "ruleset")["evidence"]["audit_ok"]
        )
        self.assertTrue(
            self.stage(report, "ruleset")["evidence"]["diff_ok"]
        )
        self.assertTrue(
            self.stage(report, "activation")["evidence"]["ready"]
        )
        self.assertFalse(
            self.stage(report, "activation")["evidence"]["live_writes"]
        )

    def test_any_stage_failure_blocks_the_result(self) -> None:
        report = self.run_inputs(
            reviewer_verdicts={"adversarial_reviewer": "REJECT"}
        )
        self.assertFalse(report["ok"])
        self.assertEqual(report["result"], "failed")
        reviewers = self.stage(report, "reviewers")
        self.assertFalse(reviewers["ok"])
        self.assertTrue(reviewers["evidence"]["rejections"])
        self.assertFalse(self.stage(report, "publisher")["ok"])
        self.assertFalse(self.stage(report, "verdict")["ok"])
        self.assertTrue(
            any("reviewers" in reason for reason in report["reasons"])
        )
        self.assertEqual(
            report["summary"]["failed"], len(report["stages"]) - 1
        )

    def test_missing_base_ref_evidence_blocks(self) -> None:
        report = self.run_inputs(
            base_ref_report={
                "schema": "change-harness/base-ref-sandbox/v0.1",
                "ok": True,
            }
        )
        self.assertFalse(report["ok"])
        base = self.stage(report, "base-ref")
        self.assertFalse(base["ok"])
        self.assertTrue(
            any("base-ref" in reason for reason in report["reasons"])
        )
        self.assertFalse(self.stage(report, "reviewers")["ok"])
        self.assertFalse(self.stage(report, "publisher")["ok"])
        self.assertFalse(self.stage(report, "verdict")["ok"])

    def test_ruleset_audit_failure_blocks(self) -> None:
        desired = copy.deepcopy(
            self.module._fake_ruleset_plan(self.module.default_inputs())
        )
        desired["rules"] = [
            rule
            for rule in desired["rules"]
            if rule.get("type") != "required_status_checks"
        ]
        report = self.run_inputs(ruleset_desired=desired)
        self.assertFalse(report["ok"])
        ruleset = self.stage(report, "ruleset")
        self.assertFalse(ruleset["ok"])
        self.assertTrue(ruleset["reasons"])
        self.assertFalse(self.stage(report, "activation")["ok"])
        self.assertTrue(
            any("ruleset" in reason for reason in report["reasons"])
        )

    def test_activation_placeholder_blocks(self) -> None:
        reviewers = self.module._reviewer_entries()
        reviewers[0]["principal"] = "REPLACE_WITH_REVIEWER"
        plan = self.module._activation_plan(
            self.module.default_inputs(), reviewers=reviewers
        )
        report = self.run_inputs(activation_plan=plan)
        self.assertFalse(report["ok"])
        activation = self.stage(report, "activation")
        self.assertFalse(activation["ok"])
        self.assertIn("placeholder", " ".join(activation["reasons"]))
        for stage_id in ("base-ref", "reviewers", "publisher", "verdict", "ruleset"):
            with self.subTest(stage=stage_id):
                self.assertTrue(self.stage(report, stage_id)["ok"])

    def test_report_has_no_secret_or_absolute_path(self) -> None:
        text = json.dumps(self.report, sort_keys=True)
        upper = text.upper()
        for marker in SECRET_MARKERS:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, upper)
        self.assertNotIn(str(REPO), text)
        self.assertNotIn(str(Path(tempfile.gettempdir())), text)
        for value in iter_strings(self.report):
            with self.subTest(value=value[:80]):
                self.assertFalse(value.startswith(("/", "\\", "~")))
                self.assertFalse(re.match(r"^[A-Za-z]:[\\/]", value))
                for marker in ABSOLUTE_MARKERS:
                    self.assertNotIn(marker, value.lower())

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
            report = self.module.run_final_state_e2e()
        self.assertTrue(report["ok"])
        self.assertFalse(report["network"])

    def test_report_is_deterministic(self) -> None:
        second = self.module.run_final_state_e2e()
        self.assertEqual(
            json.dumps(self.report, sort_keys=True),
            json.dumps(second, sort_keys=True),
        )
        self.assertEqual(
            self.report["digests"]["result"], second["digests"]["result"]
        )

    def test_cli_json_require_pass(self) -> None:
        passing = copy.deepcopy(self.report)
        with mock.patch.object(
            self.module, "run_final_state_e2e", return_value=passing
        ):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = self.module.main(["--json", "--require-pass"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output.getvalue())["ok"])

        failing = copy.deepcopy(self.report)
        failing["ok"] = False
        failing["result"] = "failed"
        with mock.patch.object(
            self.module, "run_final_state_e2e", return_value=failing
        ):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = self.module.main(["--json", "--require-pass"])
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(output.getvalue())["ok"])

    def test_doc_states_local_limits(self) -> None:
        text = DOC.read_text(encoding="utf-8")
        for needle in (
            "not a live",
            "GitHub",
            "GitLab",
            "root",
            "App",
            "no network",
            "--json --require-pass",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
