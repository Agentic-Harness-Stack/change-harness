from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO = repo_root()
DIFF_TOOL = REPO / "tools" / "ruleset_diff.py"
PLAN_TOOL = REPO / "tools" / "ruleset_plan.py"
AUDIT_TOOL = REPO / "tools" / "required_check_audit.py"

VERDICT = "change-harness/verdict"
ROOT_APPROVAL = "change-harness/root-approval"
ADJUDICATOR = 4242
ADJUDICATOR_NAME = "change-harness-adjudicator"
ACTIONS_APP = 15368


def load_tool(name: str, path: Path) -> Any:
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
        sys.modules.pop(spec.name, None)
    return module


def safe_checks() -> list[dict[str, Any]]:
    return [
        {"context": "test", "integration_id": ACTIONS_APP},
        {"context": VERDICT, "integration_id": ADJUDICATOR},
        {"context": ROOT_APPROVAL, "integration_id": ADJUDICATOR},
    ]


def ruleset(
    *,
    checks: list[dict[str, Any]] | None = None,
    strict: bool = True,
    merge_queue: bool = True,
    bypass_actors: list[dict[str, Any]] | None = None,
    enforcement: str = "active",
) -> dict[str, Any]:
    rules: list[dict[str, Any]] = [
        {
            "type": "required_status_checks",
            "parameters": {
                "strict_required_status_checks_policy": strict,
                "required_status_checks": safe_checks()
                if checks is None
                else checks,
            },
        },
        {"type": "pull_request", "parameters": {}},
        {"type": "required_linear_history"},
        {"type": "non_fast_forward"},
        {"type": "deletion"},
    ]
    if merge_queue:
        rules.insert(
            1,
            {
                "type": "merge_queue",
                "parameters": {
                    "grouping_strategy": "ALLGREEN",
                    "merge_method": "SQUASH",
                },
            },
        )
    return {
        "name": "main protection",
        "target": "branch",
        "enforcement": enforcement,
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [] if bypass_actors is None else bypass_actors,
        "rules": rules,
    }


