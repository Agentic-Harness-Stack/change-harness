from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from urllib.parse import quote

from change_harness.cli import main as cli_main
from change_harness.github_settings import (
    APP_BOUND_CHECKS,
    DEFAULT_API_BASE,
    MANAGED_RULESET_NAME,
    REQUIRED_CHECK,
    ConfigError,
    GitHubSettingsClient,
    GitHubSettingsError,
    HttpResponse,
    SettingsConfig,
    load_config,
    main,
    parse_yaml,
)

TOKEN = "test-token-value"
REPO = "owner/repo"
REPO_URL = f"{DEFAULT_API_BASE}/repos/{REPO}"
ENV_URL = f"{REPO_URL}/environments/{quote('admission', safe='')}"
POLICIES_URL = f"{ENV_URL}/deployment-branch-policies"
INSTALLATION_URL = f"{REPO_URL}/installation"
RULESETS_URL = f"{REPO_URL}/rulesets?per_page=100"
PROTECTION_URL = f"{REPO_URL}/branches/main/protection"


def base_config(
    *,
    extra: str = "",
    required_checks: str = "  - change-harness/verdict\n",
    environment: str = (
        "environment:\n"
        "  name: admission\n"
        "  deployment_branch: main\n"
    ),
) -> str:
    return (
        "schema: change-harness/consumer/v1\n"
        f"repository: {REPO}\n"
        "required_checks:\n"
        f"{required_checks}"
        f"{environment}"
        "app:\n"
        "  slug: change-harness-app\n"
        "  app_id: 123\n"
        "  installation_id: 9001\n"
        f"{extra}"
    )


def status_rule(contexts: list[str], app_id: int = 123) -> dict:
    entries = []
    for context in contexts:
        entry = {"context": context}
        if context in APP_BOUND_CHECKS:
            entry["integration_id"] = app_id
        entries.append(entry)
    return {
        "type": "required_status_checks",
        "parameters": {
            "strict_required_status_checks_policy": True,
            "required_status_checks": entries,
        },
    }


def all_rules(contexts: list[str] | None = None) -> list[dict]:
    rules = [
        status_rule(contexts or [REQUIRED_CHECK]),
        {"type": "non_fast_forward"},
        {"type": "deletion"},
        {"type": "required_linear_history"},
    ]
    return rules


def ruleset(
    ruleset_id: int,
    *,
    name: str = MANAGED_RULESET_NAME,
    rules: list[dict] | None = None,
    active: bool = True,
    include: list[str] | None = None,
) -> dict:
    return {
        "id": ruleset_id,
        "name": name,
        "target": "branch",
        "enforcement": "active" if active else "evaluate",
        "source_type": "Repository",
        "conditions": {
            "ref_name": {
                "include": include or ["refs/heads/main"],
                "exclude": [],
            }
        },
        "rules": rules if rules is not None else all_rules(),
    }


