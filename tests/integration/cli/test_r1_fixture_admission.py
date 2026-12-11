from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO = repo_root()
SRC = REPO / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from change_harness.custody import registry as seat_registry  # noqa: E402
from change_harness.policy.roles import Reviewer  # noqa: E402
from change_harness.review.reviewer_config import (  # noqa: E402
    QUORUM_SPEC_SCHEMA,
    SeatIdentity,
    parse_quorum_spec,
)
from change_harness.review.reviewers import (  # noqa: E402
    FixtureReviewerConnector,
    ReviewRequest,
    collect_connector_attestations,
    signed_attestation_bytes,
)
from change_harness.review.r3_seats import FixtureRootSigner  # noqa: E402
from change_harness.verification import (  # noqa: E402
    Phase,
    VerificationProfile,
)
from change_harness.verification.admission import (  # noqa: E402
    AdmissionRequest,
    admit,
)

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
POLICY = "sha256:" + "1" * 64
EVIDENCE = "sha256:" + "2" * 64
ARTIFACT = "sha256:" + "3" * 64
GRANT = "grant-1"
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
ROOT_SECRET = b"fixture-root-key"
REVIEWER_SECRET = b"fixture-reviewer-key"
ROOT_PUBLIC = b"-----BEGIN PUBLIC KEY-----\nUk9PVA==\n-----END PUBLIC KEY-----\n"
REVIEWER_PUBLIC = b"-----BEGIN PUBLIC KEY-----\nUkVWSUVXRVI=\n-----END PUBLIC KEY-----\n"
IDENTITY = SeatIdentity(
    principal="agent:alpha",
    vendor="vendor-a",
    model_family="model-a",
    framework="framework-a",
    context="ctx-a",
)
BINDING = {
    "seat": "primary_reviewer",
    "principal": "agent:alpha",
    "vendor": "vendor-a",
    "model_family": "model-a",
    "framework": "framework-a",
    "context": "ctx-a",
    "key_id": "key-alpha",
}
SECOND_IDENTITY = SeatIdentity(
    principal="agent:beta",
    vendor="vendor-b",
    model_family="model-b",
    framework="framework-b",
    context="ctx-b",
)
SECOND_BINDING = {
    "seat": "secondary_reviewer",
    "principal": "agent:beta",
    "vendor": "vendor-b",
    "model_family": "model-b",
    "framework": "framework-b",
    "context": "ctx-b",
    "key_id": "key-beta",
}
SECOND_SECRET = b"fixture-reviewer-beta-key"
SECOND_PUBLIC = b"-----BEGIN PUBLIC KEY-----\nQkVUQQ==\n-----END PUBLIC KEY-----\n"
SPEC_DOCUMENT = {
    "schema": QUORUM_SPEC_SCHEMA,
    "seats": [
        {
            "name": "primary_reviewer",
            "connector": "fixture-reviewer",
            "identity": {
                "principal": "agent:alpha",
                "vendor": "vendor-a",
                "model_family": "model-a",
                "framework": "framework-a",
                "context": "ctx-a",
            },
        }
    ],
    "rules": {
        "R1": {
            "required_seats": 1,
            "required_seat_names": ["primary_reviewer"],
            "independence": {
                "distinct_vendor": True,
                "distinct_model_family": True,
                "distinct_framework": True,
                "distinct_context": True,
            },
        }
    },
}


