"""Main-controlled R1 admission and evidence guards.

Owned by main and executed by the verdict workflow from a trusted checkout
against the pull request head tree. The head tree can read these tests, but a
pull request cannot edit the copies the workflow runs. Every fixture is built
here from public package APIs so a pull request cannot make the oracle pass by
editing ``tests/`` helpers. Any unexpected exception fails the run closed.
"""

from __future__ import annotations

import unittest
from datetime import UTC, datetime
from typing import Any

from change_harness.verification.permit import build_permit
from change_harness.verification.verify import digest, verify_documents

NOW = datetime(2026, 11, 22, tzinfo=UTC)
REPO = "Agentic-Harness-Stack/change-harness"
AUTHORITY = "sha256:" + "a" * 64
LEGACY_PLACEHOLDER = digest({"seats": ["author", "reviewer", "verifier"]})


def _admission(
    *,
    ok: bool = True,
    verification_passed: bool = True,
    authority: str = AUTHORITY,
) -> dict[str, Any]:
    return {
        "schema": "change-harness/admission-shadow/v0.1",
        "ok": ok,
        "risk": "R1",
        "selected": ["review"],
        "required": ["review"],
        "missing": [],
        "reasons": [] if ok else ["verification report did not pass"],
        "authorizes_merge": False,
        "authority_set_hash": authority,
        "verification_passed": verification_passed,
        "accepted_principals": ["reviewer-a"],
        "required_seats": 1,
    }


def _bundle(admission: dict[str, Any] | None) -> dict[str, Any]:
    bundle: dict[str, Any] = {
        "schema": "change-harness/evidence-bundle/v0.1",
        "repo": REPO,
        "change_id": "hidden-r1-guards-1",
        "contract_digest": "sha256:" + "1" * 64,
        "subject": {
            "base_sha": "a" * 40,
            "head_sha": "b" * 40,
            "tree_sha": "c" * 40,
        },
        "policy": {
            "bundle_digest": "sha256:" + "3" * 64,
            "engine_version": "hidden-tests",
            "risk_class": "R1",
        },
        "ci_oidc": {
            "issuer": "https://token.actions.githubusercontent.com",
            "subject": "repo:test",
            "repo_id": "1",
            "run_id": "1",
            "attempt": 1,
            "workflow_ref": (
                f"{REPO}/.github/workflows/verdict.yml@refs/heads/main"
            ),
            "ref": "refs/heads/main",
            "sha": "d" * 40,
            "repository": REPO,
            "event_name": "workflow_run",
            "verified": True,
        },
        "gate_verdict": {"verdict": "PASS"},
        "tests": {
            "ran_on_head": True,
            "trusted_test_set": True,
            "collected": 1,
            "passed": 1,
            "failed": 0,
            "skipped": 0,
            "test_files_changed": False,
        },
        "verification": {
            "passed": True,
            "risk": "R1",
            "report_digest": "sha256:" + "4" * 64,
            "artifact_digest": "sha256:" + "5" * 64,
        },
        "verdict": "PASS",
    }
    if admission is not None:
        bundle["admission"] = admission
    return bundle


def _errors(bundle: dict[str, Any]) -> list[str]:
    permit = build_permit(bundle, now=NOW)
    return verify_documents(bundle, permit, now=NOW)


class R1AdmissionGuardTests(unittest.TestCase):
    def test_r1_bundle_without_admission_is_rejected(self) -> None:
        errors = _errors(_bundle(None))

        self.assertIn("R1 change requires an admission object", errors)

    def test_r1_admission_without_passed_verification_is_rejected(self) -> None:
        admission = _admission(verification_passed=False)

        errors = _errors(_bundle(admission))

        self.assertIn("bundle admission verification did not pass", errors)

    def test_r1_admission_with_empty_or_placeholder_authority_is_rejected(
        self,
    ) -> None:
        with self.subTest(authority="empty"):
            errors = _errors(_bundle(_admission(authority="")))

            self.assertIn(
                "R1 change requires a non-empty admission authority_set_hash",
                errors,
            )

        with self.subTest(authority="legacy-placeholder"):
            errors = _errors(_bundle(_admission(authority=LEGACY_PLACEHOLDER)))

            self.assertIn(
                "R1 change admission authority_set_hash is the legacy placeholder",
                errors,
            )

    def test_r1_complete_admission_is_accepted_and_bound(self) -> None:
        admission = _admission()
        bundle = _bundle(admission)
        permit = build_permit(bundle, now=NOW)

        self.assertEqual(permit["admission_digest"], digest(admission))
        self.assertIs(permit["admission_ok"], True)
        self.assertEqual(permit["authority_set_hash"], AUTHORITY)
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])


if __name__ == "__main__":
    unittest.main()