class FakeGitHub:
    def __init__(self, *, app: dict | None = None) -> None:
        self.app = (
            {"id": 9001, "app_id": 123, "app_slug": "change-harness-app"}
            if app is None
            else app
        )
        self.environment: dict | None = None
        self.policies: list[dict] = []
        self.rulesets: dict[int, dict] = {}
        self.protection: dict | None = None
        self.next_ruleset_id = 1
        self.next_policy_id = 1
        self.calls: list[tuple[str, str, str | None, object]] = []
        self.overrides: dict[tuple[str, str], HttpResponse] = {}

    def ready(self) -> "FakeGitHub":
        self.environment = {
            "name": "admission",
            "can_admins_bypass": False,
            "deployment_branch_policy": {
                "protected_branches": False,
                "custom_branch_policies": True,
            },
        }
        self.policies = [{"id": 1, "name": "main", "type": "branch"}]
        return self

    def add_ruleset(self, detail: dict) -> dict:
        self.rulesets[detail["id"]] = detail
        self.next_ruleset_id = max(self.next_ruleset_id, detail["id"] + 1)
        return detail

    def writes(self) -> list[tuple[str, str, object]]:
        return [
            (method, url, payload)
            for method, url, _token, payload in self.calls
            if method != "GET"
        ]

    def request(
        self,
        method: str,
        url: str,
        token: str | None,
        payload: object = None,
    ) -> HttpResponse:
        self.calls.append((method, url, token, payload))
        override = self.overrides.get((method, url))
        if override is not None:
            return override
        if method == "GET" and url == REPO_URL:
            return HttpResponse(200, {"full_name": REPO})
        if method == "GET" and url == INSTALLATION_URL:
            if self.app is None:
                return HttpResponse(404, {"message": "Not Found"})
            return HttpResponse(200, dict(self.app))
        if method == "GET" and url == ENV_URL:
            if self.environment is None:
                return HttpResponse(404, {"message": "Not Found"})
            return HttpResponse(200, dict(self.environment))
        if method == "PUT" and url == ENV_URL:
            self.environment = dict(payload or {})
            self.environment.setdefault("name", "admission")
            return HttpResponse(200, self.environment)
        if method == "GET" and url == POLICIES_URL:
            return HttpResponse(
                200,
                {"total_count": len(self.policies), "branch_policies": list(self.policies)},
            )
        if method == "POST" and url == POLICIES_URL:
            entry = {"id": self.next_policy_id, **dict(payload or {})}
            self.next_policy_id += 1
            self.policies.append(entry)
            return HttpResponse(201, entry)
        if method == "GET" and url == RULESETS_URL:
            return HttpResponse(
                200,
                [
                    {
                        "id": detail["id"],
                        "name": detail["name"],
                        "target": detail["target"],
                        "enforcement": detail["enforcement"],
                        "source_type": detail.get("source_type", "Repository"),
                    }
                    for detail in self.rulesets.values()
                ],
            )
        if method == "GET" and url.startswith(f"{REPO_URL}/rulesets/"):
            ruleset_id = int(url.rsplit("/", 1)[1])
            detail = self.rulesets.get(ruleset_id)
            if detail is None:
                return HttpResponse(404, {"message": "Not Found"})
            return HttpResponse(200, detail)
        if method == "POST" and url == f"{REPO_URL}/rulesets":
            detail = {
                "id": self.next_ruleset_id,
                "source_type": "Repository",
                **dict(payload or {}),
            }
            self.next_ruleset_id += 1
            self.rulesets[detail["id"]] = detail
            return HttpResponse(201, detail)
        if method == "PUT" and url.startswith(f"{REPO_URL}/rulesets/"):
            ruleset_id = int(url.rsplit("/", 1)[1])
            existing = self.rulesets.get(ruleset_id)
            if existing is None:
                return HttpResponse(404, {"message": "Not Found"})
            detail = {
                "id": ruleset_id,
                "source_type": existing.get("source_type", "Repository"),
                **dict(payload or {}),
            }
            self.rulesets[ruleset_id] = detail
            return HttpResponse(200, detail)
        if method == "GET" and url == PROTECTION_URL:
            if self.protection is None:
                return HttpResponse(404, {"message": "Not Found"})
            return HttpResponse(200, self.protection)
        raise AssertionError(f"unexpected request {method} {url}")


class SettingsTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write_config(self, text: str) -> Path:
        path = self.root / "change-harness.yaml"
        path.write_text(text, encoding="utf-8")
        return path

    def client(self, fake: FakeGitHub, text: str | None = None) -> GitHubSettingsClient:
        path = self.write_config(base_config() if text is None else text)
        return GitHubSettingsClient(fake, load_config(path), TOKEN)


