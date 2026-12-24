from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO = repo_root()
PLAN_TOOL = REPO / "tools" / "ruleset_plan.py"
AUDIT_TOOL = REPO / "tools" / "required_check_audit.py"
MERGER_APP = 5875157


def load_tool(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    sys.modules.pop(spec.name, None)
    return module


class LedgerRulesetPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = load_tool("ruleset_plan_ledger_test", PLAN_TOOL)
        self.audit = load_tool("required_check_audit_ledger_test", AUDIT_TOOL)

    def test_builds_locked_down_ledger_ruleset_with_single_merger_bypass(self) -> None:
        document = self.plan.build_ledger_ruleset_plan(MERGER_APP)
        self.assertEqual(document["target"], "branch")
        self.assertEqual(document["enforcement"], "active")
        self.assertEqual(
            document["conditions"]["ref_name"],
            {"include": ["refs/heads/ledger"], "exclude": []},
        )
        self.assertEqual(
            document["bypass_actors"],
            [{"actor_id": MERGER_APP, "actor_type": "Integration", "bypass_mode": "always"}],
        )
        rules = {rule["type"]: rule for rule in document["rules"]}
        self.assertEqual(set(rules), {"update", "deletion", "non_fast_forward"})
        self.assertEqual(
            rules["update"]["parameters"],
            {"update_allows_fetch_and_merge": False},
        )
        self.assertIsNone(
            self.plan.validate_ledger_ruleset_plan(
                document, expected_merger_app_id=MERGER_APP
            )
        )
        report = self.audit.audit_ledger_document(
            document, expected_merger_app_id=MERGER_APP
        )
        self.assertTrue(report.ok, report.errors)

    def test_rejects_user_bypass_extra_bypass_and_weak_rules(self) -> None:
        base = self.plan.build_ledger_ruleset_plan(MERGER_APP)
        mutations = []
        user = copy.deepcopy(base)
        user["bypass_actors"] = [
            {"actor_id": 1, "actor_type": "User", "bypass_mode": "always"}
        ]
        mutations.append((user, "LEDGER_BYPASS_NOT_MERGER"))
        extra = copy.deepcopy(base)
        extra["bypass_actors"].append(
            {"actor_id": 2, "actor_type": "User", "bypass_mode": "always"}
        )
        mutations.append((extra, "LEDGER_BYPASS_ACTORS"))
        no_update = copy.deepcopy(base)
        no_update["rules"] = [r for r in no_update["rules"] if r["type"] != "update"]
        mutations.append((no_update, "LEDGER_RULE_MISSING"))
        fetch_merge = copy.deepcopy(base)
        fetch_merge["rules"][0]["parameters"]["update_allows_fetch_and_merge"] = True
        mutations.append((fetch_merge, "LEDGER_UPDATE_RULE_INVALID"))
        extra_rule = copy.deepcopy(base)
        extra_rule["rules"].append({"type": "pull_request", "parameters": {}})
        mutations.append((extra_rule, "LEDGER_RULE_UNEXPECTED"))
        mismatch = copy.deepcopy(base)
        mismatch["bypass_actors"][0]["actor_id"] = MERGER_APP + 1
        mutations.append((mismatch, "LEDGER_MERGER_APP_MISMATCH"))
        for document, code in mutations:
            with self.subTest(code=code):
                report = self.audit.audit_ledger_document(
                    document, expected_merger_app_id=MERGER_APP
                )
                self.assertFalse(report.ok)
                self.assertIn(code, {finding.code for finding in report.errors})

    def test_api_export_may_omit_default_update_parameters(self) -> None:
        document = self.plan.build_ledger_ruleset_plan(MERGER_APP)
        document["rules"][0] = {"type": "update"}
        report = self.audit.audit_ledger_document(
            document, expected_merger_app_id=MERGER_APP
        )
        self.assertTrue(report.ok, report.errors)

    def test_plan_and_audit_cli(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(PLAN_TOOL),
                "--ledger-merger-app",
                str(MERGER_APP),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        document = json.loads(proc.stdout)
        self.assertEqual(document["conditions"]["ref_name"]["include"], ["refs/heads/ledger"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            audit_proc = subprocess.run(
                [
                    sys.executable,
                    str(AUDIT_TOOL),
                    "--ruleset",
                    str(path),
                    "--ledger",
                    "--ledger-merger-app",
                    str(MERGER_APP),
                    "--json",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(audit_proc.returncode, 0, audit_proc.stderr)
            result = json.loads(audit_proc.stdout)
            self.assertTrue(result["ok"])


if __name__ == "__main__":
    unittest.main()


class LedgerRulesetApplyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = load_tool("ruleset_plan_ledger_apply", PLAN_TOOL)
        self.audit = load_tool("required_check_audit_ledger_apply", AUDIT_TOOL)
        self.apply = load_tool(
            "ruleset_apply_ledger_apply",
            REPO / "scripts" / "ops" / "ruleset_apply.py",
        )
        self.adapter = load_tool(
            "github_ruleset_adapter_ledger_apply",
            REPO / "scripts" / "ops" / "github_ruleset_adapter.py",
        )

    def _current_empty(self) -> dict[str, Any]:
        return {
            "id": 777,
            "name": "ledger protection",
            "target": "branch",
            "enforcement": "disabled",
            "conditions": {"ref_name": {"include": ["refs/heads/ledger"], "exclude": []}},
            "bypass_actors": [],
            "rules": [],
        }

    def test_check_update_ledger_ruleset_strengthens_empty_ruleset(self) -> None:
        desired = self.plan.build_ledger_ruleset_plan(MERGER_APP)
        report = self.apply.check_ruleset_change(
            self._current_empty(),
            desired,
            expected_merger_app=MERGER_APP,
        )
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["kind"], "ledger")
        self.assertEqual(report["request"]["method"], "PUT")
        self.assertEqual(report["request"]["ruleset_id"], 777)
        self.assertEqual(report["desired_digest"], self.plan.ruleset_digest(desired))

    def test_create_ledger_ruleset_request_uses_post_and_requires_confirm(self) -> None:
        desired = self.plan.build_ledger_ruleset_plan(MERGER_APP)
        report = self.apply.check_ruleset_change(
            None,
            desired,
            expected_merger_app=MERGER_APP,
        )
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["request"]["method"], "POST")
        self.assertIsNone(report["ruleset_id"])
        body = self.apply.build_apply_request(
            None,
            desired,
            confirm=True,
            expected_merger_app=MERGER_APP,
        )
        self.assertEqual(body["conditions"]["ref_name"]["include"], ["refs/heads/ledger"])
        with self.assertRaises(self.apply.ApplyError) as caught:
            self.apply.build_apply_request(
                None,
                desired,
                confirm=False,
                expected_merger_app=MERGER_APP,
            )
        self.assertEqual(caught.exception.code, "CONFIRMATION_REQUIRED")

    def test_ledger_ruleset_rejects_user_bypass_and_wrong_merger_app(self) -> None:
        desired = self.plan.build_ledger_ruleset_plan(MERGER_APP)
        desired["bypass_actors"] = [
            {"actor_id": 1, "actor_type": "User", "bypass_mode": "always"}
        ]
        report = self.apply.check_ruleset_change(
            None,
            desired,
            expected_merger_app=MERGER_APP,
        )
        self.assertFalse(report["ok"])
        self.assertIn("LEDGER_BYPASS_NOT_MERGER", {e["code"] for e in report["errors"]})
        valid = self.plan.build_ledger_ruleset_plan(MERGER_APP)
        report = self.apply.check_ruleset_change(
            None,
            valid,
            expected_merger_app=MERGER_APP + 1,
        )
        self.assertFalse(report["ok"])
        self.assertIn("LEDGER_MERGER_APP_MISMATCH", {e["code"] for e in report["errors"]})

    def test_adapter_create_posts_to_rulesets_collection(self) -> None:
        adapter_module = self.adapter

        class FakeTransport:
            def __init__(self):
                self.calls = []

            def request(self, method, url, headers, body, timeout):
                self.calls.append((method, url, json.loads(body)))
                return adapter_module.HttpResponse(201, {"id": 888, "name": "ledger protection"})

        transport = FakeTransport()
        adapter = self.adapter.GitHubRulesetAdapter(
            transport=transport,
            repo="owner/repo",
            token_provider=lambda: "token",
            create_mode=True,
        )
        body = self.plan.build_ledger_ruleset_plan(MERGER_APP)
        result = adapter.apply(body)
        self.assertEqual(transport.calls[0][0], "POST")
        self.assertEqual(transport.calls[0][1], "https://api.github.com/repos/owner/repo/rulesets")
        self.assertEqual(result["method"], "POST")
        self.assertEqual(result["response_id"], 888)
