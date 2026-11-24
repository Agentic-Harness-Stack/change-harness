from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime

from change_harness.admission import (
    AdmissionDecision,
    AdmissionRequest,
    admit,
    admit_with_policy,
)
from change_harness.attestation import (
    APPROVE,
    REASON_AUTHOR_SELF_ATTESTATION,
    REASON_DUPLICATE_PRINCIPAL,
    REASON_FIXER_SELF_ATTESTATION,
    Attestation,
    QuorumPolicy,
    SeatBinding,
    SeatRegistry,
)
from change_harness.roles import Reviewer
from change_harness.verification import Phase, VerificationProfile
from change_harness.verify import digest

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
POLICY = "sha256:" + "1" * 64
EVIDENCE = "sha256:" + "2" * 64
ARTIFACT = "sha256:" + "3" * 64
DIFFERENT_ARTIFACT = "sha256:" + "4" * 64
GRANT = "grant-1"
NOW = datetime(2026, 11, 23, 12, 0, 0, tzinfo=UTC)
ISSUED = "2026-11-23T06:00:00Z"
EXPIRES = "2026-11-23T18:00:00Z"
VALID_SIGNATURE = "sig:valid"
REPO = "github:example/change-harness"
CHANGE = "42"


def make_reviewer(principal: str) -> Reviewer:
    return Reviewer(
        principal=principal,
        vendor=f"{principal}-vendor",
        model_family=f"{principal}-model",
        framework=f"{principal}-framework",
        context=f"{principal}-context",
    )


def make_attestation(**overrides: object) -> Attestation:
    values: dict[str, object] = {
        "attestation_id": "att-1",
        "change_id": CHANGE,
        "repo": REPO,
        "base_sha": BASE,
        "head_sha": HEAD,
        "seat": "reviewer-1",
        "principal": "agent-alpha",
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "ctx-a",
        "verdict": APPROVE,
        "issued_at": ISSUED,
        "expires_at": EXPIRES,
        "signature": VALID_SIGNATURE,
        "tree_sha": TREE,
        "policy_digest": POLICY,
        "evidence_bundle_digest": EVIDENCE,
        "grant_id": GRANT,
    }
    values.update(overrides)
    return Attestation(**values)


def make_registry(*attestations: Attestation) -> SeatRegistry:
    return SeatRegistry(
        {
            (attestation.seat, attestation.principal): SeatBinding(
                attestation.seat,
                attestation.principal,
                attestation.vendor,
                attestation.model_family,
                attestation.framework,
                attestation.context,
            )
            for attestation in attestations
        }
    )


