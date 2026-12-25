from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.hosts import reviewer_providers as providers
from change_harness.review import reviewer_onboarding
from change_harness.setup import PLAN_SCHEMA, build_setup


def provider_plan(*seats: dict) -> dict:
    return {
        "schema": "change-harness/reviewer-plan/v0.1",
        "assurance": "dual",
        "target_risk": "R2",
        "seats": list(seats),
    }


class ProviderPresetTests(unittest.TestCase):
    def test_minimal_presets_and_runner_defaults(self) -> None:
        workbuddy = providers.get_provider("workbuddy-code-cli")
        self.assertTrue(workbuddy.personal)
        self.assertEqual(workbuddy.execution, "command")
        self.assertEqual(
            workbuddy.default_runner_location,
            providers.RUNNER_LOCATION_GITHUB_ACTIONS,
        )
        self.assertIn(
            providers.RUNNER_LOCATION_GITHUB_ACTIONS,
            workbuddy.allowed_runner_locations,
        )
        self.assertEqual(workbuddy.required_fields, ())
        self.assertEqual(workbuddy.optional_fields, ("internet_environment",))
        self.assertEqual(
            workbuddy.api_key_secret_name, "CHANGE_HARNESS_WORKBUDDY_API_KEY"
        )
        self.assertEqual(workbuddy.api_key_runtime_env, "CODEBUDDY_API_KEY")
        self.assertEqual(
            dict(workbuddy.region_variables),
            {"CODEBUDDY_INTERNET_ENVIRONMENT": "internal"},
        )
        for forbidden in ("enterprise_id", "agent_id", "session_id"):
            self.assertNotIn(forbidden, workbuddy.required_fields)
            self.assertNotIn(forbidden, workbuddy.optional_fields)

        kilo = providers.get_provider("kilo-cloud")
        self.assertEqual(kilo.execution, "http-json")
        self.assertEqual(
            kilo.default_runner_location,
            providers.RUNNER_LOCATION_GITHUB_ACTIONS,
        )
        self.assertEqual(kilo.api_key_secret_name, "CHANGE_HARNESS_KILO_API_KEY")
        self.assertEqual(kilo.api_key_runtime_env, "KILO_API_KEY")
        self.assertEqual(kilo.required_fields, ())

        local = providers.get_provider("local-agent")
        self.assertEqual(
            local.default_runner_location, providers.RUNNER_LOCATION_LOCAL
        )
        self.assertEqual(local.allowed_runner_locations, ("local",))

        managed = providers.get_provider("workbuddy-managed-agent")
        self.assertEqual(
            managed.required_fields,
            ("enterprise_id", "agent_id", "session_id"),
        )
        self.assertIn("workspace_id", managed.optional_fields)

    def test_public_presets_are_json_serializable_and_complete(self) -> None:
        document = [dict(item) for item in providers.public_provider_presets()]
        ids = {item["id"] for item in document}
        self.assertTrue(
            {
                "local-agent",
                "kilo-cloud",
                "workbuddy-code-cli",
                "workbuddy-managed-agent",
                "custom",
            }.issubset(ids)
        )
        serialized = json.dumps(document, sort_keys=True)
        self.assertNotIn("ck_", serialized)
        self.assertNotIn("PRIVATE KEY", serialized)


