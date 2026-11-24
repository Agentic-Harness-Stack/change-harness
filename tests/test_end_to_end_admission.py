from __future__ import annotations

"""End-to-end composition proof for admission, quorum, verification, and permits.

These tests exercise the existing provider-neutral primitives together. They do
not wire the production merge gate and they never fabricate a production
signature: quorum uses a clearly test-only trust port, and every decision or
report is asserted to keep ``authorizes_merge`` false.
"""

import unittest
from datetime import UTC, datetime

from change_harness.admission import admit_with_policy
from change_harness.artifact import Artifact, ArtifactManifest
from change_harness.attestation import (
    APPROVE,
    Attestation,
    QuorumPolicy,
    SeatBinding,
    SeatRegistry,
)
from change_harness.permit import build_permit
from change_harness.report import build_report, conclusion_for
from change_harness.roles import Reviewer
from change_harness.verification import (
    Phase,
    PhaseResult,
    VerificationProfile,
    evaluate,
    plan,
)
from change_harness.verify import digest, verify_documents

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
NOW = datetime(2026, 11, 23, 12, 0, 0, tzinfo=UTC)
ISSUED = "2026-11-23T06:00:00Z"
EXPIRES = "2026-11-23T18:00:00Z"
TEST_SIGNATURE = "test-only:valid"  # deliberately not a production signature
REPO = "Agentic-Harness-Stack/change-harness"
CHANGE = "42"
AUTHOR = "author"
FIXER = "fixer"
REVIEWER_PRINCIPAL = "agent-alpha"

POLICY = {
    "schema": "change-harness/policy/v0.1",
    "profile": "demo",
    "autonomy": "supervised",
    "c0": [".github/workflows/**", "**/conftest.py", "Dockerfile"],
    "r3": ["deploy/**"],
    "r2": ["src/**"],
    "r1": ["tests/**"],
    "r0": ["docs/**"],
    "default_risk": "R2",
}
POLICY_DIGEST = digest(POLICY)
EVIDENCE_DIGEST = digest({"evidence": "end-to-end"})
PATCH_DIGEST = digest({"patch": "diff --git a/tests/test_example.py b/tests/test_example.py"})

_TEST_ARTIFACT = Artifact(
    name="unit.log",
    kind="log",
    path="reports/unit.log",
    digest="sha256:" + "d" * 64,
    size=128,
)
ARTIFACT_MANIFEST = ArtifactManifest((_TEST_ARTIFACT,), head_sha=HEAD, base_sha=BASE)
ARTIFACT_DIGEST = ARTIFACT_MANIFEST.digest


def make_profile() -> VerificationProfile:
    phases = {name: Phase(name, "true") for name in ("static", "build", "unit")}
    return VerificationProfile(
        project="demo",
        phases=phases,
        cadences={"verify": ("static", "build", "unit")},
        risks={
            "R0": ("static",),
            "R1": ("static", "build"),
            "R2": ("static", "build", "unit"),
            "R3": ("static", "build", "unit"),
            "C0": ("static",),
        },
        capability={},
        autonomy_ceiling="R3",
    )


def make_verification_report(
    profile: VerificationProfile,
    risk: str,
    **overrides: object,
) -> dict[str, object]:
    planned = plan(profile, "verify", risk)
    results = {name: PhaseResult(name, True) for name in planned.selected}
    report = evaluate(profile, planned, results)
    report.update(
        {
            "base_sha": BASE,
            "head_sha": HEAD,
            "tree_sha": TREE,
            "artifact_digest": ARTIFACT_DIGEST,
        }
    )
    report.update(overrides)
    return report


def make_reviewer() -> Reviewer:
    return Reviewer(
        principal=REVIEWER_PRINCIPAL,
        vendor="vendor-alpha",
        model_family="model-alpha",
        framework="framework-alpha",
        context="ctx-alpha",
    )


def make_attestation(**overrides: object) -> Attestation:
    values: dict[str, object] = {
        "attestation_id": "att-alpha",
        "change_id": CHANGE,
        "repo": REPO,
        "base_sha": BASE,
        "head_sha": HEAD,
        "seat": "reviewer-1",
        "principal": REVIEWER_PRINCIPAL,
        "vendor": "vendor-alpha",
        "model_family": "model-alpha",
        "framework": "framework-alpha",
        "context": "ctx-alpha",
        "verdict": APPROVE,
        "issued_at": ISSUED,
        "expires_at": EXPIRES,
        "signature": TEST_SIGNATURE,
        "tree_sha": TREE,
        "policy_digest": POLICY_DIGEST,
        "evidence_bundle_digest": EVIDENCE_DIGEST,
        "grant_id": None,
    }
    values.update(overrides)
    return Attestation(**values)