class RulesetDiffTests(unittest.TestCase):
    def setUp(self) -> None:
        self.diff = load_tool("ruleset_diff_under_test", DIFF_TOOL)
        self.plan = load_tool("ruleset_plan_for_diff_test", PLAN_TOOL)
        self.audit = load_tool("required_check_audit_for_diff_test", AUDIT_TOOL)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.counter = 0

    def build_plan(self, **overrides: Any) -> dict[str, Any]:
        arguments: dict[str, Any] = {
            "required_checks": ["test"],
            "required_apps": {VERDICT: ADJUDICATOR, ROOT_APPROVAL: ADJUDICATOR},
            "remove_bypass_actors": True,
        }
        arguments.update(overrides)
        return self.plan.build_ruleset_plan(**arguments)

    def write(self, document: Any, name: str = "input.json") -> Path:
        path = self.root / name
        if isinstance(document, str):
            path.write_text(document, encoding="utf-8")
        else:
            path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def run_diff(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.diff.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def audit_document(
        self, document: dict[str, Any], *args: str
    ) -> tuple[int, dict[str, Any]]:
        self.counter += 1
        path = self.write(document, f"audit-{self.counter}.json")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.audit.main(["--ruleset", str(path), "--json", *args])
        return code, json.loads(out.getvalue())

    def codes(self, report: dict[str, Any]) -> list[str]:
        return [finding["code"] for finding in report["unsafe"]]

    def test_current_missing_checks_is_reported_and_desired_passes_audit(self) -> None:
        current = ruleset(
            checks=[{"context": "test", "integration_id": ACTIONS_APP}],
            strict=False,
            merge_queue=False,
            bypass_actors=[
                {
                    "actor_id": 206904126,
                    "actor_type": "User",
                    "bypass_mode": "always",
                }
            ],
        )
        desired = self.build_plan()

        report = self.diff.diff_ruleset(current, desired)

        self.assertTrue(report["ok"], report)
        self.assertEqual(
            {entry["name"] for entry in report["added_checks"]},
            {ROOT_APPROVAL, VERDICT},
        )
        self.assertEqual(report["removed_checks"], [])
        self.assertEqual(report["merge_queue"]["added"], True)
        self.assertTrue(report["strict_policy"]["changed"])
        self.assertFalse(report["strict_policy"]["disabled"])
        self.assertEqual(
            [actor["actor_id"] for actor in report["bypass_actors"]["removed"]],
            [206904126],
        )
        self.assertEqual(report["unsafe"], [])
        self.assertTrue(report["desired_audit"]["ok"], report["desired_audit"])

        audit_code, audit_report = self.audit_document(
            desired,
            "--required",
            "test",
            "--required",
            ROOT_APPROVAL,
            "--expected-app",
            f"{ADJUDICATOR_NAME}/{ADJUDICATOR}",
        )
        self.assertEqual(audit_code, 0, audit_report)
        self.assertTrue(audit_report["ok"])

    def test_removing_verdict_and_root_approval_is_unsafe(self) -> None:
        current = ruleset()
        desired = ruleset(checks=[{"context": "test", "integration_id": ACTIONS_APP}])

        report = self.diff.diff_ruleset(current, desired)

        self.assertFalse(report["ok"])
        self.assertIn("UNSAFE_REMOVE_VERDICT", self.codes(report))
        self.assertIn("UNSAFE_REMOVE_ROOT_APPROVAL", self.codes(report))
        self.assertEqual(
            {entry["name"] for entry in report["removed_checks"]},
            {ROOT_APPROVAL, VERDICT},
        )
        self.assertFalse(report["desired_audit"]["ok"])
        self.assertIn(
            "MISSING_REQUIRED_CHECK",
            [finding["code"] for finding in report["desired_audit"]["errors"]],
        )

    def test_adding_bypass_actor_is_unsafe(self) -> None:
        current = ruleset()
        desired = ruleset(
            bypass_actors=[
                {
                    "actor_id": 206904126,
                    "actor_type": "User",
                    "bypass_mode": "always",
                }
            ]
        )

        report = self.diff.diff_ruleset(current, desired)

        self.assertFalse(report["ok"])
        self.assertIn("UNSAFE_ADD_BYPASS_ACTOR", self.codes(report))
        self.assertEqual(
            [actor["actor_id"] for actor in report["bypass_actors"]["added"]],
            [206904126],
        )
        self.assertTrue(
            any("206904126" in finding["message"] for finding in report["unsafe"])
        )

    def test_app_binding_drift_is_unsafe(self) -> None:
        current = ruleset()
        drifted = safe_checks()
        drifted[1]["integration_id"] = ADJUDICATOR + 1
        desired = ruleset(checks=drifted)

        report = self.diff.diff_ruleset(current, desired)

        self.assertFalse(report["ok"])
        self.assertIn("UNSAFE_APP_BINDING_DRIFT", self.codes(report))
        changed = {
            entry["check"] for entry in report["apps"]["changed"]
        }
        self.assertIn(VERDICT, changed)
        self.assertEqual(
            [entry["name"] for entry in report["changed_checks"]], [VERDICT]
        )
        self.assertFalse(report["desired_audit"]["ok"])

    def test_disabling_strict_checks_is_unsafe(self) -> None:
        current = ruleset(strict=True)
        desired = ruleset(strict=False)

        report = self.diff.diff_ruleset(current, desired)

        self.assertFalse(report["ok"])
        self.assertIn("UNSAFE_STRICT_CHECKS_DISABLED", self.codes(report))
        self.assertTrue(report["strict_policy"]["disabled"])
        self.assertFalse(report["strict_policy"]["desired"])

    def test_removing_merge_queue_is_unsafe(self) -> None:
        current = ruleset(merge_queue=True)
        desired = ruleset(merge_queue=False)

        report = self.diff.diff_ruleset(current, desired)

        self.assertFalse(report["ok"])
        self.assertIn("UNSAFE_MERGE_QUEUE_REMOVED", self.codes(report))
        self.assertTrue(report["merge_queue"]["removed"])
        self.assertFalse(report["merge_queue"]["desired"])

    def test_enforcement_regression_is_unsafe(self) -> None:
        current = ruleset(enforcement="active")
        desired = ruleset(enforcement="evaluate")

        report = self.diff.diff_ruleset(current, desired)

        self.assertFalse(report["ok"])
        self.assertIn("UNSAFE_ENFORCEMENT_INACTIVE", self.codes(report))
        self.assertTrue(report["enforcement"]["changed"])
        self.assertEqual(report["enforcement"]["desired"], "evaluate")

    def test_desired_plan_spec_is_accepted(self) -> None:
        current = ruleset(
            checks=[{"context": "test", "integration_id": ACTIONS_APP}],
            strict=False,
            merge_queue=False,
        )
        desired_spec = {
            "required_checks": ["test"],
            "required_apps": {
                VERDICT: ADJUDICATOR,
                ROOT_APPROVAL: ADJUDICATOR,
            },
        }

        report = self.diff.diff_ruleset(current, desired_spec)

        self.assertTrue(report["ok"], report)
        self.assertEqual(
            {entry["name"] for entry in report["added_checks"]},
            {ROOT_APPROVAL, VERDICT},
        )
        self.assertTrue(report["desired_audit"]["ok"])

    def test_expected_app_override_checks_desired_binding(self) -> None:
        current = ruleset(
            checks=[{"context": "test", "integration_id": ACTIONS_APP}],
            strict=False,
            merge_queue=False,
        )
        desired = self.build_plan(required_apps={})

        report = self.diff.diff_ruleset(
            current,
            desired,
            expected_app=f"{ADJUDICATOR_NAME}/{ADJUDICATOR}",
        )

        self.assertFalse(report["ok"])
        codes = [
            finding["code"] for finding in report["desired_audit"]["errors"]
        ]
        self.assertIn("APP_BINDING_MISSING", codes)

    def test_expected_app_override_accepts_object_and_passes(self) -> None:
        current = ruleset(
            checks=[{"context": "test", "integration_id": ACTIONS_APP}],
            strict=False,
            merge_queue=False,
        )
        desired = self.build_plan()

        report = self.diff.diff_ruleset(
            current,
            desired,
            expected_app={"name": ADJUDICATOR_NAME, "app_id": ADJUDICATOR},
        )

        self.assertTrue(report["ok"], report)
        self.assertTrue(report["desired_audit"]["ok"])

    def test_invalid_expected_app_override_is_rejected(self) -> None:
        with self.assertRaises(self.diff.DiffError) as caught:
            self.diff.diff_ruleset(
                ruleset(), ruleset(), expected_app="not-an-app-id"
            )
        self.assertEqual(caught.exception.code, "INVALID_EXPECTED_APP")

    def test_unsafe_plan_spec_is_still_diffed(self) -> None:
        current = ruleset()
        desired_spec = {
            "required_checks": ["test"],
            "required_apps": {
                VERDICT: ADJUDICATOR,
                ROOT_APPROVAL: ADJUDICATOR,
            },
            "strict": False,
            "merge_queue": False,
        }

        report = self.diff.diff_ruleset(current, desired_spec)

        self.assertFalse(report["ok"])
        self.assertIn("UNSAFE_STRICT_CHECKS_DISABLED", self.codes(report))
        self.assertIn("UNSAFE_MERGE_QUEUE_REMOVED", self.codes(report))

    def test_malformed_or_missing_input_fails_closed(self) -> None:
        desired = self.write(ruleset(), "desired.json")
        missing = self.root / "missing.json"
        malformed = self.write("{not json", "malformed.json")
        non_object = self.write([1, 2, 3], "list.json")
        unknown_spec = self.write(
            {"required_checks": ["test"], "required_cheks": ["test"]},
            "unknown.json",
        )

        cases = (
            (str(missing), str(desired), "CURRENT_UNREADABLE"),
            (str(malformed), str(desired), "MALFORMED_JSON"),
            (str(desired), str(malformed), "MALFORMED_JSON"),
            (str(non_object), str(desired), "MALFORMED_INPUT"),
            (str(desired), str(unknown_spec), "UNKNOWN_INPUT_KEY"),
            (str(desired), str(missing), "DESIRED_UNREADABLE"),
        )
        for current, wanted, code_name in cases:
            with self.subTest(current=current, wanted=wanted, code=code_name):
                code, out, err = self.run_diff(
                    "--current", current, "--desired", wanted, "--json"
                )
                self.assertEqual(code, 1, err)
                self.assertEqual(err, "")
                report = json.loads(out)
                self.assertFalse(report["ok"])
                self.assertIn(
                    code_name,
                    [finding["code"] for finding in report["errors"]],
                )

    def test_unknown_current_key_is_not_a_plan_spec(self) -> None:
        current = {"required_cheks": ["test"]}
        desired = ruleset()
        with self.assertRaises(self.diff.DiffError) as caught:
            self.diff.diff_ruleset(current, desired)
        self.assertEqual(caught.exception.code, "MALFORMED_RULESET")

    def test_cli_json_is_deterministic_and_path_free(self) -> None:
        current = self.write(ruleset(), "current.json")
        desired = self.write(self.build_plan(), "desired.json")
        args = (
            "--current",
            str(current),
            "--desired",
            str(desired),
            "--json",
        )
        first_code, first, first_err = self.run_diff(*args)
        second_code, second, second_err = self.run_diff(*args)
        self.assertEqual(first_code, 0, first_err)
        self.assertEqual(second_code, 0, second_err)
        self.assertEqual(first, second)
        self.assertTrue(first.endswith("\n"))
        self.assertNotIn(str(self.root), first)
        self.assertNotIn(str(REPO), first)
        lowered = first.lower()
        for marker in ("token", "secret", "private_key", "authorization", "/home/"):
            self.assertNotIn(marker, lowered)
        report = json.loads(first)
        self.assertEqual(report["schema"], "change-harness/ruleset-diff/v0.1")
        self.assertTrue(report["ok"])

    def test_cli_text_output_reports_unsafe_changes(self) -> None:
        current = self.write(ruleset(), "current.json")
        desired = self.write(
            ruleset(checks=[{"context": "test", "integration_id": ACTIONS_APP}]),
            "desired.json",
        )
        code, out, err = self.run_diff(
            "--current", str(current), "--desired", str(desired)
        )
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        self.assertIn("ruleset diff: FAIL", out)
        self.assertIn("UNSAFE_REMOVE_VERDICT", out)
        self.assertNotIn(str(self.root), out)


if __name__ == "__main__":
    unittest.main()