class ProviderRunnerCompatibilityTests(unittest.TestCase):
    def test_cloud_and_cli_default_to_github_actions_and_local_stays_local(self) -> None:
        config = providers.normalize_seat_provider_config(
            {"provider": "workbuddy-code-cli"}
        )
        assert config is not None
        self.assertEqual(config.runner_location, "github-actions")
        self.assertEqual(config.fields, {})

        kilo = providers.normalize_seat_provider_config({"provider": "kilo-cloud"})
        assert kilo is not None
        self.assertEqual(kilo.runner_location, "github-actions")

        local = providers.normalize_seat_provider_config({"provider": "local-agent"})
        assert local is not None
        self.assertEqual(local.runner_location, "local")

        with self.assertRaisesRegex(providers.ReviewerProviderError, "remains local"):
            providers.normalize_seat_provider_config(
                {"provider": "local-agent", "runner_location": "github-actions"}
            )

    def test_rejects_unknown_provider_and_invalid_runner_location(self) -> None:
        with self.assertRaises(providers.ReviewerProviderError):
            providers.normalize_seat_provider_config({"provider": "unknown"})
        with self.assertRaises(providers.ReviewerProviderError):
            providers.normalize_seat_provider_config(
                {"provider": "kilo-cloud", "runner_location": "remote"}
            )
        with self.assertRaises(providers.ReviewerProviderError):
            providers.normalize_seat_provider_config({"provider": "kilo-cloud", "runner_location": "mars"})
        with self.assertRaises(providers.ReviewerProviderError):
            providers.normalize_seat_provider_config(
                {"provider": "kilo-cloud", "provider_config": {"unknown": "x"}}
            )

    def test_workbuddy_cli_rejects_enterprise_fields_and_accepts_region(self) -> None:
        for field in ("enterprise_id", "agent_id", "session_id", "workspace_id"):
            with self.subTest(field=field), self.assertRaises(
                providers.ReviewerProviderError
            ):
                providers.normalize_seat_provider_config(
                    {"provider": "workbuddy-code-cli", field: "value"}
                )
        config = providers.normalize_seat_provider_config(
            {
                "provider": "workbuddy-code-cli",
                "internet_environment": "internal",
            }
        )
        assert config is not None
        self.assertEqual(config.fields, {"internet_environment": "internal"})
        with self.assertRaises(providers.ReviewerProviderError):
            providers.normalize_seat_provider_config(
                {
                    "provider": "workbuddy-code-cli",
                    "internet_environment": "external",
                }
            )

    def test_managed_agent_required_fields_are_provider_only(self) -> None:
        with self.assertRaisesRegex(
            providers.ReviewerProviderError, "enterprise_id.*agent_id.*session_id"
        ):
            providers.normalize_seat_provider_config(
                {"provider": "workbuddy-managed-agent"}
            )
        config = providers.normalize_seat_provider_config(
            {
                "provider": "workbuddy-managed-agent",
                "enterprise_id": "ent-1",
                "agent_id": "agent-1",
                "session_id": "session-1",
            }
        )
        assert config is not None
        self.assertEqual(config.provider, "workbuddy-managed-agent")
        self.assertEqual(
            config.fields,
            {
                "enterprise_id": "ent-1",
                "agent_id": "agent-1",
                "session_id": "session-1",
            },
        )


class DeploymentRequirementTests(unittest.TestCase):
    def test_minimal_workbuddy_cli_and_kilo_cloud_requirements(self) -> None:
        requirements = providers.analyze_reviewer_seats(
            [
                {"seat": "primary_reviewer", "provider": "workbuddy-code-cli"},
                {"seat": "adversarial_reviewer", "provider": "kilo-cloud"},
            ]
        )
        self.assertEqual(
            requirements.github_actions_seats,
            ("primary_reviewer", "adversarial_reviewer"),
        )
        self.assertEqual(
            requirements.reviewer_secret_names,
            (
                "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY",
                "CHANGE_HARNESS_REVIEWER_ADVERSARIAL_REVIEWER_PRIVATE_KEY",
            ),
        )
        self.assertEqual(
            requirements.provider_secret_names,
            ("CHANGE_HARNESS_KILO_API_KEY", "CHANGE_HARNESS_WORKBUDDY_API_KEY"),
        )
        self.assertEqual(
            requirements.variables,
            (("CODEBUDDY_INTERNET_ENVIRONMENT", "internal"),),
        )
        self.assertEqual(
            providers.PROVIDER_RUNTIME_ENV_NAMES,
            {
                "CHANGE_HARNESS_KILO_API_KEY": "KILO_API_KEY",
                "CHANGE_HARNESS_WORKBUDDY_API_KEY": "CODEBUDDY_API_KEY",
                "CHANGE_HARNESS_COZE_API_KEY": "COZE_API_TOKEN",
            },
        )

    def test_local_agent_does_not_require_github_secrets(self) -> None:
        requirements = providers.analyze_reviewer_seats(
            [
                {"seat": "primary_reviewer", "provider": "local-agent"},
                {"seat": "adversarial_reviewer", "provider": "kilo-cloud"},
            ]
        )
        self.assertEqual(
            requirements.github_actions_seats, ("adversarial_reviewer",)
        )
        self.assertEqual(
            requirements.reviewer_secret_names,
            ("CHANGE_HARNESS_REVIEWER_ADVERSARIAL_REVIEWER_PRIVATE_KEY",),
        )
        self.assertEqual(
            requirements.provider_secret_names, ("CHANGE_HARNESS_KILO_API_KEY",)
        )
        self.assertEqual(requirements.variables, ())

    def test_duplicate_seat_and_normalized_secret_names_are_blocked(self) -> None:
        with self.assertRaisesRegex(
            providers.ReviewerProviderError, "duplicate seat"
        ):
            providers.analyze_reviewer_seats(
                [
                    {"seat": "primary_reviewer", "provider": "kilo-cloud"},
                    {"seat": "primary_reviewer", "provider": "workbuddy-code-cli"},
                ]
            )
        with self.assertRaisesRegex(
            providers.ReviewerProviderError, "duplicate private-key secret"
        ):
            providers.analyze_reviewer_seats(
                [
                    {"seat": "primary_reviewer", "provider": "kilo-cloud"},
                    {"seat": "primary-reviewer", "provider": "kilo-cloud"},
                ]
            )

    def test_reviewer_secret_name_contract(self) -> None:
        self.assertEqual(
            providers.reviewer_private_key_secret_name("primary_reviewer"),
            "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY",
        )
        self.assertEqual(
            providers.reviewer_private_key_secret_name("contracts-reviewer"),
            "CHANGE_HARNESS_REVIEWER_CONTRACTS_REVIEWER_PRIVATE_KEY",
        )
        self.assertTrue(
            providers.is_reviewer_private_key_secret_name(
                "CHANGE_HARNESS_REVIEWER_ADVERSARIAL_REVIEWER_PRIVATE_KEY"
            )
        )
        self.assertFalse(
            providers.is_reviewer_private_key_secret_name(
                "CHANGE_HARNESS_REVIEWER_"
            )
        )


