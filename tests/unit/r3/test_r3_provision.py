"""Tests for the deterministic offline R3 provisioning adapter."""

from __future__ import annotations

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from change_harness.review import r3_provision
from change_harness.review.review_policy import SCHEMA as REVIEW_POLICY_SCHEMA
from change_harness.review.r3_provision import (
    DEFAULT_VERIFICATION,
    KIT_SCHEMA,
    REVIEW_POLICY_FILE,
    SEAT_REGISTRY_FILE,
    STANDING_GRANT_FILE,
    VERIFICATION_FILE,
    VERIFICATION_SCHEMA,
    R3ProvisionError,
    build_kit,
    build_verification_provider,
    preview_kit,
    validate_kit,
    validate_verification_provider,
    write_kit,
)
from change_harness.review.r3_seats import (
    SEAT_REGISTRY_SCHEMA,
    STANDING_GRANT_SCHEMA,
    R3SeatsError,
)

SEATS = ["primary_reviewer", "adversarial_reviewer", "contracts_reviewer"]
VALID_FROM = "2099-01-01T00:00:00Z"
VALID_UNTIL = "2100-01-01T00:00:00Z"
SCOPES = [
    {
        "paths": ["docs/design/**", "templates/hosts/**"],
        "risk": "R1",
        "required_seats": SEATS[:2],
    }
]
FORBIDDEN_PATHS = [
    "root/**",
    ".github/**",
    "scripts/**",
    "gate/**",
    "src/**",
    "spec/**",
    "policies/**",
]
EXPECTED_FILES = {
    REVIEW_POLICY_FILE,
    SEAT_REGISTRY_FILE,
    STANDING_GRANT_FILE,
    VERIFICATION_FILE,
}
BASE_REF_VERIFICATION = {
    "schema": VERIFICATION_SCHEMA,
    "provider": "base-ref",
    "command": "python -m pytest",
    "workflow": ".github/workflows/base-ref.yml",
    "hidden_suite": "disabled",
}


def make_binding(seat: str, index: int, **overrides: Any) -> dict[str, Any]:
    binding: dict[str, Any] = {
        "seat": seat,
        "principal": f"agent:reviewer-{index}",
        "vendor": f"vendor-{index}",
        "model_family": f"model-{index}",
        "framework": f"framework-{index}",
        "context": f"context-{index}",
        "key_id": f"key-{index}",
    }
    binding.update(overrides)
    return binding


def make_roster() -> list[dict[str, Any]]:
    return [make_binding(seat, index) for index, seat in enumerate(SEATS)]


def make_kit(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "repo": "acme/example-repo",
        "seats": make_roster(),
        "grant_id": "r3-candidate-example",
        "valid_from": VALID_FROM,
        "valid_until": VALID_UNTIL,
        "scopes": copy.deepcopy(SCOPES),
        "forbidden_paths": list(FORBIDDEN_PATHS),
    }
    values.update(overrides)
    return build_kit(**values)


