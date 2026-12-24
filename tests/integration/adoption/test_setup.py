from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from change_harness.cli.main import main
from change_harness.setup import PLAN_SCHEMA, SetupError, build_setup


def plan(**overrides: object) -> dict:
    value: dict = {
        "schema": PLAN_SCHEMA,
        "repo": "ralf003/PPTForge",
        "root_principal": "human:ralf003",
        "harness_sha": "470e1acde88d98d232dc057356bd5a8f6381e967",
        "profile": "pptforge-r2",
        "base_ref_check": "base-ref",
        "test_command": "python -m pytest",
        "reviewers": [
            {"seat": "primary_reviewer", "owner": "a", "agent": "primary", "principal": "agent:primary", "vendor": "v-a", "model_family": "m-a", "framework": "f-a", "context": "c-a"},
            {"seat": "adversarial_reviewer", "owner": "b", "agent": "adversarial", "principal": "agent:adversarial", "vendor": "v-b", "model_family": "m-b", "framework": "f-b", "context": "c-b"},
            {"seat": "contracts_reviewer", "owner": "c", "agent": "contracts", "principal": "agent:contracts", "vendor": "v-c", "model_family": "m-c", "framework": "f-c", "context": "c-c"},
        ],
    }
    value.update(overrides)
    return value


