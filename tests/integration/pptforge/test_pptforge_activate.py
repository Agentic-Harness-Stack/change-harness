"""Tests for the dry-run PPTForge activation tool."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from change_harness import consumer_config, verification
from change_harness.custody import registry

REPO = repo_root()
TOOL = REPO / "scripts" / "ops" / "pptforge_activate.py"
SEATS = ("primary_reviewer", "adversarial_reviewer", "contracts_reviewer")
VALID_FROM = "2099-01-01T00:00:00Z"
VALID_UNTIL = "2100-01-01T00:00:00Z"
ROOT_KEY_ID = "root-key-pptforge"
BASE_REF_OBSERVED = "base-ref / base-ref"
APP_IDS = {
    "adjudicator": {"app_id": 101, "installation_id": 201},
    "merger": {"app_id": 102, "installation_id": 202},
}
EXPECTED_FILES = {
    "change-harness.candidate.yaml",
    "profiles/r3.candidate.json",
}
EXPECTED_R2_FILES = {
    "change-harness.candidate.yaml",
    "profiles/r2.candidate.json",
}
LIVE_FILES = {
    "change-harness.yaml": "live config\n",
    "profiles/r3.json": "live profile\n",
    "root/authority.yaml": "live authority\n",
    "root/verification.json": "live verification\n",
    "keys/root.pub": "public key material\n",
}
SECRET_MARKERS = (
    "-----BEGIN",
    "PRIVATE KEY",
    "OPENSSH PRIVATE",
    "GHP_",
    "GITHUB_PAT_",
    "AKIA",
    "XOXB-",
    "REPLACE_WITH",
)


def load_module():
    spec = importlib.util.spec_from_file_location(
        "pptforge_activate_under_test", TOOL
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def reviewer(seat: str, index: int) -> dict[str, str]:
    return {
        "seat": seat,
        "principal": f"agent:reviewer-{index}",
        "vendor": f"vendor-{index}",
        "model_family": f"model-{index}",
        "framework": f"framework-{index}",
        "context": f"context-{index}",
        "key_id": f"key-{index}",
    }


def make_reviewers() -> list[dict[str, str]]:
    return [reviewer(seat, index) for index, seat in enumerate(SEATS)]


def make_grant() -> dict[str, Any]:
    return {
        "grant_id": "pptforge-r3-standing",
        "valid_from": VALID_FROM,
        "valid_until": VALID_UNTIL,
        "scopes": [
            {
                "paths": ["docs/**", "templates/hosts/**"],
                "risk": "R1",
                "required_seats": list(SEATS[:2]),
            }
        ],
    }


def signed_registry(reviewers: list[dict[str, str]] | None = None) -> dict[str, Any]:
    entries = copy.deepcopy(reviewers or make_reviewers())
    document = {
        "schema": registry.SEAT_REGISTRY_SCHEMA,
        "version": 1,
        "epoch": 0,
        "description": "Root-signed PPTForge reviewer registry candidate.",
        "bindings": entries,
    }
    return registry.sign_registry(
        document,
        key_id=ROOT_KEY_ID,
        signer=lambda payload: "sig-" + hashlib.sha256(payload).hexdigest(),
    )


def make_apps() -> dict[str, dict[str, int]]:
    return copy.deepcopy(APP_IDS)


def make_plan() -> dict[str, Any]:
    reviewers = make_reviewers()
    return {
        "repo": "acme/pptforge",
        "reviewers": reviewers,
        "grant": make_grant(),
        "root_principal": "human:owner",
        "apps": make_apps(),
        "registry": signed_registry(reviewers),
        "base_ref_check": BASE_REF_OBSERVED,
    }


class ActivationTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.plan = make_plan()

    def write(self, relative: str, text: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def activation(self, plan: dict[str, Any] | None = None):
        return self.module.build_activation(plan or copy.deepcopy(self.plan))

    def assert_safe(self, text: str) -> None:
        upper = text.upper()
        self.assertNotIn(str(self.root), text)
        for marker in SECRET_MARKERS:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, upper)

    def r2_config(self) -> dict[str, Any]:
        config = copy.deepcopy(self.activation()["config"])
        config["autonomy"] = "R2"
        config["profile"] = "profiles/r2.json"
        return config

    def r2_plan(self) -> dict[str, Any]:
        return {
            "target_risk": "R2",
            "config": self.r2_config(),
            "root_principal": "human:owner",
            "apps": make_apps(),
            "registry": signed_registry(),
            "base_ref_check": BASE_REF_OBSERVED,
        }


class BuildActivationTests(ActivationTestCase):
    def test_valid_r3_activation_is_target_first_and_base_ref(self) -> None:
        activation = self.activation()

        self.assertEqual(activation["schema"], self.module.ACTIVATION_SCHEMA)
        self.assertEqual(activation["repo"], "acme/pptforge")
        self.assertEqual(activation["status"], "unsigned-candidate")
        self.assertTrue(activation["candidate_only"])
        self.assertTrue(activation["unsigned"])
        self.assertFalse(activation["private_keys"])

        config = activation["config"]
        self.assertEqual(config["mode"], "enforce")
        self.assertEqual(config["autonomy"], "R3")
        self.assertEqual(config["profile"], "profiles/r3.json")
        self.assertEqual(
            [seat for seat in config["reviewers"]],
            sorted(SEATS),
        )
        self.assertEqual(
            config["required_checks"],
            [
                "quality (3.11)",
                "quality (3.12)",
                "quality (3.13)",
                BASE_REF_OBSERVED,
                "change-harness/verdict",
                "change-harness/root-approval",
            ],
        )
        self.assertNotIn("render-preview", config["required_checks"])
        self.assertTrue(config["merge_queue"]["enabled"])

        verification_document = activation["verification"]
        self.assertEqual(verification_document["provider"], "base-ref")
        self.assertEqual(verification_document["hidden_suite"], "disabled")
        self.assertEqual(
            verification_document["workflow"],
            ".github/workflows/base-ref.yml",
        )
        self.assertEqual(activation["profile"]["autonomy_ceiling"], "R3")
        self.assertIn("tests", activation["profile"]["risks"]["R3"])
        self.assertEqual(
            set(activation["candidate_paths"].values()), EXPECTED_FILES
        )
        self.assertEqual(
            activation["live_paths"],
            {
                "config": "change-harness.yaml",
                "profile": "profiles/r3.json",
            },
        )
        self.assertEqual(activation["target_risk"], "R3")
        self.assertEqual(activation["checks"]["target_first"], True)
        self.assertEqual(activation["checks"]["root_approval"], "change-harness/root-approval")
        self.assertEqual(activation["checks"]["render_preview"], "advisory")
        self.assertFalse(activation["live_writes"])

        apps = activation["apps"]
        self.assertEqual(set(apps), {"adjudicator", "merger"})
        self.assertEqual(
            apps["adjudicator"]["manifest"]["default_permissions"],
            {
                "checks": "write",
                "contents": "read",
                "pull_requests": "read",
                "metadata": "read",
            },
        )
        self.assertEqual(
            apps["merger"]["manifest"]["default_permissions"],
            {
                "contents": "write",
                "pull_requests": "read",
                "metadata": "read",
            },
        )
        self.assertEqual(
            apps["adjudicator"]["manifest"]["default_events"],
            ["pull_request"],
        )
        self.assertEqual(apps["adjudicator"]["app_id"], 101)
        self.assertEqual(apps["adjudicator"]["installation_id"], 201)
        self.assertEqual(apps["merger"]["app_id"], 102)
        self.assertEqual(apps["merger"]["installation_id"], 202)
        self.assertEqual(
            apps["adjudicator"]["manifest_path"],
            "apps/adjudicator.candidate.json",
        )
        self.assertEqual(
            apps["merger"]["manifest_path"], "apps/merger.candidate.json"
        )
        self.assertNotIn(
            "checks", apps["merger"]["manifest"]["default_permissions"]
        )

        plan = activation["activation_plan"]
        self.assertEqual(plan["schema"], self.module.ROOT_PLAN_SCHEMA)
        self.assertEqual(plan["readiness"], activation["readiness"])
        self.assertEqual(plan["status"], "not-live")
        self.assertFalse(plan["live_writes"])
        self.assertEqual(
            plan["root"]["principal"], "human:owner"
        )
        self.assertEqual(
            [entry["seat"] for entry in plan["reviewers"]], sorted(SEATS)
        )
        self.assertEqual(
            {
                entry["seat"]: entry["key_id"]
                for entry in plan["reviewers"]
            },
            {seat: f"key-{index}" for index, seat in enumerate(SEATS)},
        )
        self.assertEqual(plan["required_checks"], config["required_checks"])
        self.assertTrue(plan["auto_merge"]["enabled"])
        self.assertEqual(plan["auto_merge"]["merger_app"], "merger")
        self.assertEqual(plan["auto_merge"]["target_risk"], "R3")
        self.assertEqual(plan["break_glass"]["owner"], "root")
        self.assertFalse(plan["break_glass"]["app_bypass"])
        self.assertEqual(
            [item["id"] for item in plan["checklist"]],
            [
                "root",
                "reviewers",
                "apps",
                "required-checks",
                "auto-merge",
                "break-glass",
            ],
        )
        self.assertTrue(
            all(item["status"] == "pending" for item in plan["checklist"])
        )

        readiness = activation["readiness"]
        self.assertEqual(readiness["schema"], self.module.READINESS_SCHEMA)
        self.assertEqual(readiness["target_risk"], "R3")
        self.assertEqual(readiness["status"], "ready")
        self.assertTrue(readiness["ready"])
        self.assertFalse(readiness["live_writes"])
        self.assertEqual(readiness["root"]["principal"], "human:owner")
        self.assertEqual(readiness["root"]["signature_key_id"], ROOT_KEY_ID)
        self.assertTrue(readiness["root"]["registry_signed"])
        self.assertTrue(readiness["root"]["c0_root_only"])
        self.assertEqual(
            [entry["seat"] for entry in readiness["reviewers"]], sorted(SEATS)
        )
        self.assertEqual(
            {
                entry["seat"]: entry["key_id"]
                for entry in readiness["reviewers"]
            },
            {seat: f"key-{index}" for index, seat in enumerate(SEATS)},
        )
        self.assertEqual(readiness["apps"]["adjudicator"]["app_id"], 101)
        self.assertEqual(readiness["apps"]["merger"]["installation_id"], 202)
        self.assertEqual(readiness["required_checks"], config["required_checks"])
        self.assertEqual(readiness["base_ref"], BASE_REF_OBSERVED)
        self.assertEqual(
            readiness["root_approval"], "change-harness/root-approval"
        )
        self.assertTrue(readiness["target_first"])
        self.assertEqual(
            [item["id"] for item in readiness["checks"]],
            list(self.module.READINESS_CHECK_IDS),
        )
        self.assertTrue(all(item["status"] == "pass" for item in readiness["checks"]))
        self.assertEqual(readiness["blockers"], [])
        self.assertEqual(
            [item["id"] for item in readiness["external_actions"]],
            list(self.module.EXTERNAL_ACTION_IDS),
        )
        for action in readiness["external_actions"]:
            self.assertTrue(action["action"])
            self.assertTrue(action["evidence"])
        self.assertEqual(
            activation["checklist"],
            self.module._checklist_lines(readiness["external_actions"]),
        )
        self.assertIn("adjudicator App 101", " ".join(activation["checklist"]))
        self.assertIn("Evidence:", "\n".join(activation["checklist"]))
        self.assert_safe(json.dumps(activation, sort_keys=True))

    def test_r2_plan_activates_r2_paths_only(self) -> None:
        activation = self.activation(self.r2_plan())

        self.assertEqual(activation["target_risk"], "R2")
        self.assertEqual(activation["config"]["autonomy"], "R2")
        self.assertEqual(activation["config"]["profile"], "profiles/r2.json")
        self.assertEqual(activation["profile"]["autonomy_ceiling"], "R2")
        self.assertNotIn("R3", activation["profile"]["risks"])
        self.assertIn("tests", activation["profile"]["risks"]["R2"])
        self.assertEqual(
            set(activation["candidate_paths"].values()), EXPECTED_R2_FILES
        )
        self.assertEqual(
            activation["live_paths"]["profile"], "profiles/r2.json"
        )
        for path in (
            activation["live_paths"]["profile"],
            activation["candidate_paths"]["profile"],
        ):
            with self.subTest(path=path):
                self.assertNotIn("r3", path.lower())
        checks = activation["required_checks"]
        self.assertIn(BASE_REF_OBSERVED, checks)
        self.assertIn("change-harness/verdict", checks)
        self.assertIn("change-harness/root-approval", checks)
        self.assertEqual(activation["checks"]["autonomy"], "R2")
        self.assertTrue(activation["checks"]["target_first"])
        self.assertFalse(activation["checks"]["r3_first"])
        self.assertEqual(
            activation["checks"]["root_approval"],
            "change-harness/root-approval",
        )
        readiness = activation["readiness"]
        self.assertEqual(readiness["target_risk"], "R2")
        self.assertTrue(readiness["target_first"])
        self.assertFalse(readiness["r3_first"])
        self.assertEqual(readiness["base_ref"], BASE_REF_OBSERVED)
        self.assertEqual(
            [item["id"] for item in readiness["external_actions"]],
            list(self.module.external_action_ids("R2")),
        )
        self.assertIn(
            "first-live-r2",
            [item["id"] for item in readiness["external_actions"]],
        )
        self.assertEqual(
            activation["activation_plan"]["auto_merge"]["target_risk"], "R2"
        )
        preview = self.module.preview_activation(self.root, activation)
        self.assertEqual(
            {item["path"] for item in preview["files"]}, EXPECTED_R2_FILES
        )
        self.assertEqual(preview["target_risk"], "R2")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_r2_target_can_be_derived_from_config(self) -> None:
        plan = self.r2_plan()
        del plan["target_risk"]
        activation = self.activation(plan)
        self.assertEqual(activation["target_risk"], "R2")
        self.assertEqual(activation["config"]["autonomy"], "R2")
        self.assertEqual(activation["profile"]["autonomy_ceiling"], "R2")

    def test_r2_rejects_the_r3_kit(self) -> None:
        plan = copy.deepcopy(self.plan)
        plan["target_risk"] = "R2"
        with self.assertRaises(self.module.PPTForgeActivationError) as error:
            self.activation(plan)
        self.assertIn("conflict", str(error.exception).lower())

    def test_r2_rejects_r3_profile_paths(self) -> None:
        plan = self.r2_plan()
        plan["live_profile_path"] = "profiles/r3.json"
        plan["config"]["profile"] = "profiles/r3.json"
        with self.assertRaises(self.module.PPTForgeActivationError) as error:
            self.activation(plan)
        self.assertIn("R3 path", str(error.exception))

        config_plan = self.r2_plan()
        config_plan["config"] = self.r2_config()
        config_plan["config"]["profile"] = "profiles/r3.json"
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(config_plan)

    def test_r2_rejects_an_r3_profile_document(self) -> None:
        plan = self.r2_plan()
        plan["profile"] = copy.deepcopy(self.activation()["profile"])
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(plan)

        r3_map = self.activation(self.r2_plan())["profile"]
        r3_map["risks"]["R3"] = ["static", "format", "build", "tests"]
        plan = self.r2_plan()
        plan["profile"] = r3_map
        with self.assertRaises(self.module.PPTForgeActivationError) as error:
            self.activation(plan)
        self.assertIn("R3 risk path", str(error.exception))

    def test_conflicting_target_sources_are_rejected(self) -> None:
        plan = self.r2_plan()
        plan["target_risk"] = "R3"
        with self.assertRaises(self.module.PPTForgeActivationError) as error:
            self.activation(plan)
        self.assertIn("conflict", str(error.exception).lower())

    def test_built_kit_document_is_accepted(self) -> None:
        kit_module = self.module._load_kit_module()
        kit = kit_module.build_kit(
            self.root,
            "acme/pptforge",
            make_reviewers(),
            make_grant(),
            root_principal="human:owner",
        )
        activation = self.module.build_activation(
            {
                "kit": kit,
                "apps": make_apps(),
                "registry": signed_registry(),
                "base_ref_check": BASE_REF_OBSERVED,
            }
        )
        self.assertEqual(activation["repo"], "acme/pptforge")
        self.assertEqual(activation["target_risk"], "R3")
        self.assertEqual(
            activation["required_checks"],
            [
                "quality (3.11)",
                "quality (3.12)",
                "quality (3.13)",
                BASE_REF_OBSERVED,
                "change-harness/verdict",
                "change-harness/root-approval",
            ],
        )

    def test_config_only_plan_is_supported(self) -> None:
        config = self.activation()["config"]
        activation = self.module.build_activation(
            {
                "config": config,
                "root_principal": "human:owner",
                "apps": make_apps(),
                "registry": signed_registry(),
            }
        )
        self.assertEqual(activation["repo"], "acme/pptforge")
        self.assertEqual(activation["config"]["required_checks"], config["required_checks"])

    def test_config_path_and_profile_path_are_supported(self) -> None:
        activation = self.activation()
        config_path = self.write(
            "source-change-harness.yaml",
            self.module._config_text(activation["config"]),
        )
        profile_path = self.write(
            "source-r3.json",
            self.module._profile_text(activation["profile"]),
        )
        plan = copy.deepcopy(self.plan)
        plan["config_path"] = str(config_path)
        plan["profile"] = str(profile_path)
        built = self.module.build_activation(plan)
        self.assertEqual(built["config"]["repo"], "acme/pptforge")
        self.assertEqual(built["profile"]["project"], "pptforge")

    def test_invalid_required_checks_are_rejected(self) -> None:
        cases = {
            "missing verdict": [
                "quality (3.11)",
                "quality (3.12)",
                "quality (3.13)",
                BASE_REF_OBSERVED,
                "change-harness/root-approval",
            ],
            "missing root approval": [
                "quality (3.11)",
                "quality (3.12)",
                "quality (3.13)",
                BASE_REF_OBSERVED,
                "change-harness/verdict",
            ],
            "missing quality": [
                "quality (3.11)",
                "quality (3.12)",
                BASE_REF_OBSERVED,
                "change-harness/verdict",
                "change-harness/root-approval",
            ],
            "wrong quality": [
                "quality (3.11)",
                "quality (3.12)",
                "quality (3.10)",
                BASE_REF_OBSERVED,
                "change-harness/verdict",
                "change-harness/root-approval",
            ],
            "render-preview required": [
                "quality (3.11)",
                "quality (3.12)",
                "quality (3.13)",
                BASE_REF_OBSERVED,
                "render-preview",
                "change-harness/verdict",
                "change-harness/root-approval",
            ],
            "hidden check": [
                "quality (3.11)",
                "quality (3.12)",
                "quality (3.13)",
                BASE_REF_OBSERVED,
                "hidden-tests",
                "change-harness/verdict",
                "change-harness/root-approval",
            ],
            "guessed base-ref": [
                "quality (3.11)",
                "quality (3.12)",
                "quality (3.13)",
                "base-ref",
                "change-harness/verdict",
                "change-harness/root-approval",
            ],
            "duplicate": [
                "quality (3.11)",
                "quality (3.12)",
                "quality (3.13)",
                BASE_REF_OBSERVED,
                "change-harness/verdict",
                "change-harness/root-approval",
                "change-harness/verdict",
            ],
        }
        for name, checks in cases.items():
            with self.subTest(case=name):
                plan = copy.deepcopy(self.plan)
                plan["required_checks"] = list(checks)
                with self.assertRaises(self.module.PPTForgeActivationError):
                    self.activation(plan)

    def test_invalid_profile_is_rejected(self) -> None:
        base_profile = self.activation()["profile"]
        cases: dict[str, dict[str, Any]] = {}

        ceiling = copy.deepcopy(base_profile)
        ceiling["autonomy_ceiling"] = "R2"
        cases["ceiling"] = ceiling

        missing_tests = copy.deepcopy(base_profile)
        missing_tests["risks"]["R3"] = ["static", "format", "build", "render"]
        cases["missing tests"] = missing_tests

        missing_phase = copy.deepcopy(base_profile)
        missing_phase["cadences"]["merge"] = ["static", "format", "build", "tests"]
        cases["not executable"] = missing_phase

        bad_schema = copy.deepcopy(base_profile)
        bad_schema["schema"] = "change-harness/verification-profile/v9"
        cases["schema"] = bad_schema

        unknown = copy.deepcopy(base_profile)
        unknown["extra"] = True
        cases["unknown field"] = unknown

        for name, profile in cases.items():
            with self.subTest(case=name):
                plan = copy.deepcopy(self.plan)
                plan["profile"] = profile
                with self.assertRaises(self.module.PPTForgeActivationError):
                    self.activation(plan)

    def test_placeholders_and_secrets_are_rejected(self) -> None:
        placeholder = copy.deepcopy(self.plan)
        placeholder["reviewers"][0]["principal"] = "agent:REPLACE_WITH_REVIEWER"
        with self.assertRaises(self.module.PPTForgeActivationError) as error:
            self.activation(placeholder)
        self.assertIn("REPLACE_WITH", str(error.exception))

        secret = copy.deepcopy(self.plan)
        secret["reviewers"][0]["key_id"] = "ghp_" + "a" * 36
        with self.assertRaises(self.module.PPTForgeActivationError) as error:
            self.activation(secret)
        self.assertIn("secret", str(error.exception).lower())

        grant_secret = copy.deepcopy(self.plan)
        grant_secret["grant"]["grant_id"] = "AKIA" + "B" * 16
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(grant_secret)

        profile_placeholder = copy.deepcopy(self.plan)
        profile_placeholder["profile"] = self.activation()["profile"]
        profile_placeholder["profile"]["phases"]["tests"][
            "command"
        ] = "REPLACE_WITH_TEST_COMMAND"
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(profile_placeholder)

        private_key = copy.deepcopy(self.plan)
        private_key["verification"] = {
            "command": "-----BEGIN PRIVATE KEY-----",
        }
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(private_key)

        app_placeholder = copy.deepcopy(self.plan)
        app_placeholder["apps"]["adjudicator"]["app_id"] = "REPLACE_WITH_APP"
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(app_placeholder)

        check_placeholder = copy.deepcopy(self.plan)
        check_placeholder["required_checks"] = [
            "quality (3.11)",
            "quality (3.12)",
            "quality (3.13)",
            "base-ref # REPLACE_WITH_OBSERVED_NAME",
            "change-harness/verdict",
        ]
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(check_placeholder)

        registry_key_placeholder = copy.deepcopy(self.plan)
        registry_key_placeholder["registry"]["signature"][
            "key_id"
        ] = "REPLACE_WITH_ROOT_KEY"
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(registry_key_placeholder)

    def test_missing_root_reviewer_app_and_check_values_are_rejected(self) -> None:
        cases: dict[str, dict[str, Any]] = {}

        missing_root = copy.deepcopy(self.plan)
        del missing_root["root_principal"]
        cases["missing root"] = missing_root

        default_root = copy.deepcopy(self.plan)
        default_root["root_principal"] = "human:root"
        cases["default root"] = default_root

        missing_apps = copy.deepcopy(self.plan)
        del missing_apps["apps"]
        cases["missing apps"] = missing_apps

        missing_installation = copy.deepcopy(self.plan)
        missing_installation["apps"]["merger"].pop("installation_id")
        cases["missing installation"] = missing_installation

        missing_registry = copy.deepcopy(self.plan)
        del missing_registry["registry"]
        cases["missing registry"] = missing_registry

        missing_checks = copy.deepcopy(self.plan)
        missing_checks["required_checks"] = [
            "quality (3.11)",
            "quality (3.12)",
            "quality (3.13)",
            "change-harness/verdict",
            "change-harness/root-approval",
        ]
        cases["missing base-ref"] = missing_checks

        missing_observed = copy.deepcopy(self.plan)
        del missing_observed["base_ref_check"]
        cases["missing observed base-ref"] = missing_observed

        guessed_observed = copy.deepcopy(self.plan)
        guessed_observed["base_ref_check"] = "base-ref"
        cases["guessed observed base-ref"] = guessed_observed

        missing_root_approval = copy.deepcopy(self.plan)
        missing_root_approval["required_checks"] = [
            "quality (3.11)",
            "quality (3.12)",
            "quality (3.13)",
            BASE_REF_OBSERVED,
            "change-harness/verdict",
        ]
        cases["missing root approval"] = missing_root_approval

        for name, plan in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(self.module.PPTForgeActivationError):
                    self.activation(plan)

    def test_reviewer_and_registry_readiness_is_enforced(self) -> None:
        reviewers = make_reviewers()
        bad_reviewers = copy.deepcopy(reviewers)
        bad_reviewers[0]["key_id"] = bad_reviewers[1]["key_id"]
        duplicate_reviewers = copy.deepcopy(self.plan)
        duplicate_reviewers["reviewers"] = bad_reviewers
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(duplicate_reviewers)

        unsigned = copy.deepcopy(self.plan)
        unsigned["registry"].pop("signature")
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(unsigned)

        tampered = copy.deepcopy(self.plan)
        tampered["registry"]["bindings"][0]["principal"] = "agent:other"
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(tampered)

        root_equals_reviewer = copy.deepcopy(self.plan)
        root_equals_reviewer["root_principal"] = "agent:reviewer-0"
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(root_equals_reviewer)

        wrong_root_key = copy.deepcopy(self.plan)
        wrong_root_key["root_key_id"] = "some-other-root-key"
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(wrong_root_key)

    def test_profile_path_must_stay_relative(self) -> None:
        plan = copy.deepcopy(self.plan)
        plan["profile_path"] = "/tmp/r3.json"
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(plan)

        plan = copy.deepcopy(self.plan)
        plan["profile_path"] = "profiles/other.json"
        plan["config"] = {"profile": "profiles/r3.json"}
        with self.assertRaises(self.module.PPTForgeActivationError):
            self.activation(plan)

    def test_build_is_deterministic(self) -> None:
        first = self.activation()
        second = self.activation()
        self.assertEqual(first, second)
        self.assertEqual(
            json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True)
        )

    def test_human_checklist_names_external_actions_and_evidence(self) -> None:
        activation = self.activation()
        text = self.module.human_checklist(activation)
        self.assertEqual(text, self.module.render_checklist(activation))
        self.assertIn("repo: acme/pptforge", text)
        self.assertIn("root registry signing key: " + ROOT_KEY_ID, text)
        for action in activation["readiness"]["external_actions"]:
            self.assertIn(action["id"], text)
            self.assertIn(action["evidence"], text)
        self.assertIn("adjudicator App 101", text)
        self.assertIn("merger App 102", text)
        self.assertIn("Evidence:", text)
        self.assertNotIn(str(self.root), text)
        upper = text.upper()
        for marker in SECRET_MARKERS:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, upper)

    def test_app_and_installation_ids_are_carried_in_the_plan(self) -> None:
        plan = copy.deepcopy(self.plan)
        plan["apps"] = {
            "adjudicator": {"app_id": 101, "installation_id": 201},
            "merger": {"app_id": 102, "installation_id": "202"},
        }
        activation = self.activation(plan)
        self.assertEqual(activation["apps"]["adjudicator"]["app_id"], 101)
        self.assertEqual(
            activation["apps"]["adjudicator"]["installation_id"], 201
        )
        self.assertEqual(activation["apps"]["merger"]["app_id"], 102)
        self.assertEqual(
            activation["apps"]["merger"]["installation_id"], 202
        )
        self.assertEqual(
            activation["activation_plan"]["apps"]["adjudicator"]["app_id"],
            101,
        )
        self.assertEqual(
            activation["activation_plan"]["apps"]["merger"]["installation_id"],
            202,
        )

    def test_shared_or_invalid_app_ids_are_rejected(self) -> None:
        cases = (
            {
                "adjudicator": {"app_id": 7, "installation_id": 8},
                "merger": {"app_id": 7, "installation_id": 9},
            },
            {
                "adjudicator": {"app_id": 7, "installation_id": 8},
                "merger": {"app_id": 9, "installation_id": 8},
            },
            {
                "adjudicator": {"app_id": 0, "installation_id": 8},
                "merger": {"app_id": 9, "installation_id": 10},
            },
            {
                "adjudicator": {"app_id": True, "installation_id": 8},
                "merger": {"app_id": 9, "installation_id": 10},
            },
            {
                "adjudicator": {"app_id": "not-a-number"},
                "merger": {"app_id": 9, "installation_id": 10},
            },
            {
                "adjudicator": {"app_id": 7, "installation_id": 8},
                "merger": {"app_id": 9, "installation_id": 10},
                "other": {"app_id": 11, "installation_id": 12},
            },
            {
                "adjudicator": {
                    "app_id": 7,
                    "installation_id": 8,
                    "client_secret": "not allowed",
                },
                "merger": {"app_id": 9, "installation_id": 10},
            },
        )
        for apps in cases:
            with self.subTest(apps=apps):
                plan = copy.deepcopy(self.plan)
                plan["apps"] = apps
                with self.assertRaises(self.module.PPTForgeActivationError):
                    self.activation(plan)

    def test_tampered_apps_and_plan_are_rejected(self) -> None:
        activation = self.activation()
        cases: list[tuple[str, dict[str, Any]]] = []

        manifest_permission = copy.deepcopy(activation)
        manifest_permission["apps"]["merger"]["manifest"][
            "default_permissions"
        ]["checks"] = "write"
        cases.append(("manifest permission", manifest_permission))

        shared_ids = copy.deepcopy(activation)
        shared_ids["apps"]["adjudicator"]["app_id"] = 5
        shared_ids["apps"]["merger"]["app_id"] = 5
        shared_ids["apps"]["adjudicator"]["installation_id"] = 11
        shared_ids["apps"]["merger"]["installation_id"] = 12
        shared_ids["activation_plan"]["apps"]["adjudicator"]["app_id"] = 5
        shared_ids["activation_plan"]["apps"]["merger"]["app_id"] = 5
        shared_ids["activation_plan"]["apps"]["adjudicator"][
            "installation_id"
        ] = 11
        shared_ids["activation_plan"]["apps"]["merger"][
            "installation_id"
        ] = 12
        cases.append(("shared ids", shared_ids))

        live_writes = copy.deepcopy(activation)
        live_writes["live_writes"] = True
        cases.append(("live writes", live_writes))

        plan_live = copy.deepcopy(activation)
        plan_live["activation_plan"]["live_writes"] = True
        cases.append(("plan live writes", plan_live))

        app_bypass = copy.deepcopy(activation)
        app_bypass["activation_plan"]["break_glass"]["app_bypass"] = True
        cases.append(("app bypass", app_bypass))

        missing_checklist = copy.deepcopy(activation)
        missing_checklist["activation_plan"]["checklist"].pop()
        cases.append(("missing checklist", missing_checklist))

        wrong_checks = copy.deepcopy(activation)
        wrong_checks["activation_plan"]["required_checks"].pop()
        cases.append(("wrong checks", wrong_checks))

        wrong_reviewer = copy.deepcopy(activation)
        wrong_reviewer["activation_plan"]["reviewers"][0][
            "principal"
        ] = "agent:someone-else"
        cases.append(("wrong reviewer", wrong_reviewer))

        not_target_first = copy.deepcopy(activation)
        not_target_first["checks"]["target_first"] = False
        cases.append(("not target-first", not_target_first))

        wrong_target = copy.deepcopy(activation)
        wrong_target["checks"]["autonomy"] = "R2"
        cases.append(("wrong target", wrong_target))

        missing_root_approval = copy.deepcopy(activation)
        missing_root_approval["checks"]["root_approval"] = "change-harness/verdict"
        cases.append(("wrong root approval", missing_root_approval))

        advisory_required = copy.deepcopy(activation)
        advisory_required["checks"]["render_preview"] = "required"
        cases.append(("advisory required", advisory_required))

        wrong_readiness = copy.deepcopy(activation)
        wrong_readiness["readiness"]["ready"] = False
        cases.append(("readiness false", wrong_readiness))

        for name, tampered in cases:
            with self.subTest(case=name):
                with self.assertRaises(self.module.PPTForgeActivationError):
                    self.module.preview_activation(self.root, tampered)
        self.assertEqual(list(self.root.iterdir()), [])


class PreviewWriteTests(ActivationTestCase):
    def test_preview_writes_nothing_and_uses_candidate_names(self) -> None:
        activation = self.activation()
        preview = self.module.preview_activation(self.root, activation)

        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(preview["schema"], self.module.PREVIEW_SCHEMA)
        self.assertEqual(preview["mode"], "preview")
        self.assertTrue(preview["dry_run"])
        self.assertTrue(preview["candidate_only"])
        self.assertEqual({item["path"] for item in preview["files"]}, EXPECTED_FILES)
        self.assertEqual(set(preview["writes"]), EXPECTED_FILES)
        self.assertEqual(set(preview["digests"]), EXPECTED_FILES)
        self.assertEqual(preview["digest"], "sha256:" + preview["sha256"])
        self.assert_safe(json.dumps(preview, sort_keys=True))

    def test_preview_bytes_load_with_existing_loaders(self) -> None:
        activation = self.activation()
        preview = self.module.preview_activation(self.root, activation)
        with tempfile.TemporaryDirectory() as name:
            target = Path(name)
            (target / "profiles").mkdir()
            (target / "change-harness.yaml").write_text(
                preview["writes"]["change-harness.candidate.yaml"],
                encoding="utf-8",
            )
            (target / "profiles/r3.json").write_text(
                preview["writes"]["profiles/r3.candidate.json"],
                encoding="utf-8",
            )
            config = consumer_config.load_config(
                target / "change-harness.yaml", require_repository=False
            )
            profile = verification.load_profile(target / "profiles/r3.json")
        self.assertEqual(config.mode, "enforce")
        self.assertEqual(config.autonomy, "R3")
        self.assertEqual(profile.autonomy_ceiling, "R3")
        planned = verification.plan(profile, "merge", "R3")
        self.assertTrue(planned.ok)
        self.assertFalse(planned.blocked)

    def test_preview_is_deterministic(self) -> None:
        activation = self.activation()
        first = self.module.preview_activation(self.root, activation)
        second = self.module.preview_activation(self.root, activation)
        self.assertEqual(first["digest"], second["digest"])
        self.assertEqual(first["files"], second["files"])
        self.assertEqual(first["writes"], second["writes"])

    def test_write_requires_confirm(self) -> None:
        with self.assertRaises(self.module.PPTForgeActivationError) as error:
            self.module.write_activation(self.root, self.activation())
        self.assertIn("confirm", str(error.exception))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_write_writes_only_consumer_candidates(self) -> None:
        for relative, text in LIVE_FILES.items():
            self.write(relative, text)
        activation = self.activation()
        preview = self.module.preview_activation(self.root, activation)
        result = self.module.write_activation(self.root, activation, confirm=True)

        self.assertEqual(set(result["written"]), EXPECTED_FILES)
        self.assertEqual(result["digest"], preview["digest"])
        for relative, text in LIVE_FILES.items():
            with self.subTest(relative=relative):
                self.assertEqual(
                    (self.root / relative).read_text(encoding="utf-8"), text
                )
                self.assertNotIn(relative, result["written"])
        for relative in EXPECTED_FILES:
            actual = (self.root / relative).read_text(encoding="utf-8")
            self.assertEqual(actual, preview["writes"][relative])
            self.assertNotIn("PRIVATE KEY", actual.upper())
            self.assertNotIn("REPLACE_WITH", actual.upper())
        self.assertFalse((self.root / "apps").exists())
        self.assertFalse(activation["live_writes"])

    def test_existing_non_empty_candidate_requires_force(self) -> None:
        target = self.write("change-harness.candidate.yaml", "someone else\n")
        with self.assertRaises(self.module.PPTForgeActivationError) as error:
            self.module.write_activation(
                self.root, self.activation(), confirm=True
            )
        self.assertIn("non-empty", str(error.exception))
        self.assertIn("force", str(error.exception))
        self.assertEqual(target.read_text(encoding="utf-8"), "someone else\n")

        preview = self.module.preview_activation(self.root, self.activation())
        self.module.write_activation(
            self.root, self.activation(), confirm=True, force=True
        )
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            preview["writes"]["change-harness.candidate.yaml"],
        )

    def test_symlink_candidate_is_refused(self) -> None:
        outside_dir = tempfile.TemporaryDirectory()
        self.addCleanup(outside_dir.cleanup)
        outside = Path(outside_dir.name) / "outside.yaml"
        outside.write_text("outside\n", encoding="utf-8")
        target = self.root / "change-harness.candidate.yaml"
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(outside, target)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")

        with self.assertRaises(self.module.PPTForgeActivationError) as error:
            self.module.write_activation(
                self.root, self.activation(), confirm=True, force=True
            )
        self.assertIn("symlink", str(error.exception))
        self.assertEqual(outside.read_text(encoding="utf-8"), "outside\n")

    def test_mid_write_failure_rolls_back_and_preserves_originals(self) -> None:
        original = self.write("change-harness.candidate.yaml", "original\n")
        real_replace = self.module.os.replace
        failing_target = self.root / "profiles/r3.candidate.json"

        def flaky_replace(source: object, destination: object) -> None:
            if str(destination) == str(failing_target):
                raise OSError("simulated mid-write failure")
            real_replace(source, destination)

        with mock.patch.object(
            self.module.os, "replace", side_effect=flaky_replace
        ):
            with self.assertRaises(OSError):
                self.module.write_activation(
                    self.root, self.activation(), confirm=True, force=True
                )

        self.assertEqual(original.read_text(encoding="utf-8"), "original\n")
        self.assertFalse(failing_target.exists())
        actual = {
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(actual, {"change-harness.candidate.yaml"})

    def test_root_and_live_paths_are_never_targeted(self) -> None:
        activation = self.activation()
        for candidate in (
            "root/authority.candidate.json",
            "keys/root.candidate.json",
            "change-harness.yaml",
            "profiles/r3.json",
        ):
            with self.subTest(candidate=candidate):
                tampered = copy.deepcopy(activation)
                tampered["candidate_paths"]["config"] = candidate
                with self.assertRaises(self.module.PPTForgeActivationError):
                    self.module.write_activation(
                        self.root, tampered, confirm=True, force=True
                    )
        self.assertEqual(list(self.root.iterdir()), [])

    def test_no_network_calls(self) -> None:
        with (
            mock.patch(
                "socket.create_connection",
                side_effect=AssertionError("network call attempted"),
            ),
            mock.patch(
                "urllib.request.urlopen",
                side_effect=AssertionError("network call attempted"),
            ),
        ):
            activation = self.activation()
            preview = self.module.preview_activation(self.root, activation)
            self.module.write_activation(self.root, activation, confirm=True)
        self.assertTrue(preview["dry_run"])


class CliTests(ActivationTestCase):
    def plan_path(self) -> Path:
        return self.write("activation-plan.json", json.dumps(self.plan))

    def run_tool(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(TOOL), *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "PYTHONPATH": str(REPO / "src")},
        )

    def test_cli_target_flag_selects_r2(self) -> None:
        plan = self.r2_plan()
        del plan["target_risk"]
        path = self.write("r2-plan.json", json.dumps(plan))
        completed = self.run_tool(
            "--root",
            str(self.root),
            "--plan",
            str(path),
            "--target",
            "R2",
            "--json",
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        document = json.loads(completed.stdout)
        self.assertEqual(document["target_risk"], "R2")
        self.assertEqual(
            {item["path"] for item in document["files"]}, EXPECTED_R2_FILES
        )
        self.assertFalse((self.root / "profiles/r3.candidate.json").exists())

    def test_cli_target_flag_must_match_the_plan(self) -> None:
        path = self.plan_path()
        completed = self.run_tool(
            "--root",
            str(self.root),
            "--plan",
            str(path),
            "--target",
            "R2",
            "--json",
        )
        self.assertEqual(completed.returncode, 1)
        self.assertIn("conflict", completed.stderr.lower())

    def test_plan_json_is_dry_run(self) -> None:
        plan = self.plan_path()
        completed = self.run_tool(
            "--root", str(self.root), "--plan", str(plan), "--json"
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        document = json.loads(completed.stdout)
        self.assertEqual(document["schema"], self.module.PREVIEW_SCHEMA)
        self.assertTrue(document["dry_run"])
        self.assertEqual(
            {item["path"] for item in document["files"]}, EXPECTED_FILES
        )
        self.assertFalse((self.root / "change-harness.candidate.yaml").exists())
        self.assertFalse((self.root / "profiles").exists())

    def test_write_mode_writes_candidates_and_requires_force(self) -> None:
        plan = self.plan_path()
        base = ("--root", str(self.root), "--plan", str(plan), "--json")

        first = self.run_tool(*base, "--write")
        self.assertEqual(first.returncode, 0, first.stderr)
        actual = {
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(actual, EXPECTED_FILES | {"activation-plan.json"})
        first_bytes = {
            relative: (self.root / relative).read_bytes()
            for relative in EXPECTED_FILES
        }

        second = self.run_tool(*base, "--write")
        self.assertEqual(second.returncode, 1)
        self.assertIn("force", second.stderr)
        for relative, data in first_bytes.items():
            self.assertEqual((self.root / relative).read_bytes(), data)

        third = self.run_tool(*base, "--write", "--force")
        self.assertEqual(third.returncode, 0, third.stderr)
        for relative, data in first_bytes.items():
            self.assertEqual((self.root / relative).read_bytes(), data)

    def test_checklist_prints_actions_without_writing(self) -> None:
        plan = self.plan_path()
        completed = self.run_tool(
            "--root", str(self.root), "--plan", str(plan), "--checklist"
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("PPTForge activation readiness checklist", completed.stdout)
        self.assertIn("root-registry-signing", completed.stdout)
        self.assertIn("Evidence:", completed.stdout)
        self.assertFalse((self.root / "change-harness.candidate.yaml").exists())
        self.assertFalse((self.root / "profiles").exists())

        conflict = self.run_tool(
            "--root",
            str(self.root),
            "--plan",
            str(plan),
            "--checklist",
            "--write",
        )
        self.assertEqual(conflict.returncode, 2)
        self.assertIn("--checklist", conflict.stderr)
        self.assertFalse((self.root / "change-harness.candidate.yaml").exists())

    def test_force_without_write_is_a_usage_error(self) -> None:
        completed = self.run_tool(
            "--root", str(self.root), "--plan", str(self.plan_path()), "--force"
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("--force requires --write", completed.stderr)
        self.assertFalse((self.root / "change-harness.candidate.yaml").exists())

    def test_invalid_plan_fails_closed(self) -> None:
        plan = copy.deepcopy(self.plan)
        plan["required_checks"] = ["base-ref", "change-harness/verdict"]
        path = self.write("bad-plan.json", json.dumps(plan))
        completed = self.run_tool(
            "--root", str(self.root), "--plan", str(path), "--json"
        )
        self.assertEqual(completed.returncode, 1)
        error = json.loads(completed.stderr)
        self.assertFalse(error["ok"])
        self.assertIn("quality", error["error"])
        self.assertFalse((self.root / "change-harness.candidate.yaml").exists())


if __name__ == "__main__":
    unittest.main()