class ReviewerPlanProviderTests(unittest.TestCase):
    def test_minimal_workbuddy_cli_plan_derives_metadata_without_enterprise_fields(self) -> None:
        plan = provider_plan(
            {
                "seat": "primary_reviewer",
                "provider": "workbuddy-code-cli",
            },
            {
                "seat": "adversarial_reviewer",
                "provider": "kilo-cloud",
                "internet_environment": None,
            },
        )
        normalized = reviewer_onboarding.build_reviewer_plan(plan)
        by_seat = {item["seat"]: item for item in normalized["seats"]}
        workbuddy = by_seat["primary_reviewer"]
        self.assertEqual(workbuddy["provider"], "workbuddy-code-cli")
        self.assertEqual(workbuddy["runner_location"], "github-actions")
        self.assertEqual(workbuddy["execution"], "command")
        self.assertEqual(workbuddy["vendor"], "workbuddy")
        self.assertEqual(workbuddy["model_family"], "workbuddy-personal")
        for forbidden in (
            "enterprise_id",
            "agent_id",
            "session_id",
            "workspace_id",
        ):
            self.assertNotIn(forbidden, workbuddy)
        kilo = by_seat["adversarial_reviewer"]
        self.assertEqual(kilo["provider"], "kilo-cloud")
        self.assertEqual(kilo["runner_location"], "github-actions")
        self.assertEqual(kilo["execution"], "http-json")
        self.assertNotIn("internet_environment", kilo)
        self.assertNotIn("ck_", json.dumps(normalized))

    def test_legacy_plan_is_unchanged_without_provider_fields(self) -> None:
        plan = provider_plan(
            {
                "seat": "primary_reviewer",
                "owner": "a",
                "agent": "primary",
                "principal": "agent:primary",
                "vendor": "v-a",
                "model_family": "m-a",
                "framework": "f-a",
                "context": "c-a",
                "execution": "command",
                "signing": "runtime",
            },
            {
                "seat": "adversarial_reviewer",
                "owner": "b",
                "agent": "adversarial",
                "principal": "agent:adversarial",
                "vendor": "v-b",
                "model_family": "m-b",
                "framework": "f-b",
                "context": "c-b",
                "execution": "http-json",
                "signing": "runtime",
            },
        )
        normalized = reviewer_onboarding.build_reviewer_plan(plan)
        for item in normalized["seats"]:
            self.assertNotIn("provider", item)
            self.assertNotIn("runner_location", item)

    def test_managed_agent_keeps_required_fields_and_cli_rejects_them(self) -> None:
        managed = {
            "seat": "primary_reviewer",
            "provider": "workbuddy-managed-agent",
            "enterprise_id": "ent-1",
            "agent_id": "agent-1",
            "session_id": "session-1",
        }
        other = {
            "seat": "adversarial_reviewer",
            "provider": "kilo-cloud",
        }
        normalized = reviewer_onboarding.build_reviewer_plan(
            provider_plan(managed, other)
        )
        by_seat = {item["seat"]: item for item in normalized["seats"]}
        self.assertEqual(by_seat["primary_reviewer"]["enterprise_id"], "ent-1")
        self.assertEqual(by_seat["primary_reviewer"]["agent_id"], "agent-1")
        self.assertEqual(by_seat["primary_reviewer"]["session_id"], "session-1")

        missing = dict(managed)
        missing.pop("session_id")
        with self.assertRaisesRegex(
            reviewer_onboarding.ReviewerOnboardingError, "requires provider fields"
        ):
            reviewer_onboarding.build_reviewer_plan(provider_plan(missing, other))

        cli = {
            "seat": "primary_reviewer",
            "provider": "workbuddy-code-cli",
            "enterprise_id": "ent-1",
        }
        with self.assertRaisesRegex(
            reviewer_onboarding.ReviewerOnboardingError, "only supported"
        ):
            reviewer_onboarding.build_reviewer_plan(provider_plan(cli, other))

    def test_plan_scan_rejects_workbuddy_api_key_values(self) -> None:
        plan = provider_plan(
            {
                "seat": "primary_reviewer",
                "provider": "workbuddy-code-cli",
                "context": "ck_live_secret_value_123456",
            },
            {"seat": "adversarial_reviewer", "provider": "kilo-cloud"},
        )
        with self.assertRaisesRegex(
            reviewer_onboarding.ReviewerOnboardingError, "secret material"
        ):
            reviewer_onboarding.build_reviewer_plan(plan)

    def test_setup_plan_accepts_minimal_workbuddy_cli_and_kilo_cloud(self) -> None:
        plan_document = {
            "schema": PLAN_SCHEMA,
            "assurance": "dual",
            "reviewer_count": 2,
            "repo": "ralf003/PPTForge",
            "root_principal": "human:ralf003",
            "harness_sha": "470e1acde88d98d232dc057356bd5a8f6381e967",
            "profile": "pptforge-r2",
            "base_ref_check": "base-ref",
            "test_command": "python -m pytest",
            "reviewers": [
                {"seat": "primary_reviewer", "provider": "workbuddy-code-cli"},
                {"seat": "adversarial_reviewer", "provider": "kilo-cloud"},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            result = build_setup(plan_document, root=tmp, write=True)
            self.assertTrue(result["ok"])
            written = json.loads(
                (Path(tmp) / ".change-harness" / "reviewer-plan.json").read_text(
                    encoding="utf-8"
                )
            )
            seats = {item["seat"]: item for item in written["seats"]}
            self.assertEqual(
                seats["primary_reviewer"]["provider"], "workbuddy-code-cli"
            )
            self.assertEqual(
                seats["primary_reviewer"]["runner_location"], "github-actions"
            )
            self.assertEqual(seats["adversarial_reviewer"]["provider"], "kilo-cloud")
            self.assertEqual(
                seats["adversarial_reviewer"]["runner_location"],
                "github-actions",
            )
            for forbidden in ("enterprise_id", "agent_id", "session_id"):
                self.assertNotIn(forbidden, seats["primary_reviewer"])



class CozeProviderTests(unittest.TestCase):
    def test_coze_preset_fields_secret_and_runner(self) -> None:
        provider = providers.get_provider("coze")
        self.assertEqual(provider.label, "Coze Agent API")
        self.assertEqual(provider.execution, "http-json")
        self.assertEqual(provider.default_runner_location, "github-actions")
        self.assertEqual(provider.allowed_runner_locations, ("github-actions", "local"))
        self.assertEqual(provider.required_fields, ("bot_id",))
        self.assertEqual(provider.optional_fields, ("base_url", "user_id"))
        self.assertEqual(provider.api_key_secret_name, "CHANGE_HARNESS_COZE_API_KEY")
        self.assertEqual(provider.api_key_runtime_env, "COZE_API_TOKEN")
        self.assertTrue(provider.personal)

    def test_coze_provider_config_normalizes_and_requires_bot_id(self) -> None:
        config = providers.normalize_seat_provider_config(
            {
                "provider": "coze",
                "runner_location": "local",
                "provider_config": {"bot_id": "bot-123", "base_url": "https://api.coze.com"},
            }
        )
        assert config is not None
        self.assertEqual(config.provider, "coze")
        self.assertEqual(config.runner_location, "local")
        self.assertEqual(config.fields["bot_id"], "bot-123")
        self.assertEqual(config.fields["base_url"], "https://api.coze.com")
        with self.assertRaisesRegex(providers.ReviewerProviderError, "bot_id"):
            providers.normalize_seat_provider_config({"provider": "coze"})



if __name__ == "__main__":
    unittest.main()