def make_registry(attestation: Attestation) -> SeatRegistry:
    return SeatRegistry(
        {
            (attestation.seat, attestation.principal): SeatBinding(
                seat=attestation.seat,
                principal=attestation.principal,
                vendor=attestation.vendor,
                model_family=attestation.model_family,
                framework=attestation.framework,
                context=attestation.context,
            )
        }
    )


def make_quorum_policy(required_seats: int = 1) -> QuorumPolicy:
    return QuorumPolicy(
        required_seats=required_seats,
        require_distinct_vendor=False,
        require_distinct_model_family=False,
        require_distinct_framework=False,
        require_distinct_context=False,
        author_principal=AUTHOR,
        fixer_principals=(FIXER,),
    )


def test_only_signature_verifier(attestation: Attestation) -> bool:
    """Test-only trust port standing in for a real signature verifier."""
    return attestation.signature == TEST_SIGNATURE


def make_request(
    *,
    risk: str,
    verification: dict[str, object] | None,
    artifact_digest: str | None,
    policy_digest: str = POLICY_DIGEST,
) -> "AdmissionRequest":
    from change_harness.admission import AdmissionRequest

    return AdmissionRequest(
        risk=risk,
        author=AUTHOR,
        fixers=(FIXER,),
        base_sha=BASE,
        head_sha=HEAD,
        tree_sha=TREE,
        policy_digest=policy_digest,
        evidence_bundle_digest=EVIDENCE_DIGEST,
        grant_id=None,
        verification=verification,
        artifact_digest=artifact_digest,
    )


def make_bundle(
    *,
    risk: str,
    verification: dict[str, object] | None = None,
) -> dict[str, object]:
    contract = {
        "intent": "end-to-end admission composition",
        "risk_class": risk,
        "paths": ["docs/guide.md"] if risk == "R0" else ["tests/test_example.py"],
    }
    bundle: dict[str, object] = {
        "schema": "change-harness/evidence-bundle/v0.1",
        "bundle_id": "bundle-1",
        "repo": REPO,
        "change_id": CHANGE,
        "contract_digest": digest(contract),
        "nonce": "n" * 16,
        "subject": {
            "base_sha": BASE,
            "head_sha": HEAD,
            "tree_sha": TREE,
            "patch_digest": PATCH_DIGEST,
        },
        "policy": {
            "bundle_digest": POLICY_DIGEST,
            "engine_version": "test",
            "risk_class": risk,
        },
        "producer": {
            "seat": "verifier",
            "principal": "service:test",
            "vendor": "test",
            "model": "none",
            "framework": "test",
        },
        "verifier": {
            "id": "test-suite",
            "version": "v0.1",
            "kind": "ci",
            "independence": "deterministic",
        },
        "execution": {
            "runner_id": "local",
            "started_at": "2026-11-23T11:59:00Z",
            "ended_at": "2026-11-23T12:00:00Z",
            "commands": [{"argv": ["python", "-m", "unittest"], "exit_code": 0}],
        },
        "ci_oidc": {
            "issuer": "https://token.actions.githubusercontent.com",
            "subject": "repo:test",
            "repo_id": "1",
            "run_id": "1",
            "attempt": 1,
            "workflow_ref": f"{REPO}/.github/workflows/verdict.yml@refs/heads/main",
            "ref": "refs/heads/main",
            "sha": HEAD,
            "repository": REPO,
            "event_name": "workflow_run",
            "verified": True,
        },
        "gate_verdict": {"verdict": "PASS", "computed_at": "2026-11-23T12:00:00Z"},
        "tests": {
            "ran_on_head": True,
            "trusted_test_set": True,
            "collected": 1,
            "passed": 1,
            "failed": 0,
            "skipped": 0,
            "test_files_changed": False,
        },
        "verdict": "PASS",
        "signatures": [],
        "created_at": "2026-11-23T12:00:00Z",
    }
    if verification is not None:
        bundle["verification"] = verification
    return bundle


def valid_r1_inputs() -> tuple[
    VerificationProfile,
    dict[str, object],
    Attestation,
    SeatRegistry,
]:
    profile = make_profile()
    report = make_verification_report(profile, "R1")
    attestation = make_attestation()
    return profile, report, attestation, make_registry(attestation)