class KitBuildTests(unittest.TestCase):
    def test_valid_three_seat_two_of_three_kit(self) -> None:
        kit = make_kit()

        self.assertIsNone(validate_kit(kit))
        self.assertEqual(kit["schema"], KIT_SCHEMA)
        self.assertEqual(kit["repo"], "acme/example-repo")
        self.assertTrue(kit["unsigned"])
        self.assertFalse(kit["private_keys"])

        policy = kit["review_policy"]
        self.assertEqual(policy["schema"], REVIEW_POLICY_SCHEMA)
        self.assertEqual(policy["allowed_seats"], sorted(SEATS))
        self.assertEqual(
            policy["rules"]["R3"], {"required": 2, "of": 3, "waivers": []}
        )
        self.assertEqual(
            policy["rules"]["C0"],
            {"required": 3, "of": 3, "root": True, "waivers": []},
        )

        registry = kit["seat_registry"]
        self.assertEqual(registry["schema"], SEAT_REGISTRY_SCHEMA)
        self.assertNotIn("signature", registry)
        self.assertEqual(len(registry["bindings"]), 3)

        grant = kit["standing_grant"]
        self.assertEqual(grant["schema"], STANDING_GRANT_SCHEMA)
        self.assertNotIn("signature", grant)
        self.assertNotIn("issued_by", grant)
        self.assertEqual(grant["required_seats"], sorted(SEATS))
        self.assertEqual(grant["grant_id"], "r3-candidate-example")

        self.assertEqual(kit["verification"], BASE_REF_VERIFICATION)
        self.assertEqual(kit["verification"], DEFAULT_VERIFICATION)

        text = json.dumps(kit)
        self.assertNotIn('"signature"', text)
        self.assertNotIn("PRIVATE KEY", text.upper())

    def test_accepts_agent_to_binding_mapping(self) -> None:
        roster = {
            f"agent-{index}": make_binding(seat, index)
            for index, seat in enumerate(SEATS)
        }
        kit = make_kit(seats=roster)
        self.assertIsNone(validate_kit(kit))
        self.assertEqual(
            kit["review_policy"]["allowed_seats"], sorted(SEATS)
        )

    def test_build_is_deterministic(self) -> None:
        first = make_kit()
        second = make_kit()
        self.assertEqual(first, second)
        self.assertEqual(
            json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True)
        )
        self.assertEqual(first["verification"], second["verification"])

    def test_verification_defaults_to_base_ref(self) -> None:
        kit = make_kit()

        self.assertEqual(
            kit["verification"],
            {
                "schema": "change-harness/verification-provider/v0.1",
                "provider": "base-ref",
                "command": "python -m pytest",
                "workflow": ".github/workflows/base-ref.yml",
                "hidden_suite": "disabled",
            },
        )
        self.assertIsNone(validate_verification_provider(kit["verification"]))
        self.assertEqual(build_verification_provider(), kit["verification"])

    def test_verification_overrides_are_merged_over_defaults(self) -> None:
        kit = make_kit(verification={"hidden_suite": "enabled"})

        self.assertEqual(kit["verification"]["provider"], "base-ref")
        self.assertEqual(kit["verification"]["hidden_suite"], "enabled")
        self.assertEqual(
            kit["verification"]["command"], "python -m pytest"
        )
        self.assertEqual(
            kit["verification"]["workflow"], ".github/workflows/base-ref.yml"
        )

    def test_hidden_tests_verification_provider_is_accepted(self) -> None:
        kit = make_kit(
            verification={
                "provider": "hidden-tests",
                "command": "python -m pytest tests/",
                "workflow": ".github/workflows/hidden-tests.yml",
                "hidden_suite": "enabled",
            }
        )

        self.assertEqual(kit["verification"]["provider"], "hidden-tests")
        self.assertEqual(kit["verification"]["hidden_suite"], "enabled")
        self.assertIsNone(validate_kit(kit))

        minimal = make_kit(verification={"provider": "hidden-tests"})
        self.assertEqual(minimal["verification"]["provider"], "hidden-tests")
        self.assertEqual(minimal["verification"]["command"], "python -m pytest")

    def test_invalid_verification_providers_and_fields_are_rejected(self) -> None:
        cases: tuple[dict[str, Any], ...] = (
            {"provider": "other"},
            {"provider": None},
            {"schema": "change-harness/verification-provider/v9"},
            {"command": ""},
            {"command": "   "},
            {"workflow": ""},
            {"workflow": "\t"},
            {"hidden_suite": "maybe"},
            {"hidden_suite": None},
        )
        for overrides in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(R3ProvisionError):
                    make_kit(verification=overrides)

        kit = make_kit()
        kit["verification"]["provider"] = "other"
        with self.assertRaises(R3ProvisionError) as error:
            validate_kit(kit)
        self.assertIn("base-ref or hidden-tests", str(error.exception))

        with self.assertRaises(R3ProvisionError):
            build_verification_provider({"unknown": "value"})
        with self.assertRaises(R3ProvisionError):
            build_verification_provider(["not", "a", "mapping"])

    def test_verification_rejects_placeholders_secrets_and_absolute_paths(
        self,
    ) -> None:
        cases = (
            ("command", "python -m pytest REPLACE_WITH_COMMAND"),
            ("command", "ghp_" + "a" * 36),
            ("workflow", "-----BEGIN PRIVATE KEY-----"),
            ("command", "/usr/bin/python -m pytest"),
            ("command", "python --root=/tmp/tests"),
            ("workflow", "/tmp/base-ref.yml"),
            ("workflow", "C:\\workflows\\base-ref.yml"),
            ("workflow", "../workflows/base-ref.yml"),
        )
        for field, value in cases:
            with self.subTest(field=field, value=value):
                with self.assertRaises(R3ProvisionError):
                    build_verification_provider({field: value})
                with self.assertRaises(R3ProvisionError):
                    make_kit(verification={field: value})

    def test_duplicate_seat_and_key_are_rejected_with_clear_errors(self) -> None:
        duplicate_seat = make_roster()
        duplicate_seat[1]["seat"] = duplicate_seat[0]["seat"]
        with self.assertRaises(R3SeatsError) as seat_error:
            make_kit(seats=duplicate_seat)
        self.assertIn("duplicate seat", str(seat_error.exception))

        duplicate_key = make_roster()
        duplicate_key[2]["key_id"] = duplicate_key[0]["key_id"]
        with self.assertRaises(R3SeatsError) as key_error:
            make_kit(seats=duplicate_key)
        self.assertIn("duplicate key_id", str(key_error.exception))

    def test_duplicate_seat_in_a_tampered_kit_is_rejected(self) -> None:
        kit = make_kit()
        kit["seat_registry"]["bindings"][1]["seat"] = kit["seat_registry"][
            "bindings"
        ][0]["seat"]
        with self.assertRaises(R3SeatsError) as error:
            validate_kit(kit)
        self.assertIn("duplicate seat", str(error.exception))

    def test_weak_quorums_are_rejected(self) -> None:
        cases = (
            ("R3", {"required": 1, "of": 3, "waivers": []}),
            ("R2", {"required": 1, "of": 2, "waivers": []}),
            ("C0", {"required": 3, "of": 3, "waivers": []}),
            ("C0", {"required": 2, "of": 2, "root": True, "waivers": []}),
        )
        for risk, rule in cases:
            with self.subTest(risk=risk, rule=rule):
                kit = make_kit()
                kit["review_policy"]["rules"][risk] = rule
                with self.assertRaises(R3SeatsError):
                    validate_kit(kit)

    def test_grant_level_quorum_weakening_is_rejected(self) -> None:
        kit = make_kit()
        kit["standing_grant"]["required_seats"] = SEATS[:1]
        with self.assertRaises(R3ProvisionError) as floor_error:
            validate_kit(kit)
        self.assertIn("R3 policy quorum floor", str(floor_error.exception))

        kit = make_kit()
        kit["standing_grant"]["required_seats"] = SEATS[:2]
        kit["standing_grant"]["scopes"] = [
            {
                "paths": ["docs/**"],
                "risk": "R1",
                "required_seats": [SEATS[2]],
            }
        ]
        with self.assertRaises(R3ProvisionError) as subset_error:
            validate_kit(kit)
        self.assertIn("subset of grant required_seats", str(subset_error.exception))

        kit = make_kit()
        kit["standing_grant"]["scopes"][0] = {
            "paths": ["docs/**"],
            "risk": "C0-SCOPED",
            "required_seats": [SEATS[0]],
        }
        with self.assertRaises(R3ProvisionError) as c0_error:
            validate_kit(kit)
        self.assertIn("C0-scoped", str(c0_error.exception))

        legal = make_kit()
        legal["standing_grant"]["required_seats"] = SEATS[:2]
        self.assertIsNone(validate_kit(legal))

    def test_kit_markers_are_required(self) -> None:
        cases = (
            ("schema", None),
            ("schema", "change-harness/other/v0.1"),
            ("status", None),
            ("status", "signed"),
            ("unsigned", None),
            ("unsigned", False),
            ("private_keys", None),
            ("private_keys", True),
            ("repo", None),
            ("verification", None),
        )
        for key, value in cases:
            with self.subTest(key=key, value=value):
                kit = make_kit()
                if value is None:
                    del kit[key]
                else:
                    kit[key] = value
                with self.assertRaises(R3ProvisionError):
                    validate_kit(kit)

    def test_c0_and_c0_scoped_violations_are_rejected(self) -> None:
        for risk in ("C0", "C0-critical"):
            with self.subTest(risk=risk):
                with self.assertRaises(R3SeatsError) as error:
                    make_kit(scopes=[{"paths": ["docs/**"], "risk": risk}])
                self.assertIn("cannot be delegated", str(error.exception))

        c0_scope = {
            "paths": ["docs/**"],
            "risk": "C0-scoped",
            "required_seats": SEATS[:1],
        }
        with self.assertRaises(R3SeatsError) as scope_error:
            make_kit(scopes=[c0_scope])
        self.assertIn("C0-scoped", str(scope_error.exception))

        with self.assertRaises(R3SeatsError):
            make_kit(scopes=[{"paths": ["root/**"], "risk": "R1"}])

    def test_c0_scoped_with_two_seats_is_accepted(self) -> None:
        kit = make_kit(
            scopes=[
                {
                    "paths": ["docs/**"],
                    "risk": "C0-scoped",
                    "required_seats": SEATS[:2],
                }
            ]
        )
        self.assertIsNone(validate_kit(kit))

    def test_bad_and_expired_windows_are_rejected(self) -> None:
        with self.assertRaises(R3SeatsError):
            make_kit(valid_until=VALID_FROM)
        with self.assertRaises(R3SeatsError):
            make_kit(valid_from="not-a-time")

        with self.assertRaises(R3ProvisionError) as expired:
            make_kit(
                valid_from="2020-01-01T00:00:00Z",
                valid_until="2020-02-01T00:00:00Z",
            )
        self.assertIn("expired", str(expired.exception))

        kit = make_kit()
        kit["standing_grant"]["valid_from"] = "2020-01-01T00:00:00Z"
        kit["standing_grant"]["valid_until"] = "2020-02-01T00:00:00Z"
        with self.assertRaises(R3ProvisionError) as tampered:
            validate_kit(kit)
        self.assertIn("expired", str(tampered.exception))

    def test_placeholders_and_secrets_are_rejected(self) -> None:
        placeholder = make_roster()
        placeholder[0]["principal"] = "agent:REPLACE_WITH_REVIEWER"
        with self.assertRaises(R3SeatsError) as placeholder_error:
            make_kit(seats=placeholder)
        self.assertIn("REPLACE_WITH", str(placeholder_error.exception))

        secret = make_roster()
        secret[1]["key_id"] = "-----BEGIN PRIVATE KEY-----"
        with self.assertRaises(R3SeatsError) as secret_error:
            make_kit(seats=secret)
        self.assertIn("private key", str(secret_error.exception).lower())

        kit = make_kit()
        kit["repo"] = "REPLACE_WITH_OWNER/example"
        with self.assertRaises(R3ProvisionError) as repo_error:
            validate_kit(kit)
        self.assertIn("REPLACE_WITH", str(repo_error.exception))

        kit = make_kit()
        kit["standing_grant"]["grant_id"] = "ghp_exampletokenvalue"
        with self.assertRaises(R3SeatsError):
            validate_kit(kit)

    def test_repo_must_be_an_owner_name_identifier(self) -> None:
        for repo in (
            "/tmp/repo",
            "../repo",
            "acme",
            "https://github.com/acme/repo",
            "acme/../root",
            "acme/repo/extra",
        ):
            with self.subTest(repo=repo):
                with self.assertRaises(R3ProvisionError):
                    make_kit(repo=repo)

    def test_absolute_and_traversal_scope_paths_are_rejected(self) -> None:
        for path in ("/root/**", "../root/**", "docs/../../root/x", "docs\\x/**"):
            with self.subTest(path=path):
                with self.assertRaises(R3SeatsError):
                    make_kit(scopes=[{"paths": [path]}])
        for path in ("/secrets/**", "../secrets/**"):
            with self.subTest(forbidden=path):
                with self.assertRaises(R3SeatsError):
                    make_kit(forbidden_paths=[path])