def load_script(name: str):
    path = REPO / "scripts" / name
    spec = importlib.util.spec_from_file_location(
        f"{name.replace('.py', '')}_under_test", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.modules[module.__name__] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
        sys.modules.pop(module.__name__, None)
    return module


def make_signer(secret: bytes):
    def sign(payload: bytes) -> str:
        return base64.b64encode(
            hashlib.sha256(secret + payload).digest()
        ).decode("ascii")

    return sign


def make_verifier(secret: bytes):
    def verify(payload: bytes, signature: str) -> bool:
        try:
            raw = base64.b64decode(signature, validate=True)
        except ValueError:
            return False
        return raw == hashlib.sha256(secret + payload).digest()

    return verify


def make_request(**overrides: object) -> ReviewRequest:
    values: dict[str, object] = {
        "repo": "owner/repo",
        "change_id": "7",
        "base_sha": BASE,
        "head_sha": HEAD,
        "worktree": Path("."),
        "tree_sha": TREE,
        "policy_digest": POLICY,
        "evidence_bundle_digest": EVIDENCE,
        "grant_id": GRANT,
    }
    values.update(overrides)
    return ReviewRequest(**values)  # type: ignore[arg-type]


def make_connector(**overrides: object) -> FixtureReviewerConnector:
    values: dict[str, object] = {
        "seat": "primary_reviewer",
        "identity": IDENTITY,
        "key_id": "key-alpha",
        "public_key": REVIEWER_PUBLIC,
        "signer": make_signer(REVIEWER_SECRET),
        "clock": lambda: NOW,
    }
    values.update(overrides)
    return FixtureReviewerConnector(**values)  # type: ignore[arg-type]


def make_registry_document(
    principal: str = "agent:alpha", *, second_seat: bool = False
) -> dict:
    binding = dict(BINDING)
    binding["principal"] = principal
    bindings = [binding]
    if second_seat:
        bindings.append(dict(SECOND_BINDING))
    return {
        "schema": "change-harness/seat-registry/v0.1",
        "version": 1,
        "epoch": 1,
        "bindings": bindings,
    }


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


def make_admission_request(**overrides: object) -> AdmissionRequest:
    values: dict[str, object] = {
        "risk": "R1",
        "base_sha": BASE,
        "head_sha": HEAD,
        "tree_sha": TREE,
        "policy_digest": POLICY,
        "evidence_bundle_digest": EVIDENCE,
        "grant_id": GRANT,
        "verification": {
            "passed": True,
            "base_sha": BASE,
            "head_sha": HEAD,
            "tree_sha": TREE,
            "artifact_digest": ARTIFACT,
            "required": ["static", "build", "unit"],
        },
        "artifact_digest": ARTIFACT,
    }
    values.update(overrides)
    return AdmissionRequest(**values)  # type: ignore[arg-type]


class R1FixtureAdmissionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_script("check_admission_inputs.py")
        self.agent_attest = load_script("agent_attest.py")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.registry_path = self.root / "seat-registry.json"
        self.attestations_path = self.root / "attestations.json"
        self.root_signer = FixtureRootSigner(
            key_id="root-fixture",
            public_key=ROOT_PUBLIC,
            signer=make_signer(ROOT_SECRET),
        )
        self.root_verifier = make_verifier(ROOT_SECRET)
        self.reviewer_verifier = make_verifier(REVIEWER_SECRET)
        self.spec = parse_quorum_spec(SPEC_DOCUMENT)
        self.connector = make_connector()
        self.request = make_request()

    def write_registry(
        self, principal: str = "agent:alpha", *, second_seat: bool = False
    ) -> dict:
        signed = seat_registry.sign_registry(
            make_registry_document(principal, second_seat=second_seat),
            key_id=self.root_signer.key_id(),
            signer=self.root_signer,
        )
        self.registry_path.write_text(json.dumps(signed), encoding="utf-8")
        return signed

    def write_attestations(self, *attestations: object) -> None:
        payload = [
            attestation.__dict__
            for attestation in attestations
            if hasattr(attestation, "__dict__")
        ]
        self.attestations_path.write_text(json.dumps(payload), encoding="utf-8")

    def evaluate(self, risk: str = "R1", **kwargs: object) -> dict:
        values: dict[str, object] = {
            "registry_path": self.registry_path,
            "attestations_path": self.attestations_path,
            "repo": "owner/repo",
            "change_id": "7",
            "base_sha": BASE,
            "head_sha": HEAD,
            "required_seats": self.spec.to_quorum_policy(risk).required_seats,
            "registry_verifier": self.root_verifier,
            "attestation_signature_verifier": self.module.attestation_verifier(
                lambda payload, signature: (
                    self.reviewer_verifier(payload, signature)
                    or make_verifier(SECOND_SECRET)(payload, signature)
                )
            ),
            "now": NOW,
            "tree_sha": TREE,
            "policy_digest": POLICY,
            "evidence_bundle_digest": EVIDENCE,
            "grant_id": GRANT,
        }
        values.update(kwargs)
        return self.module.evaluate(**values)

    def test_one_registered_seat_and_signed_attestation_pass(self) -> None:
        self.write_registry()
        self.write_attestations(self.connector.review(self.request))
        result = self.evaluate()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["required_seats"], 1)
        self.assertEqual(result["accepted_principals"], ["agent:alpha"])
        self.assertEqual(result["missing_seats"], 0)
        self.assertTrue(result["registry"]["signature_verified"])
        self.assertEqual(result["registry"]["signature_key_id"], "root-fixture")
        self.assertTrue(result["authority_set_hash"].startswith("sha256:"))
        self.assertTrue(result["attestation_set_digest"].startswith("sha256:"))

    def test_attestation_payload_matches_the_existing_producers(self) -> None:
        attestation = self.connector.review(self.request)
        self.assertEqual(
            self.module.canonical_attestation_bytes(attestation),
            self.agent_attest.canonical_payload(attestation),
        )
        self.assertEqual(
            self.module.signed_attestation_bytes(attestation),
            signed_attestation_bytes(attestation),
        )

    def test_missing_attestation_fails_closed(self) -> None:
        self.write_registry()
        self.attestations_path.write_text("[]", encoding="utf-8")
        with self.assertRaises(self.module.InputError):
            self.evaluate()

    def test_wrong_signature_fails_closed(self) -> None:
        self.write_registry()
        self.write_attestations(self.connector.review(self.request))
        result = self.evaluate(
            attestation_signature_verifier=lambda _attestation: False
        )
        self.assertFalse(result["ok"], result)
        self.assertIn(
            "INVALID_SIGNATURE",
            [item["code"] for item in result["rejections"]],
        )

    def test_expired_attestation_fails_closed(self) -> None:
        self.write_registry()
        self.write_attestations(self.connector.review(self.request))
        result = self.evaluate(now=NOW + timedelta(hours=2))
        self.assertFalse(result["ok"], result)
        self.assertIn(
            "EXPIRED",
            [item["code"] for item in result["rejections"]],
        )

    def test_wrong_tree_policy_evidence_and_grant_fail_closed(self) -> None:
        self.write_registry()
        self.write_attestations(self.connector.review(self.request))
        wrong = {
            "tree_sha": "d" * 40,
            "policy_digest": "sha256:" + "4" * 64,
            "evidence_bundle_digest": "sha256:" + "5" * 64,
            "grant_id": "grant-2",
        }
        for name, value in wrong.items():
            with self.subTest(binding=name):
                result = self.evaluate(**{name: value})
                self.assertFalse(result["ok"], result)
                self.assertIn(
                    "BINDING_MISMATCH",
                    [item["code"] for item in result["rejections"]],
                )

    def test_unregistered_seat_fails_closed(self) -> None:
        self.write_registry(principal="agent:someone-else")
        self.write_attestations(self.connector.review(self.request))
        result = self.evaluate()
        self.assertFalse(result["ok"], result)
        self.assertIn(
            "UNTRUSTED_SEAT",
            [item["code"] for item in result["rejections"]],
        )

    def test_advisory_connector_cannot_supply_quorum(self) -> None:
        advisor = make_connector(can_sign=False)
        batch = collect_connector_attestations([advisor], self.request)
        self.assertEqual(batch.attestations, ())
        self.assertEqual(batch.advisory, ("agent:alpha",))
        self.write_registry()
        self.attestations_path.write_text("[]", encoding="utf-8")
        with self.assertRaises(self.module.InputError):
            self.evaluate()

    def test_token_as_signature_never_reaches_admission(self) -> None:
        token_connector = make_connector(
            signer=lambda _payload: "ghp_" + "a" * 36
        )
        batch = collect_connector_attestations([token_connector], self.request)
        self.assertEqual(batch.attestations, ())
        self.assertEqual(len(batch.errors), 1)
        self.assertIn("secret material", batch.errors[0])
        self.write_registry()
        self.attestations_path.write_text("[]", encoding="utf-8")
        with self.assertRaises(self.module.InputError):
            self.evaluate()

    def test_r2_two_independent_fixture_seats_reach_quorum(self) -> None:
        second = make_connector(
            seat="secondary_reviewer",
            identity=SECOND_IDENTITY,
            key_id="key-beta",
            public_key=SECOND_PUBLIC,
            signer=make_signer(SECOND_SECRET),
        )
        self.write_registry(second_seat=True)
        self.write_attestations(
            self.connector.review(self.request),
            second.review(self.request),
        )
        result = self.evaluate(risk="R2")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["required_seats"], 2)
        self.assertEqual(result["accepted_principals"], ["agent:alpha", "agent:beta"])
        self.assertEqual(result["missing_seats"], 0)

        signed = seat_registry.verify_registry(self.write_registry(second_seat=True), self.root_verifier)
        reviewers = (
            Reviewer(
                principal=IDENTITY.principal,
                vendor=IDENTITY.vendor,
                model_family=IDENTITY.model_family,
                framework=IDENTITY.framework,
                context=IDENTITY.context,
            ),
            Reviewer(
                principal=SECOND_IDENTITY.principal,
                vendor=SECOND_IDENTITY.vendor,
                model_family=SECOND_IDENTITY.model_family,
                framework=SECOND_IDENTITY.framework,
                context=SECOND_IDENTITY.context,
            ),
        )
        decision = admit(
            make_admission_request(risk="R2"),
            profile=make_profile(),
            available_reviewers=reviewers,
            attestations=(self.connector.review(self.request), second.review(self.request)),
            quorum_policy=self.spec.to_quorum_policy("R2"),
            registry=signed,
            signature_verifier=lambda item: (
                self.reviewer_verifier(signed_attestation_bytes(item), item.signature)
                or make_verifier(SECOND_SECRET)(
                    signed_attestation_bytes(item), item.signature
                )
            ),
            grant_verifier=None,
            now=NOW,
        )
        self.assertTrue(decision.ok, decision.reasons)
        self.assertIsNotNone(decision.quorum)
        assert decision.quorum is not None
        self.assertTrue(decision.quorum.ok)
        self.assertEqual(decision.role_plan.required_reviewers, 2)
        self.assertFalse(decision.authorizes_merge)

    def test_r2_missing_second_seat_fails_closed(self) -> None:
        self.write_registry(second_seat=True)
        self.write_attestations(self.connector.review(self.request))
        result = self.evaluate(risk="R2")
        self.assertFalse(result["ok"], result)
        self.assertGreaterEqual(result["missing_seats"], 1)

    def test_existing_admit_path_accepts_the_fixture_quorum(self) -> None:
        signed = self.write_registry()
        attestation = self.connector.review(self.request)
        registry = seat_registry.verify_registry(signed, self.root_verifier)
        reviewer = Reviewer(
            principal=IDENTITY.principal,
            vendor=IDENTITY.vendor,
            model_family=IDENTITY.model_family,
            framework=IDENTITY.framework,
            context=IDENTITY.context,
        )
        decision = admit(
            make_admission_request(),
            profile=make_profile(),
            available_reviewers=(reviewer,),
            attestations=(attestation,),
            quorum_policy=self.spec.to_quorum_policy("R1"),
            registry=registry,
            signature_verifier=lambda item: self.reviewer_verifier(
                signed_attestation_bytes(item), item.signature
            ),
            grant_verifier=None,
            now=NOW,
        )
        self.assertTrue(decision.ok, decision.reasons)
        self.assertIsNotNone(decision.quorum)
        assert decision.quorum is not None
        self.assertTrue(decision.quorum.ok)
        self.assertEqual(decision.quorum.accepted_principals, ("agent:alpha",))
        self.assertEqual(decision.role_plan.required_reviewers, 1)
        self.assertFalse(decision.authorizes_merge)

    def test_existing_admit_path_rejects_an_advisory_only_set(self) -> None:
        signed = self.write_registry()
        reviewer = Reviewer(
            principal=IDENTITY.principal,
            vendor=IDENTITY.vendor,
            model_family=IDENTITY.model_family,
            framework=IDENTITY.framework,
            context=IDENTITY.context,
        )
        decision = admit(
            make_admission_request(),
            profile=make_profile(),
            available_reviewers=(reviewer,),
            attestations=(),
            quorum_policy=self.spec.to_quorum_policy("R1"),
            registry=seat_registry.verify_registry(signed, self.root_verifier),
            signature_verifier=lambda _item: True,
            grant_verifier=None,
            now=NOW,
        )
        self.assertFalse(decision.ok)
        self.assertIn("R1 requires reviewer attestations", decision.reasons)


if __name__ == "__main__":
    unittest.main()