class R0DocumentPathEndToEndTests(unittest.TestCase):
    def test_r0_docs_admit_without_reviewers_or_verification(self) -> None:
        profile = make_profile()
        request = make_request(
            risk="R0",
            verification=None,
            artifact_digest=None,
        )
        decision = admit_with_policy(
            request,
            paths=("docs/guide.md",),
            policy=POLICY,
            profile=profile,
            available_reviewers=(),
            attestations=(),
            quorum_policy=None,
            registry=None,
            signature_verifier=None,
            grant_verifier=None,
            now=NOW,
        )

        self.assertTrue(decision.ok)
        self.assertEqual(decision.role_plan.risk, "R0")
        self.assertEqual(decision.role_plan.required_reviewers, 0)
        self.assertIsNone(decision.quorum)
        self.assertEqual(decision.authority_set_hash, "")
        self.assertFalse(decision.verification_passed)
        self.assertIsNone(decision.artifact_digest)
        self.assertFalse(decision.authorizes_merge)
        self.assertEqual(decision.reasons, ())

        bundle = make_bundle(risk="R0")
        permit = build_permit(bundle, now=NOW)

        self.assertEqual(permit["risk_class"], "R0")
        self.assertRegex(permit["authority_set_hash"], r"^sha256:[0-9a-f]{64}$")
        self.assertEqual(permit["signatures"], [])

        structural_errors = verify_documents(bundle, permit, now=NOW)
        self.assertEqual(structural_errors, [])

        # verify_documents is structural-only. No production signature was
        # created, so the trust path stays INCOMPLETE and never authorizes a
        # merge; this is the expected "missing signature" outcome, not a fake.
        verdict, conclusion, exit_code = conclusion_for(
            errors=structural_errors,
            signatures_verified=False,
            consumed=False,
        )
        self.assertEqual(verdict, "INCOMPLETE")
        self.assertEqual(conclusion, "action_required")
        self.assertNotEqual(exit_code, 0)

        report = build_report(
            bundle,
            permit,
            structural_errors,
            signatures_verified=False,
            now=NOW,
        )
        self.assertFalse(report["verification"]["signatures_verified"])
        self.assertNotEqual(report["verdict"], "PASS")
        self.assertFalse(report["authorizes_merge"])


class R1EndToEndTests(unittest.TestCase):
    def test_r1_composes_admission_quorum_verification_and_permit(self) -> None:
        profile, verification, attestation, registry = valid_r1_inputs()
        request = make_request(
            risk="R1",
            verification=verification,
            artifact_digest=ARTIFACT_DIGEST,
        )
        decision = admit_with_policy(
            request,
            paths=("tests/test_example.py",),
            policy=POLICY,
            profile=profile,
            available_reviewers=(make_reviewer(),),
            attestations=(attestation,),
            quorum_policy=make_quorum_policy(1),
            registry=registry,
            signature_verifier=test_only_signature_verifier,
            grant_verifier=None,
            now=NOW,
        )

        self.assertTrue(decision.ok)
        self.assertEqual(decision.role_plan.risk, "R1")
        self.assertIsNotNone(decision.quorum)
        self.assertTrue(decision.quorum.ok)
        self.assertEqual(
            decision.quorum.accepted_principals,
            (REVIEWER_PRINCIPAL,),
        )
        self.assertRegex(decision.authority_set_hash, r"^sha256:[0-9a-f]{64}$")
        self.assertTrue(decision.verification_passed)
        self.assertEqual(decision.artifact_digest, ARTIFACT_DIGEST)
        self.assertFalse(decision.authorizes_merge)

        verification_digest = digest(verification)
        bundle = make_bundle(
            risk="R1",
            verification={
                "report_digest": verification_digest,
                "artifact_digest": ARTIFACT_DIGEST,
                "cadence": "verify",
                "risk": "R1",
                "passed": True,
            },
        )
        bundle["admission"] = {
            "schema": "change-harness/admission-shadow/v0.1",
            "ok": True,
            "risk": "R1",
            "selected": ["static", "build"],
            "required": ["static", "build"],
            "missing": [],
            "reasons": [],
            "authorizes_merge": False,
            "authority_set_hash": decision.authority_set_hash,
            "verification_passed": True,
        }
        assert decision.quorum is not None
        bundle["admission_quorum"] = {
            "verdict_digest": digest({"verdict": "test-admission-quorum"}),
            "authority_set_hash": decision.authority_set_hash,
            "attestation_set_digest": digest(
                {"attestation": attestation.attestation_id}
            ),
            "registry_digest": digest({"registry": "test-only"}),
            "registry_version": 1,
            "registry_epoch": 1,
            "registry_signature_key_id": "test-only-key",
            "accepted_principals": list(decision.quorum.accepted_principals),
            "required_seats": decision.quorum.required_seats,
        }
        permit = build_permit(
            bundle,
            now=NOW,
            authority_set_hash=decision.authority_set_hash,
            verification_digest=verification_digest,
            artifact_digest=decision.artifact_digest,
        )

        self.assertEqual(permit["authority_set_hash"], decision.authority_set_hash)
        self.assertEqual(permit["verification_digest"], verification_digest)
        self.assertEqual(permit["artifact_digest"], ARTIFACT_DIGEST)
        self.assertEqual(
            permit["admission_quorum_digest"], digest(bundle["admission_quorum"])
        )
        self.assertEqual(permit["risk_class"], "R1")
        self.assertEqual(permit["signatures"], [])
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])

    def test_r1_verification_mismatch_blocks_admission_and_permit(self) -> None:
        profile, report, attestation, registry = valid_r1_inputs()
        cases = (
            ("head_sha", "e" * 40),
            ("tree_sha", "f" * 40),
            ("artifact_digest", "sha256:" + "9" * 64),
            ("required", ["static"]),
        )
        for field, value in cases:
            with self.subTest(field=field):
                mismatched = dict(report)
                mismatched[field] = value
                request = make_request(
                    risk="R1",
                    verification=mismatched,
                    artifact_digest=ARTIFACT_DIGEST,
                )
                decision = admit_with_policy(
                    request,
                    paths=("tests/test_example.py",),
                    policy=POLICY,
                    profile=profile,
                    available_reviewers=(make_reviewer(),),
                    attestations=(attestation,),
                    quorum_policy=make_quorum_policy(1),
                    registry=registry,
                    signature_verifier=test_only_signature_verifier,
                    grant_verifier=None,
                    now=NOW,
                )
                self.assertFalse(decision.ok)
                self.assertFalse(decision.authorizes_merge)
                if field == "required":
                    self.assertTrue(
                        any("required phases" in reason for reason in decision.reasons)
                    )
                else:
                    self.assertTrue(
                        any(
                            field in reason or "artifact" in reason
                            for reason in decision.reasons
                        )
                    )

        verification_digest = digest(report)
        bundle = make_bundle(
            risk="R1",
            verification={
                "report_digest": verification_digest,
                "artifact_digest": ARTIFACT_DIGEST,
                "cadence": "verify",
                "risk": "R1",
                "passed": True,
            },
        )
        with self.assertRaises(ValueError):
            build_permit(
                bundle,
                now=NOW,
                verification_digest=digest({"different": "report"}),
            )
        with self.assertRaises(ValueError):
            build_permit(
                bundle,
                now=NOW,
                artifact_digest="sha256:" + "8" * 64,
            )


