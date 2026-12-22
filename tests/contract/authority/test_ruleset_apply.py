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
from typing import Any
from unittest import mock

REPO = repo_root()
APPLY_TOOL = REPO / "scripts" / "ops" / "ruleset_apply.py"
PLAN_TOOL = REPO / "tools" / "ruleset_plan.py"
AUDIT_TOOL = REPO / "tools" / "required_check_audit.py"
DIFF_TOOL = REPO / "tools" / "ruleset_diff.py"

VERDICT = "change-harness/verdict"
ROOT_APPROVAL = "change-harness/root-approval"
ADJUDICATOR = 4242
ADJUDICATOR_NAME = "change-harness-adjudicator"
ACTIONS_APP = 15368
RULESET_ID = 27826412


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


def ruleset(
    *,
    checks: list[dict[str, Any]] | None = None,
    strict: bool = False,
    merge_queue: bool = False,
    bypass_actors: list[dict[str, Any]] | None = None,
    enforcement: str = "active",
) -> dict[str, Any]:
    rules: list[dict[str, Any]] = [
        {
            "type": "required_status_checks",
            "parameters": {
                "strict_required_status_checks_policy": strict,
                "required_status_checks": checks
                if checks is not None
                else [{"context": "test", "integration_id": ACTIONS_APP}],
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
    document: dict[str, Any] = {
        "id": RULESET_ID,
        "name": "main protection",
        "target": "branch",
        "source": "Agentic-Harness-Stack/change-harness",
        "enforcement": enforcement,
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": []
        if bypass_actors is None
        else bypass_actors,
        "rules": rules,
    }
    return document


def risky_current() -> dict[str, Any]:
    return ruleset(
        bypass_actors=[
            {
                "actor_id": 206904126,
                "actor_type": "User",
                "bypass_mode": "always",
            }
        ]
    )


class RulesetApplyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.apply = load_tool("ruleset_apply_under_test", APPLY_TOOL)
        self.plan = load_tool("ruleset_plan_for_apply_test", PLAN_TOOL)
        self.audit = load_tool("required_check_audit_for_apply_test", AUDIT_TOOL)
        self.diff = load_tool("ruleset_diff_for_apply_test", DIFF_TOOL)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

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

    def run_cli(self, *args: str, adapter: Any = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.apply.main(list(args), adapter=adapter)
        return code, out.getvalue(), err.getvalue()

    def status_entries(self, document: dict[str, Any]) -> list[dict[str, Any]]:
        for rule in document["rules"]:
            if rule["type"] == "required_status_checks":
                return rule["parameters"]["required_status_checks"]
        raise AssertionError("document has no required_status_checks rule")

    def error_codes(self, error: Any) -> set[str]:
        self.assertIsInstance(error, self.apply.ApplyError)
        return {
            error.code,
            *(
                token.split(":", 1)[0].strip()
                for token in str(error).split(";")
                if token.strip()
            ),
        }

    def test_safe_plan_passes_and_request_is_the_canonical_body(self) -> None:
        current = risky_current()
        desired = self.build_plan()

        report = self.apply.check_ruleset_change(current, desired)

        self.assertTrue(report["ok"], report)
        self.assertEqual(report["schema"], self.apply.CHECK_SCHEMA)
        self.assertTrue(report["current_digest"].startswith("sha256:"))
        self.assertTrue(report["desired_digest"].startswith("sha256:"))
        self.assertNotEqual(report["current_digest"], report["desired_digest"])
        self.assertTrue(report["diff"]["ok"], report["diff"])
        self.assertTrue(report["audit"]["ok"], report["audit"])
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["request"]["method"], "PUT")
        self.assertEqual(report["request"]["ruleset_id"], RULESET_ID)

        request = self.apply.build_apply_request(current, desired, confirm=True)
        self.assertEqual(
            json.dumps(request, sort_keys=True),
            json.dumps(desired, sort_keys=True),
        )
        self.assertEqual(request["enforcement"], "active")
        self.assertEqual(request["bypass_actors"], [])
        self.assertNotIn("id", request)
        self.assertNotIn("source", request)
        entries = {
            entry["context"]: entry
            for entry in self.status_entries(request)
        }
        self.assertEqual(entries[VERDICT]["integration_id"], ADJUDICATOR)
        self.assertEqual(entries[ROOT_APPROVAL]["integration_id"], ADJUDICATOR)
        self.assertIn("merge_queue", {rule["type"] for rule in request["rules"]})
        parameters = request["rules"][0]["parameters"]
        self.assertIs(parameters["strict_required_status_checks_policy"], True)

    def test_confirm_is_required_and_must_be_exactly_true(self) -> None:
        current = risky_current()
        desired = self.build_plan()
        for confirm in (False, None, 1, "yes"):
            with self.subTest(confirm=confirm):
                with self.assertRaises(self.apply.ApplyError) as caught:
                    self.apply.build_apply_request(
                        current, desired, confirm=confirm
                    )
                self.assertEqual(
                    caught.exception.code, "CONFIRMATION_REQUIRED"
                )

    def test_unsafe_plan_is_refused(self) -> None:
        current = risky_current()
        safe = self.build_plan()

        missing_checks = copy.deepcopy(safe)
        entries = self.status_entries(missing_checks)
        entries[:] = [
            entry
            for entry in entries
            if entry["context"] not in (VERDICT, ROOT_APPROVAL)
        ]

        bypass = copy.deepcopy(safe)
        bypass["bypass_actors"] = [
            {
                "actor_id": 206904126,
                "actor_type": "User",
                "bypass_mode": "always",
            }
        ]

        no_strict = copy.deepcopy(safe)
        no_strict["rules"][0]["parameters"][
            "strict_required_status_checks_policy"
        ] = False

        no_queue = copy.deepcopy(safe)
        no_queue["rules"] = [
            rule for rule in no_queue["rules"] if rule["type"] != "merge_queue"
        ]

        inactive = copy.deepcopy(safe)
        inactive["enforcement"] = "evaluate"

        unbound = self.build_plan(required_apps={})

        mismatched = copy.deepcopy(safe)
        for entry in self.status_entries(mismatched):
            if entry["context"] == ROOT_APPROVAL:
                entry["integration_id"] = ADJUDICATOR + 1

        cases = (
            (
                missing_checks,
                {
                    "MISSING_REQUIRED_CHECK",
                    "UNSAFE_REMOVE_VERDICT",
                    "UNSAFE_REMOVE_ROOT_APPROVAL",
                },
            ),
            (bypass, {"BYPASS_ACTORS", "UNSAFE_ADD_BYPASS_ACTOR"}),
            (no_strict, {"STRICT_CHECKS_DISABLED", "UNSAFE_STRICT_CHECKS_DISABLED"}),
            (no_queue, {"MISSING_MERGE_QUEUE_RULE", "UNSAFE_MERGE_QUEUE_REMOVED"}),
            (inactive, {"ENFORCEMENT_INACTIVE", "UNSAFE_ENFORCEMENT_INACTIVE"}),
            (unbound, {"APP_BINDING_MISSING"}),
            (mismatched, {"APP_BINDING_MISMATCH"}),
        )
        for desired, expected_codes in cases:
            with self.subTest(codes=expected_codes):
                report = self.apply.check_ruleset_change(current, desired)
                self.assertFalse(report["ok"], report)
                self.assertTrue(
                    expected_codes
                    & {finding["code"] for finding in report["errors"]},
                    report["errors"],
                )
                with self.assertRaises(self.apply.ApplyError) as caught:
                    self.apply.build_apply_request(
                        current, desired, confirm=True
                    )
                self.assertTrue(
                    expected_codes & self.error_codes(caught.exception),
                    str(caught.exception),
                )

    def test_explicit_retarget_is_refused(self) -> None:
        current = ruleset()
        current["conditions"]["ref_name"]["include"] = ["refs/heads/main"]
        desired = self.build_plan()
        desired["conditions"]["ref_name"]["include"] = ["refs/heads/other"]

        report = self.apply.check_ruleset_change(current, desired)

        self.assertFalse(report["ok"])
        self.assertIn(
            "TARGET_CHANGED",
            {finding["code"] for finding in report["errors"]},
        )

    def test_symbolic_default_branch_is_not_a_retarget(self) -> None:
        current = ruleset()
        current["conditions"]["ref_name"]["include"] = ["refs/heads/main"]

        report = self.apply.check_ruleset_change(current, self.build_plan())

        self.assertTrue(report["ok"], report)

    def test_expected_app_pin_mismatch_is_refused(self) -> None:
        report = self.apply.check_ruleset_change(
            risky_current(),
            self.build_plan(),
            expected_app=f"{ADJUDICATOR_NAME}/{ADJUDICATOR + 1}",
        )
        self.assertFalse(report["ok"])
        self.assertIn(
            "APP_BINDING_MISMATCH",
            {finding["code"] for finding in report["errors"]},
        )

    def test_review_package_has_the_reviewed_evidence(self) -> None:
        current = risky_current()
        desired = self.build_plan()

        package = self.apply.build_review_package(current, desired)

        self.assertEqual(package["schema"], self.apply.PACKAGE_SCHEMA)
        self.assertTrue(package["ok"], package)
        self.assertTrue(package["current_digest"].startswith("sha256:"))
        self.assertTrue(package["desired_digest"].startswith("sha256:"))
        self.assertEqual(package["diff"]["schema"], "change-harness/ruleset-diff/v0.1")
        self.assertEqual(
            package["audit"]["schema"],
            "change-harness/required-check-audit/v0.1",
        )
        rollback = package["rollback"]
        self.assertEqual(rollback["method"], "PUT")
        self.assertEqual(rollback["ruleset_id"], RULESET_ID)
        self.assertEqual(rollback["body_digest"], package["current_digest"])
        self.assertTrue(rollback["steps"])
        self.assertEqual(
            rollback["body"], self.plan.writable_ruleset(current)
        )
        self.assertEqual(
            package["request"]["body_digest"], package["desired_digest"]
        )

    def test_offline_apply_exits_2_with_a_clear_refusal(self) -> None:
        current = self.write(risky_current(), "current.json")
        desired = self.write(self.build_plan(), "desired.json")

        code, out, err = self.run_cli(
            "--current", str(current), "--desired", str(desired), "--apply"
        )
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("OFFLINE_ADAPTER_REQUIRED", err)
        self.assertIn("adapter", err)
        self.assertIn("No GitHub API call was made", err)

        code, out, err = self.run_cli("--apply")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")

    def test_apply_requires_an_injected_adapter_and_then_uses_it(self) -> None:
        current = self.write(risky_current(), "current.json")
        desired = self.write(self.build_plan(), "desired.json")

        class FakeAdapter:
            def __init__(self) -> None:
                self.requests: list[dict[str, Any]] = []

            def apply(self, request: dict[str, Any]) -> dict[str, Any]:
                self.requests.append(request)
                return {"id": RULESET_ID, "updated": True}

        adapter = FakeAdapter()
        code, out, err = self.run_cli(
            "--current",
            str(current),
            "--desired",
            str(desired),
            "--apply",
            "--confirm",
            adapter=adapter,
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        result = json.loads(out)
        self.assertEqual(result["schema"], self.apply.APPLY_SCHEMA)
        self.assertTrue(result["applied"])
        self.assertEqual(result["result"]["id"], RULESET_ID)
        self.assertEqual(len(adapter.requests), 1)
        self.assertEqual(
            json.dumps(adapter.requests[0], sort_keys=True),
            json.dumps(self.build_plan(), sort_keys=True),
        )

        without_confirm = FakeAdapter()
        code, out, err = self.run_cli(
            "--current",
            str(current),
            "--desired",
            str(desired),
            "--apply",
            adapter=without_confirm,
        )
        self.assertEqual(code, 2)
        self.assertIn("CONFIRMATION_REQUIRED", err)
        self.assertEqual(without_confirm.requests, [])

    def test_check_and_package_cli(self) -> None:
        current = self.write(risky_current(), "current.json")
        desired = self.write(self.build_plan(), "desired.json")

        code, out, err = self.run_cli(
            "--current", str(current), "--desired", str(desired), "--check", "--json"
        )
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertTrue(report["ok"])
        self.assertEqual(report["schema"], self.apply.CHECK_SCHEMA)

        package_path = self.root / "package.json"
        code, out, err = self.run_cli(
            "--current",
            str(current),
            "--desired",
            str(desired),
            "--package",
            str(package_path),
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "")
        package = json.loads(package_path.read_text(encoding="utf-8"))
        self.assertTrue(package["ok"])
        self.assertEqual(package["rollback"]["body_digest"], package["current_digest"])

        code, out, err = self.run_cli(
            "--current", str(current), "--desired", str(desired), "--package"
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["schema"], self.apply.PACKAGE_SCHEMA)

    def test_unsafe_cli_check_exits_1(self) -> None:
        current = self.write(risky_current(), "current.json")
        unsafe = self.build_plan()
        unsafe["enforcement"] = "evaluate"
        desired = self.write(unsafe, "desired.json")
        code, out, err = self.run_cli(
            "--current", str(current), "--desired", str(desired), "--check", "--json"
        )
        self.assertEqual(code, 1, err)
        report = json.loads(out)
        self.assertFalse(report["ok"])
        self.assertIn(
            "ENFORCEMENT_INACTIVE",
            {finding["code"] for finding in report["errors"]},
        )

    def test_no_network_call_is_made(self) -> None:
        def deny(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("network call attempted")

        current = risky_current()
        desired = self.build_plan()
        with mock.patch.object(socket, "socket", deny), mock.patch.object(
            socket, "create_connection", deny
        ), mock.patch.object(urllib.request, "urlopen", deny):
            report = self.apply.check_ruleset_change(current, desired)
            self.assertTrue(report["ok"], report)
            package = self.apply.build_review_package(current, desired)
            self.assertTrue(package["ok"], package)
            request = self.apply.build_apply_request(
                current, desired, confirm=True
            )
            self.assertEqual(request["enforcement"], "active")
            with self.assertRaises(self.apply.ApplyError) as caught:
                self.apply.apply_ruleset(request)
            self.assertEqual(
                caught.exception.code, "OFFLINE_ADAPTER_REQUIRED"
            )

    def test_package_is_deterministic_and_path_free(self) -> None:
        current = risky_current()
        desired = self.build_plan()
        first = json.dumps(
            self.apply.build_review_package(current, desired),
            indent=2,
            sort_keys=True,
        )
        second = json.dumps(
            self.apply.build_review_package(current, desired),
            indent=2,
            sort_keys=True,
        )
        self.assertEqual(first, second)
        self.assertNotIn(str(self.root), first)
        self.assertNotIn(str(REPO), first)
        lowered = first.lower()
        for marker in ("token", "secret", "private_key", "authorization", "/home/"):
            self.assertNotIn(marker, lowered)

    def test_malformed_and_missing_input_fail_closed(self) -> None:
        desired = self.write(self.build_plan(), "desired.json")
        missing = self.root / "missing.json"
        malformed = self.write("{not json", "malformed.json")
        cases = (
            (str(missing), str(desired), "CURRENT_UNREADABLE"),
            (str(malformed), str(desired), "MALFORMED_JSON"),
        )
        for current_path, desired_path, code_name in cases:
            with self.subTest(code=code_name):
                code, out, err = self.run_cli(
                    "--current",
                    current_path,
                    "--desired",
                    desired_path,
                    "--check",
                    "--json",
                )
                self.assertEqual(code, 1, err)
                self.assertEqual(err, "")
                report = json.loads(out)
                self.assertFalse(report["ok"])
                self.assertIn(
                    code_name,
                    {finding["code"] for finding in report["errors"]},
                )

    def test_minimal_profile_plan_passes_without_root_approval(self) -> None:
        current = risky_current()
        desired = self.plan.build_ruleset_plan(
            required_checks=["test"],
            required_apps={VERDICT: ADJUDICATOR},
            remove_bypass_actors=True,
            profile="minimal",
        )
        report = self.apply.check_ruleset_change(current, desired)
        self.assertTrue(report["ok"], report)
        entries = {entry["context"]: entry for entry in self.status_entries(desired)}
        self.assertIn(VERDICT, entries)
        self.assertNotIn(ROOT_APPROVAL, entries)
        self.assertEqual(entries[VERDICT]["integration_id"], ADJUDICATOR)
        pull = next(rule for rule in desired["rules"] if rule["type"] == "pull_request")
        self.assertGreaterEqual(
            pull["parameters"]["required_approving_review_count"], 1
        )
        request = self.apply.build_apply_request(current, desired, confirm=True)
        self.assertEqual(
            json.dumps(request, sort_keys=True), json.dumps(desired, sort_keys=True)
        )

    def test_minimal_profile_without_human_review_is_refused(self) -> None:
        current = risky_current()
        desired = self.plan.build_ruleset_plan(
            required_checks=["test"],
            required_apps={VERDICT: ADJUDICATOR},
            remove_bypass_actors=True,
            profile="minimal",
        )
        for rule in desired["rules"]:
            if rule["type"] == "pull_request":
                rule["parameters"]["required_approving_review_count"] = 0
        report = self.apply.check_ruleset_change(current, desired)
        self.assertFalse(report["ok"])
        self.assertTrue(
            any(error["code"] == "MISSING_HUMAN_REVIEW" for error in report["errors"]),
            report["errors"],
        )

    def test_minimal_profile_may_omit_merge_queue(self) -> None:
        current = risky_current()
        desired = self.plan.build_ruleset_plan(
            required_checks=["test"],
            required_apps={VERDICT: ADJUDICATOR},
            remove_bypass_actors=True,
            profile="minimal",
            merge_queue=False,
        )
        report = self.apply.check_ruleset_change(current, desired)
        self.assertTrue(report["ok"], report)
        self.assertNotIn(
            "merge_queue",
            {rule["type"] for rule in report["request"]["body"]["rules"]},
        )


class NonAsciiDigitIdTests(unittest.TestCase):
    """Identity ids must be ASCII decimal; non-ASCII digits fail closed."""

    def setUp(self) -> None:
        self.apply = load_tool("ruleset_apply_for_digit_test", APPLY_TOOL)

    def error_codes(self, error: Any) -> set[str]:
        self.assertIsInstance(error, self.apply.ApplyError)
        return {
            error.code,
            *(
                token.split(":", 1)[0].strip()
                for token in str(error).split(";")
                if token.strip()
            ),
        }

    def test_expected_app_rejects_non_ascii_digits_without_crashing(self) -> None:
        for bad in ("²", "１", "١٢", "app/１", "app/²"):
            with self.subTest(bad=bad):
                with self.assertRaises(self.apply.ApplyError) as caught:
                    self.apply._normalize_expected_app(bad)
                self.assertIn("INVALID_EXPECTED_APP", self.error_codes(caught.exception))

    def test_ruleset_id_rejects_non_ascii_digits_without_coercing(self) -> None:
        for bad in ("²", "１", "١٢"):
            with self.subTest(bad=bad):
                with self.assertRaises(self.apply.ApplyError) as caught:
                    self.apply._ruleset_id({"id": bad})
                self.assertIn("INVALID_RULESET_ID", self.error_codes(caught.exception))

    def test_ascii_numeric_ids_keep_their_behavior(self) -> None:
        app = self.apply._normalize_expected_app("app/42")
        self.assertEqual(app.app_id, 42)
        self.assertEqual(self.apply._ruleset_id({"id": "42"}), 42)


if __name__ == "__main__":
    unittest.main()