class PreviewTests(unittest.TestCase):
    def make_root(self) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name)

    def test_dry_run_writes_nothing(self) -> None:
        root = self.make_root()
        preview = preview_kit(root, make_kit())

        self.assertEqual(list(root.iterdir()), [])
        self.assertFalse((root / "root").exists())
        self.assertEqual(
            {item["path"] for item in preview["files"]}, EXPECTED_FILES
        )
        self.assertEqual(len(preview["files"]), 4)
        self.assertEqual(set(preview["writes"]), EXPECTED_FILES)
        self.assertEqual(len(preview["writes"]), 4)
        self.assertEqual(set(preview["digests"]), EXPECTED_FILES)
        self.assertEqual(preview["digest"], "sha256:" + preview["sha256"])
        self.assertTrue(preview["unsigned"])
        self.assertFalse(preview["private_keys"])

    def test_digest_and_json_are_deterministic(self) -> None:
        first = preview_kit(self.make_root(), make_kit())
        second = preview_kit(self.make_root(), make_kit())
        self.assertEqual(first["digest"], second["digest"])
        self.assertEqual(first["files"], second["files"])
        self.assertEqual(first["writes"], second["writes"])
        for relative, text in first["writes"].items():
            self.assertEqual(
                text,
                json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n",
                relative,
            )
        self.assertEqual(
            json.loads(first["writes"][VERIFICATION_FILE]),
            BASE_REF_VERIFICATION,
        )