def make_profile() -> VerificationProfile:
    phases = {
        name: Phase(name, "true")
        for name in ("static", "build", "unit")
    }
    return VerificationProfile(
        project="demo",
        phases=phases,
        cadences={
            "verify": ("static", "build", "unit"),
            "merge": ("static", "build", "unit"),
        },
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


def make_policy(
    seats: int,
    *,
    author: str = "author",
    fixers: tuple[str, ...] = ("fixer",),
) -> QuorumPolicy:
    return QuorumPolicy(
        required_seats=seats,
        require_distinct_vendor=True,
        require_distinct_model_family=True,
        require_distinct_framework=True,
        require_distinct_context=True,
        author_principal=author,
        fixer_principals=fixers,
    )


def make_verification(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "passed": True,
        "base_sha": BASE,
        "head_sha": HEAD,
        "tree_sha": TREE,
        "artifact_digest": ARTIFACT,
        "required": ["static", "build", "unit"],
    }
    values.update(overrides)
    return values


def make_request(**overrides: object) -> AdmissionRequest:
    values: dict[str, object] = {
        "risk": "R1",
        "author": "author",
        "fixers": ("fixer",),
        "base_sha": BASE,
        "head_sha": HEAD,
        "tree_sha": TREE,
        "policy_digest": POLICY,
        "evidence_bundle_digest": EVIDENCE,
        "grant_id": GRANT,
        "verification": make_verification(),
        "artifact_digest": ARTIFACT,
    }
    values.update(overrides)
    return AdmissionRequest(**values)


def valid_signature(attestation: Attestation) -> bool:
    return attestation.signature == VALID_SIGNATURE


def decide(
    request: AdmissionRequest,
    *,
    profile: VerificationProfile | None = None,
    available_reviewers: tuple[Reviewer, ...] = (),
    attestations: tuple[object, ...] = (),
    quorum_policy: QuorumPolicy | None = None,
    registry: SeatRegistry | None = None,
    grant_verifier=None,
    now: datetime = NOW,
    mode: str = "gate",
) -> AdmissionDecision:
    return admit(
        request,
        profile=profile if profile is not None else make_profile(),
        available_reviewers=available_reviewers,
        attestations=attestations,
        quorum_policy=quorum_policy,
        registry=registry,
        signature_verifier=valid_signature,
        grant_verifier=grant_verifier,
        now=now,
        mode=mode,
    )


class AdmissionR0Tests(unittest.TestCase):
    def test_r0_requires_no_quorum(self) -> None:
        request = make_request(
            risk="R0",
            grant_id=None,
            verification=None,
            artifact_digest=None,
        )
        decision = decide(request)

        self.assertTrue(decision.ok)
        self.assertIsNone(decision.quorum)
        self.assertEqual(decision.authority_set_hash, "")
        self.assertFalse(decision.verification_passed)
        self.assertIsNone(decision.artifact_digest)
        self.assertFalse(decision.authorizes_merge)
        self.assertEqual(decision.role_plan.required_reviewers, 0)
        self.assertEqual(decision.reasons, ())


class AdmissionR1Tests(unittest.TestCase):
    def test_r1_valid_decision(self) -> None:
        attestation = make_attestation()
        decision = decide(
            make_request(),
            available_reviewers=(make_reviewer("agent-alpha"),),
            attestations=(attestation,),
            quorum_policy=make_policy(1),
            registry=make_registry(attestation),
        )

        self.assertTrue(decision.ok)
        self.assertTrue(decision.quorum is not None and decision.quorum.ok)
        self.assertEqual(decision.quorum.accepted_principals, ("agent-alpha",))
        self.assertEqual(
            decision.authority_set_hash,
            decision.quorum.authority_set_hash,
        )
        self.assertTrue(decision.verification_passed)
        self.assertEqual(decision.artifact_digest, ARTIFACT)
        self.assertFalse(decision.authorizes_merge)
        self.assertEqual(decision.reasons, ())

    def test_r1_requires_registry(self) -> None:
        attestation = make_attestation()
        decision = decide(
            make_request(),
            available_reviewers=(make_reviewer("agent-alpha"),),
            attestations=(attestation,),
            quorum_policy=make_policy(1),
            registry=None,
        )

        self.assertFalse(decision.ok)
        self.assertIsNone(decision.quorum)
        self.assertTrue(any("registry" in reason for reason in decision.reasons))

    def test_r1_requires_verification(self) -> None:
        attestation = make_attestation()
        decision = decide(
            make_request(verification=None),
            available_reviewers=(make_reviewer("agent-alpha"),),
            attestations=(attestation,),
            quorum_policy=make_policy(1),
            registry=make_registry(attestation),
        )

        self.assertFalse(decision.ok)
        self.assertFalse(decision.verification_passed)
        self.assertTrue(any("verification" in reason for reason in decision.reasons))


class AdmissionR1GateInputTests(unittest.TestCase):
    def test_r1_requires_attestations(self) -> None:
        decision = decide(
            make_request(),
            available_reviewers=(make_reviewer("agent-alpha"),),
            attestations=(),
            quorum_policy=make_policy(1),
            registry=SeatRegistry({}),
        )

        self.assertFalse(decision.ok)
        self.assertIsNone(decision.quorum)
        self.assertTrue(any("attestations" in reason for reason in decision.reasons))

    def test_r1_gate_mode_positive_with_test_registry_and_attestations(self) -> None:
        attestation = make_attestation()
        decision = decide(
            make_request(),
            available_reviewers=(make_reviewer("agent-alpha"),),
            attestations=(attestation,),
            quorum_policy=make_policy(1),
            registry=make_registry(attestation),
            mode="gate",
        )

        self.assertTrue(decision.ok)
        self.assertEqual(decision.mode, "gate")
        self.assertFalse(decision.authorizes_merge)
        self.assertTrue(decision.authority_set_hash.startswith("sha256:"))

    def test_r1_self_review_is_rejected(self) -> None:
        author = make_attestation(
            attestation_id="att-author",
            seat="reviewer-author",
            principal="author",
            vendor="vendor-author",
            model_family="model-author",
            framework="framework-author",
            context="ctx-author",
        )
        decision = decide(
            make_request(),
            available_reviewers=(make_reviewer("author"),),
            attestations=(author,),
            quorum_policy=make_policy(1),
            registry=make_registry(author),
        )

        self.assertFalse(decision.ok)
        self.assertIsNotNone(decision.quorum)
        codes = [rejection.code for rejection in decision.quorum.rejections]
        self.assertIn(REASON_AUTHOR_SELF_ATTESTATION, codes)
        self.assertEqual(decision.quorum.accepted_principals, ())

    def test_duplicate_principal_is_rejected(self) -> None:
        alpha_one = make_attestation(
            attestation_id="att-alpha-1", seat="reviewer-1"
        )
        alpha_two = make_attestation(
            attestation_id="att-alpha-2", seat="reviewer-2"
        )
        decision = decide(
            make_request(risk="R2"),
            available_reviewers=(
                make_reviewer("agent-alpha"),
                make_reviewer("agent-beta"),
            ),
            attestations=(alpha_one, alpha_two),
            quorum_policy=make_policy(2),
            registry=make_registry(alpha_one, alpha_two),
        )

        self.assertFalse(decision.ok)
        self.assertIsNotNone(decision.quorum)
        codes = [rejection.code for rejection in decision.quorum.rejections]
        self.assertIn(REASON_DUPLICATE_PRINCIPAL, codes)
        self.assertEqual(decision.quorum.accepted_principals, ("agent-alpha",))


class AdmissionShadowModeTests(unittest.TestCase):
    def test_shadow_mode_cannot_pass_r1(self) -> None:
        attestation = make_attestation()
        decision = decide(
            make_request(),
            available_reviewers=(make_reviewer("agent-alpha"),),
            attestations=(attestation,),
            quorum_policy=make_policy(1),
            registry=make_registry(attestation),
            mode="shadow",
        )

        self.assertFalse(decision.ok)
        self.assertEqual(decision.mode, "shadow")
        self.assertTrue(
            any("shadow admission" in reason for reason in decision.reasons)
        )

    def test_shadow_mode_r0_is_allowed(self) -> None:
        decision = decide(
            make_request(
                risk="R0",
                grant_id=None,
                verification=None,
                artifact_digest=None,
            ),
            mode="shadow",
        )

        self.assertTrue(decision.ok)
        self.assertEqual(decision.mode, "shadow")
        self.assertEqual(decision.authority_set_hash, "")


class AdmissionR2Tests(unittest.TestCase):
    def test_r2_quorum_shortfall(self) -> None:
        attestation = make_attestation()
        decision = decide(
            make_request(risk="R2"),
            available_reviewers=(
                make_reviewer("agent-alpha"),
                make_reviewer("agent-beta"),
            ),
            attestations=(attestation,),
            quorum_policy=make_policy(2),
            registry=make_registry(attestation),
        )

        self.assertFalse(decision.ok)
        self.assertIsNotNone(decision.quorum)
        self.assertFalse(decision.quorum.ok)
        self.assertEqual(decision.quorum.missing_seats, 1)
        self.assertTrue(any("shortfall" in reason for reason in decision.reasons))


class AdmissionRootTests(unittest.TestCase):
    def test_r3_rejects_unverified_grant(self) -> None:
        alpha = make_attestation(attestation_id="att-alpha")
        beta = make_attestation(
            attestation_id="att-beta",
            seat="reviewer-2",
            principal="agent-beta",
            vendor="vendor-b",
            model_family="model-b",
            framework="framework-b",
            context="ctx-b",
        )
        decision = decide(
            make_request(risk="R3"),
            available_reviewers=(make_reviewer("agent-alpha"), make_reviewer("agent-beta")),
            attestations=(alpha, beta),
            quorum_policy=make_policy(2),
            registry=make_registry(alpha, beta),
        )

        self.assertFalse(decision.ok)
        self.assertTrue(any("grant" in reason for reason in decision.reasons))

    def test_r3_requires_grant(self) -> None:
        alpha = make_attestation(attestation_id="att-alpha")
        beta = make_attestation(
            attestation_id="att-beta",
            seat="reviewer-2",
            principal="agent-beta",
            vendor="vendor-b",
            model_family="model-b",
            framework="framework-b",
            context="ctx-b",
        )
        decision = decide(
            make_request(risk="R3", grant_id=None),
            available_reviewers=(
                make_reviewer("agent-alpha"),
                make_reviewer("agent-beta"),
            ),
            attestations=(alpha, beta),
            quorum_policy=make_policy(2),
            registry=make_registry(alpha, beta),
        )

        self.assertFalse(decision.ok)
        self.assertTrue(any("grant" in reason for reason in decision.reasons))

    def test_grant_verifier_receives_the_scope_context(self) -> None:
        alpha = make_attestation(attestation_id="att-alpha")
        beta = make_attestation(
            attestation_id="att-beta",
            seat="reviewer-2",
            principal="agent-beta",
            vendor="vendor-b",
            model_family="model-b",
            framework="framework-b",
            context="ctx-b",
        )
        seen: dict = {}

        def verifier(grant_id: str, context: dict) -> bool:
            seen["grant_id"] = grant_id
            seen.update(context)
            return True

        decision = decide(
            make_request(risk="R3", paths=("src/app.py", "docs/guide.md")),
            available_reviewers=(make_reviewer("agent-alpha"), make_reviewer("agent-beta")),
            attestations=(alpha, beta),
            quorum_policy=make_policy(2),
            registry=make_registry(alpha, beta),
            grant_verifier=verifier,
        )

        self.assertTrue(decision.ok, decision.reasons)
        self.assertEqual(seen["grant_id"], "grant-1")
        self.assertEqual(seen["risk"], "R3")
        self.assertEqual(seen["paths"], ("src/app.py", "docs/guide.md"))
        self.assertIs(seen["quorum_ok"], True)

    def test_grant_verifier_sees_a_quorum_shortfall(self) -> None:
        alpha = make_attestation(attestation_id="att-alpha")
        seen: dict = {}

        def verifier(grant_id: str, context: dict) -> bool:
            seen["quorum_ok"] = context["quorum_ok"]
            return context["quorum_ok"]

        decision = decide(
            make_request(risk="R3"),
            available_reviewers=(make_reviewer("agent-alpha"), make_reviewer("agent-beta")),
            attestations=(alpha,),
            quorum_policy=make_policy(2),
            registry=make_registry(alpha),
            grant_verifier=verifier,
        )

        self.assertIs(seen["quorum_ok"], False)
        self.assertFalse(decision.ok)

    def test_single_argument_grant_verifier_still_works(self) -> None:
        alpha = make_attestation(attestation_id="att-alpha")
        beta = make_attestation(
            attestation_id="att-beta",
            seat="reviewer-2",
            principal="agent-beta",
            vendor="vendor-b",
            model_family="model-b",
            framework="framework-b",
            context="ctx-b",
        )
        decision = decide(
            make_request(risk="R3"),
            available_reviewers=(make_reviewer("agent-alpha"), make_reviewer("agent-beta")),
            attestations=(alpha, beta),
            quorum_policy=make_policy(2),
            registry=make_registry(alpha, beta),
            grant_verifier=lambda grant_id: True,
        )

        self.assertTrue(decision.ok, decision.reasons)

    def test_c0_requires_grant(self) -> None:
        alpha = make_attestation(attestation_id="att-alpha")
        beta = make_attestation(
            attestation_id="att-beta",
            seat="reviewer-2",
            principal="agent-beta",
            vendor="vendor-b",
            model_family="model-b",
            framework="framework-b",
            context="ctx-b",
        )
        decision = decide(
            make_request(risk="C0", grant_id=None),
            available_reviewers=(
                make_reviewer("agent-alpha"),
                make_reviewer("agent-beta"),
            ),
            attestations=(alpha, beta),
            quorum_policy=make_policy(2),
            registry=make_registry(alpha, beta),
        )

        self.assertFalse(decision.ok)
        self.assertFalse(decision.authorizes_merge)
        self.assertTrue(any("grant" in reason for reason in decision.reasons))

    def test_c0_with_grant_is_admitted_without_merge_authority(self) -> None:
        alpha = make_attestation(attestation_id="att-alpha")
        beta = make_attestation(
            attestation_id="att-beta",
            seat="reviewer-2",
            principal="agent-beta",
            vendor="vendor-b",
            model_family="model-b",
            framework="framework-b",
            context="ctx-b",
        )
        decision = decide(
            make_request(risk="C0"),
            available_reviewers=(
                make_reviewer("agent-alpha"),
                make_reviewer("agent-beta"),
            ),
            attestations=(alpha, beta),
            quorum_policy=make_policy(2),
            registry=make_registry(alpha, beta),
            grant_verifier=lambda grant_id: grant_id == GRANT,
        )

        self.assertTrue(decision.ok)
        self.assertFalse(decision.authorizes_merge)
        self.assertTrue(decision.quorum is not None and decision.quorum.ok)


class AdmissionVerificationTests(unittest.TestCase):
    def test_verification_failure_blocks(self) -> None:
        attestation = make_attestation()
        decision = decide(
            make_request(verification=make_verification(passed=False)),
            available_reviewers=(make_reviewer("agent-alpha"),),
            attestations=(attestation,),
            quorum_policy=make_policy(1),
            registry=make_registry(attestation),
        )

        self.assertFalse(decision.ok)
        self.assertFalse(decision.verification_passed)
        self.assertTrue(any("verification" in reason for reason in decision.reasons))

    def test_verification_requires_head_tree_and_artifact(self) -> None:
        for field in ("base_sha", "head_sha", "tree_sha", "artifact_digest"):
            with self.subTest(field=field):
                attestation = make_attestation()
                report = make_verification()
                del report[field]
                decision = decide(
                    make_request(
                        verification=report,
                        artifact_digest=None if field == "artifact_digest" else ARTIFACT,
                    ),
                    available_reviewers=(make_reviewer("agent-alpha"),),
                    attestations=(attestation,),
                    quorum_policy=make_policy(1),
                    registry=make_registry(attestation),
                )
                self.assertFalse(decision.ok)
                self.assertTrue(any(field in reason or "artifact" in reason for reason in decision.reasons))

    def test_verification_binds_head_and_tree(self) -> None:
        for field, value in (
            ("head_sha", "e" * 40),
            ("tree_sha", "f" * 40),
        ):
            with self.subTest(field=field):
                attestation = make_attestation()
                decision = decide(
                    make_request(verification=make_verification(**{field: value})),
                    available_reviewers=(make_reviewer("agent-alpha"),),
                    attestations=(attestation,),
                    quorum_policy=make_policy(1),
                    registry=make_registry(attestation),
                )

                self.assertFalse(decision.ok)
                self.assertTrue(
                    any(field in reason for reason in decision.reasons)
                )

    def test_verification_must_cover_profile_required_phases(self) -> None:
        alpha = make_attestation(attestation_id="att-alpha")
        beta = make_attestation(
            attestation_id="att-beta",
            seat="reviewer-2",
            principal="agent-beta",
            vendor="vendor-b",
            model_family="model-b",
            framework="framework-b",
            context="ctx-b",
        )
        decision = decide(
            make_request(
                risk="R2",
                verification=make_verification(required=["static"]),
            ),
            available_reviewers=(
                make_reviewer("agent-alpha"),
                make_reviewer("agent-beta"),
            ),
            attestations=(alpha, beta),
            quorum_policy=make_policy(2),
            registry=make_registry(alpha, beta),
        )

        self.assertFalse(decision.ok)
        self.assertTrue(
            any("required phases" in reason for reason in decision.reasons)
        )

    def test_quorum_principal_must_be_routed(self) -> None:
        attestation = make_attestation()
        decision = decide(
            make_request(),
            available_reviewers=(make_reviewer("agent-other"),),
            attestations=(attestation,),
            quorum_policy=make_policy(1),
            registry=make_registry(attestation),
        )

        self.assertFalse(decision.ok)
        self.assertTrue(any("routed" in reason for reason in decision.reasons))

    def test_artifact_digest_mismatch_blocks(self) -> None:
        attestation = make_attestation()
        decision = decide(
            make_request(artifact_digest=DIFFERENT_ARTIFACT),
            available_reviewers=(make_reviewer("agent-alpha"),),
            attestations=(attestation,),
            quorum_policy=make_policy(1),
            registry=make_registry(attestation),
        )

        self.assertFalse(decision.ok)
        self.assertTrue(any("artifact" in reason for reason in decision.reasons))

    def test_artifact_digest_is_required_when_verification_has_one(self) -> None:
        attestation = make_attestation()
        decision = decide(
            make_request(artifact_digest=None),
            available_reviewers=(make_reviewer("agent-alpha"),),
            attestations=(attestation,),
            quorum_policy=make_policy(1),
            registry=make_registry(attestation),
        )

        self.assertFalse(decision.ok)
        self.assertTrue(
            any("artifact_digest" in reason for reason in decision.reasons)
        )


class AdmissionAttestationTests(unittest.TestCase):
    def test_attestation_bindings_are_enforced(self) -> None:
        cases = (
            ("tree_sha", "d" * 40),
            ("policy_digest", "sha256:" + "5" * 64),
            ("evidence_bundle_digest", "sha256:" + "6" * 64),
            ("grant_id", "grant-2"),
        )
        for field, value in cases:
            with self.subTest(field=field):
                attestation = make_attestation(**{field: value})
                decision = decide(
                    make_request(),
                    available_reviewers=(make_reviewer("agent-alpha"),),
                    attestations=(attestation,),
                    quorum_policy=make_policy(1),
                    registry=make_registry(attestation),
                )

                self.assertFalse(decision.ok)
                self.assertIsNotNone(decision.quorum)
                self.assertIn(
                    "BINDING_MISMATCH",
                    [rejection.code for rejection in decision.quorum.rejections],
                )

    def test_author_and_fixer_are_excluded_from_quorum(self) -> None:
        author = make_attestation(
            attestation_id="att-author",
            seat="reviewer-author",
            principal="author",
            vendor="vendor-author",
            model_family="model-author",
            framework="framework-author",
            context="ctx-author",
        )
        fixer = make_attestation(
            attestation_id="att-fixer",
            seat="reviewer-fixer",
            principal="fixer",
            vendor="vendor-fixer",
            model_family="model-fixer",
            framework="framework-fixer",
            context="ctx-fixer",
        )
        alpha = make_attestation(attestation_id="att-alpha")
        decision = decide(
            make_request(risk="R2"),
            available_reviewers=(
                make_reviewer("agent-alpha"),
                make_reviewer("agent-beta"),
            ),
            attestations=(author, fixer, alpha),
            quorum_policy=make_policy(2),
            registry=make_registry(author, fixer, alpha),
        )

        self.assertFalse(decision.ok)
        self.assertIsNotNone(decision.quorum)
        self.assertEqual(decision.quorum.accepted_principals, ("agent-alpha",))
        codes = [rejection.code for rejection in decision.quorum.rejections]
        self.assertIn(REASON_AUTHOR_SELF_ATTESTATION, codes)
        self.assertIn(REASON_FIXER_SELF_ATTESTATION, codes)


class AdmissionContractTests(unittest.TestCase):
    def test_request_is_frozen(self) -> None:
        request = make_request()
        with self.assertRaises(FrozenInstanceError):
            request.risk = "R2"  # type: ignore[misc]

    def test_request_rejects_unknown_risk(self) -> None:
        with self.assertRaises(ValueError):
            make_request(risk="R9")

    def test_decision_never_authorizes_merge(self) -> None:
        attestation = make_attestation()
        decision = decide(
            make_request(),
            available_reviewers=(make_reviewer("agent-alpha"),),
            attestations=(attestation,),
            quorum_policy=make_policy(1),
            registry=make_registry(attestation),
        )
        self.assertTrue(decision.ok)
        with self.assertRaises(ValueError):
            replace(decision, authorizes_merge=True)



POLICY_DICT: dict[str, object] = {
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


def make_admission_policy(**overrides: object) -> dict[str, object]:
    values = dict(POLICY_DICT)
    values.update(overrides)
    return values


def advise(
    request: AdmissionRequest,
    *,
    paths: tuple[str, ...],
    policy: dict[str, object],
    profile: VerificationProfile | None = None,
    available_reviewers: tuple[Reviewer, ...] = (),
    attestations: tuple[object, ...] = (),
    quorum_policy: QuorumPolicy | None = None,
    registry: SeatRegistry | None = None,
    grant_verifier=None,
    now: datetime = NOW,
) -> AdmissionDecision:
    return admit_with_policy(
        request,
        paths=paths,
        policy=policy,
        profile=profile if profile is not None else make_profile(),
        available_reviewers=available_reviewers,
        attestations=attestations,
        quorum_policy=quorum_policy,
        registry=registry,
        signature_verifier=valid_signature,
        grant_verifier=grant_verifier,
        now=now,
    )


class AdmissionPolicyTests(unittest.TestCase):
    def test_r0_document_path_is_admitted(self) -> None:
        policy = make_admission_policy()
        request = make_request(
            risk="R0",
            grant_id=None,
            verification=None,
            artifact_digest=None,
            policy_digest=digest(policy),
        )
        decision = advise(
            request,
            paths=("docs/readme.md",),
            policy=policy,
        )

        self.assertTrue(decision.ok)
        self.assertFalse(decision.authorizes_merge)
        self.assertEqual(decision.reasons, ())
        self.assertEqual(decision.role_plan.risk, "R0")

    def test_c0_path_with_caller_r0_is_rejected(self) -> None:
        policy = make_admission_policy()
        request = make_request(risk="R0", policy_digest=digest(policy))
        decision = advise(
            request,
            paths=(".github/workflows/ci.yml",),
            policy=policy,
        )

        self.assertFalse(decision.ok)
        self.assertFalse(decision.authorizes_merge)
        self.assertTrue(any("risk" in reason for reason in decision.reasons))

    def test_r1_path_with_caller_r1_is_admitted(self) -> None:
        policy = make_admission_policy()
        attestation = make_attestation(policy_digest=digest(policy))
        decision = advise(
            make_request(policy_digest=digest(policy)),
            paths=("tests/test_foo.py",),
            policy=policy,
            available_reviewers=(make_reviewer("agent-alpha"),),
            attestations=(attestation,),
            quorum_policy=make_policy(1),
            registry=make_registry(attestation),
        )

        self.assertTrue(decision.ok)
        self.assertTrue(decision.quorum is not None and decision.quorum.ok)
        self.assertFalse(decision.authorizes_merge)
        self.assertEqual(decision.role_plan.risk, "R1")

    def test_policy_digest_mismatch_is_rejected(self) -> None:
        policy = make_admission_policy()
        request = make_request(
            risk="R0",
            policy_digest="sha256:" + "9" * 64,
        )
        decision = advise(
            request,
            paths=("docs/readme.md",),
            policy=policy,
        )

        self.assertFalse(decision.ok)
        self.assertFalse(decision.authorizes_merge)
        self.assertTrue(
            any("policy digest" in reason for reason in decision.reasons)
        )

    def test_empty_paths_are_rejected(self) -> None:
        policy = make_admission_policy()
        request = make_request(risk="R0", policy_digest=digest(policy))
        decision = advise(request, paths=(), policy=policy)

        self.assertFalse(decision.ok)
        self.assertFalse(decision.authorizes_merge)
        self.assertTrue(any("paths" in reason for reason in decision.reasons))

    def test_unknown_derived_risk_is_rejected(self) -> None:
        policy = make_admission_policy(default_risk="R9")
        request = make_request(risk="R0", policy_digest=digest(policy))
        decision = advise(
            request,
            paths=("misc/notes.xyz",),
            policy=policy,
        )

        self.assertFalse(decision.ok)
        self.assertFalse(decision.authorizes_merge)
        self.assertTrue(any("unknown risk" in reason for reason in decision.reasons))


if __name__ == "__main__":
    unittest.main()