class PolicyDerivedRiskTests(unittest.TestCase):
    def test_caller_r0_on_c0_path_is_rejected(self) -> None:
        request = make_request(
            risk="R0",
            verification=None,
            artifact_digest=None,
        )
        decision = admit_with_policy(
            request,
            paths=(".github/workflows/ci.yml",),
            policy=POLICY,
            profile=make_profile(),
            available_reviewers=(),
            attestations=(),
            quorum_policy=None,
            registry=None,
            signature_verifier=None,
            grant_verifier=None,
            now=NOW,
        )

        self.assertFalse(decision.ok)
        self.assertFalse(decision.authorizes_merge)
        self.assertEqual(decision.role_plan.risk, "C0")
        self.assertTrue(
            any(
                "does not match caller risk" in reason
                for reason in decision.reasons
            )
        )


class MissingInputTests(unittest.TestCase):
    def test_r1_without_registry_is_rejected(self) -> None:
        profile, report, attestation, _ = valid_r1_inputs()
        request = make_request(
            risk="R1",
            verification=report,
            artifact_digest=ARTIFACT_DIGEST,
        )
        decision = admit_with_policy(
            request,
            paths=("tests/test_example.py",),
            policy=POLICY,
            profile=profile,
            available_reviewers=(make_reviewer(),),
            attestations=(attestation,),
            quorum_policy=make_quorum_policy(1),
            registry=None,
            signature_verifier=test_only_signature_verifier,
            grant_verifier=None,
            now=NOW,
        )

        self.assertFalse(decision.ok)
        self.assertIsNone(decision.quorum)
        self.assertFalse(decision.authorizes_merge)
        self.assertTrue(
            any("registry" in reason for reason in decision.reasons)
        )

    def test_r1_without_verification_is_rejected(self) -> None:
        profile, _, attestation, registry = valid_r1_inputs()
        request = make_request(
            risk="R1",
            verification=None,
            artifact_digest=None,
        )
        decision = admit_with_policy(
            request,
            paths=("tests/test_example.py",),
            policy=POLICY,
            profile=profile,
            available_reviewers=(make_reviewer(),),
            attestations=(attestation,),
            quorum_policy=make_quorum_policy(1),
            registry=registry,
            signature_verifier=test_only_signature_verifier,
            grant_verifier=None,
            now=NOW,
        )

        self.assertFalse(decision.ok)
        self.assertFalse(decision.verification_passed)
        self.assertFalse(decision.authorizes_merge)
        self.assertTrue(
            any("verification" in reason for reason in decision.reasons)
        )


if __name__ == "__main__":
    unittest.main()
