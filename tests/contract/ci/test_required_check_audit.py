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

REPO = repo_root()
TOOL = REPO / "tools" / "required_check_audit.py"

VERDICT = "change-harness/verdict"
ROOT_APPROVAL = "change-harness/root-approval"
ADJUDICATOR = 4242


def load_module():
    spec = importlib.util.spec_from_file_location("required_check_audit_under_test", TOOL)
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


def default_checks() -> list[dict[str, object]]:
    return [
        {"context": "test", "integration_id": 15368},
        {"context": VERDICT, "integration_id": ADJUDICATOR},
        {"context": ROOT_APPROVAL, "integration_id": ADJUDICATOR},
    ]


def ruleset(
    *,
    checks: list[dict[str, object]] | None = None,
    enforcement: object = "active",
    bypass_actors: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    document: dict[str, object] = {
        "name": "main protection",
        "target": "branch",
        "enforcement": enforcement,
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [] if bypass_actors is None else bypass_actors,
        "rules": [
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
                    "required_status_checks": default_checks()
                    if checks is None
                    else checks,
                },
            }
        ],
    }
    return document


def branch_protection(
    *,
    admin_enforced: object = {"enabled": True},
    checks: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "required_status_checks": {
            "strict": True,
            "contexts": ["test"],
            "checks": default_checks()
            if checks is None
            else checks,
        },
        "enforce_admins": admin_enforced,
    }


class RequiredCheckAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def write(self, document: object, name: str = "ruleset.json") -> Path:
        path = self.root / name
        if isinstance(document, str):
            path.write_text(document, encoding="utf-8")
        else:
            path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def run_tool(self, *args: str) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = self.module.main(list(args))
        return code, output.getvalue()

    def audit(self, document: object, *extra: str) -> tuple[int, dict[str, object]]:
        path = self.write(document)
        code, text = self.run_tool("--ruleset", str(path), "--json", *extra)
        return code, json.loads(text)

    def codes(self, report: dict[str, object]) -> list[str]:
        errors = report["errors"]
        assert isinstance(errors, list)
        return [error["code"] for error in errors]

    def messages(self, report: dict[str, object]) -> str:
        errors = report["errors"]
        assert isinstance(errors, list)
        return "\n".join(error["message"] for error in errors)

    def test_complete_ruleset_passes(self) -> None:
        code, report = self.audit(
            ruleset(),
            "--required",
            "test",
            "--required",
            ROOT_APPROVAL,
            "--expected-app",
            f"change-harness-bot/{ADJUDICATOR}",
        )
        self.assertEqual(code, 0, report)
        self.assertTrue(report["ok"])
        self.assertEqual(report["source"], "ruleset")
        self.assertEqual(report["enforcement"], "active")
        root = report["root_approval"]
        assert isinstance(root, dict)
        self.assertEqual(root["observed"], [ROOT_APPROVAL])

    def test_missing_verdict_fails(self) -> None:
        checks = [check for check in default_checks() if check["context"] != VERDICT]
        code, report = self.audit(
            ruleset(checks=checks),
            "--required",
            "test",
            "--required",
            ROOT_APPROVAL,
        )
        self.assertEqual(code, 1)
        self.assertFalse(report["ok"])
        self.assertIn("MISSING_REQUIRED_CHECK", self.codes(report))
        self.assertIn(VERDICT, self.messages(report))

    def test_missing_root_approval_fails_when_configured(self) -> None:
        checks = [
            check for check in default_checks() if check["context"] != ROOT_APPROVAL
        ]
        code, report = self.audit(
            ruleset(checks=checks),
            "--required",
            "test",
            "--required",
            ROOT_APPROVAL,
        )
        self.assertEqual(code, 1)
        self.assertIn("MISSING_REQUIRED_CHECK", self.codes(report))
        self.assertIn(ROOT_APPROVAL, self.messages(report))

    def test_wrong_app_fails(self) -> None:
        checks = default_checks()
        checks[1]["integration_id"] = 9999
        code, report = self.audit(
            ruleset(checks=checks),
            "--required",
            "test",
            "--expected-app",
            f"change-harness-bot/{ADJUDICATOR}",
        )
        self.assertEqual(code, 1)
        self.assertIn("APP_BINDING_MISMATCH", self.codes(report))
        self.assertIn("9999", self.messages(report))

    def test_missing_app_binding_fails_when_expected(self) -> None:
        checks = default_checks()
        checks[1].pop("integration_id")
        code, report = self.audit(
            ruleset(checks=checks),
            "--required",
            "test",
            "--expected-app",
            f"change-harness-bot/{ADJUDICATOR}",
        )
        self.assertEqual(code, 1)
        self.assertIn("APP_BINDING_MISSING", self.codes(report))
        self.assertIn(VERDICT, self.messages(report))

    def test_wrong_app_name_metadata_fails(self) -> None:
        checks = default_checks()
        checks[1]["app_name"] = "some-other-app"
        code, report = self.audit(
            ruleset(checks=checks),
            "--required",
            "test",
            "--expected-app",
            f"change-harness-bot/{ADJUDICATOR}",
        )
        self.assertEqual(code, 1)
        self.assertIn("APP_BINDING_MISMATCH", self.codes(report))
        self.assertIn("some-other-app", self.messages(report))

    def test_bypass_actor_fails(self) -> None:
        code, report = self.audit(
            ruleset(
                bypass_actors=[
                    {
                        "actor_id": 206904126,
                        "actor_type": "User",
                        "bypass_mode": "always",
                    }
                ]
            ),
            "--required",
            "test",
        )
        self.assertEqual(code, 1)
        self.assertIn("BYPASS_ACTORS", self.codes(report))
        self.assertIn("206904126", self.messages(report))

    def test_missing_enforcement_fails(self) -> None:
        document = ruleset()
        document.pop("enforcement")
        code, report = self.audit(document, "--required", "test")
        self.assertEqual(code, 1)
        self.assertIn("MISSING_ENFORCEMENT", self.codes(report))

    def test_inactive_enforcement_fails(self) -> None:
        code, report = self.audit(
            ruleset(enforcement="evaluate"),
            "--required",
            "test",
        )
        self.assertEqual(code, 1)
        self.assertIn("ENFORCEMENT_INACTIVE", self.codes(report))
        self.assertIn("evaluate", self.messages(report))

    def test_empty_required_checks_fails(self) -> None:
        code, report = self.audit(ruleset(checks=[]), "--required", "test")
        self.assertEqual(code, 1)
        self.assertIn("EMPTY_REQUIRED_CHECKS", self.codes(report))
        self.assertIn("MISSING_REQUIRED_CHECK", self.codes(report))

    def test_malformed_json_fails(self) -> None:
        code, report = self.audit("{not json")
        self.assertEqual(code, 1)
        self.assertIn("MALFORMED_JSON", self.codes(report))

    def test_empty_file_fails(self) -> None:
        code, report = self.audit("")
        self.assertEqual(code, 1)
        self.assertIn("MALFORMED_JSON", self.codes(report))

    def test_empty_object_fails(self) -> None:
        code, report = self.audit({})
        self.assertEqual(code, 1)
        self.assertIn("MALFORMED_RULESET", self.codes(report))

    def test_missing_file_fails(self) -> None:
        code, text = self.run_tool(
            "--ruleset", str(self.root / "missing.json"), "--json"
        )
        self.assertEqual(code, 1)
        report = json.loads(text)
        self.assertIn("RULESET_UNREADABLE", self.codes(report))

    def test_duplicate_expected_check_fails(self) -> None:
        code, report = self.audit(
            ruleset(),
            "--required",
            "test",
            "--required",
            "test",
        )
        self.assertEqual(code, 1)
        self.assertIn("DUPLICATE_EXPECTED_CHECK", self.codes(report))
        self.assertIn("'test'", self.messages(report))

    def test_duplicate_ruleset_check_fails(self) -> None:
        checks = default_checks()
        checks.append({"context": "test", "integration_id": 15368})
        code, report = self.audit(ruleset(checks=checks), "--required", "test")
        self.assertEqual(code, 1)
        self.assertIn("DUPLICATE_REQUIRED_NAME", self.codes(report))

    def test_pending_check_fails(self) -> None:
        checks = default_checks()
        checks[0]["status"] = "in_progress"
        code, report = self.audit(ruleset(checks=checks), "--required", "test")
        self.assertEqual(code, 1)
        self.assertIn("CHECK_PENDING", self.codes(report))
        self.assertIn("in_progress", self.messages(report))

    def test_neutral_only_checks_fail(self) -> None:
        checks = default_checks()
        for check in checks:
            check["conclusion"] = "neutral"
        code, report = self.audit(ruleset(checks=checks), "--required", "test")
        self.assertEqual(code, 1)
        self.assertEqual(self.codes(report).count("CHECK_NOT_SUCCESS"), len(checks))
        self.assertIn("neutral", self.messages(report))

    def test_branch_protection_complete_passes(self) -> None:
        code, report = self.audit(
            branch_protection(),
            "--required",
            "test",
            "--required",
            ROOT_APPROVAL,
            "--expected-app",
            f"change-harness-bot/{ADJUDICATOR}",
        )
        self.assertEqual(code, 0, report)
        self.assertEqual(report["source"], "branch-protection")
        self.assertEqual(report["enforcement"], "active")

    def test_branch_protection_admin_bypass_fails(self) -> None:
        code, report = self.audit(
            branch_protection(admin_enforced={"enabled": False}),
            "--required",
            "test",
        )
        self.assertEqual(code, 1)
        self.assertIn("ADMIN_BYPASS", self.codes(report))

    def test_branch_protection_without_enforcement_fails(self) -> None:
        document = branch_protection()
        document.pop("enforce_admins")
        code, report = self.audit(document, "--required", "test")
        self.assertEqual(code, 1)
        self.assertIn("MISSING_ENFORCEMENT", self.codes(report))

    def test_verdict_may_be_repeated_as_explicit_expected_check(self) -> None:
        code, report = self.audit(
            ruleset(),
            "--required",
            "test",
            "--required",
            VERDICT,
            "--required",
            ROOT_APPROVAL,
        )
        self.assertEqual(code, 0, report)
        self.assertEqual(report["required"], [ROOT_APPROVAL, VERDICT, "test"])

    def test_clean_json_is_deterministic_and_has_no_absolute_paths(self) -> None:
        path = self.write(ruleset())
        args = (
            "--ruleset",
            str(path),
            "--required",
            "test",
            "--required",
            ROOT_APPROVAL,
            "--expected-app",
            f"change-harness-bot/{ADJUDICATOR}",
            "--json",
        )
        first_code, first = self.run_tool(*args)
        second_code, second = self.run_tool(*args)
        self.assertEqual(first_code, 0)
        self.assertEqual(second_code, 0)
        self.assertEqual(first, second)
        self.assertNotIn(str(self.root), first)
        self.assertNotIn(str(REPO), first)
        report = json.loads(first)
        self.assertEqual(
            report["schema"], "change-harness/required-check-audit/v0.1"
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["errors"], [])
        self.assertTrue(first.endswith("\n"))

    def test_json_failure_report_is_also_deterministic(self) -> None:
        path = self.write("{")
        args = ("--ruleset", str(path), "--json")
        first_code, first = self.run_tool(*args)
        second_code, second = self.run_tool(*args)
        self.assertEqual(first_code, 1)
        self.assertEqual(second_code, 1)
        self.assertEqual(first, second)
        self.assertNotIn(str(self.root), first)
        report = json.loads(first)
        self.assertFalse(report["ok"])
        self.assertIn("MALFORMED_JSON", self.codes(report))


if __name__ == "__main__":
    unittest.main()