class SetupTests(unittest.TestCase):
    def test_dry_run_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = build_setup(plan(), root=tmp)
            self.assertTrue(result["ok"])
            self.assertFalse(result["written"])
            self.assertFalse((Path(tmp) / "policies").exists())

    def test_write_generates_candidates_without_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = build_setup(plan(), root=tmp, write=True)
            self.assertTrue(result["ok"])
            for name in result["files"]:
                self.assertTrue((Path(tmp) / name).is_file(), name)
            policy = json.loads((Path(tmp) / "policies" / "consumer.policy.json").read_text())
            self.assertEqual(policy["risk_ceiling"], "R2")
            config = (Path(tmp) / "change-harness.candidate.yaml").read_text()
            self.assertIn("repo: ralf003/PPTForge", config)
            self.assertIn("change-harness/verdict", config)
            setup = (Path(tmp) / "SETUP.md").read_text()
            self.assertNotIn("PRIVATE KEY", setup)
            self.assertNotIn("BEGIN ", setup)

    def test_cli_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan_path = Path(tmp) / "plan.json"
            plan_path.write_text(json.dumps(plan()), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = main(["setup", "--plan", str(plan_path), "--root", tmp, "--json"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(out.getvalue())["ok"])
            self.assertFalse((Path(tmp) / "policies").exists())

    def test_existing_files_are_not_overwritten_without_force(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            build_setup(plan(), root=tmp, write=True)
            with self.assertRaises(SetupError):
                build_setup(plan(), root=tmp, write=True)
            build_setup(plan(), root=tmp, write=True, force=True)

    def test_protected_branch_defaults_to_main_and_can_be_changed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            build_setup(plan(), root=tmp, write=True)
            config = (Path(tmp) / "change-harness.candidate.yaml").read_text()
            ruleset = json.loads((Path(tmp) / "ruleset.candidate.json").read_text())
            caller = (Path(tmp) / "base-ref-caller.candidate.yml").read_text()
            self.assertIn("branch: main", config)
            self.assertIn("deployment_branch: main", config)
            self.assertEqual(ruleset["conditions"]["ref_name"]["include"], ["refs/heads/main"])
            self.assertIn("branches: [\"main\"]", caller)

        with tempfile.TemporaryDirectory() as tmp:
            build_setup(plan(branch="release/1.0"), root=tmp, write=True)
            config = (Path(tmp) / "change-harness.candidate.yaml").read_text()
            ruleset = json.loads((Path(tmp) / "ruleset.candidate.json").read_text())
            caller = (Path(tmp) / "base-ref-caller.candidate.yml").read_text()
            self.assertIn("branch: release/1.0", config)
            self.assertIn("deployment_branch: release/1.0", config)
            self.assertEqual(ruleset["name"], "release/1.0 protection")
            self.assertEqual(
                ruleset["conditions"]["ref_name"]["include"],
                ["refs/heads/release/1.0"],
            )
            self.assertIn("branches: [\"release/1.0\"]", caller)

    def test_invalid_protected_branch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for branch in ("", "../main", "release//1.0", "release 1.0"):
                with self.subTest(branch=branch), self.assertRaises(SetupError):
                    build_setup(plan(branch=branch), root=tmp)

    def test_secret_and_invalid_sha_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SetupError):
                build_setup(plan(private_key="nope"), root=tmp)
            with self.assertRaises(SetupError):
                build_setup(plan(harness_sha="short"), root=tmp)

    def test_single_owner_profile_generates_review_and_no_root_approval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = build_setup(
                plan(c0_profile="single-owner"), root=tmp, write=True
            )
            self.assertEqual(result["c0_profile"], "single-owner")
            ruleset = json.loads((Path(tmp) / "ruleset.candidate.json").read_text())
            contexts = [
                item["context"]
                for item in ruleset["rules"][0]["parameters"]["required_status_checks"]
            ]
            self.assertIn("change-harness/verdict", contexts)
            self.assertNotIn("change-harness/root-approval", contexts)
            pull = next(rule for rule in ruleset["rules"] if rule["type"] == "pull_request")
            self.assertEqual(pull["parameters"]["required_approving_review_count"], 0)
            overlay = json.loads(
                (Path(tmp) / "policies" / "consumer.policy.json").read_text()
            )
            self.assertEqual(overlay["c0_profile"], "single-owner")

    def test_multi_custodian_profile_keeps_root_approval_and_zero_reviews(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = build_setup(
                plan(c0_profile="multi-custodian"), root=tmp, write=True
            )
            self.assertEqual(result["c0_profile"], "multi-custodian")
            ruleset = json.loads((Path(tmp) / "ruleset.candidate.json").read_text())
            contexts = [
                item["context"]
                for item in ruleset["rules"][0]["parameters"]["required_status_checks"]
            ]
            self.assertIn("change-harness/root-approval", contexts)
            pull = next(rule for rule in ruleset["rules"] if rule["type"] == "pull_request")
            self.assertEqual(pull["parameters"]["required_approving_review_count"], 0)

    def test_legacy_c0_profile_alias_is_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = build_setup(plan(c0_profile="minimal"), root=tmp)
            self.assertEqual(result["c0_profile"], "single-owner")

    def test_required_checks_are_preserved_in_config_and_ruleset(self) -> None:
        checks = ["quality (3.11)", "base-ref", "change-harness/verdict", "change-harness/root-approval"]
        with tempfile.TemporaryDirectory() as tmp:
            build_setup(plan(required_checks=checks), root=tmp, write=True)
            config = (Path(tmp) / "change-harness.candidate.yaml").read_text()
            ruleset = json.loads((Path(tmp) / "ruleset.candidate.json").read_text())
            self.assertIn("quality (3.11)", config)
            contexts = [item["context"] for item in ruleset["rules"][0]["parameters"]["required_status_checks"]]
            self.assertEqual(contexts, checks)

    def test_required_checks_must_keep_the_gate_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SetupError):
                build_setup(plan(required_checks=["quality (3.11)"]), root=tmp)

    def test_adjudicator_app_id_binds_ruleset_and_config(self) -> None:
        apps = {
            "adjudicator": {"app_id": 101, "installation_id": 201},
            "merger": {"app_id": 102, "installation_id": 202},
        }
        checks = [
            "quality (3.11)",
            "base-ref",
            "change-harness/verdict",
            "change-harness/root-approval",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            build_setup(plan(required_checks=checks, apps=apps), root=tmp, write=True)
            ruleset = json.loads((Path(tmp) / "ruleset.candidate.json").read_text())
            status = next(
                rule
                for rule in ruleset["rules"]
                if rule["type"] == "required_status_checks"
            )
            entries = {
                entry["context"]: entry
                for entry in status["parameters"]["required_status_checks"]
            }
            self.assertEqual(entries["change-harness/verdict"]["integration_id"], 101)
            self.assertEqual(
                entries["change-harness/root-approval"]["integration_id"], 101
            )
            self.assertNotIn("integration_id", entries["quality (3.11)"])
            manifest = (Path(tmp) / "SETUP.md").read_text()
            self.assertIn("adjudicator App", manifest)
            self.assertIn("integration_id: 101", manifest)
            self.assertNotIn("REPLACE_WITH", manifest)

    def test_ledger_ruleset_candidate_generated_when_merger_app_present(self) -> None:
        apps = {
            "adjudicator": {"app_id": 101, "installation_id": 201},
            "merger": {"app_id": 102, "installation_id": 202},
        }
        with tempfile.TemporaryDirectory() as tmp:
            result = build_setup(plan(apps=apps), root=tmp, write=True)
            self.assertIn("ledger-ruleset.candidate.json", result["files"])
            ledger = json.loads(
                (Path(tmp) / "ledger-ruleset.candidate.json").read_text()
            )
            self.assertEqual(
                ledger["conditions"]["ref_name"],
                {"include": ["refs/heads/ledger"], "exclude": []},
            )
            self.assertEqual(
                ledger["bypass_actors"],
                [{"actor_id": 102, "actor_type": "Integration", "bypass_mode": "always"}],
            )
            self.assertEqual(
                {rule["type"] for rule in ledger["rules"]},
                {"update", "deletion", "non_fast_forward"},
            )
            manifest = (Path(tmp) / "SETUP.md").read_text()
            self.assertIn("ledger-ruleset.candidate.json", manifest)

    def test_setup_warns_when_app_id_is_not_supplied(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            build_setup(plan(), root=tmp, write=True)
            ruleset = json.loads((Path(tmp) / "ruleset.candidate.json").read_text())
            status = next(
                rule
                for rule in ruleset["rules"]
                if rule["type"] == "required_status_checks"
            )
            entries = {
                entry["context"]: entry
                for entry in status["parameters"]["required_status_checks"]
            }
            self.assertNotIn("integration_id", entries["change-harness/verdict"])
            manifest = (Path(tmp) / "SETUP.md").read_text()
            self.assertIn("apps.adjudicator.app_id", manifest)
            self.assertIn("context-only", manifest)
            config = (Path(tmp) / "change-harness.candidate.yaml").read_text()
            self.assertIn("app.app_id", config)

    def test_app_id_placeholder_value_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for apps in (
                {"adjudicator": {"app_id": 0}},
                {"adjudicator": {"app_id": "REPLACE_WITH_APP_ID"}},
                {"adjudicator": {}},
            ):
                with self.subTest(apps=apps), self.assertRaises(SetupError):
                    build_setup(plan(apps=apps), root=tmp)

    def test_duplicate_seat_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = plan()
            bad["reviewers"][1]["seat"] = bad["reviewers"][0]["seat"]
            with self.assertRaises(Exception):
                build_setup(bad, root=tmp)


class DualSeatSetupTests(unittest.TestCase):
    def test_dual_setup_plan_writes_two_seat_plan_and_config(self) -> None:
        dual = plan(assurance="dual")
        dual["reviewers"] = dual["reviewers"][:2]
        with tempfile.TemporaryDirectory() as tmp:
            result = build_setup(dual, root=tmp, write=True)

            self.assertTrue(result["ok"])
            self.assertEqual(result["assurance"], "dual")
            self.assertEqual(result["reviewer_count"], 2)
            self.assertIn(
                "two reviewer public keys and runner owners",
                result["external_actions"],
            )
            config = (Path(tmp) / "change-harness.candidate.yaml").read_text()
            self.assertIn("assurance: dual", config)
            self.assertIn("primary_reviewer:", config)
            self.assertIn("adversarial_reviewer:", config)
            self.assertNotIn("contracts_reviewer:", config)
            written = json.loads(
                (Path(tmp) / ".change-harness" / "reviewer-plan.json").read_text()
            )
            self.assertEqual(written["assurance"], "dual")
            self.assertEqual(written["reviewer_count"], 2)
            self.assertEqual(
                [row["seat"] for row in written["seats"]],
                ["primary_reviewer", "adversarial_reviewer"],
            )
            setup = (Path(tmp) / "SETUP.md").read_text()
            self.assertIn("Assurance: `dual` (2 reviewer seats)", setup)
            self.assertNotIn("contracts_reviewer", setup)

    def test_dual_setup_plan_rejects_bad_counts_and_single_assurance(self) -> None:
        cases = (
            plan(assurance="dual"),
            plan(assurance="dual", reviewers=plan()["reviewers"][:1]),
            plan(assurance="single"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            for value in cases:
                with self.subTest(plan=value), self.assertRaises(SetupError):
                    build_setup(value, root=tmp)


if __name__ == "__main__":
    unittest.main()
