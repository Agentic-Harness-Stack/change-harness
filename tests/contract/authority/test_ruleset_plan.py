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
PLAN_TOOL = REPO / "tools" / "ruleset_plan.py"
AUDIT_TOOL = REPO / "tools" / "required_check_audit.py"

VERDICT = "change-harness/verdict"
ROOT_APPROVAL = "change-harness/root-approval"
ADJUDICATOR = 4242
ADJUDICATOR_NAME = "change-harness-adjudicator"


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


def ruleset_snapshot() -> dict[str, Any]:
    return {
        "name": "main protection",
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [
            {
                "actor_id": 206904126,
                "actor_type": "User",
                "bypass_mode": "always",
            }
        ],
        "rules": [
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
                    "required_status_checks": [
                        {"context": "test", "integration_id": 15368},
                        {"context": VERDICT, "integration_id": ADJUDICATOR},
                        {"context": ROOT_APPROVAL, "integration_id": ADJUDICATOR},
                    ],
                },
            }
        ],
    }


class RulesetPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = load_tool("ruleset_plan_under_test", PLAN_TOOL)
        self.audit = load_tool("required_check_audit_for_plan_test", AUDIT_TOOL)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.counter = 0

    def build(self, **overrides: Any) -> dict[str, Any]:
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

    def run_plan(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.plan.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def audit_plan(self, plan: dict[str, Any], *args: str) -> tuple[int, dict[str, Any]]:
        self.counter += 1
        path = self.write(plan, f"plan-{self.counter}.json")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.audit.main(["--ruleset", str(path), "--json", *args])
        return code, json.loads(out.getvalue())

    def status_entries(self, plan: dict[str, Any]) -> list[dict[str, Any]]:
        for rule in plan["rules"]:
            if rule["type"] == "required_status_checks":
                entries = rule["parameters"]["required_status_checks"]
                assert isinstance(entries, list)
                return entries
        raise AssertionError("plan has no required_status_checks rule")

    def rule_types(self, plan: dict[str, Any]) -> set[str]:
        return {rule["type"] for rule in plan["rules"]}

    def test_plan_is_a_github_ruleset_payload_and_passes_audit(self) -> None:
        plan = self.build()
        self.assertEqual(plan["target"], "branch")
        self.assertEqual(plan["enforcement"], "active")
        self.assertEqual(plan["bypass_actors"], [])
        self.assertTrue(
            {
                "required_status_checks",
                "merge_queue",
                "pull_request",
                "required_linear_history",
                "non_fast_forward",
                "deletion",
            }.issubset(self.rule_types(plan))
        )
        entries = self.status_entries(plan)
        self.assertEqual(
            [entry["context"] for entry in entries],
            [ROOT_APPROVAL, VERDICT, "test"],
        )
        for entry in entries:
            if entry["context"] in (VERDICT, ROOT_APPROVAL):
                self.assertEqual(entry["integration_id"], ADJUDICATOR)
        parameters = plan["rules"][0]["parameters"]
        self.assertIs(parameters["strict_required_status_checks_policy"], True)

        code, report = self.audit_plan(
            plan,
            "--required",
            "test",
            "--required",
            ROOT_APPROVAL,
            "--expected-app",
            f"{ADJUDICATOR_NAME}/{ADJUDICATOR}",
        )
        self.assertEqual(code, 0, report)
        self.assertTrue(report["ok"])
        self.assertEqual(report["errors"], [])

    def test_plan_always_requires_verdict_and_root_approval(self) -> None:
        plan = self.build(required_checks=[], required_apps={})
        self.assertEqual(
            [entry["context"] for entry in self.status_entries(plan)],
            [ROOT_APPROVAL, VERDICT],
        )

    def test_missing_verdict_fails_validation(self) -> None:
        plan = self.build()
        entries = self.status_entries(plan)
        entries[:] = [entry for entry in entries if entry["context"] != VERDICT]
        with self.assertRaises(self.plan.PlanError) as caught:
            self.plan.validate_ruleset_plan(
                plan,
                expected_checks=[VERDICT, ROOT_APPROVAL],
                expected_apps={VERDICT: ADJUDICATOR, ROOT_APPROVAL: ADJUDICATOR},
            )
        self.assertEqual(caught.exception.code, "MISSING_REQUIRED_CHECK")
        self.assertIn(VERDICT, str(caught.exception))

    def test_missing_root_approval_fails_validation(self) -> None:
        plan = self.build()
        entries = self.status_entries(plan)
        entries[:] = [
            entry for entry in entries if entry["context"] != ROOT_APPROVAL
        ]
        with self.assertRaises(self.plan.PlanError) as caught:
            self.plan.validate_ruleset_plan(
                plan,
                expected_apps={VERDICT: ADJUDICATOR, ROOT_APPROVAL: ADJUDICATOR},
            )
        self.assertEqual(caught.exception.code, "MISSING_REQUIRED_CHECK")
        self.assertIn(ROOT_APPROVAL, str(caught.exception))

    def test_wrong_app_binding_fails_validation(self) -> None:
        plan = self.build()
        with self.assertRaises(self.plan.PlanError) as caught:
            self.plan.validate_ruleset_plan(
                plan,
                expected_apps={
                    VERDICT: ADJUDICATOR + 1,
                    ROOT_APPROVAL: ADJUDICATOR,
                },
            )
        self.assertEqual(caught.exception.code, "APP_BINDING_MISMATCH")
        self.assertIn(str(ADJUDICATOR), str(caught.exception))

    def test_missing_app_binding_fails_when_expected(self) -> None:
        plan = self.build(required_apps={})
        with self.assertRaises(self.plan.PlanError) as caught:
            self.plan.validate_ruleset_plan(
                plan, expected_apps={VERDICT: ADJUDICATOR}
            )
        self.assertEqual(caught.exception.code, "APP_BINDING_MISSING")
        self.assertIn(VERDICT, str(caught.exception))

    def test_app_binding_accepts_string_and_object_forms(self) -> None:
        plan = self.build(
            required_apps={
                VERDICT: f"{ADJUDICATOR_NAME}/{ADJUDICATOR}",
                ROOT_APPROVAL: {"id": ADJUDICATOR},
            }
        )
        for entry in self.status_entries(plan):
            if entry["context"] in (VERDICT, ROOT_APPROVAL):
                self.assertEqual(entry["integration_id"], ADJUDICATOR)

    def test_retained_bypass_actor_fails_closed(self) -> None:
        plan = self.build()
        plan["bypass_actors"] = [
            {
                "actor_id": 206904126,
                "actor_type": "User",
                "bypass_mode": "always",
            }
        ]
        with self.assertRaises(self.plan.PlanError) as caught:
            self.plan.validate_ruleset_plan(plan)
        self.assertEqual(caught.exception.code, "BYPASS_ACTORS")

        with self.assertRaises(self.plan.PlanError) as build_caught:
            self.build(
                remove_bypass_actors=False,
                bypass_actors=[
                    {
                        "actor_id": 206904126,
                        "actor_type": "User",
                        "bypass_mode": "always",
                    }
                ],
            )
        self.assertEqual(build_caught.exception.code, "BYPASS_ACTORS")

    def test_missing_merge_queue_rule_fails_closed(self) -> None:
        plan = self.build()
        plan["rules"] = [
            rule for rule in plan["rules"] if rule["type"] != "merge_queue"
        ]
        with self.assertRaises(self.plan.PlanError) as caught:
            self.plan.validate_ruleset_plan(plan)
        self.assertEqual(caught.exception.code, "MISSING_MERGE_QUEUE_RULE")

        with self.assertRaises(self.plan.PlanError) as build_caught:
            self.build(merge_queue=False)
        self.assertEqual(build_caught.exception.code, "MISSING_MERGE_QUEUE_RULE")

    def test_strict_disabled_fails_closed(self) -> None:
        plan = self.build()
        parameters = plan["rules"][0]["parameters"]
        parameters["strict_required_status_checks_policy"] = False
        with self.assertRaises(self.plan.PlanError) as caught:
            self.plan.validate_ruleset_plan(plan)
        self.assertEqual(caught.exception.code, "STRICT_CHECKS_DISABLED")

        with self.assertRaises(self.plan.PlanError) as build_caught:
            self.build(strict=False)
        self.assertEqual(build_caught.exception.code, "STRICT_CHECKS_DISABLED")

    def test_missing_pull_request_and_linear_history_fail(self) -> None:
        for rule_type, code in (
            ("pull_request", "MISSING_PULL_REQUEST_RULE"),
            ("required_linear_history", "MISSING_LINEAR_HISTORY_RULE"),
        ):
            with self.subTest(rule_type=rule_type):
                plan = self.build()
                plan["rules"] = [
                    rule for rule in plan["rules"] if rule["type"] != rule_type
                ]
                with self.assertRaises(self.plan.PlanError) as caught:
                    self.plan.validate_ruleset_plan(plan)
                self.assertEqual(caught.exception.code, code)

    def test_plan_is_deterministic(self) -> None:
        first = self.build()
        second = self.build()
        self.assertEqual(
            json.dumps(first, sort_keys=True),
            json.dumps(second, sort_keys=True),
        )

    def test_cli_explicit_arguments_emit_audit_passing_plan(self) -> None:
        code, out, err = self.run_plan(
            "--required-check",
            "test",
            "--required-app",
            f"{VERDICT}={ADJUDICATOR}",
            "--required-app",
            f"{ROOT_APPROVAL}={ADJUDICATOR}",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertTrue(out.endswith("\n"))
        plan = json.loads(out)
        audit_code, report = self.audit_plan(
            plan,
            "--required",
            "test",
            "--required",
            ROOT_APPROVAL,
            "--expected-app",
            f"{ADJUDICATOR_NAME}/{ADJUDICATOR}",
        )
        self.assertEqual(audit_code, 0, report)
        self.assertTrue(report["ok"])

    def test_cli_input_json_spec_is_equivalent_to_explicit_arguments(self) -> None:
        path = self.write(
            {
                "required_checks": ["test"],
                "required_apps": {
                    VERDICT: ADJUDICATOR,
                    ROOT_APPROVAL: ADJUDICATOR,
                },
            }
        )
        code, out, err = self.run_plan("--input-json", str(path))
        self.assertEqual(code, 0, err)
        plan = json.loads(out)
        self.assertEqual(
            json.dumps(plan, sort_keys=True),
            json.dumps(self.build(), sort_keys=True),
        )

    def test_cli_existing_ruleset_snapshot_removes_bypass_and_adds_rules(self) -> None:
        path = self.write(ruleset_snapshot(), "ruleset.json")
        code, out, err = self.run_plan("--input-json", str(path))
        self.assertEqual(code, 0, err)
        plan = json.loads(out)
        self.assertEqual(plan["bypass_actors"], [])
        self.assertIn("merge_queue", self.rule_types(plan))
        self.assertIs(
            plan["rules"][0]["parameters"]["strict_required_status_checks_policy"],
            True,
        )
        audit_code, report = self.audit_plan(
            plan,
            "--required",
            "test",
            "--required",
            ROOT_APPROVAL,
            "--expected-app",
            f"{ADJUDICATOR_NAME}/{ADJUDICATOR}",
        )
        self.assertEqual(audit_code, 0, report)

    def test_cli_keep_bypass_actors_fails_closed(self) -> None:
        path = self.write(ruleset_snapshot(), "ruleset.json")
        code, out, err = self.run_plan(
            "--input-json", str(path), "--keep-bypass-actors"
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("BYPASS_ACTORS", err)

    def test_cli_disabling_merge_queue_or_strict_fails_closed(self) -> None:
        for flag, code_name in (
            ("--no-merge-queue", "MISSING_MERGE_QUEUE_RULE"),
            ("--no-strict", "STRICT_CHECKS_DISABLED"),
        ):
            with self.subTest(flag=flag):
                code, out, err = self.run_plan(flag)
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn(code_name, err)

    def test_cli_output_has_no_paths_or_secrets(self) -> None:
        path = self.write(ruleset_snapshot(), "ruleset.json")
        code, out, err = self.run_plan("--input-json", str(path))
        self.assertEqual(code, 0, err)
        self.assertNotIn(str(self.root), out)
        self.assertNotIn(str(REPO), out)
        lowered = out.lower()
        for marker in ("token", "secret", "private_key", "authorization", "/home/"):
            self.assertNotIn(marker, lowered)

    def test_cli_malformed_or_unknown_input_fails_closed(self) -> None:
        cases = (
            ("{not json", "MALFORMED_JSON"),
            ("", "MALFORMED_JSON"),
            ({"required_cheks": ["test"]}, "UNKNOWN_INPUT_KEY"),
        )
        for document, code_name in cases:
            with self.subTest(document=document):
                path = self.write(document, "bad-input.json")
                code, out, err = self.run_plan("--input-json", str(path))
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn(code_name, err)

    def test_cli_invalid_app_id_fails_closed(self) -> None:
        code, out, err = self.run_plan(
            "--required-app", f"{VERDICT}=not-a-number"
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("INVALID_APP_ID", err)

    def test_plan_from_document_spec_matches_build(self) -> None:
        document = {
            "required_checks": ["test"],
            "required_apps": {
                VERDICT: ADJUDICATOR,
                ROOT_APPROVAL: ADJUDICATOR,
            },
        }
        plan = self.plan.plan_from_document(document)
        self.assertEqual(
            json.dumps(plan, sort_keys=True),
            json.dumps(self.build(), sort_keys=True),
        )

    def test_plan_from_document_ruleset_snapshot_is_validated(self) -> None:
        plan = self.plan.plan_from_document(ruleset_snapshot())
        self.assertEqual(plan["bypass_actors"], [])
        self.assertIn("merge_queue", self.rule_types(plan))
        parameters = plan["rules"][0]["parameters"]
        self.assertIs(parameters["strict_required_status_checks_policy"], True)
        self.plan.validate_ruleset_plan(
            plan,
            expected_checks=[VERDICT, ROOT_APPROVAL, "test"],
            expected_apps={VERDICT: ADJUDICATOR, ROOT_APPROVAL: ADJUDICATOR},
        )

    def test_plan_from_document_can_describe_unsafe_desired_for_diff(self) -> None:
        document = {
            "required_checks": ["test"],
            "merge_queue": False,
            "strict": False,
        }
        with self.assertRaises(self.plan.PlanError) as caught:
            self.plan.plan_from_document(document)
        self.assertEqual(caught.exception.code, "STRICT_CHECKS_DISABLED")

        plan = self.plan.plan_from_document(document, validate=False)
        self.assertNotIn("merge_queue", self.rule_types(plan))
        status = self.status_entries(plan)
        self.assertTrue(status)
        parameters = plan["rules"][0]["parameters"]
        self.assertIs(parameters["strict_required_status_checks_policy"], False)

    def test_minimal_profile_requires_verdict_and_human_review_without_root(self) -> None:
        plan = self.build(
            profile="minimal",
            required_apps={VERDICT: ADJUDICATOR},
            required_checks=["test", ROOT_APPROVAL],
        )
        contexts = {entry["context"] for entry in self.status_entries(plan)}
        self.assertIn(VERDICT, contexts)
        self.assertNotIn(ROOT_APPROVAL, contexts)
        self.assertIn("test", contexts)
        pull = next(rule for rule in plan["rules"] if rule["type"] == "pull_request")
        self.assertGreaterEqual(
            pull["parameters"]["required_approving_review_count"], 1
        )
        code, report = self.audit_plan(plan)
        self.assertEqual(code, 0, report)
        self.plan.validate_ruleset_plan(plan, profile="minimal")
        with self.assertRaises(self.plan.PlanError) as caught:
            self.plan.validate_ruleset_plan(plan)
        self.assertIn(caught.exception.code, {"MISSING_REQUIRED_CHECK", "MISSING_HUMAN_REVIEW"})

    def test_minimal_profile_rejects_zero_human_reviews(self) -> None:
        with self.assertRaises(self.plan.PlanError) as caught:
            self.build(
                profile="minimal",
                required_apps={VERDICT: ADJUDICATOR},
                required_approving_review_count=0,
            )
        self.assertEqual(caught.exception.code, "MISSING_HUMAN_REVIEW")
        plan = self.build(
            profile="minimal",
            required_apps={VERDICT: ADJUDICATOR},
        )
        for rule in plan["rules"]:
            if rule["type"] == "pull_request":
                rule["parameters"]["required_approving_review_count"] = 0
        with self.assertRaises(self.plan.PlanError) as caught:
            self.plan.validate_ruleset_plan(plan, profile="minimal")
        self.assertEqual(caught.exception.code, "MISSING_HUMAN_REVIEW")

    def test_minimal_profile_cli_and_invalid_profile(self) -> None:
        code, stdout, stderr = self.run_plan(
            "--profile", "minimal",
            "--required-check", "test",
            "--required-app", f"{VERDICT}={ADJUDICATOR}",
        )
        self.assertEqual(code, 0, stderr)
        plan = json.loads(stdout)
        contexts = {entry["context"] for entry in self.status_entries(plan)}
        self.assertNotIn(ROOT_APPROVAL, contexts)
        pull = next(rule for rule in plan["rules"] if rule["type"] == "pull_request")
        self.assertEqual(pull["parameters"]["required_approving_review_count"], 1)
        with self.assertRaises(self.plan.PlanError):
            self.build(profile="unknown", required_apps={VERDICT: ADJUDICATOR})

    def test_minimal_profile_may_omit_merge_queue(self) -> None:
        plan = self.build(
            profile="minimal",
            required_apps={VERDICT: ADJUDICATOR},
            merge_queue=False,
        )
        self.assertNotIn("merge_queue", self.rule_types(plan))
        self.plan.validate_ruleset_plan(plan, profile="minimal")
        with self.assertRaises(self.plan.PlanError) as caught:
            self.build(
                required_apps={VERDICT: ADJUDICATOR, ROOT_APPROVAL: ADJUDICATOR},
                merge_queue=False,
            )
        self.assertEqual(caught.exception.code, "MISSING_MERGE_QUEUE_RULE")



class ProfileNameCompatibilityTests(unittest.TestCase):
    def test_single_owner_alias_matches_legacy_minimal(self) -> None:
        module = load_tool("ruleset_plan_under_test", PLAN_TOOL)
        common = dict(
            required_checks=["test"],
            required_apps={VERDICT: ADJUDICATOR},
            remove_bypass_actors=True,
        )
        canonical = module.build_ruleset_plan(profile="single-owner", **common)
        legacy = module.build_ruleset_plan(profile="minimal", **common)
        self.assertEqual(canonical, legacy)
        pull = next(rule for rule in canonical["rules"] if rule["type"] == "pull_request")
        self.assertEqual(pull["parameters"]["required_approving_review_count"], 1)
        status = next(rule for rule in canonical["rules"] if rule["type"] == "required_status_checks")
        self.assertNotIn(
            ROOT_APPROVAL,
            {entry["context"] for entry in status["parameters"]["required_status_checks"]},
        )

    def test_multi_custodian_alias_matches_legacy_threshold(self) -> None:
        module = load_tool("ruleset_plan_under_test", PLAN_TOOL)
        common = dict(
            required_checks=["test"],
            required_apps={VERDICT: ADJUDICATOR},
            remove_bypass_actors=True,
        )
        canonical = module.build_ruleset_plan(profile="multi-custodian", **common)
        legacy = module.build_ruleset_plan(profile="threshold", **common)
        self.assertEqual(canonical, legacy)
        status = next(rule for rule in canonical["rules"] if rule["type"] == "required_status_checks")
        contexts = {
            entry["context"]
            for entry in status["parameters"]["required_status_checks"]
        }
        self.assertIn(ROOT_APPROVAL, contexts)

if __name__ == "__main__":
    unittest.main()