class WriteTests(unittest.TestCase):
    def make_root(self) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name)

    def test_refuses_without_confirm(self) -> None:
        root = self.make_root()
        with self.assertRaises(R3ProvisionError) as error:
            write_kit(root, make_kit())
        self.assertIn("confirm", str(error.exception))
        self.assertEqual(list(root.iterdir()), [])

    def test_confirm_writes_exactly_four_files(self) -> None:
        root = self.make_root()
        kit = make_kit()
        preview = preview_kit(root, kit)
        result = write_kit(root, kit, confirm=True)

        actual = {
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(actual, EXPECTED_FILES)
        self.assertEqual(set(result["written"]), EXPECTED_FILES)
        self.assertEqual(len(result["written"]), 4)
        self.assertEqual(len(result["digests"]), 4)
        self.assertEqual(result["digest"], preview["digest"])
        for relative in EXPECTED_FILES:
            self.assertEqual(
                (root / relative).read_text(encoding="utf-8"),
                preview["writes"][relative],
            )
        self.assertEqual(
            json.loads((root / REVIEW_POLICY_FILE).read_text(encoding="utf-8")),
            kit["review_policy"],
        )
        self.assertEqual(
            json.loads((root / SEAT_REGISTRY_FILE).read_text(encoding="utf-8")),
            kit["seat_registry"],
        )
        self.assertEqual(
            json.loads((root / STANDING_GRANT_FILE).read_text(encoding="utf-8")),
            kit["standing_grant"],
        )
        self.assertEqual(
            json.loads((root / VERIFICATION_FILE).read_text(encoding="utf-8")),
            BASE_REF_VERIFICATION,
        )

    def test_existing_non_empty_file_is_refused_without_force(self) -> None:
        root = self.make_root()
        target = root / REVIEW_POLICY_FILE
        target.parent.mkdir(parents=True)
        target.write_text("someone else's policy\n", encoding="utf-8")

        with self.assertRaises(R3ProvisionError) as error:
            write_kit(root, make_kit(), confirm=True)
        self.assertIn("non-empty", str(error.exception))
        self.assertIn("force=True", str(error.exception))
        self.assertEqual(
            target.read_text(encoding="utf-8"), "someone else's policy\n"
        )

        preview = preview_kit(root, make_kit())
        write_kit(root, make_kit(), confirm=True, force=True)
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            preview["writes"][REVIEW_POLICY_FILE],
        )

    def test_existing_empty_file_may_be_filled(self) -> None:
        root = self.make_root()
        target = root / REVIEW_POLICY_FILE
        target.parent.mkdir(parents=True)
        target.write_text("", encoding="utf-8")
        write_kit(root, make_kit(), confirm=True)
        self.assertGreater(target.stat().st_size, 0)

    def test_symlink_target_is_refused(self) -> None:
        root = self.make_root()
        outside = self.make_root() / "outside.json"
        outside.write_text("outside\n", encoding="utf-8")
        target = root / REVIEW_POLICY_FILE
        target.parent.mkdir(parents=True)
        try:
            os.symlink(outside, target)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")

        with self.assertRaises(R3ProvisionError) as error:
            write_kit(root, make_kit(), confirm=True, force=True)
        self.assertIn("symlink", str(error.exception))
        self.assertEqual(outside.read_text(encoding="utf-8"), "outside\n")

    def test_symlinked_root_directory_is_refused(self) -> None:
        root = self.make_root()
        outside = self.make_root()
        try:
            os.symlink(outside, root / "root")
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")

        with self.assertRaises(R3ProvisionError) as error:
            write_kit(root, make_kit(), confirm=True)
        self.assertIn("symlink", str(error.exception))
        self.assertEqual(list(outside.iterdir()), [])

    def test_symlinked_caller_root_is_refused(self) -> None:
        real = self.make_root()
        link_parent = self.make_root()
        link = link_parent / "link"
        try:
            os.symlink(real, link)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")

        with self.assertRaises(R3ProvisionError) as error:
            write_kit(link, make_kit(), confirm=True)
        self.assertIn("symlink", str(error.exception))
        self.assertEqual(list(real.iterdir()), [])

    def test_caller_root_must_be_a_directory(self) -> None:
        root = self.make_root()
        target = root / "not-a-directory"
        target.write_text("file\n", encoding="utf-8")
        with self.assertRaises(R3ProvisionError):
            write_kit(target, make_kit(), confirm=True)
        with self.assertRaises(R3ProvisionError):
            write_kit(root / "missing", make_kit(), confirm=True)

    def test_non_directory_root_component_is_refused(self) -> None:
        root = self.make_root()
        (root / "root").write_text("occupied\n", encoding="utf-8")
        with self.assertRaises(R3ProvisionError) as error:
            write_kit(root, make_kit(), confirm=True)
        self.assertIn("non-directory", str(error.exception))

    def test_force_must_be_boolean(self) -> None:
        root = self.make_root()
        for value in (1, 0, "true", None, [True]):
            with self.subTest(force=value):
                with self.assertRaises(R3ProvisionError):
                    write_kit(root, make_kit(), confirm=True, force=value)
        self.assertEqual(list(root.iterdir()), [])

    def test_writes_candidate_policy_not_live_policy(self) -> None:
        root = self.make_root()
        live = root / "root" / "review-policy.json"
        live_verification = root / "root" / "verification.json"
        live.parent.mkdir(parents=True)
        live.write_text("live policy\n", encoding="utf-8")
        live_verification.write_text("live verification\n", encoding="utf-8")

        result = write_kit(root, make_kit(), confirm=True)

        self.assertEqual(REVIEW_POLICY_FILE, "root/review-policy.candidate.json")
        self.assertEqual(
            VERIFICATION_FILE, "root/verification.candidate.json"
        )
        self.assertIn(REVIEW_POLICY_FILE, result["written"])
        self.assertIn(VERIFICATION_FILE, result["written"])
        self.assertNotIn("root/review-policy.json", result["written"])
        self.assertNotIn("root/verification.json", result["written"])
        self.assertTrue((root / REVIEW_POLICY_FILE).is_file())
        self.assertTrue((root / VERIFICATION_FILE).is_file())
        self.assertEqual(live.read_text(encoding="utf-8"), "live policy\n")
        self.assertEqual(
            live_verification.read_text(encoding="utf-8"),
            "live verification\n",
        )

    def test_mid_write_oserror_rolls_back_and_preserves_originals(self) -> None:
        root = self.make_root()
        targets = [
            root / REVIEW_POLICY_FILE,
            root / SEAT_REGISTRY_FILE,
            root / STANDING_GRANT_FILE,
            root / VERIFICATION_FILE,
        ]
        originals = {
            targets[0]: "original policy\n",
            targets[1]: "original registry\n",
        }
        targets[0].parent.mkdir(parents=True)
        for target, text in originals.items():
            target.write_text(text, encoding="utf-8")

        real_replace = os.replace
        failing_target = targets[3]

        def flaky_replace(source: object, destination: object) -> None:
            if Path(destination) == failing_target:
                raise OSError("simulated mid-write failure")
            real_replace(source, destination)

        with mock.patch.object(
            r3_provision.os, "replace", side_effect=flaky_replace
        ):
            with self.assertRaises(OSError):
                write_kit(root, make_kit(), confirm=True, force=True)

        for target, text in originals.items():
            self.assertEqual(target.read_text(encoding="utf-8"), text)
        self.assertFalse(targets[2].exists())
        self.assertFalse(targets[3].exists())
        actual = {
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(
            actual, {REVIEW_POLICY_FILE, SEAT_REGISTRY_FILE}
        )

    def test_forced_overwrite_failure_before_replace_keeps_originals(self) -> None:
        root = self.make_root()
        target = root / REVIEW_POLICY_FILE
        target.parent.mkdir(parents=True)
        target.write_text("original policy\n", encoding="utf-8")

        real_write_temp = r3_provision._write_temp
        calls = {"count": 0}

        def flaky_write_temp(path: Path, data: bytes) -> Path:
            calls["count"] += 1
            if calls["count"] == 2:
                raise OSError("simulated temp-file failure")
            return real_write_temp(path, data)

        with mock.patch.object(
            r3_provision, "_write_temp", side_effect=flaky_write_temp
        ):
            with self.assertRaises(OSError):
                write_kit(root, make_kit(), confirm=True, force=True)

        self.assertEqual(
            target.read_text(encoding="utf-8"), "original policy\n"
        )
        actual = {
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(actual, {REVIEW_POLICY_FILE})

    def test_preflight_prevents_partial_writes(self) -> None:
        root = self.make_root()
        occupied = root / STANDING_GRANT_FILE
        occupied.parent.mkdir(parents=True)
        occupied.write_text("occupied\n", encoding="utf-8")

        with self.assertRaises(R3ProvisionError):
            write_kit(root, make_kit(), confirm=True)
        actual = {
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(actual, {STANDING_GRANT_FILE})
        self.assertEqual(occupied.read_text(encoding="utf-8"), "occupied\n")


class OutputSafetyTests(unittest.TestCase):
    def make_root(self) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name)

    def test_output_has_no_absolute_paths_or_secrets(self) -> None:
        root = self.make_root()
        kit = make_kit()
        preview = preview_kit(root, kit)
        written = write_kit(root, kit, confirm=True)
        text = json.dumps(
            {"kit": kit, "preview": preview, "write": written}, sort_keys=True
        )

        self.assertNotIn(str(root), text)
        self.assertNotIn(str(root.resolve()), text)
        self.assertNotIn('"signature"', text)
        for marker in (
            "-----BEGIN",
            "PRIVATE KEY",
            "OPENSSH PRIVATE",
            "GHP_",
            "AKIA",
            "XOXB-",
            "REPLACE_WITH",
        ):
            self.assertNotIn(marker, text.upper())

    def test_digest_is_sha256_and_stable_after_force_rewrite(self) -> None:
        root = self.make_root()
        kit = make_kit()
        first = write_kit(root, kit, confirm=True)
        second = write_kit(root, kit, confirm=True, force=True)
        self.assertRegex(first["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(first["digest"], second["digest"])
        self.assertEqual(first["digests"], second["digests"])


if __name__ == "__main__":
    unittest.main()