class ConfigTests(SettingsTestBase):
    def test_base_config_loads(self) -> None:
        config = load_config(self.write_config(base_config()))
        self.assertEqual(config.repository, REPO)
        self.assertEqual(config.required_checks, (REQUIRED_CHECK,))
        self.assertEqual(config.environment, "admission")
        self.assertEqual(config.deployment_branch, "main")
        self.assertEqual(config.app_slug, "change-harness-app")
        self.assertEqual(config.app_id, 123)
        self.assertEqual(config.installation_id, 9001)
        self.assertFalse(config.merge_queue_enabled)

    def test_legacy_app_existing_reads_adjudicator_identity_from_root_apps(self) -> None:
        apps = self.root / "root" / "apps.yaml"
        apps.parent.mkdir(parents=True, exist_ok=True)
        apps.write_text(
            "schema: change-harness/apps/v0.1\n"
            "apps:\n"
            "  - slug: doc-harness-ch-adjudicator\n"
            "    app_id: 5871655\n"
            "    installation_id: 184585264\n"
            "    role: adjudicator\n"
            "  - slug: doc-harness-merger\n"
            "    app_id: 5875157\n"
            "    installation_id: 184683283\n"
            "    role: merger\n",
            encoding="utf-8",
        )
        path = self.write_config(
            "schema: change-harness/consumer/v0.1\n"
            f"repo: {REPO}\n"
            "app: existing\n"
        )
        config = load_config(path)
        self.assertEqual(config.app_slug, "doc-harness-ch-adjudicator")
        self.assertEqual(config.app_id, 5871655)
        self.assertEqual(config.installation_id, 184585264)
        self.assertIn(REQUIRED_CHECK, config.required_checks)
        self.assertTrue(config.block_force_push)

    def test_yaml_subset_supports_inline_lists_comments_and_quotes(self) -> None:
        parsed = parse_yaml(
            "# leading comment\n"
            "repository: 'owner/repo'  # trailing comment\n"
            "required_checks: [change-harness/verdict, extra]\n"
            "enabled: yes\n"
            "count: 3\n"
        )
        self.assertEqual(parsed["repository"], "owner/repo")
        self.assertEqual(parsed["required_checks"], [REQUIRED_CHECK, "extra"])
        self.assertTrue(parsed["enabled"])
        self.assertEqual(parsed["count"], 3)

    def test_missing_required_check_is_rejected(self) -> None:
        path = self.write_config(
            base_config(required_checks="  - another/check\n")
        )
        with self.assertRaises(ConfigError) as caught:
            load_config(path)
        self.assertIn(REQUIRED_CHECK, str(caught.exception))

    def test_malformed_yaml_is_rejected(self) -> None:
        with self.assertRaises(ConfigError):
            parse_yaml("repository: [owner/repo\n")
        with self.assertRaises(ConfigError):
            parse_yaml("repository: owner/repo\n  branch: main\n")

    def test_wrong_types_are_rejected(self) -> None:
        with self.assertRaises(ConfigError):
            load_config(self.write_config(base_config().replace("app_id: 123", "app_id: nope")))
        with self.assertRaises(ConfigError):
            load_config(
                self.write_config(
                    base_config(
                        extra="protections:\n  block_force_push: maybe\n"
                    )
                )
            )

    def test_admin_bypass_config_is_rejected(self) -> None:
        text = base_config(
            environment=(
                "environment:\n"
                "  name: admission\n"
                "  deployment_branch: main\n"
                "  can_admins_bypass: true\n"
            )
        )
        with self.assertRaises(ConfigError) as caught:
            load_config(self.write_config(text))
        self.assertIn("admin bypass", str(caught.exception))

    def test_unknown_keys_are_rejected(self) -> None:
        with self.assertRaises(ConfigError) as caught:
            load_config(self.write_config(base_config(extra="unexpected: true\n")))
        self.assertIn("unknown key", str(caught.exception))

    def test_invalid_merge_method_is_rejected(self) -> None:
        text = base_config(
            extra="merge_queue:\n  enabled: true\n  merge_method: FAST\n"
        )
        with self.assertRaises(ConfigError):
            load_config(self.write_config(text))

    def test_missing_config_file(self) -> None:
        with self.assertRaises(ConfigError) as caught:
            load_config(self.root / "absent.yaml")
        self.assertIn("configuration not found", str(caught.exception))


