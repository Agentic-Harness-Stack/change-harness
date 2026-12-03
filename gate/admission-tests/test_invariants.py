"""Main-controlled invariant tests for the change-harness boundary.

These tests are owned by main and executed by the verdict workflow from a
trusted checkout against the pull request head tree. They are not secret: the
head tree can read them, but a pull request cannot edit the copies the workflow
runs. Only public package APIs are used.
"""

from __future__ import annotations

import os
import unittest
from datetime import UTC, datetime
from pathlib import Path

from change_harness.permit import build_permit
from change_harness.policy import classify, load_policy
from change_harness.verification import (
    Phase,
    PhaseResult,
    VerificationProfile,
    evaluate,
    plan,
)
from change_harness.verify import verify_documents

def _repository_root(start: Path) -> Path:
    for parent in (start, *start.parents):
        if (parent / "policies" / "change-harness.policy.json").is_file():
            return parent
    raise RuntimeError("cannot locate the change-harness repository root")


def _policy_path() -> Path:
    # The runner publishes the trusted policy file when tests execute in an
    # extracted head tree that does not contain the factory layout.
    env = os.environ.get("CHANGE_HARNESS_POLICY_FILE")
    if env:
        candidate = Path(env)
        if candidate.is_file():
            return candidate
    root = _repository_root(Path(__file__).resolve().parent)
    return root / "policies" / "change-harness.policy.json"


POLICY = _policy_path()
REPO_ROOT = POLICY.parents[1]
NOW = datetime(2026, 11, 22, tzinfo=UTC)
C0_ROOT_APPROVAL_ERROR = "C0 change requires root approval"


def _policy() -> dict:
    return load_policy(POLICY)


def _c0_profile() -> VerificationProfile:
    return VerificationProfile(
        project="hidden-tests",
        phases={"docs": Phase("docs", "true")},
        cadences={"verify": ("docs",)},
        risks={"C0": ("docs",)},
        capability={},
        autonomy_ceiling="R0",
    )


def _bundle(risk: str = "R1") -> dict:
    repo = "Agentic-Harness-Stack/change-harness"
    return {
        "schema": "change-harness/evidence-bundle/v0.1",
        "repo": repo,
        "change_id": "hidden-invariants-1",
        "contract_digest": "sha256:" + "1" * 64,
        "subject": {
            "base_sha": "a" * 40,
            "head_sha": "b" * 40,
            "tree_sha": "c" * 40,
        },
        "policy": {
            "bundle_digest": "sha256:" + "3" * 64,
            "engine_version": "hidden-tests",
            "risk_class": risk,
        },
        "admission": {
            "schema": "change-harness/admission-shadow/v0.1",
            "ok": True,
            "risk": risk,
            "selected": [],
            "required": [],
            "missing": [],
            "reasons": [],
            "authorizes_merge": False,
            "authority_set_hash": "sha256:" + "a" * 64,
            "verification_passed": True,
            "accepted_principals": ["reviewer-a"],
            "required_seats": 1,
        },
        "ci_oidc": {
            "issuer": "https://token.actions.githubusercontent.com",
            "subject": "repo:test",
            "repo_id": "1",
            "run_id": "1",
            "attempt": 1,
            "workflow_ref": (
                f"{repo}/.github/workflows/verdict.yml@refs/heads/main"
            ),
            "ref": "refs/heads/main",
            "sha": "d" * 40,
            "repository": repo,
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
            "risk": risk,
            "report_digest": "sha256:" + "4" * 64,
            "artifact_digest": "sha256:" + "5" * 64,
        },
        "verdict": "PASS",
    }


class PolicyBoundaryTests(unittest.TestCase):
    def test_unknown_path_fails_closed_to_c0(self) -> None:
        decision = classify(["unrouted/asset.bin"], _policy())

        self.assertEqual(decision["risk"], "C0")
        self.assertTrue(decision["c0"])
        self.assertEqual(decision["decision"], "ESCALATE")
        self.assertEqual(decision["matched_paths"], [])

    def test_admission_tests_resolve_through_an_explicit_pattern(self) -> None:
        # 58565eb5 separated the floor consumers extend from this repository's
        # own gate: this policy is R3-unrestricted with an empty `c0`, so
        # `gate/**` is rated R3 here and the consumer floor is what protects
        # adopters. The invariant that holds under every policy these tests
        # run against - this repository's own and a consumer's trusted policy,
        # published through CHANGE_HARNESS_POLICY_FILE - is that admission
        # tests resolve through an explicit pattern rather than falling
        # through to `default_risk`. The rating itself is the policy's to make:
        # under the consumer floor `gate/**` is C0 (Zeren #271 after repinning
        # past #512, which had pinned this assertion to this repository's R3).
        path = "gate/admission-tests/test_invariants.py"
        decision = classify([path], _policy())

        self.assertEqual(decision["matched_paths"], [path])
        if POLICY.name == "change-harness.policy.json":
            self.assertEqual(decision["risk"], "R3")
            self.assertFalse(decision["c0"])


class C0VerificationTests(unittest.TestCase):
    def test_c0_verification_cannot_pass(self) -> None:
        profile = _c0_profile()
        planned = plan(profile, "verify", "C0")

        self.assertTrue(planned.blocked)
        self.assertFalse(planned.ok)
        self.assertIn("root approval", planned.reason)

        report = evaluate(profile, planned, {"docs": PhaseResult("docs", True)})

        self.assertFalse(report["passed"])
        self.assertFalse(report["authorizes_merge"])


class PermitAuthorityTests(unittest.TestCase):
    def test_c0_permit_is_rejected(self) -> None:
        bundle = _bundle("C0")
        permit = build_permit(bundle, now=NOW)

        self.assertIn(
            C0_ROOT_APPROVAL_ERROR,
            verify_documents(bundle, permit, now=NOW),
        )

    def test_external_action_requires_a_matching_permit(self) -> None:
        bundle = _bundle()
        permit = build_permit(bundle, now=NOW)

        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])

        without_permit = verify_documents(bundle, {}, now=NOW)
        self.assertTrue(without_permit)

        stale = dict(permit)
        stale["head_sha"] = "e" * 40
        self.assertIn(
            "bundle head_sha does not match permit",
            verify_documents(bundle, stale, now=NOW),
        )


if __name__ == "__main__":
    unittest.main()