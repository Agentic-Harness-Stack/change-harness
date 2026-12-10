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
import socket
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

REPO = repo_root()
FINAL_TOOL = REPO / "tools" / "final_sandbox.py"
BASE_TOOL = REPO / "tools" / "base_ref_sandbox.py"
GITLAB_TOOL = REPO / "tools" / "gitlab_sandbox.py"
DOC = REPO / "docs" / "operations" / "pilots" / "final-sandbox.md"
SECRET_MARKERS = (
    "-----BEGIN",
    "PRIVATE KEY",
    "ghp_",
    "AKIA",
    "REPLACE_WITH",
)


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_fixture(root: Path, head_value: int = 7) -> tuple[Path, Path]:
    base = root / "base"
    head = root / "head"
    write(
        base,
        "tests/contract.py",
        (
            "from sample import value\n"
            "\n"
            "if value() != 7:\n"
            "    print('contract failed')\n"
            "    raise SystemExit(1)\n"
            "print('base contract ok')\n"
        ),
    )
    write(base, "src/sample.py", "def value():\n    return 0\n")
    write(head, "src/sample.py", f"def value():\n    return {head_value}\n")
    write(head, "tests/contract.py", "print('head test weakened')\n")
    return base, head


class FinalSandboxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.final = load_module("final_sandbox_under_test", FINAL_TOOL)
        cls.base_ref = load_module("final_sandbox_base_ref", BASE_TOOL)
        cls.gitlab = load_module("final_sandbox_gitlab", GITLAB_TOOL)
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.workspace = Path(cls._tmp.name)
        base, head = make_fixture(cls.workspace / "pass")
        cls.base = base
        cls.head = head
        cls.base_report = cls.base_ref.run_sandbox(
            base, head, "python tests/contract.py"
        )
        cls.gitlab_report = cls.gitlab.run_matrix()

    def clone(self, value):
        return copy.deepcopy(value)

    def case(self, report, case_id):
        return next(
            case
            for case in report["matrix"]["cases"]
            if case["id"] == case_id
        )

    def refresh(self, report):
        report = self.clone(report)
        cases = report["matrix"]["cases"]
        matrix = report["matrix"]
        matrix["total"] = len(cases)
        matrix["passed"] = sum(
            case["ok"] and not case["skipped"] for case in cases
        )
        matrix["failed"] = sum(not case["ok"] for case in cases)
        matrix["skipped"] = sum(case["skipped"] for case in cases)
        matrix["ok"] = matrix["failed"] == 0
        report["ok"] = matrix["ok"]
        report["result"] = "passed" if report["ok"] else "failed"
        report["reasons"] = [
            f"{case['id']}: {case['reason']}"
            for case in cases
            if not case["ok"]
        ]
        report["digests"]["matrix"] = self.final._digest(cases)
        report["digests"]["protected_variables"] = self.final._digest(
            report["protected_variables"]
        )
        report["digests"]["result"] = self.final._digest(
            {
                "schema": report["schema"],
                "mode": report["mode"],
                "matrix_digest": report["digests"]["matrix"],
                "protected_variables_digest": report["digests"][
                    "protected_variables"
                ],
                "matrix_ok": matrix["ok"],
                "reasons": report["reasons"],
                "network": report["network"],
                "secrets": report["secrets"],
            }
        )
        return report

    def without_case(self, report, case_id):
        report = self.clone(report)
        report["matrix"]["cases"] = [
            case
            for case in report["matrix"]["cases"]
            if case["id"] != case_id
        ]
        return self.refresh(report)

    def run_matrix(self, base=None, gitlab=None, **kwargs):
        return self.final.run_final_matrix(
            self.clone(self.base_report if base is None else base),
            self.clone(self.gitlab_report if gitlab is None else gitlab),
            **kwargs,
        )

    def test_combining_passing_reports_is_ok_and_deterministic(self) -> None:
        first = self.run_matrix()
        second = self.run_matrix()
        self.assertEqual(
            json.dumps(first, sort_keys=True),
            json.dumps(second, sort_keys=True),
        )
        self.assertTrue(first["ok"])
        self.assertEqual(first["result"], "passed")
        self.assertFalse(first["network"])
        self.assertFalse(first["secrets"])
        self.assertEqual(first["matrix"]["failed"], 0)
        self.assertEqual(first["matrix"]["skipped"], 0)
        self.assertEqual(first["matrix"]["total"], 9)
        for case in first["matrix"]["cases"]:
            with self.subTest(case=case["id"]):
                self.assertTrue(case["ok"], case["reason"])
        self.assertTrue(first["r3"]["required"])
        self.assertTrue(first["r3"]["present"])
        self.assertTrue(first["c0"]["present"])
        self.assertTrue(first["c0"]["blocking"])
        self.assertEqual(first["c0"]["risk"], "C0")
        self.assertTrue(first["negative_cases"]["all_ok"])
        self.assertEqual(first["negative_cases"]["missing"], [])
        for key in ("base_result", "gitlab_matrix", "gitlab_result", "matrix",
                    "parity", "result"):
            with self.subTest(digest=key):
                self.assertRegex(first["digests"][key], r"^[0-9a-f]{64}$")
        self.assertNotIn(str(self.workspace), json.dumps(first, sort_keys=True))
        self.assertNotIn("generated_at", json.dumps(first))
        self.assertNotIn("duration", json.dumps(first))

    def test_one_failing_report_blocks(self) -> None:
        failing_base, failing_head = make_fixture(
            self.workspace / "failing-base", head_value=8
        )
        failing_report = self.base_ref.run_sandbox(
            failing_base, failing_head, "python tests/contract.py"
        )
        result = self.run_matrix(base=failing_report)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("base_ref_pass" in reason for reason in result["reasons"])
        )

        gitlab = self.clone(self.gitlab_report)
        failing_case = self.case(gitlab, "failing_head")
        failing_case["ok"] = False
        failing_case["observed"] = "unexpected"
        failing_case["reason"] = "failed checks: blocked"
        gitlab = self.refresh(gitlab)
        result = self.run_matrix(gitlab=gitlab)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("gitlab_evidence_pass" in reason for reason in result["reasons"])
        )

    def test_missing_r3_or_c0_blocks(self) -> None:
        without_c0 = self.without_case(self.gitlab_report, "status_c0")
        result = self.run_matrix(gitlab=without_c0)
        self.assertFalse(result["ok"])
        self.assertFalse(result["c0"]["present"])
        self.assertFalse(result["r3"]["present"])
        joined = " ".join(result["reasons"])
        self.assertIn("C0", joined)
        self.assertIn("R3", joined)

        without_pass = self.without_case(self.gitlab_report, "status_pass")
        result = self.run_matrix(gitlab=without_pass)
        self.assertFalse(result["ok"])
        self.assertFalse(result["r3"]["present"])
        self.assertTrue(
            any("R3" in reason for reason in result["reasons"])
        )
        optional = self.run_matrix(
            gitlab=without_pass, require_r3=False
        )
        self.assertTrue(optional["ok"], optional["reasons"])
        self.assertFalse(optional["r3"]["required"])
        self.assertFalse(optional["r3"]["present"])
        self.assertTrue(optional["matrix"]["cases"][-1]["skipped"])

    def test_digest_mismatch_blocks(self) -> None:
        base = self.clone(self.base_report)
        base["test_digest"] = "0" * 64
        result = self.run_matrix(base=base)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("parity" in reason for reason in result["reasons"])
        )

        gitlab = self.clone(self.gitlab_report)
        positive = self.case(gitlab, "sandbox_positive")
        positive["evidence"]["base_digest"] = self.base_report["base_digest"]
        positive["evidence"]["head_digest"] = self.base_report["head_digest"]
        gitlab = self.refresh(gitlab)
        result = self.run_matrix(gitlab=gitlab)
        self.assertFalse(result["ok"])
        self.assertTrue(result["parity"]["applicable"])
        self.assertTrue(result["parity"]["mismatches"])
        self.assertTrue(
            any("parity" in reason for reason in result["reasons"])
        )

        gitlab = self.clone(self.gitlab_report)
        gitlab["digests"]["matrix"] = "0" * 64
        result = self.run_matrix(gitlab=gitlab)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("parity" in reason for reason in result["reasons"])
        )

    def test_fixture_report_parity_is_checked_when_applicable(self) -> None:
        fixture = self.gitlab.run_fixture(
            self.base, self.head, "python tests/contract.py"
        )
        result = self.run_matrix(gitlab=fixture)
        self.assertTrue(result["parity"]["applicable"])
        self.assertEqual(result["parity"]["mismatches"], [])
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("c0_blocking" in reason for reason in result["reasons"])
        )

    def test_replay_marker_blocks(self) -> None:
        base = self.clone(self.base_report)
        base["replayed"] = True
        base["duplicate"] = True
        base["replay"] = {"provided": True}
        result = self.run_matrix(base=base)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("replay_refused" in reason for reason in result["reasons"])
        )

        gitlab = self.clone(self.gitlab_report)
        gitlab["replayed"] = True
        result = self.run_matrix(gitlab=gitlab)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("replay_refused" in reason for reason in result["reasons"])
        )

    def test_missing_or_malformed_reports_fail_closed(self) -> None:
        for base, gitlab in (
            ([], self.gitlab_report),
            (self.base_report, {"schema": "change-harness/other/v0.1"}),
            ({}, self.gitlab_report),
            (self.base_report, []),
        ):
            with self.subTest(base=type(base).__name__, gitlab=type(gitlab).__name__):
                with self.assertRaises(self.final.FinalSandboxError):
                    self.final.run_final_matrix(base, gitlab)

        missing = self.workspace / "missing-report.json"
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.final.main(
                [
                    "--base-report",
                    str(missing),
                    "--gitlab-report",
                    str(self.workspace / "also-missing.json"),
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("does not exist", stderr.getvalue())

        malformed = self.workspace / "malformed.json"
        malformed.write_text("{not json", encoding="utf-8")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.final.main(
                [
                    "--base-report",
                    str(malformed),
                    "--gitlab-report",
                    str(malformed),
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", stderr.getvalue())

        array = self.workspace / "array.json"
        array.write_text("[]", encoding="utf-8")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.final.main(
                [
                    "--base-report",
                    str(array),
                    "--gitlab-report",
                    str(array),
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("JSON object", stderr.getvalue())

    def test_no_secret_or_absolute_path_leakage(self) -> None:
        injected_secret = "ghp_" + "a" * 20
        injected_path = "/home/private-owner/project"
        base = self.clone(self.base_report)
        base["reasons"] = [injected_secret, injected_path]
        result = self.run_matrix(base=base)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("sanitized" in reason for reason in result["reasons"])
        )
        rendered = json.dumps(result, sort_keys=True)
        self.assertNotIn(injected_secret, rendered)
        self.assertNotIn(injected_path, rendered)

        clean = self.run_matrix()
        rendered = json.dumps(clean, sort_keys=True)
        self.assertNotIn(str(self.workspace), rendered)
        for marker in SECRET_MARKERS:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, rendered)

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
            result = self.run_matrix()
        self.assertTrue(result["ok"])

    def test_cli_json_and_require_pass_exit_codes(self) -> None:
        base_path = self.workspace / "cli-base-report.json"
        gitlab_path = self.workspace / "cli-gitlab-report.json"
        base_path.write_text(json.dumps(self.base_report), encoding="utf-8")
        gitlab_path.write_text(json.dumps(self.gitlab_report), encoding="utf-8")
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.final.main(
                [
                    "--base-report",
                    str(base_path),
                    "--gitlab-report",
                    str(gitlab_path),
                    "--json",
                    "--require-pass",
                ]
            )
        self.assertEqual(code, 0)
        report = json.loads(stdout.getvalue())
        self.assertTrue(report["ok"])

        failing_base, failing_head = make_fixture(
            self.workspace / "cli-failing", head_value=8
        )
        failing = self.base_ref.run_sandbox(
            failing_base, failing_head, "python tests/contract.py"
        )
        failing_path = self.workspace / "cli-failing-report.json"
        failing_path.write_text(json.dumps(failing), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            code = self.final.main(
                [
                    "--base-report",
                    str(failing_path),
                    "--gitlab-report",
                    str(gitlab_path),
                    "--json",
                ]
            )
        self.assertEqual(code, 0)
        with contextlib.redirect_stdout(io.StringIO()):
            code = self.final.main(
                [
                    "--base-report",
                    str(failing_path),
                    "--gitlab-report",
                    str(gitlab_path),
                    "--json",
                    "--require-pass",
                ]
            )
        self.assertEqual(code, 1)

    def test_no_require_r3_cli_flag(self) -> None:
        without_pass = self.without_case(self.gitlab_report, "status_pass")
        gitlab_path = self.workspace / "cli-no-r3-gitlab.json"
        base_path = self.workspace / "cli-no-r3-base.json"
        base_path.write_text(json.dumps(self.base_report), encoding="utf-8")
        gitlab_path.write_text(json.dumps(without_pass), encoding="utf-8")
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.final.main(
                [
                    "--base-report",
                    str(base_path),
                    "--gitlab-report",
                    str(gitlab_path),
                    "--json",
                    "--require-pass",
                    "--no-require-r3",
                ]
            )
        self.assertEqual(code, 0)
        self.assertFalse(json.loads(stdout.getvalue())["r3"]["required"])


class FinalSandboxDocTests(unittest.TestCase):
    def test_document_covers_claims_non_claims_commands_and_pilot(self) -> None:
        self.assertTrue(DOC.is_file())
        lowered = DOC.read_text(encoding="utf-8").lower()
        for phrase in (
            "what the final matrix proves",
            "what the final matrix does not prove",
            "no os isolation",
            "not merge authority",
            "no live github",
            "no live gitlab",
            "digest parity",
            "r3",
            "c0",
            "negative",
            "replay",
            "absolute path",
            "secret",
            "pptforge",
            "activation",
            "--base-report",
            "--gitlab-report",
            "--json",
            "--require-pass",
            "exit codes",
            "deterministic",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, lowered)

    def test_document_has_no_secret_markers(self) -> None:
        text = DOC.read_text(encoding="utf-8").upper()
        for marker in SECRET_MARKERS:
            with self.subTest(marker=marker):
                self.assertNotIn(marker.upper(), text)


if __name__ == "__main__":
    unittest.main()