class AppBindingTests(SettingsTestBase):
    def test_desired_payload_binds_app_owned_checks_to_integration_id(self) -> None:
        text = base_config(
            required_checks=(
                "  - change-harness/verdict\n"
                "  - change-harness/root-approval\n"
                "  - quality (3.12)\n"
            )
        )
        plan = self.client(FakeGitHub(), text).plan()
        create = next(action for action in plan.actions if action.kind == "create-ruleset")
        assert create.payload is not None
        status = next(
            rule
            for rule in create.payload["rules"]
            if rule["type"] == "required_status_checks"
        )
        entries = {
            entry["context"]: entry
            for entry in status["parameters"]["required_status_checks"]
        }
        self.assertEqual(entries[REQUIRED_CHECK]["integration_id"], 123)
        self.assertEqual(
            entries["change-harness/root-approval"]["integration_id"], 123
        )
        self.assertNotIn("integration_id", entries["quality (3.12)"])

    def test_matching_readback_with_integration_id_is_compliant(self) -> None:
        fake = FakeGitHub().ready()
        fake.add_ruleset(ruleset(1))
        plan = self.client(fake).plan()
        self.assertTrue(plan.ok, plan)

    def test_wrong_readback_integration_id_is_drift(self) -> None:
        fake = FakeGitHub().ready()
        fake.add_ruleset(
            ruleset(1, rules=[status_rule([REQUIRED_CHECK], app_id=999)])
        )
        plan = self.client(fake).plan()
        self.assertFalse(plan.ok)
        update = next(action for action in plan.actions if action.kind == "update-ruleset")
        assert update.payload is not None
        status = next(
            rule
            for rule in update.payload["rules"]
            if rule["type"] == "required_status_checks"
        )
        entry = next(
            entry
            for entry in status["parameters"]["required_status_checks"]
            if entry["context"] == REQUIRED_CHECK
        )
        self.assertEqual(entry["integration_id"], 123)

    def test_context_only_readback_is_drift(self) -> None:
        fake = FakeGitHub().ready()
        fake.add_ruleset(
            ruleset(
                1,
                rules=[
                    {
                        "type": "required_status_checks",
                        "parameters": {
                            "strict_required_status_checks_policy": True,
                            "required_status_checks": [{"context": REQUIRED_CHECK}],
                        },
                    },
                    {"type": "non_fast_forward"},
                    {"type": "deletion"},
                    {"type": "required_linear_history"},
                ],
            )
        )
        plan = self.client(fake).plan()
        self.assertFalse(plan.ok)
        self.assertIn(
            "update-ruleset", [action.kind for action in plan.actions]
        )

    def test_custom_context_only_readback_does_not_count_as_compliant(self) -> None:
        fake = FakeGitHub().ready()
        fake.add_ruleset(
            ruleset(
                7,
                name="custom-rules",
                rules=[
                    {
                        "type": "required_status_checks",
                        "parameters": {
                            "strict_required_status_checks_policy": True,
                            "required_status_checks": [{"context": REQUIRED_CHECK}],
                        },
                    },
                    {"type": "non_fast_forward"},
                    {"type": "deletion"},
                    {"type": "required_linear_history"},
                ],
            )
        )
        plan = self.client(fake).plan()
        self.assertFalse(plan.ok)
        self.assertIn("create-ruleset", [action.kind for action in plan.actions])

    def test_existing_non_app_binding_is_preserved_on_merge(self) -> None:
        fake = FakeGitHub().ready()
        rules = [
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": True,
                    "required_status_checks": [
                        {"context": "quality (3.12)", "integration_id": 15368},
                        {"context": REQUIRED_CHECK},
                    ],
                },
            },
            {"type": "non_fast_forward"},
            {"type": "deletion"},
            {"type": "required_linear_history"},
        ]
        fake.add_ruleset(ruleset(1, rules=rules))
        plan = self.client(fake).plan()
        update = next(action for action in plan.actions if action.kind == "update-ruleset")
        assert update.payload is not None
        status = next(
            rule
            for rule in update.payload["rules"]
            if rule["type"] == "required_status_checks"
        )
        entries = {
            entry["context"]: entry
            for entry in status["parameters"]["required_status_checks"]
        }
        self.assertEqual(entries["quality (3.12)"]["integration_id"], 15368)
        self.assertEqual(entries[REQUIRED_CHECK]["integration_id"], 123)

    def test_config_without_app_id_fails_closed_before_any_write(self) -> None:
        missing_app = (
            "schema: change-harness/consumer/v1\n"
            f"repository: {REPO}\n"
            "required_checks:\n"
            "  - change-harness/verdict\n"
        )
        path = self.write_config(missing_app)
        with self.assertRaises(ConfigError) as caught:
            load_config(path)
        self.assertIn("app.app_id", str(caught.exception))

        fake = FakeGitHub()
        client = GitHubSettingsClient(fake, SettingsConfig(repository=REPO), TOKEN)
        plan = client.plan()
        self.assertFalse(plan.ok)
        self.assertTrue(any("app.app_id" in blocker for blocker in plan.blockers))
        with self.assertRaises(GitHubSettingsError):
            client.apply(plan)
        self.assertEqual(fake.calls, [])


