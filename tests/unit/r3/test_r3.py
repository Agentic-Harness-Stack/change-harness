from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness import cli, protection
from change_harness.verification import hidden_evidence
from change_harness.custody import registry
from change_harness.review import r3, r3_seats

CONFIG = '''\
schema: change-harness/consumer/v0.1
repo: acme/app
mode: enforce
layout: lightweight
autonomy: R3
profile: profiles/r3.json
required_checks:
  - change-harness/verdict
reviewers:
  primary_reviewer:
    seat: primary_reviewer
  adversarial_reviewer:
    seat: adversarial_reviewer
'''
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "autonomy_ceiling": "R3",
    "risks": {"R3": ["tests"], "R2": ["tests"], "R1": ["tests"], "R0": ["tests"]},
    "phases": {"tests": {"command": "true"}},
    "cadences": {"verify": ["tests"], "merge": ["tests"]},
}
SEATS = ["primary_reviewer", "adversarial_reviewer", "contracts_reviewer"]
POLICY = r3_seats.build_review_policy(SEATS)
REGISTRY = registry.sign_registry(
    r3_seats.build_seat_registry_candidate(
        [
            {
                "seat": seat,
                "principal": f"agent:{seat}",
                "vendor": f"vendor-{index}",
                "model_family": f"model-{index}",
                "framework": f"framework-{index}",
                "context": f"context-{index}",
                "key_id": f"key-{index}",
            }
            for index, seat in enumerate(SEATS)
        ]
    ),
    key_id="root",
    signer=lambda _payload: "test-signature",
)
GRANT = r3_seats.build_standing_grant_candidate(
    grant_id="r3-test",
    scopes=[
        {
            "paths": ["docs/**"],
            "risk": "R1",
            "required_seats": SEATS[:2],
        }
    ],
    valid_from="2026-01-01T00:00:00Z",
    valid_until="2027-01-01T00:00:00Z",
    required_seats=SEATS,
    forbidden_paths=["root/**"],
)
GRANT["signature"] = "test-signature"
HIDDEN = {
    "schema": "change-harness/hidden-tests/v0.1",
    "repo": "acme/hidden-tests",
    "ref": "b" * 40,
    "test_ids": ["test_r3_alpha"],
}
VERIFICATION = {
    "schema": "change-harness/verification-provider/v0.1",
    "provider": "base-ref",
    "command": "python -m pytest",
    "workflow": ".github/workflows/base-ref.yml",
    "hidden_suite": "disabled",
}


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class R3PreflightTests(unittest.TestCase):
    def make_root(self) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        write(root / "change-harness.yaml", CONFIG)
        write(root / "profiles" / "r3.json", json.dumps(PROFILE))
        write(
            root / "root" / "authority.yaml",
            "schema: change-harness/authority/v0.1\nautonomy:\n  current_risk_ceiling: R3\n",
        )
        write(root / "root" / "review-policy.json", json.dumps(POLICY))
        write(root / "root" / "seat-registry.json", json.dumps(REGISTRY))
        write(root / "root" / "standing-grants.json", json.dumps(GRANT))
        write(root / "root" / "hidden-tests.json", json.dumps(HIDDEN))
        write(
            root / r3.HIDDEN_EVIDENCE_FILE,
            json.dumps(
                {
                    "binding": "root/hidden-tests.json",
                    "results": {"test_r3_alpha": {"status": "pass"}},
                    "pinned_digest": hidden_evidence.binding_digest(HIDDEN),
                }
            ),
        )
        write(root / "root" / "lightweight-policy.json", json.dumps({"epoch": 1}))
        write(root / "root" / "trustees.public.pem", "public")
        write(root / ".github" / "workflows" / "base-ref.yml", "name: base-ref\n")
        return root

    def write_verification(self, root: Path, **overrides: object) -> None:
        document = dict(VERIFICATION)
        document.update(overrides)
        write(root / "root" / "verification.json", json.dumps(document))

    def preflight(self, root: Path) -> dict:
        state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)
        repo_id = protection.repo_key(root, "acme/app")
        write(
            state / "repos" / repo_id / "canary.json",
            json.dumps(
                {
                    "positive": {"status": "pass"},
                    "negative": {"status": "pass"},
                }
            ),
        )
        with mock.patch.dict(os.environ, {"CHANGE_HARNESS_STATE": str(state)}):
            return r3.preflight(root, "acme/app")

    def checks(self, document: dict) -> dict[str, dict]:
        return {str(item["id"]): item for item in document["checks"]}

    def test_missing_config_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            document = r3.preflight(Path(tmp), "acme/app")
        self.assertFalse(document["ready"])
        self.assertTrue(document["blockers"])

    def test_complete_fixture_is_ready(self) -> None:
        root = self.make_root()
        state = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(state, ignore_errors=True))
        repo_id = protection.repo_key(root, "acme/app")
        write(
            state / "repos" / repo_id / "canary.json",
            json.dumps(
                {
                    "positive": {"status": "pass"},
                    "negative": {"status": "pass"},
                }
            ),
        )
        with mock.patch.dict(os.environ, {"CHANGE_HARNESS_STATE": str(state)}):
            document = r3.preflight(root, "acme/app")
        self.assertTrue(document["ready"], document["blockers"])

    def test_base_ref_provider_without_hidden_suite_is_ready(self) -> None:
        root = self.make_root()
        (root / "root" / "hidden-tests.json").unlink()
        (root / r3.HIDDEN_EVIDENCE_FILE).unlink()
        self.write_verification(root)

        document = self.preflight(root)
        checks = self.checks(document)

        self.assertTrue(document["ready"], document["blockers"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "skip")
        self.assertNotIn("hidden_evidence", checks)
        self.assertNotIn(
            "hidden_tests", [item["id"] for item in document["blockers"]]
        )

    def test_base_ref_provider_with_hidden_binding_keeps_evidence_rules(self) -> None:
        root = self.make_root()
        self.write_verification(root)

        document = self.preflight(root)
        checks = self.checks(document)

        self.assertTrue(document["ready"], document["blockers"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "pass")
        self.assertEqual(checks["hidden_evidence"]["status"], "pass")

        (root / r3.HIDDEN_EVIDENCE_FILE).unlink()
        document = self.preflight(root)
        checks = self.checks(document)

        self.assertFalse(document["ready"])
        self.assertEqual(checks["hidden_tests"]["status"], "pass")
        self.assertEqual(checks["hidden_evidence"]["status"], "fail")

    def test_base_ref_hidden_suite_enabled_requires_binding(self) -> None:
        root = self.make_root()
        (root / "root" / "hidden-tests.json").unlink()
        (root / r3.HIDDEN_EVIDENCE_FILE).unlink()
        self.write_verification(root, hidden_suite="enabled")

        document = self.preflight(root)
        checks = self.checks(document)

        self.assertFalse(document["ready"])
        self.assertEqual(checks["verification"]["status"], "fail")
        self.assertIn("hidden_suite", checks["verification"]["detail"])
        self.assertEqual(checks["hidden_tests"]["status"], "fail")
        self.assertNotEqual(checks["hidden_tests"]["status"], "skip")

    def test_base_ref_hidden_suite_enabled_with_evidence_is_ready(self) -> None:
        root = self.make_root()
        self.write_verification(root, hidden_suite="enabled")

        document = self.preflight(root)
        checks = self.checks(document)

        self.assertTrue(document["ready"], document["blockers"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "pass")
        self.assertEqual(checks["hidden_evidence"]["status"], "pass")

    def test_base_ref_hidden_suite_enabled_requires_evidence(self) -> None:
        root = self.make_root()
        (root / r3.HIDDEN_EVIDENCE_FILE).unlink()
        self.write_verification(root, hidden_suite="enabled")

        document = self.preflight(root)
        checks = self.checks(document)

        self.assertFalse(document["ready"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "pass")
        self.assertEqual(checks["hidden_evidence"]["status"], "fail")

    def test_base_ref_requires_hidden_suite_value(self) -> None:
        root = self.make_root()
        document = dict(VERIFICATION)
        document.pop("hidden_suite")
        write(root / "root" / "verification.json", json.dumps(document))

        result = self.preflight(root)
        check = self.checks(result)["verification"]

        self.assertFalse(result["ready"])
        self.assertEqual(check["status"], "fail")
        self.assertIn("hidden_suite", check["detail"])

    def test_base_ref_missing_workflow_blocks(self) -> None:
        root = self.make_root()
        self.write_verification(
            root, workflow=".github/workflows/missing.yml"
        )

        document = self.preflight(root)
        check = self.checks(document)["verification"]

        self.assertFalse(document["ready"])
        self.assertEqual(check["status"], "fail")
        self.assertIn("workflow", check["detail"])
        self.assertIn("missing", check["detail"])

    def test_base_ref_workflow_must_be_repo_relative_under_workflows(self) -> None:
        cases = (
            "../base-ref.yml",
            "/home/alice/base-ref.yml",
            ".github/workflows/../base-ref.yml",
            "workflows/base-ref.yml",
            ".github/other/base-ref.yml",
            "file:///home/alice/base-ref.yml",
        )
        for workflow in cases:
            with self.subTest(workflow=workflow):
                root = self.make_root()
                self.write_verification(root, workflow=workflow)

                document = self.preflight(root)
                check = self.checks(document)["verification"]

                self.assertFalse(document["ready"])
                self.assertEqual(check["status"], "fail")
                self.assertIn("workflow", check["detail"])
                self.assertNotIn(workflow, check["detail"])

    def test_base_ref_trivial_commands_block(self) -> None:
        cases = ("true", "false", ":", "exit 0", "  exit   0  ")
        for command in cases:
            with self.subTest(command=command):
                root = self.make_root()
                self.write_verification(root, command=command)

                document = self.preflight(root)
                check = self.checks(document)["verification"]

                self.assertFalse(document["ready"])
                self.assertEqual(check["status"], "fail")
                self.assertIn("command", check["detail"])

    def test_provider_validation_details_do_not_echo_paths_or_secrets(self) -> None:
        root = self.make_root()
        secret = "ghp_" + "c" * 36
        self.write_verification(
            root,
            command=secret,
            workflow=f"/home/alice/{secret}.yml",
        )

        document = self.preflight(root)
        rendered = json.dumps(document, sort_keys=True)
        check = self.checks(document)["verification"]

        self.assertFalse(document["ready"])
        self.assertEqual(check["status"], "fail")
        self.assertNotIn(str(root), rendered)
        self.assertNotIn(secret, rendered)
        self.assertNotIn("/home/alice", rendered)

    def test_hidden_tests_provider_requires_binding_and_evidence(self) -> None:
        root = self.make_root()
        (root / "root" / "hidden-tests.json").unlink()
        (root / r3.HIDDEN_EVIDENCE_FILE).unlink()
        self.write_verification(root, provider="hidden-tests")

        document = self.preflight(root)
        checks = self.checks(document)

        self.assertFalse(document["ready"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "fail")

    def test_hidden_tests_provider_requires_evidence_with_binding(self) -> None:
        root = self.make_root()
        (root / r3.HIDDEN_EVIDENCE_FILE).unlink()
        self.write_verification(root, provider="hidden-tests")

        document = self.preflight(root)
        checks = self.checks(document)

        self.assertFalse(document["ready"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "pass")
        self.assertEqual(checks["hidden_evidence"]["status"], "fail")

    def test_hidden_tests_provider_with_evidence_is_ready(self) -> None:
        root = self.make_root()
        self.write_verification(root, provider="hidden-tests")

        document = self.preflight(root)
        checks = self.checks(document)

        self.assertTrue(document["ready"], document["blockers"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "pass")
        self.assertEqual(checks["hidden_evidence"]["status"], "pass")

    def test_absent_verification_keeps_hidden_tests_required(self) -> None:
        root = self.make_root()
        (root / "root" / "hidden-tests.json").unlink()
        (root / r3.HIDDEN_EVIDENCE_FILE).unlink()

        document = self.preflight(root)
        checks = self.checks(document)

        self.assertFalse(document["ready"])
        self.assertNotIn("verification", checks)
        self.assertEqual(checks["hidden_tests"]["status"], "fail")

    def test_invalid_verification_documents_block(self) -> None:
        cases = (
            ({"provider": "cloud"}, "provider"),
            ({"schema": "change-harness/verification-provider/v9"}, "schema"),
            ({"command": "REPLACE_WITH pytest"}, "placeholder"),
            ({"workflow": "   "}, "workflow"),
            ({"hidden_suite": "maybe"}, "hidden_suite"),
            ({"hidden_suite": []}, "hidden_suite"),
        )
        for overrides, expected in cases:
            with self.subTest(overrides=overrides):
                root = self.make_root()
                self.write_verification(root, **overrides)

                document = self.preflight(root)
                checks = self.checks(document)

                self.assertFalse(document["ready"])
                self.assertEqual(checks["verification"]["status"], "fail")
                self.assertIn(expected, checks["verification"]["detail"])
                self.assertIn(
                    "verification",
                    [item["id"] for item in document["blockers"]],
                )

    def test_verification_details_do_not_echo_paths_or_secrets(self) -> None:
        root = self.make_root()
        secret = "ghp_" + "a" * 36
        write(
            root / "root" / "verification.json",
            json.dumps(
                {
                    "schema": "change-harness/verification-provider/v9",
                    "provider": secret,
                    "command": str(root / "private-command"),
                    "workflow": "/home/alice/.ssh/base-ref.yml",
                    "hidden_suite": "maybe",
                }
            ),
        )

        document = self.preflight(root)
        rendered = json.dumps(document, sort_keys=True)
        check = self.checks(document)["verification"]

        self.assertEqual(check["status"], "fail")
        self.assertFalse(document["ready"])
        self.assertNotIn(str(root), rendered)
        self.assertNotIn(secret, rendered)
        self.assertNotIn("/home/alice", rendered)

    def test_hidden_test_binding_requires_an_immutable_commit(self) -> None:
        root = self.make_root()
        write(
            root / "root" / "hidden-tests.json",
            json.dumps(
                {
                    "schema": "change-harness/hidden-tests/v0.1",
                    "repo": "acme/hidden-tests",
                    "ref": "main",
                    "test_ids": ["test_r3_alpha"],
                }
            ),
        )
        document = r3.preflight(root, "acme/app")
        self.assertIn("hidden_tests", [item["id"] for item in document["blockers"]])

    def test_detached_grant_bundle_is_accepted(self) -> None:
        root = self.make_root()
        write(
            root / "root" / "standing-grants.json",
            json.dumps({key: value for key, value in GRANT.items() if key != "signature"}),
        )
        write(root / "root" / "standing-grants.bundle", "bundle")
        document = r3.preflight(root, "acme/app")
        self.assertNotIn(
            "standing_grant", [item["id"] for item in document["blockers"]]
        )

    def test_invalid_registry_bindings_block(self) -> None:
        root = self.make_root()
        broken = dict(REGISTRY)
        broken["bindings"] = [
            {
                "seat": "primary_reviewer",
                "principal": "agent:one",
                "vendor": "v",
                "model_family": "m",
                "framework": "f",
                "context": "c",
                "key_id": "k",
            },
            {
                "seat": "primary_reviewer",
                "principal": "agent:two",
                "vendor": "v",
                "model_family": "m",
                "framework": "f",
                "context": "c",
                "key_id": "k2",
            },
            {
                "seat": "third",
                "principal": "agent:three",
                "vendor": "v",
                "model_family": "m",
                "framework": "f",
                "context": "c",
                "key_id": "k",
            },
        ]
        write(root / "root" / "seat-registry.json", json.dumps(broken))
        document = r3.preflight(root, "acme/app")
        self.assertIn("seat_registry", [item["id"] for item in document["blockers"]])

    def test_empty_grant_scope_blocks(self) -> None:
        root = self.make_root()
        write(
            root / "root" / "standing-grants.json",
            json.dumps({**GRANT, "scopes": []}),
        )
        document = r3.preflight(root, "acme/app")
        self.assertIn("standing_grant", [item["id"] for item in document["blockers"]])

    def test_c0_policy_is_required(self) -> None:
        root = self.make_root()
        write(
            root / "root" / "review-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/review-policy/v0.1",
                    "allowed_seats": SEATS,
                    "rules": {"R3": {"required": 2, "of": 3, "waivers": []}},
                }
            ),
        )
        document = r3.preflight(root, "acme/app")
        self.assertIn("review_policy", [item["id"] for item in document["blockers"]])

    def test_expired_standing_grant_blocks(self) -> None:
        root = self.make_root()
        write(
            root / "root" / "standing-grants.json",
            json.dumps(
                {
                    **GRANT,
                    "valid_from": "2019-01-01T00:00:00Z",
                    "valid_until": "2020-01-01T00:00:00Z",
                }
            ),
        )
        document = r3.preflight(root, "acme/app")
        self.assertIn("standing_grant", [item["id"] for item in document["blockers"]])

    def test_private_source_reference_blocks(self) -> None:
        root = self.make_root()
        write(
            root / ".github" / "workflows" / "bad.yml",
            "uses: Agentic-Harness-Stack/change-harness/.github/workflows/x.yml@sha\n",
        )
        state = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(state, ignore_errors=True))
        with mock.patch.dict(os.environ, {"CHANGE_HARNESS_STATE": str(state)}):
            document = r3.preflight(root, "acme/app")
        self.assertIn("distribution_source", [item["id"] for item in document["blockers"]])

    def test_cli_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code = cli.main(["r3", "preflight", "--repo", tmp, "--json"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
