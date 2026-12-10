"""Tests for the dry-run PPTForge final-state kit generator."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import copy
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

REPO = repo_root()
TOOL = REPO / "scripts" / "ops" / "pptforge_kit.py"
SEATS = ("primary_reviewer", "adversarial_reviewer", "contracts_reviewer")
VALID_FROM = "2099-01-01T00:00:00Z"
VALID_UNTIL = "2100-01-01T00:00:00Z"
EXPECTED_FILES = {
    "root/authority.candidate.json",
    "root/review-policy.candidate.json",
    "root/seat-registry.candidate.json",
    "root/standing-grants.candidate.json",
    "root/verification.candidate.json",
    "apps/adjudicator.candidate.json",
    "apps/merger.candidate.json",
}
APP_FILES = {
    "apps/adjudicator.candidate.json",
    "apps/merger.candidate.json",
}
LIVE_FILES = {
    "root/authority.yaml": "live authority\n",
    "root/review-policy.json": "live policy\n",
    "root/seat-registry.json": "live registry\n",
    "root/standing-grants.json": "live grant\n",
    "root/verification.json": "live verification\n",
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
    spec = importlib.util.spec_from_file_location("pptforge_kit_under_test", TOOL)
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


class KitTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.reviewers = make_reviewers()
        self.grant = make_grant()

    def make_kit(self, **overrides: Any) -> dict[str, Any]:
        values: dict[str, Any] = {
            "root": self.root,
            "repo": "acme/pptforge",
            "reviewers": copy.deepcopy(self.reviewers),
            "grant": copy.deepcopy(self.grant),
            "verification": None,
        }
        values.update(overrides)
        return self.module.build_kit(**values)

    def assert_kit_safe(self, text: str) -> None:
        upper = text.upper()
        self.assertNotIn(str(self.root), text)
        self.assertNotIn('"signature"', text)
        for marker in SECRET_MARKERS:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, upper)


class BuildTests(KitTestCase):
    def test_valid_three_seat_kit(self) -> None:
        kit = self.make_kit(root_principal="human:owner")

        self.assertIsNone(self.module.validate_kit(kit))
        self.assertEqual(kit["schema"], self.module.KIT_SCHEMA)
        self.assertEqual(kit["repo"], "acme/pptforge")
        self.assertEqual(kit["status"], "unsigned-candidate")
        self.assertTrue(kit["unsigned"])
        self.assertFalse(kit["private_keys"])
        self.assertEqual(
            set(kit),
            {
                "schema",
                "repo",
                "status",
                "unsigned",
                "private_keys",
                "authority",
                "review_policy",
                "seat_registry",
                "standing_grant",
                "verification",
                "app_manifests",
            },
        )

        policy = kit["review_policy"]
        self.assertEqual(policy["allowed_seats"], sorted(SEATS))
        self.assertEqual(policy["rules"]["R3"], {"required": 2, "of": 3, "waivers": []})
        self.assertEqual(
            policy["rules"]["C0"],
            {"required": 3, "of": 3, "root": True, "waivers": []},
        )

        registry = kit["seat_registry"]
        self.assertEqual(len(registry["bindings"]), 3)
        self.assertNotIn("signature", registry)

        grant = kit["standing_grant"]
        self.assertEqual(grant["required_seats"], sorted(SEATS))
        self.assertNotIn("signature", grant)
        self.assertNotIn("issued_by", grant)

        verification = kit["verification"]
        self.assertEqual(verification["provider"], "base-ref")
        self.assertEqual(verification["command"], "python -m pytest")
        self.assertEqual(
            verification["workflow"], ".github/workflows/base-ref.yml"
        )
        self.assertEqual(verification["hidden_suite"], "disabled")

        authority = kit["authority"]
        self.assertEqual(authority["schema"], self.module.AUTHORITY_SCHEMA)
        self.assertEqual(
            authority["autonomy"]["current_risk_ceiling"], "R3"
        )
        self.assertEqual(
            authority["seats"]["root"]["principals"], ["human:owner"]
        )
        self.assertEqual(
            authority["seats"]["primary_reviewer"]["principals"],
            ["agent:reviewer-0"],
        )
        self.assertEqual(
            authority["constraints"]["independent_review"],
            {
                "require_distinct_vendor": True,
                "require_distinct_model_family": True,
                "require_distinct_framework": True,
                "require_distinct_context": True,
            },
        )

        self.assert_kit_safe(json.dumps(kit, sort_keys=True))

    def test_exactly_three_complete_reviewers_are_required(self) -> None:
        for count in (0, 1, 2):
            with self.subTest(count=count):
                with self.assertRaises(self.module.PPTForgeKitError):
                    self.make_kit(reviewers=make_reviewers()[:count])
        four = make_reviewers()
        four.append(reviewer("extra_reviewer", 9))
        with self.assertRaises(self.module.PPTForgeKitError):
            self.make_kit(reviewers=four)

        incomplete = make_reviewers()
        del incomplete[1]["framework"]
        with self.assertRaises(self.module.PPTForgeKitError) as error:
            self.make_kit(reviewers=incomplete)
        self.assertIn("missing required fields", str(error.exception))

        unknown = make_reviewers()
        unknown[0]["private_key"] = "not allowed"
        with self.assertRaises(self.module.PPTForgeKitError) as error:
            self.make_kit(reviewers=unknown)
        self.assertIn("unknown fields", str(error.exception))

    def test_duplicate_reviewer_dimensions_are_rejected(self) -> None:
        for field in (
            "seat",
            "principal",
            "key_id",
            "vendor",
            "model_family",
            "framework",
            "context",
        ):
            with self.subTest(field=field):
                reviewers = make_reviewers()
                reviewers[1][field] = reviewers[0][field]
                with self.assertRaises(self.module.PPTForgeKitError) as error:
                    self.make_kit(reviewers=reviewers)
                self.assertIn("distinct", str(error.exception))

    def test_private_keys_and_placeholders_are_rejected(self) -> None:
        private = make_reviewers()
        private[0]["key_id"] = "-----BEGIN PRIVATE KEY-----"
        with self.assertRaises(self.module.PPTForgeKitError) as error:
            self.make_kit(reviewers=private)
        self.assertIn("private key", str(error.exception).lower())

        placeholder = make_reviewers()
        placeholder[0]["principal"] = "agent:REPLACE_WITH_REVIEWER"
        with self.assertRaises(self.module.PPTForgeKitError) as error:
            self.make_kit(reviewers=placeholder)
        self.assertIn("REPLACE_WITH", str(error.exception))

        with self.assertRaises(self.module.PPTForgeKitError):
            self.make_kit(repo="REPLACE_WITH_OWNER/pptforge")
        with self.assertRaises(self.module.PPTForgeKitError):
            self.make_kit(repo="/tmp/pptforge")
        with self.assertRaises(self.module.PPTForgeKitError):
            grant = make_grant()
            grant["grant_id"] = "ghp_" + "a" * 36
            self.make_kit(grant=grant)

    def test_base_ref_provider_and_disabled_hidden_suite_are_required(self) -> None:
        with self.assertRaises(self.module.PPTForgeKitError) as error:
            self.make_kit(verification={"provider": "hidden-tests"})
        self.assertIn("base-ref", str(error.exception))

        with self.assertRaises(self.module.PPTForgeKitError) as error:
            self.make_kit(verification={"hidden_suite": "enabled"})
        self.assertIn("hidden_suite", str(error.exception))

        with self.assertRaises(self.module.PPTForgeKitError):
            self.make_kit(verification={"command": "REPLACE_WITH_COMMAND"})
        with self.assertRaises(self.module.PPTForgeKitError):
            self.make_kit(verification={"workflow": "/tmp/base-ref.yml"})

    def test_grant_rules_are_validated(self) -> None:
        bad_scopes = (
            [{"paths": ["root/**"], "risk": "R1"}],
            [{"paths": ["docs/**"], "risk": "C0"}],
            [{"paths": ["docs/**"], "risk": "C0-critical"}],
            [{"paths": ["../docs/**"], "risk": "R1"}],
        )
        for scopes in bad_scopes:
            with self.subTest(scopes=scopes):
                grant = make_grant()
                grant["scopes"] = scopes
                with self.assertRaises(self.module.PPTForgeKitError):
                    self.make_kit(grant=grant)

        for field in ("grant_id", "valid_from", "valid_until", "scopes"):
            with self.subTest(field=field):
                grant = make_grant()
                del grant[field]
                with self.assertRaises(self.module.PPTForgeKitError):
                    self.make_kit(grant=grant)

        expired = make_grant()
        expired["valid_from"] = "2020-01-01T00:00:00Z"
        expired["valid_until"] = "2020-02-01T00:00:00Z"
        with self.assertRaises(self.module.PPTForgeKitError):
            self.make_kit(grant=expired)

        unknown_seat = make_grant()
        unknown_seat["required_seats"] = ["primary_reviewer", "missing_reviewer"]
        with self.assertRaises(self.module.PPTForgeKitError) as error:
            self.make_kit(grant=unknown_seat)
        self.assertIn("absent from the reviewers", str(error.exception))

        weak_grant = make_grant()
        weak_grant["required_seats"] = ["primary_reviewer"]
        with self.assertRaises(self.module.PPTForgeKitError):
            self.make_kit(grant=weak_grant)

    def test_prebuilt_grant_candidate_is_accepted(self) -> None:
        grant = self.make_kit()["standing_grant"]
        kit = self.make_kit(grant=grant)
        self.assertIsNone(self.module.validate_kit(kit))
        self.assertEqual(kit["standing_grant"], grant)

    def test_build_is_deterministic_and_root_principal_is_supported(self) -> None:
        first = self.make_kit(root_principal="human:owner")
        second = self.make_kit(root_principal="human:owner")
        self.assertEqual(first, second)
        self.assertEqual(
            json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True)
        )

        from_principal_argument = self.module.build_kit(
            "human:owner", "acme/pptforge", make_reviewers(), make_grant()
        )
        self.assertEqual(
            from_principal_argument["authority"]["seats"]["root"]["principals"],
            ["human:owner"],
        )

        from_grant = make_grant()
        from_grant["root_principal"] = "human:grant-owner"
        from_grant["author_principal"] = "agent:grant-author"
        kit = self.make_kit(grant=from_grant)
        self.assertEqual(
            kit["authority"]["seats"]["root"]["principals"],
            ["human:grant-owner"],
        )
        self.assertEqual(
            kit["authority"]["seats"]["author"]["principals"],
            ["agent:grant-author"],
        )

    def test_tampered_kit_is_rejected(self) -> None:
        kit = self.make_kit()
        kit["review_policy"]["rules"]["R3"]["required"] = 1
        with self.assertRaises((self.module.PPTForgeKitError, ValueError)):
            self.module.validate_kit(kit)

        kit = self.make_kit()
        kit["seat_registry"]["bindings"][1]["vendor"] = kit["seat_registry"][
            "bindings"
        ][0]["vendor"]
        with self.assertRaises(self.module.PPTForgeKitError):
            self.module.validate_kit(kit)

        kit = self.make_kit()
        kit["authority"]["autonomy"]["current_risk_ceiling"] = "R0"
        with self.assertRaises(self.module.PPTForgeKitError):
            self.module.validate_kit(kit)

        kit = self.make_kit()
        kit["authority"]["seats"]["primary_reviewer"]["private_key"] = "not allowed"
        with self.assertRaises(self.module.PPTForgeKitError):
            self.module.validate_kit(kit)

        kit = self.make_kit()
        kit["verification"]["provider"] = "hidden-tests"
        with self.assertRaises(self.module.PPTForgeKitError):
            self.module.validate_kit(kit)


class AppManifestTests(KitTestCase):
    def test_manifest_shape_and_placeholders(self) -> None:
        manifests = self.module.build_app_manifests("acme/pptforge")
        self.assertIsNone(self.module.validate_app_manifests(manifests))
        self.assertEqual(set(manifests), {"adjudicator", "merger"})

        adjudicator = manifests["adjudicator"]
        self.assertEqual(adjudicator["name"], "acme-pptforge-adjudicator")
        self.assertEqual(
            adjudicator["url"], "https://github.com/acme/pptforge"
        )
        self.assertEqual(
            adjudicator["default_permissions"],
            {
                "checks": "write",
                "contents": "read",
                "pull_requests": "read",
                "metadata": "read",
            },
        )
        self.assertEqual(adjudicator["default_events"], ["pull_request"])
        self.assertNotIn(
            "write", adjudicator["default_permissions"]["contents"]
        )

        merger = manifests["merger"]
        self.assertEqual(merger["name"], "acme-pptforge-merger")
        self.assertEqual(
            merger["default_permissions"],
            {
                "contents": "write",
                "pull_requests": "read",
                "metadata": "read",
            },
        )
        self.assertEqual(merger["default_events"], [])
        self.assertNotIn("checks", merger["default_permissions"])

        for role, manifest in manifests.items():
            with self.subTest(role=role):
                self.assertFalse(manifest["public"])
                self.assertTrue(
                    manifest["redirect_url"].startswith(
                        f"https://pptforge-{role}.invalid/"
                    )
                )
                self.assertTrue(
                    manifest["hook_attributes"]["url"].startswith(
                        f"https://pptforge-{role}.invalid/"
                    )
                )
                self.assertIs(manifest["hook_attributes"]["active"], False)
                text = json.dumps(manifest, sort_keys=True)
                for field in (
                    "app_id",
                    "client_id",
                    "client_secret",
                    "installation_id",
                    "pem",
                    "private_key",
                    "token",
                    "webhook_secret",
                ):
                    self.assertNotIn(f'"{field}"', text)
                self.assertNotIn("*", text)
                self.assertNotIn("REPLACE_WITH", text.upper())

    def test_kit_carries_the_app_manifest_candidates(self) -> None:
        kit = self.make_kit()
        self.assertEqual(
            kit["app_manifests"],
            self.module.build_app_manifests("acme/pptforge"),
        )
        self.assertIsNone(self.module.validate_kit(kit))

    def test_permission_separation_is_enforced(self) -> None:
        cases: list[tuple[str, Any]] = []

        contents_write = self.module.build_app_manifests("acme/pptforge")
        contents_write["adjudicator"]["default_permissions"][
            "contents"
        ] = "write"
        cases.append(("adjudicator contents write", contents_write))

        checks_read = self.module.build_app_manifests("acme/pptforge")
        checks_read["adjudicator"]["default_permissions"]["checks"] = "read"
        cases.append(("adjudicator no checks write", checks_read))

        merger_checks = self.module.build_app_manifests("acme/pptforge")
        merger_checks["merger"]["default_permissions"]["checks"] = "write"
        cases.append(("merger checks write", merger_checks))

        merger_contents = self.module.build_app_manifests("acme/pptforge")
        merger_contents["merger"]["default_permissions"]["contents"] = "read"
        cases.append(("merger no contents write", merger_contents))

        for name, manifests in cases:
            with self.subTest(case=name):
                with self.assertRaises(self.module.PPTForgeKitError):
                    self.module.validate_app_manifests(manifests)

    def test_invalid_permissions_and_wildcards_are_rejected(self) -> None:
        cases: list[tuple[str, Any]] = []
        for name, permission, access in (
            ("extra permission", "actions", "read"),
            ("admin access", "checks", "admin"),
            ("wildcard key", "*", "read"),
            ("wildcard value", "checks", "*"),
        ):
            manifests = self.module.build_app_manifests("acme/pptforge")
            manifests["adjudicator"]["default_permissions"][permission] = access
            cases.append((name, manifests))

        shared_name = self.module.build_app_manifests("acme/pptforge")
        shared_name["merger"]["name"] = shared_name["adjudicator"]["name"]
        cases.append(("shared name", shared_name))

        credentials = self.module.build_app_manifests("acme/pptforge")
        credentials["adjudicator"]["client_secret"] = "not allowed"
        cases.append(("credential field", credentials))

        private_key = self.module.build_app_manifests("acme/pptforge")
        private_key["merger"]["private_key"] = "-----BEGIN PRIVATE KEY-----"
        cases.append(("private key", private_key))

        for name, manifests in cases:
            with self.subTest(case=name):
                with self.assertRaises(self.module.PPTForgeKitError):
                    self.module.validate_app_manifests(manifests)

    def test_example_manifests_match_the_generator(self) -> None:
        expected = self.module.build_app_manifests("acme/pptforge")
        for role in ("adjudicator", "merger"):
            path = (
                REPO / "examples" / "pptforge" / "apps"
                / f"{role}.candidate.json"
            )
            with self.subTest(role=role):
                self.assertTrue(path.is_file())
                self.assertEqual(
                    json.loads(path.read_text(encoding="utf-8")),
                    expected[role],
                )

    def test_manifest_generation_is_deterministic(self) -> None:
        first = self.module.build_app_manifests("acme/pptforge")
        second = self.module.build_app_manifests("acme/pptforge")
        self.assertEqual(first, second)
        self.assertEqual(
            json.dumps(first, sort_keys=True),
            json.dumps(second, sort_keys=True),
        )

    def test_tampered_kit_manifest_is_rejected(self) -> None:
        kit = self.make_kit()
        kit["app_manifests"]["merger"]["default_permissions"][
            "checks"
        ] = "write"
        with self.assertRaises(self.module.PPTForgeKitError):
            self.module.validate_kit(kit)


class PreviewTests(KitTestCase):
    def test_preview_reports_pending_external_readiness(self) -> None:
        kit = self.make_kit(root_principal="human:owner")
        plan = self.module.preview_kit(self.root, kit)
        readiness = plan["readiness"]
        self.assertEqual(readiness["schema"], self.module.READINESS_SCHEMA)
        self.assertEqual(readiness["repo"], "acme/pptforge")
        self.assertEqual(readiness["status"], "ready-for-signing")
        self.assertFalse(readiness["live_writes"])
        checks = {item["id"]: item["status"] for item in readiness["checks"]}
        self.assertEqual(checks["reviewer-seats"], "pass")
        self.assertEqual(checks["reviewer-keys"], "pass")
        self.assertEqual(checks["root-principal"], "pass")
        self.assertEqual(checks["registry-signature"], "pending")
        self.assertEqual(checks["app-registration"], "pending")
        self.assertEqual(checks["activation-readiness"], "pending")
        self.assertEqual(
            [item["id"] for item in readiness["external_actions"]],
            ["root-sign-registry", "install-apps", "promote-candidates"],
        )
        for action in readiness["external_actions"]:
            self.assertTrue(action["action"])
            self.assertTrue(action["evidence"])
        self.assertEqual(
            plan["readiness"]["checklist"],
            [
                f"[ ] {item['id']}: {item['action']} Evidence: "
                f"{item['evidence']}"
                for item in readiness["external_actions"]
            ],
        )
        self.assertEqual(list(self.root.iterdir()), [])
        self.assert_kit_safe(json.dumps(readiness, sort_keys=True))

        pending = self.module.preview_kit(self.root, self.make_kit())
        pending_checks = {
            item["id"]: item["status"] for item in pending["readiness"]["checks"]
        }
        self.assertEqual(pending["readiness"]["status"], "pending-root")
        self.assertEqual(pending_checks["root-principal"], "pending")

        again = self.module.preview_kit(self.root, kit)
        self.assertEqual(again["readiness"], readiness)

    def test_dry_run_writes_nothing_and_uses_candidate_names(self) -> None:
        plan = self.module.preview_kit(self.root, self.make_kit())

        self.assertEqual(list(self.root.iterdir()), [])
        self.assertFalse((self.root / "root").exists())
        self.assertEqual(plan["schema"], self.module.PLAN_SCHEMA)
        self.assertEqual(plan["mode"], "preview")
        self.assertTrue(plan["dry_run"])
        self.assertTrue(plan["candidate_only"])
        self.assertTrue(plan["unsigned"])
        self.assertFalse(plan["private_keys"])
        self.assertEqual({item["path"] for item in plan["files"]}, EXPECTED_FILES)
        self.assertEqual(set(plan["writes"]), EXPECTED_FILES)
        self.assertEqual(set(plan["digests"]), EXPECTED_FILES)
        self.assertEqual(plan["digest"], "sha256:" + plan["sha256"])
        for relative, text in plan["writes"].items():
            self.assertTrue(relative.endswith(".candidate.json"))
            self.assertEqual(
                text,
                json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n",
                relative,
            )
        self.assert_kit_safe(json.dumps(plan, sort_keys=True))

    def test_preview_is_deterministic(self) -> None:
        first = self.module.preview_kit(self.root, self.make_kit())
        second = self.module.preview_kit(self.root, self.make_kit())
        self.assertEqual(first["digest"], second["digest"])
        self.assertEqual(first["files"], second["files"])
        self.assertEqual(first["writes"], second["writes"])


class WriteTests(KitTestCase):
    def test_write_requires_confirm(self) -> None:
        with self.assertRaises(self.module.PPTForgeKitError) as error:
            self.module.write_kit(self.root, self.make_kit())
        self.assertIn("confirm", str(error.exception))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_write_writes_exactly_seven_candidates(self) -> None:
        kit = self.make_kit()
        plan = self.module.preview_kit(self.root, kit)
        result = self.module.write_kit(self.root, kit, confirm=True)

        actual = {
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(actual, EXPECTED_FILES)
        self.assertEqual(set(result["written"]), EXPECTED_FILES)
        self.assertEqual(result["mode"], "write")
        self.assertFalse(result["dry_run"])
        self.assertEqual(result["digest"], plan["digest"])
        for relative in EXPECTED_FILES:
            self.assertEqual(
                (self.root / relative).read_text(encoding="utf-8"),
                plan["writes"][relative],
            )
        self.assert_kit_safe(json.dumps(result, sort_keys=True))

    def test_live_root_files_are_never_overwritten(self) -> None:
        (self.root / "root").mkdir()
        for relative, text in LIVE_FILES.items():
            (self.root / relative).write_text(text, encoding="utf-8")

        result = self.module.write_kit(self.root, self.make_kit(), confirm=True)

        for relative, text in LIVE_FILES.items():
            with self.subTest(relative=relative):
                self.assertEqual(
                    (self.root / relative).read_text(encoding="utf-8"), text
                )
                self.assertNotIn(relative, result["written"])
        self.assertEqual(set(result["written"]), EXPECTED_FILES)

    def test_existing_non_empty_candidate_requires_force(self) -> None:
        target = self.root / "root/review-policy.candidate.json"
        target.parent.mkdir(parents=True)
        target.write_text("someone else's candidate\n", encoding="utf-8")

        with self.assertRaises(self.module.PPTForgeKitError) as error:
            self.module.write_kit(self.root, self.make_kit(), confirm=True)
        self.assertIn("non-empty", str(error.exception))
        self.assertIn("force", str(error.exception))
        self.assertEqual(
            target.read_text(encoding="utf-8"), "someone else's candidate\n"
        )

        plan = self.module.preview_kit(self.root, self.make_kit())
        self.module.write_kit(self.root, self.make_kit(), confirm=True, force=True)
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            plan["writes"][
                "root/review-policy.candidate.json"
            ],
        )

    def test_empty_candidate_file_may_be_filled(self) -> None:
        target = self.root / "root/authority.candidate.json"
        target.parent.mkdir(parents=True)
        target.write_text("", encoding="utf-8")
        self.module.write_kit(self.root, self.make_kit(), confirm=True)
        self.assertGreater(target.stat().st_size, 0)

    def test_force_must_be_boolean_and_requires_explicit_write(self) -> None:
        for value in (1, 0, "true", None, [True]):
            with self.subTest(force=value):
                with self.assertRaises(self.module.PPTForgeKitError):
                    self.module.write_kit(
                        self.root, self.make_kit(), confirm=True, force=value
                    )
        self.assertEqual(list(self.root.iterdir()), [])

    def test_symlink_target_is_refused(self) -> None:
        outside_dir = tempfile.TemporaryDirectory()
        self.addCleanup(outside_dir.cleanup)
        outside = Path(outside_dir.name) / "outside.json"
        outside.write_text("outside\n", encoding="utf-8")
        target = self.root / "root/verification.candidate.json"
        target.parent.mkdir(parents=True)
        try:
            os.symlink(outside, target)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")

        with self.assertRaises(self.module.PPTForgeKitError) as error:
            self.module.write_kit(
                self.root, self.make_kit(), confirm=True, force=True
            )
        self.assertIn("symlink", str(error.exception))
        self.assertEqual(outside.read_text(encoding="utf-8"), "outside\n")

    def test_symlinked_caller_root_is_refused(self) -> None:
        real = self.root
        link = self.root.parent / f"{self.root.name}-link"
        try:
            os.symlink(real, link)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        self.addCleanup(link.unlink, missing_ok=True)

        with self.assertRaises(self.module.PPTForgeKitError) as error:
            self.module.write_kit(link, self.make_kit(), confirm=True)
        self.assertIn("symlink", str(error.exception))
        self.assertEqual(list(real.iterdir()), [])

    def test_caller_root_must_be_a_directory(self) -> None:
        file_root = self.root / "file"
        file_root.write_text("not a directory\n", encoding="utf-8")
        with self.assertRaises(self.module.PPTForgeKitError):
            self.module.write_kit(file_root, self.make_kit(), confirm=True)
        with self.assertRaises(self.module.PPTForgeKitError):
            self.module.write_kit(self.root / "missing", self.make_kit(), confirm=True)

    def test_mid_write_failure_rolls_back_and_preserves_originals(self) -> None:
        kit = self.make_kit()
        targets = [self.root / relative for _key, relative in self.module.KIT_FILES]
        originals = {
            targets[0]: "original authority\n",
            targets[1]: "original policy\n",
        }
        targets[0].parent.mkdir(parents=True)
        for target, text in originals.items():
            target.write_text(text, encoding="utf-8")

        real_replace = self.module.os.replace
        failing_target = targets[-1]

        def flaky_replace(source: object, destination: object) -> None:
            if Path(destination) == failing_target:
                raise OSError("simulated mid-write failure")
            real_replace(source, destination)

        with mock.patch.object(
            self.module.os, "replace", side_effect=flaky_replace
        ):
            with self.assertRaises(OSError):
                self.module.write_kit(
                    self.root, kit, confirm=True, force=True
                )

        for target, text in originals.items():
            self.assertEqual(target.read_text(encoding="utf-8"), text)
        self.assertFalse(targets[-1].exists())
        self.assertFalse(targets[-2].exists())
        actual = {
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(
            actual,
            {"root/authority.candidate.json", "root/review-policy.candidate.json"},
        )

    def test_digest_is_stable_after_forced_rewrite(self) -> None:
        kit = self.make_kit()
        first = self.module.write_kit(self.root, kit, confirm=True)
        second = self.module.write_kit(self.root, kit, confirm=True, force=True)
        self.assertRegex(first["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(first["digest"], second["digest"])
        self.assertEqual(first["digests"], second["digests"])


class CliTests(KitTestCase):
    def plan_path(self) -> Path:
        path = self.root / "kit-plan.json"
        path.write_text(
            json.dumps(
                {
                    "repo": "acme/pptforge",
                    "reviewers": make_reviewers(),
                    "grant": make_grant(),
                    "root_principal": "human:owner",
                }
            ),
            encoding="utf-8",
        )
        return path

    def run_tool(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(TOOL), *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "PYTHONPATH": str(REPO / "src")},
        )

    def test_plan_json_is_dry_run_and_leaks_no_paths_or_secrets(self) -> None:
        plan = self.plan_path()
        completed = self.run_tool(
            "--root",
            str(self.root),
            "--plan",
            str(plan),
            "--json",
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        document = json.loads(completed.stdout)
        self.assertEqual(document["schema"], self.module.PLAN_SCHEMA)
        self.assertTrue(document["dry_run"])
        self.assertEqual({item["path"] for item in document["files"]}, EXPECTED_FILES)
        self.assertFalse((self.root / "root").exists())
        self.assert_kit_safe(completed.stdout)

    def test_separate_input_files_are_supported(self) -> None:
        reviewers = self.root / "reviewers.json"
        grant = self.root / "grant.json"
        reviewers.write_text(json.dumps(make_reviewers()), encoding="utf-8")
        grant.write_text(json.dumps(make_grant()), encoding="utf-8")

        completed = self.run_tool(
            "--root",
            str(self.root),
            "--repo",
            "acme/pptforge",
            "--reviewers",
            str(reviewers),
            "--grant",
            str(grant),
            "--root-principal",
            "human:owner",
            "--json",
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        document = json.loads(completed.stdout)
        self.assertEqual(document["schema"], self.module.PLAN_SCHEMA)
        self.assertFalse((self.root / "root").exists())
        self.assert_kit_safe(completed.stdout)

    def test_write_mode_writes_candidates_and_requires_force(self) -> None:
        plan = self.plan_path()
        base = ("--root", str(self.root), "--plan", str(plan), "--json")

        first = self.run_tool(*base, "--write")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(
            {
                path.relative_to(self.root).as_posix()
                for path in self.root.rglob("*")
                if path.is_file()
            },
            EXPECTED_FILES | {"kit-plan.json"},
        )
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

    def test_force_without_write_is_a_usage_error(self) -> None:
        plan = self.plan_path()
        completed = self.run_tool(
            "--root", str(self.root), "--plan", str(plan), "--force"
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("--force requires --write", completed.stderr)
        self.assertFalse((self.root / "root").exists())

    def test_missing_inputs_fail_closed(self) -> None:
        completed = self.run_tool(
            "--root",
            str(self.root),
            "--repo",
            "acme/pptforge",
            "--plan",
            "--json",
        )
        self.assertEqual(completed.returncode, 1)
        self.assertIn("reviewers are required", completed.stderr)
        self.assertFalse((self.root / "root").exists())


if __name__ == "__main__":
    unittest.main()