class PlanTests(SettingsTestBase):
    def test_plan_creates_environment_and_ruleset_without_writes(self) -> None:
        fake = FakeGitHub()
        plan = self.client(fake).plan()

        self.assertEqual(
            [action.kind for action in plan.actions],
            ["create-environment", "add-environment-branch-policy", "create-ruleset"],
        )
        self.assertEqual(fake.writes(), [])
        self.assertTrue(plan.checks)
        self.assertEqual(
            [check.name for check in plan.checks],
            ["app-installation"],
        )

    def test_plan_has_no_actions_when_settings_already_match(self) -> None:
        fake = FakeGitHub().ready()
        fake.add_ruleset(ruleset(1))
        plan = self.client(fake).plan()

        self.assertTrue(plan.ok)
        self.assertEqual(plan.actions, ())
        self.assertEqual(fake.writes(), [])

    def test_existing_custom_ruleset_satisfies_and_is_preserved(self) -> None:
        fake = FakeGitHub().ready()
        custom = fake.add_ruleset(ruleset(7, name="custom-rules", rules=all_rules()))
        before = json.loads(json.dumps(custom))
        plan = self.client(fake).plan()

        self.assertTrue(plan.ok)
        self.assertEqual(fake.writes(), [])
        self.assertEqual(fake.rulesets[7], before)

    def test_managed_ruleset_drift_is_updated(self) -> None:
        fake = FakeGitHub().ready()
        drifted = fake.add_ruleset(
            ruleset(
                2,
                rules=[
                    {"type": "pull_request", "parameters": {"required_approving_review_count": 1}},
                    {"type": "non_fast_forward"},
                ],
            )
        )
        plan = self.client(fake).plan()

        self.assertEqual([action.kind for action in plan.actions], ["update-ruleset"])
        client = self.client(fake)
        client.apply(plan)

        updated = fake.rulesets[2]
        types = {rule["type"] for rule in updated["rules"]}
        self.assertIn("required_status_checks", types)
        self.assertIn("pull_request", types)
        status = next(
            rule for rule in updated["rules"] if rule["type"] == "required_status_checks"
        )
        self.assertIn(
            REQUIRED_CHECK,
            {
                item["context"]
                for item in status["parameters"]["required_status_checks"]
            },
        )
        self.assertIn("deletion", types)
        self.assertIn("required_linear_history", types)
        self.assertNotEqual(drifted, updated)

    def test_merge_queue_is_added_when_configured(self) -> None:
        fake = FakeGitHub().ready()
        text = base_config(
            extra="merge_queue:\n  enabled: true\n  merge_method: SQUASH\n"
        )
        client = self.client(fake, text)
        plan = client.plan()
        self.assertEqual([action.kind for action in plan.actions], ["create-ruleset"])

        client.apply(plan)
        created = next(iter(fake.rulesets.values()))
        queue = [rule for rule in created["rules"] if rule["type"] == "merge_queue"]
        self.assertEqual(queue[0]["parameters"]["merge_method"], "SQUASH")

    def test_existing_merge_queue_is_preserved_when_not_configured(self) -> None:
        fake = FakeGitHub().ready()
        rules = all_rules() + [
            {"type": "merge_queue", "parameters": {"merge_method": "REBASE"}}
        ]
        fake.add_ruleset(ruleset(3, rules=rules))
        plan = self.client(fake).plan()

        self.assertTrue(plan.ok)
        queue = [
            rule for rule in fake.rulesets[3]["rules"] if rule["type"] == "merge_queue"
        ]
        self.assertEqual(queue[0]["parameters"]["merge_method"], "REBASE")


