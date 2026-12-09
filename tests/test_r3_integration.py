"""Integration tests for R3 preflight wiring of pinned hidden evidence."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness import protection
from change_harness.verification import hidden_evidence, hidden_tests
from change_harness.custody import registry
from change_harness.review import r3, r3_seats

SEATS = ["primary_reviewer", "adversarial_reviewer", "contracts_reviewer"]
REPO = "acme/app"
TEST_IDS = [
    "hidden.suite.Alpha.test_one",
    "hidden.suite.Beta.test_two",
]
UNSAFE_PATH = "/home/alice/.ssh/id_ed25519"
SECRET = "ghp_" + "a" * 36

CONFIG = """\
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
"""
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "autonomy_ceiling": "R3",
    "risks": {"R3": ["tests"], "R2": ["tests"], "R1": ["tests"], "R0": ["tests"]},
    "phases": {"tests": {"command": "true"}},
    "cadences": {"verify": ["tests"], "merge": ["tests"]},
}
HIDDEN_BINDING = {
    "schema": hidden_tests.SCHEMA,
    "repo": "acme/private-hidden-tests",
    "ref": "a" * 40,
    "test_ids": list(TEST_IDS),
}
VERIFICATION = {
    "schema": "change-harness/verification-provider/v0.1",
    "provider": "base-ref",
    "command": "python -m pytest",
    "workflow": ".github/workflows/base-ref.yml",
    "hidden_suite": "disabled",
}
RESULTS = {test_id: {"status": "pass"} for test_id in TEST_IDS}


def write_json(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def policy() -> dict:
    return r3_seats.build_review_policy(SEATS)


def seat_registry() -> dict:
    return registry.sign_registry(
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


def standing_grant() -> dict:
    grant = r3_seats.build_standing_grant_candidate(
        grant_id="r3-integration",
        scopes=[
            {
                "paths": ["docs/**"],
                "risk": "R1",
                "required_seats": SEATS[:2],
            }
        ],
        valid_from="2020-01-01T00:00:00Z",
        valid_until="2100-01-01T00:00:00Z",
        required_seats=SEATS,
        forbidden_paths=["root/**"],
    )
    grant["signature"] = "test-signature"
    return grant


def pin() -> str:
    return hidden_evidence.binding_digest(HIDDEN_BINDING)


def divergent_binding() -> dict:
    document = dict(HIDDEN_BINDING)
    document["test_ids"] = [*TEST_IDS, "hidden.suite.Gamma.test_three"]
    return document


class HiddenEvidencePreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.write_fixture()

    def write_fixture(self) -> None:
        self.root.mkdir(parents=True)
        (self.root / "change-harness.yaml").write_text(CONFIG, encoding="utf-8")
        write_json(self.root / "profiles" / "r3.json", PROFILE)
        (self.root / "root").mkdir()
        (self.root / "root" / "authority.yaml").write_text(
            "schema: change-harness/authority/v0.1\n"
            "autonomy:\n"
            "  current_risk_ceiling: R3\n",
            encoding="utf-8",
        )
        write_json(self.root / "root" / "review-policy.json", policy())
        write_json(self.root / "root" / "seat-registry.json", seat_registry())
        write_json(self.root / "root" / "standing-grants.json", standing_grant())
        write_json(self.root / "root" / "hidden-tests.json", HIDDEN_BINDING)
        write_json(self.root / "root" / "lightweight-policy.json", {"epoch": 1})
        (self.root / "root" / "trustees.public.pem").write_text(
            "public", encoding="utf-8"
        )
        workflow = self.root / ".github" / "workflows" / "base-ref.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text("name: base-ref\n", encoding="utf-8")

    def preflight(self, root: Path | None = None) -> dict:
        state = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(state, ignore_errors=True))
        repo_id = protection.repo_key(root or self.root, REPO)
        write_json(
            state / "repos" / repo_id / "canary.json",
            {
                "positive": {"status": "pass"},
                "negative": {"status": "pass"},
            },
        )
        with mock.patch.dict(os.environ, {"CHANGE_HARNESS_STATE": str(state)}):
            return r3.preflight(root or self.root, REPO)

    def checks(self, document: dict) -> dict[str, dict]:
        return {str(item["id"]): item for item in document["checks"]}

    def write_provider(self, **overrides: object) -> None:
        document = dict(VERIFICATION)
        document.update(overrides)
        write_json(self.root / "root" / "verification.json", document)

    def test_base_ref_without_hidden_binding_skips_hidden_checks(self) -> None:
        (self.root / "root" / "hidden-tests.json").unlink()
        self.write_provider()

        document = self.preflight()
        checks = self.checks(document)

        self.assertTrue(document["ready"], document["blockers"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "skip")
        self.assertNotIn("hidden_evidence", checks)

    def test_base_ref_with_hidden_binding_requires_pinned_evidence(self) -> None:
        self.write_provider()

        document = self.preflight()
        checks = self.checks(document)

        self.assertFalse(document["ready"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "pass")
        self.assertEqual(checks["hidden_evidence"]["status"], "fail")

    def test_base_ref_with_hidden_binding_and_evidence_passes(self) -> None:
        write_json(self.root / "root" / "hidden-evidence-results.json", RESULTS)
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": "root/hidden-tests.json",
                "results": "root/hidden-evidence-results.json",
                "pinned_digest": pin(),
            },
        )
        self.write_provider()

        document = self.preflight()
        checks = self.checks(document)

        self.assertTrue(document["ready"], document["blockers"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "pass")
        self.assertEqual(checks["hidden_evidence"]["status"], "pass")

    def test_base_ref_hidden_suite_enabled_requires_binding(self) -> None:
        (self.root / "root" / "hidden-tests.json").unlink()
        self.write_provider(hidden_suite="enabled")

        document = self.preflight()
        checks = self.checks(document)

        self.assertFalse(document["ready"])
        self.assertEqual(checks["verification"]["status"], "fail")
        self.assertIn("hidden_suite", checks["verification"]["detail"])
        self.assertEqual(checks["hidden_tests"]["status"], "fail")
        self.assertNotEqual(checks["hidden_tests"]["status"], "skip")

    def test_base_ref_hidden_suite_enabled_with_evidence_passes(self) -> None:
        write_json(self.root / "root" / "hidden-evidence-results.json", RESULTS)
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": "root/hidden-tests.json",
                "results": "root/hidden-evidence-results.json",
                "pinned_digest": pin(),
            },
        )
        self.write_provider(hidden_suite="enabled")

        document = self.preflight()
        checks = self.checks(document)

        self.assertTrue(document["ready"], document["blockers"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "pass")
        self.assertEqual(checks["hidden_evidence"]["status"], "pass")

    def test_base_ref_missing_workflow_blocks(self) -> None:
        self.write_provider(workflow=".github/workflows/missing.yml")

        document = self.preflight()
        check = self.checks(document)["verification"]

        self.assertFalse(document["ready"])
        self.assertEqual(check["status"], "fail")
        self.assertIn("workflow", check["detail"])

    def test_base_ref_unsafe_workflow_blocks_without_echoing_it(self) -> None:
        workflow = f"{self.root}/.github/workflows/base-ref.yml"
        self.write_provider(workflow=workflow)

        document = self.preflight()
        rendered = json.dumps(document, sort_keys=True)
        check = self.checks(document)["verification"]

        self.assertFalse(document["ready"])
        self.assertEqual(check["status"], "fail")
        self.assertIn("workflow", check["detail"])
        self.assertNotIn(workflow, check["detail"])
        self.assertNotIn(str(self.root), rendered)

    def test_base_ref_trivial_command_blocks(self) -> None:
        for command in ("true", "false", ":", "exit 0"):
            with self.subTest(command=command):
                self.write_provider(command=command)

                document = self.preflight()
                check = self.checks(document)["verification"]

                self.assertFalse(document["ready"])
                self.assertEqual(check["status"], "fail")
                self.assertIn("command", check["detail"])

    def test_hidden_tests_provider_still_requires_evidence(self) -> None:
        self.write_provider(provider="hidden-tests")

        document = self.preflight()
        checks = self.checks(document)

        self.assertFalse(document["ready"])
        self.assertEqual(checks["verification"]["status"], "pass")
        self.assertEqual(checks["hidden_tests"]["status"], "pass")
        self.assertEqual(checks["hidden_evidence"]["status"], "fail")

    def test_invalid_provider_document_blocks_without_echoing_values(self) -> None:
        secret = "ghp_" + "b" * 36
        write_json(
            self.root / "root" / "verification.json",
            {
                **VERIFICATION,
                "provider": secret,
                "workflow": f"{self.root}/.github/workflows/base-ref.yml",
            },
        )

        document = self.preflight()
        rendered = json.dumps(document, sort_keys=True)
        checks = self.checks(document)

        self.assertFalse(document["ready"])
        self.assertEqual(checks["verification"]["status"], "fail")
        self.assertIn(
            "verification", [item["id"] for item in document["blockers"]]
        )
        self.assertNotIn(str(self.root), rendered)
        self.assertNotIn(secret, rendered)

    def test_absent_evidence_with_root_binding_blocks(self) -> None:
        document = self.preflight()

        self.assertFalse(document["ready"])
        check = self.checks(document)["hidden_evidence"]
        self.assertEqual(check["status"], "fail")
        self.assertIn("required", check["detail"])

    def test_absent_evidence_without_root_binding_is_not_checked(self) -> None:
        (self.root / "root" / "hidden-tests.json").unlink()

        document = self.preflight()

        self.assertNotIn("hidden_evidence", self.checks(document))

    def test_broken_symlink_evidence_blocks(self) -> None:
        path = self.root / r3.HIDDEN_EVIDENCE_FILE
        try:
            os.symlink(self.root / "missing-evidence.json", path)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")

        document = self.preflight()

        self.assertFalse(document["ready"])
        check = self.checks(document)["hidden_evidence"]
        self.assertEqual(check["status"], "fail")
        self.assertIn("regular file", check["detail"])

    def test_directory_evidence_blocks(self) -> None:
        (self.root / r3.HIDDEN_EVIDENCE_FILE).mkdir()

        document = self.preflight()

        self.assertFalse(document["ready"])
        check = self.checks(document)["hidden_evidence"]
        self.assertEqual(check["status"], "fail")
        self.assertIn("regular file", check["detail"])

    def test_valid_pinned_evidence_passes(self) -> None:
        write_json(
            self.root / "root" / "hidden-evidence-results.json", RESULTS
        )
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": "root/hidden-tests.json",
                "results": "root/hidden-evidence-results.json",
                "pinned_digest": pin(),
            },
        )

        document = self.preflight()

        self.assertTrue(document["ready"], document["blockers"])
        check = self.checks(document)["hidden_evidence"]
        self.assertEqual(check["status"], "pass")
        self.assertIn("2 expected", check["detail"])

    def test_inline_binding_and_results_pass(self) -> None:
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": HIDDEN_BINDING,
                "results": RESULTS,
                "pinned_digest": pin(),
            },
        )

        document = self.preflight()

        self.assertTrue(document["ready"], document["blockers"])
        self.assertEqual(
            self.checks(document)["hidden_evidence"]["status"], "pass"
        )

    def test_divergent_evidence_binding_blocks(self) -> None:
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": divergent_binding(),
                "results": RESULTS,
                "pinned_digest": pin(),
            },
        )

        document = self.preflight()

        self.assertFalse(document["ready"])
        check = self.checks(document)["hidden_evidence"]
        self.assertEqual(check["status"], "fail")
        self.assertIn("does not match", check["detail"])

    def test_self_pinned_divergent_binding_blocks(self) -> None:
        divergent = divergent_binding()
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": divergent,
                "results": RESULTS,
                "pinned_digest": hidden_evidence.binding_digest(divergent),
            },
        )

        document = self.preflight()

        self.assertFalse(document["ready"])
        check = self.checks(document)["hidden_evidence"]
        self.assertEqual(check["status"], "fail")
        self.assertIn("does not match", check["detail"])

    def test_binding_path_outside_root_is_rejected(self) -> None:
        outside = self.root.parent / "outside-binding.json"
        write_json(outside, HIDDEN_BINDING)
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": "../outside-binding.json",
                "results": RESULTS,
                "pinned_digest": pin(),
            },
        )

        document = self.preflight()
        rendered = json.dumps(document, sort_keys=True)

        self.assertFalse(document["ready"])
        check = self.checks(document)["hidden_evidence"]
        self.assertEqual(check["status"], "fail")
        self.assertIn("inside the inspected root", check["detail"])
        self.assertNotIn(str(outside), rendered)

    def test_absolute_and_traversal_results_paths_are_rejected(self) -> None:
        outside = self.root.parent / "outside-results.json"
        write_json(outside, RESULTS)
        for results_path in ("../outside-results.json", str(outside)):
            with self.subTest(results_path=results_path):
                write_json(
                    self.root / r3.HIDDEN_EVIDENCE_FILE,
                    {
                        "binding": "root/hidden-tests.json",
                        "results": results_path,
                        "pinned_digest": pin(),
                    },
                )

                document = self.preflight()
                rendered = json.dumps(document, sort_keys=True)

                self.assertFalse(document["ready"])
                check = self.checks(document)["hidden_evidence"]
                self.assertEqual(check["status"], "fail")
                self.assertIn("inside the inspected root", check["detail"])
                self.assertNotIn(str(outside), rendered)

    def test_wrong_pinned_digest_blocks(self) -> None:
        write_json(
            self.root / "root" / "hidden-evidence-results.json", RESULTS
        )
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": "root/hidden-tests.json",
                "results": "root/hidden-evidence-results.json",
                "pinned_digest": "sha256:" + "0" * 64,
            },
        )

        document = self.preflight()

        self.assertFalse(document["ready"])
        self.assertIn(
            "hidden_evidence", [item["id"] for item in document["blockers"]]
        )

    def test_missing_pinned_digest_blocks(self) -> None:
        write_json(
            self.root / "root" / "hidden-evidence-results.json", RESULTS
        )
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": "root/hidden-tests.json",
                "results": "root/hidden-evidence-results.json",
            },
        )

        document = self.preflight()

        self.assertFalse(document["ready"])
        check = self.checks(document)["hidden_evidence"]
        self.assertEqual(check["status"], "fail")
        self.assertIn("pinned_digest", check["detail"])

    def test_missing_results_blocks(self) -> None:
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": "root/hidden-tests.json",
                "results": "root/missing-results.json",
                "pinned_digest": pin(),
            },
        )

        document = self.preflight()

        self.assertFalse(document["ready"])
        self.assertEqual(
            self.checks(document)["hidden_evidence"]["status"], "fail"
        )

    def test_failing_expected_test_blocks(self) -> None:
        results = dict(RESULTS)
        results[TEST_IDS[0]] = {"status": "fail"}
        write_json(self.root / "root" / "hidden-evidence-results.json", results)
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": "root/hidden-tests.json",
                "results": "root/hidden-evidence-results.json",
                "pinned_digest": pin(),
            },
        )

        document = self.preflight()

        self.assertFalse(document["ready"])
        self.assertEqual(
            self.checks(document)["hidden_evidence"]["status"], "fail"
        )

    def test_unreadable_configuration_blocks(self) -> None:
        (self.root / r3.HIDDEN_EVIDENCE_FILE).write_text(
            "{not json", encoding="utf-8"
        )

        document = self.preflight()

        self.assertFalse(document["ready"])
        check = self.checks(document)["hidden_evidence"]
        self.assertEqual(check["status"], "fail")
        self.assertIn("unreadable", check["detail"])

    def test_preflight_output_has_no_absolute_paths_or_secret_echoes(self) -> None:
        results = dict(RESULTS)
        results[TEST_IDS[0]] = {
            "status": "fail",
            "detail": f"{UNSAFE_PATH} {SECRET}",
        }
        write_json(self.root / "root" / "hidden-evidence-results.json", results)
        write_json(
            self.root / r3.HIDDEN_EVIDENCE_FILE,
            {
                "binding": "root/hidden-tests.json",
                "results": "root/hidden-evidence-results.json",
                "pinned_digest": pin(),
            },
        )

        document = self.preflight()
        rendered = json.dumps(document, sort_keys=True)

        self.assertFalse(document["ready"])
        self.assertNotIn(str(self.root), rendered)
        self.assertNotIn(str(self.root.resolve()), rendered)
        self.assertNotIn(UNSAFE_PATH, rendered)
        self.assertNotIn(SECRET, rendered)


if __name__ == "__main__":
    unittest.main()