class ApplyTests(SettingsTestBase):
    def test_apply_creates_and_is_idempotent(self) -> None:
        fake = FakeGitHub()
        client = self.client(fake)
        applied = client.apply()
        self.assertEqual(len(applied), 3)
        self.assertIsNotNone(fake.environment)
        self.assertFalse(fake.environment["can_admins_bypass"])
        self.assertEqual(fake.policies, [{"id": 1, "name": "main", "type": "branch"}])
        self.assertEqual(len(fake.rulesets), 1)
        detail = next(iter(fake.rulesets.values()))
        self.assertEqual(detail["name"], MANAGED_RULESET_NAME)
        self.assertEqual(detail["conditions"]["ref_name"]["include"], ["refs/heads/main"])
        types = {rule["type"] for rule in detail["rules"]}
        self.assertEqual(
            types,
            {
                "required_status_checks",
                "non_fast_forward",
                "deletion",
                "required_linear_history",
            },
        )

        writes_after_first = len(fake.writes())
        second = client.apply()
        self.assertEqual(second, [])
        self.assertEqual(len(fake.writes()), writes_after_first)

    def test_apply_blocks_on_environment_extra_branch_policy(self) -> None:
        fake = FakeGitHub().ready()
        fake.policies.append({"id": 2, "name": "release", "type": "branch"})
        plan = self.client(fake).plan()

        self.assertTrue(any("extra entries" in blocker for blocker in plan.blockers))
        with self.assertRaises(GitHubSettingsError):
            self.client(fake).apply(plan)
        self.assertEqual(fake.writes(), [])

    def test_apply_blocks_on_admin_bypass(self) -> None:
        fake = FakeGitHub().ready()
        fake.environment["can_admins_bypass"] = True
        plan = self.client(fake).plan()

        self.assertTrue(any("admin bypass" in blocker for blocker in plan.blockers))
        with self.assertRaises(GitHubSettingsError):
            self.client(fake).apply(plan)
        self.assertEqual(fake.writes(), [])

    def test_apply_blocks_when_app_is_not_installed(self) -> None:
        fake = FakeGitHub()
        fake.app = None
        plan = self.client(fake).plan()

        self.assertTrue(any("is not installed" in blocker for blocker in plan.blockers))
        with self.assertRaises(GitHubSettingsError):
            self.client(fake).apply(plan)
        self.assertEqual(fake.writes(), [])

    def test_apply_blocks_when_app_does_not_match_config(self) -> None:
        fake = FakeGitHub(app={"id": 111, "app_id": 222, "app_slug": "other-app"})
        plan = self.client(fake).plan()

        self.assertTrue(any("does not match" in blocker for blocker in plan.blockers))
        self.assertEqual(fake.writes(), [])

    def test_apply_blocks_on_environment_without_custom_policy(self) -> None:
        fake = FakeGitHub()
        fake.environment = {
            "name": "admission",
            "can_admins_bypass": False,
            "deployment_branch_policy": {
                "protected_branches": True,
                "custom_branch_policies": False,
            },
        }
        plan = self.client(fake).plan()

        self.assertTrue(any("protected branches" in blocker for blocker in plan.blockers))
        with self.assertRaises(GitHubSettingsError):
            self.client(fake).apply(plan)
        self.assertEqual(fake.writes(), [])

    def test_apply_adds_main_policy_when_custom_list_is_empty(self) -> None:
        fake = FakeGitHub().ready()
        fake.policies = []
        plan = self.client(fake).plan()
        self.assertEqual(
            [action.kind for action in plan.actions],
            ["add-environment-branch-policy", "create-ruleset"],
        )
        self.client(fake).apply(plan)
        self.assertEqual(fake.policies, [{"id": 1, "name": "main", "type": "branch"}])


class CliTests(SettingsTestBase):
    def run_cli(self, argv: list[str], fake: FakeGitHub, environ: dict[str, str]):
        out = io.StringIO()
        err = io.StringIO()
        code = main(
            argv,
            transport=fake,
            environ=environ,
            output=out,
            error=err,
        )
        return code, out.getvalue(), err.getvalue()

    def test_missing_token_fails_before_any_request(self) -> None:
        path = self.write_config(base_config())
        fake = FakeGitHub()
        code, out, err = self.run_cli(
            ["plan", "--config", str(path)],
            fake,
            {},
        )

        self.assertEqual(code, 2)
        self.assertEqual(fake.calls, [])
        self.assertIn("GITHUB_TOKEN", err)
        self.assertNotIn(TOKEN, out + err)

    def test_dry_run_never_writes(self) -> None:
        path = self.write_config(base_config())
        fake = FakeGitHub()
        code, out, err = self.run_cli(
            ["apply", "--dry-run", "--config", str(path)],
            fake,
            {"GITHUB_TOKEN": TOKEN},
        )

        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        self.assertIn("plan: create environment", out)
        self.assertEqual(fake.writes(), [])

    def test_plan_json_output(self) -> None:
        path = self.write_config(base_config())
        fake = FakeGitHub()
        code, out, err = self.run_cli(
            ["plan", "--json", "--config", str(path)],
            fake,
            {"GITHUB_TOKEN": TOKEN},
        )

        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        result = json.loads(out)
        self.assertEqual(result["schema"], "change-harness/github-settings/v0.1")
        self.assertEqual(result["repository"], REPO)
        self.assertFalse(result["ok"])
        self.assertIn(
            "create-ruleset", [action["kind"] for action in result["actions"]]
        )

    def test_apply_cli_succeeds_and_reports_verified(self) -> None:
        path = self.write_config(base_config())
        fake = FakeGitHub()
        code, out, err = self.run_cli(
            ["apply", "--config", str(path)],
            fake,
            {"GITHUB_TOKEN": TOKEN},
        )

        self.assertEqual(code, 0, err)
        self.assertIn("applied: settings verified", out)
        self.assertTrue(fake.environment is not None)

    def test_clean_plan_exits_zero(self) -> None:
        path = self.write_config(base_config())
        fake = FakeGitHub().ready()
        fake.add_ruleset(ruleset(1))
        code, out, err = self.run_cli(
            ["plan", "--config", str(path)],
            fake,
            {"GITHUB_TOKEN": TOKEN},
        )

        self.assertEqual(code, 0, err)
        self.assertIn("no changes", out)

    def test_custom_token_env_is_used(self) -> None:
        path = self.write_config(base_config())
        fake = FakeGitHub()
        code, _, _ = self.run_cli(
            ["plan", "--config", str(path), "--token-env", "CH_TOKEN"],
            fake,
            {"CH_TOKEN": TOKEN, "GITHUB_TOKEN": "wrong-token"},
        )

        self.assertEqual(code, 1)
        self.assertTrue(fake.calls)
        self.assertTrue(all(call[2] == TOKEN for call in fake.calls))


class ErrorTests(SettingsTestBase):
    def test_missing_permission_reports_precise_action(self) -> None:
        fake = FakeGitHub()
        fake.overrides[("GET", RULESETS_URL)] = HttpResponse(
            403, {"message": "Resource not accessible by integration"}
        )
        with self.assertRaises(GitHubSettingsError) as caught:
            self.client(fake).plan()
        message = str(caught.exception)
        self.assertIn("HTTP 403", message)
        self.assertIn("Administration: read", message)
        self.assertNotIn(TOKEN, message)

    def test_invalid_token_reports_action(self) -> None:
        fake = FakeGitHub()
        fake.overrides[("GET", REPO_URL)] = HttpResponse(401, {"message": "Bad credentials"})
        with self.assertRaises(GitHubSettingsError) as caught:
            self.client(fake).plan()
        message = str(caught.exception)
        self.assertIn("HTTP 401", message)
        self.assertIn("valid GitHub token", message)

    def test_malformed_ruleset_list_does_not_read_as_empty(self) -> None:
        fake = FakeGitHub()
        fake.overrides[("GET", RULESETS_URL)] = HttpResponse(200, {"rulesets": []})
        with self.assertRaises(GitHubSettingsError):
            self.client(fake).plan()

    def test_rulesets_unavailable_blocks_creation(self) -> None:
        fake = FakeGitHub().ready()
        fake.overrides[("GET", RULESETS_URL)] = HttpResponse(404, {"message": "Not Found"})
        plan = self.client(fake).plan()

        self.assertTrue(plan.warnings)
        self.assertTrue(any("rulesets are unavailable" in blocker for blocker in plan.blockers))
        self.assertEqual(fake.writes(), [])

    def test_apply_does_not_converge_on_stale_server_state(self) -> None:
        class StaleServer(FakeGitHub):
            def request(self, method, url, token, payload=None):
                response = super().request(method, url, token, payload)
                if method == "POST" and url == f"{REPO_URL}/rulesets":
                    self.rulesets.clear()
                return response

        fake = StaleServer()
        with self.assertRaises(GitHubSettingsError) as caught:
            self.client(fake).apply()
        self.assertIn("did not converge", str(caught.exception))


class CliWiringTests(SettingsTestBase):
    def test_ch_consumer_apply_plan_uses_settings_transport(self) -> None:
        path = self.write_config(base_config())
        fake = FakeGitHub()
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": TOKEN}, clear=False):
            with mock.patch(
                "change_harness.hosts.github_settings.UrllibHttpTransport",
                return_value=fake,
            ):
                with contextlib.redirect_stdout(out):
                    code = cli_main(
                        ["consumer-apply", "plan", "--config", str(path)]
                    )
        self.assertEqual(code, 1)
        self.assertIn("plan: create environment", out.getvalue())
        self.assertEqual(fake.writes(), [])


if __name__ == "__main__":
    unittest.main()



