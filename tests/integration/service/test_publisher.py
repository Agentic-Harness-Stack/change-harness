from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import hashlib
import json
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from change_harness.evidence import dsse
from change_harness import root_custody
from change_harness.verification.permit import build_permit
from change_harness.publisher import (
    PublisherResult,
    TrustAnchorError,
    gate_signing_payload,
    select_trust_anchor,
    verify_publisher_input,
)
from change_harness.trust_policy import (
    TrustPolicySource,
    canonical_trust_policy_bytes,
)
from change_harness.verification.verify import digest

# `python -m unittest tests.test_<name>` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded bootstrap
# lets the shared `helpers` module resolve in BOTH discovery and
# package-style runs. See #317 for the layering change that would remove it.
sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_bundle  # noqa: E402

BUILT_AT = datetime(2026, 11, 22, 0, 3, tzinfo=UTC)
VALID_AT = BUILT_AT + timedelta(minutes=1)


def signer(_pae: bytes) -> tuple[str, bytes]:
    return "gate-key", b"test-signature-bytes"


def make_evidence(bundle: dict) -> dict:
    return dsse.create_envelope(bundle, signer)


def make_detached(bundle: dict, **extra: object) -> dict:
    evidence: dict[str, object] = {
        "signature": "c2ln",
        "key_id": "gate-key",
        "evidence_bundle_digest": digest(bundle),
    }
    evidence.update(extra)
    return evidence


def gate_payload(bundle: dict, permit: dict) -> bytes:
    return gate_signing_payload(digest(permit), digest(bundle))


ANCHOR_PUBLIC_KEY = "anchor-public-key"
ANCHOR_KEY_ID = "gate-key"
ANCHOR_VALID_UNTIL = "2030-01-01T00:00:00Z"
ROOT_PUBLIC_KEY = "root-public-key"
ROOT_KEY_ID = "root-key"
ROOT_SIGNATURE = "root-signature"


def root_verifier(payload: bytes, signature: str, public_key: str) -> bool:
    return signature == ROOT_SIGNATURE and public_key == ROOT_PUBLIC_KEY


def anchor_key(**overrides: object) -> dict:
    key: dict[str, object] = {
        "key_id": ANCHOR_KEY_ID,
        "public_key": ANCHOR_PUBLIC_KEY,
        "epoch": 1,
        "valid_until": ANCHOR_VALID_UNTIL,
    }
    key.update(overrides)
    return key


def trust_policy(
    *, keys: object = None, **overrides: object
) -> dict[str, object]:
    policy: dict[str, object] = {
        "schema": "change-harness/publisher-trust-policy/v0.1",
        "epoch": 1,
        "epoch_floor": 1,
        "valid_until": ANCHOR_VALID_UNTIL,
        "keys": [anchor_key()] if keys is None else keys,
        "root_signature": {
            "schema": "change-harness/root-signature/v0.1",
            "key_id": ROOT_KEY_ID,
            "public_key": ROOT_PUBLIC_KEY,
            "signature": ROOT_SIGNATURE,
        },
    }
    policy.update(overrides)
    return policy


class RecordingVerifier:
    """An injected verifier that only accepts one exact payload/key/signature."""

    def __init__(self, *, payload: bytes, signature: str, public_key: str) -> None:
        self.payload = payload
        self.signature = signature
        self.public_key = public_key
        self.calls: list[tuple[bytes, str, str]] = []

    def verify_signature(
        self, payload: bytes, signature: str, public_key: str
    ) -> bool:
        self.calls.append((payload, signature, public_key))
        return (
            payload == self.payload
            and signature == self.signature
            and public_key == self.public_key
        )


def custody_verifier(payload: bytes, signature: str, public_key: str) -> bool:
    return root_custody.verify_payload(public_key, payload, signature)


def signed_detached(bundle: dict, payload: bytes, key: object) -> dict:
    signature = root_custody.sign_payload(key, payload)
    key_id = getattr(key, "key_id")
    return make_detached(
        bundle, signature=signature, key_id=key_id, evidence_bundle_digest=digest(bundle)
    )


def scope(bundle: dict) -> dict:
    return {
        "repo": bundle["repo"],
        "base_sha": bundle["subject"]["base_sha"],
        "head_sha": bundle["subject"]["head_sha"],
        "tree_sha": bundle["subject"]["tree_sha"],
        "policy_digest": bundle["policy"]["bundle_digest"],
        "check_name": "change-harness/verdict",
    }


class PublisherVerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle = make_bundle()
        self.permit = build_permit(self.bundle, now=BUILT_AT)
        self.evidence = make_evidence(self.bundle)

    def verify(
        self,
        *,
        bundle: object | None = None,
        permit: object | None = None,
        evidence: object | None = None,
        now: datetime | str | None = None,
        extra: dict | None = None,
        verifier: object | None = None,
        public_key: object = None,
        trust_policy_doc: object = None,
        trust_policy_loader: object = None,
        tenant: object = None,
        expected_app_id: int | None = None,
        expected_installation_id: int | None = None,
    ) -> PublisherResult:
        arguments = scope(self.bundle)
        if extra:
            arguments.update(extra)
        return verify_publisher_input(
            self.bundle if bundle is None else bundle,
            self.permit if permit is None else permit,
            self.evidence if evidence is None else evidence,
            now=VALID_AT if now is None else now,
            verifier=verifier,
            public_key=public_key,
            trust_policy=trust_policy_doc,
            trust_policy_loader=trust_policy_loader,
            tenant=tenant,
            expected_app_id=expected_app_id,
            expected_installation_id=expected_installation_id,
            **arguments,
        )

    def test_valid_match_succeeds_with_signature_verification_unavailable(self) -> None:
        result = self.verify()

        self.assertTrue(result.ok)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.signature_verification, "unavailable")
        self.assertEqual(result.signature_format, "dsse")
        self.assertEqual(result.evidence_bundle_digest, digest(self.bundle))
        self.assertEqual(result.repo, self.bundle["repo"])
        self.assertEqual(result.tree_sha, self.bundle["subject"]["tree_sha"])
        self.assertEqual(result.permit_digest, digest(self.permit))
        self.assertTrue(result.idempotency_key.startswith("sha256:"))
        document = result.to_dict()
        self.assertFalse(document["cryptographic_trust"])
        self.assertFalse(document["authorizes_merge"])
        self.assertEqual(document["policy_decision"], "not_evaluated")
        self.assertEqual(document["merge"], "not_performed")

    def test_adjudicator_identity_binding(self) -> None:
        permit = dict(self.permit)
        permit["app_id"] = 7
        permit["installation_id"] = 8
        result = self.verify(
            permit=permit,
            expected_app_id=7,
            expected_installation_id=8,
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.status, "success")

        missing = dict(permit)
        missing.pop("app_id")
        result = self.verify(
            permit=missing,
            expected_app_id=7,
            expected_installation_id=8,
        )
        self.assertFalse(result.ok)
        self.assertTrue(
            any("adjudicator app_id" in reason for reason in result.reasons),
            result.reasons,
        )

        wrong = dict(permit)
        wrong["app_id"] = 9
        result = self.verify(
            permit=wrong,
            expected_app_id=7,
            expected_installation_id=8,
        )
        self.assertFalse(result.ok)
        self.assertTrue(
            any("configured adjudicator App" in reason for reason in result.reasons),
            result.reasons,
        )

        wrong_installation = dict(permit)
        wrong_installation["installation_id"] = 9
        result = self.verify(
            permit=wrong_installation,
            expected_app_id=7,
            expected_installation_id=8,
        )
        self.assertFalse(result.ok)
        self.assertTrue(
            any(
                "configured adjudicator installation" in reason
                for reason in result.reasons
            ),
            result.reasons,
        )

    def test_repo_mismatch_is_action_required(self) -> None:
        result = self.verify(extra={"repo": "other/repo"})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("repo" in reason for reason in result.reasons))

    def test_base_mismatch_is_action_required(self) -> None:
        result = self.verify(extra={"base_sha": "d" * 40})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("base_sha" in reason for reason in result.reasons))

    def test_head_mismatch_is_action_required(self) -> None:
        result = self.verify(extra={"head_sha": "d" * 40})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("head_sha" in reason for reason in result.reasons))

    def test_tree_mismatch_is_action_required(self) -> None:
        result = self.verify(extra={"tree_sha": "d" * 40})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("tree" in reason for reason in result.reasons))

    def test_policy_mismatch_is_action_required(self) -> None:
        result = self.verify(extra={"policy_digest": "sha256:" + "9" * 64})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("policy_digest" in reason for reason in result.reasons))

    def test_permit_tree_mismatch_is_action_required(self) -> None:
        permit = dict(self.permit)
        permit["result_tree_sha"] = "d" * 40
        result = self.verify(permit=permit)
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("tree" in reason for reason in result.reasons))

    def test_missing_permit_is_blocking(self) -> None:
        result = self.verify(permit={})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("permit" in reason for reason in result.reasons))

    def test_missing_evidence_is_blocking(self) -> None:
        result = self.verify(evidence={})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("evidence" in reason for reason in result.reasons))

    def test_missing_gate_signature_is_blocking(self) -> None:
        result = self.verify(evidence=dict(self.bundle))
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(
            any("signature" in reason for reason in result.reasons),
            result.reasons,
        )

    def test_expired_permit_is_action_required(self) -> None:
        result = self.verify(now=BUILT_AT + timedelta(minutes=11))
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("permit is expired", result.reasons)

    def test_not_yet_valid_permit_is_action_required(self) -> None:
        result = self.verify(now=BUILT_AT - timedelta(minutes=1))
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("permit is not yet valid", result.reasons)

    def test_malformed_event_digest_is_blocking(self) -> None:
        result = self.verify(extra={"policy_digest": "not-a-digest"})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("digest" in reason for reason in result.reasons))

    def test_malformed_permit_digest_is_blocking(self) -> None:
        permit = dict(self.permit)
        permit["policy_digest"] = "sha256:ABC"
        result = self.verify(permit=permit)
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("policy_digest" in reason for reason in result.reasons))

    def test_seen_delivery_id_is_action_required(self) -> None:
        result = verify_publisher_input(
            self.bundle,
            self.permit,
            self.evidence,
            now=VALID_AT,
            delivery_id="delivery-1",
            seen_delivery_ids=("delivery-1",),
            **scope(self.bundle),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("replay or duplicate signal", result.reasons)

    def test_evidence_duplicate_signal_is_action_required(self) -> None:
        result = self.verify(
            evidence=make_detached(self.bundle, duplicate=True),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("replay or duplicate signal", result.reasons)

    def test_seen_nonce_is_action_required(self) -> None:
        result = verify_publisher_input(
            self.bundle,
            self.permit,
            self.evidence,
            now=VALID_AT,
            seen_nonces=(self.bundle["nonce"],),
            **scope(self.bundle),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("replay or duplicate signal", result.reasons)

    def test_secret_bearing_evidence_is_blocking_and_not_echoed(self) -> None:
        token = "ghp_" + "a" * 30
        result = self.verify(
            evidence=make_detached(self.bundle, token=token),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("secret" in reason for reason in result.reasons))
        self.assertNotIn(token, result.to_json())

    def test_absolute_path_evidence_is_blocking_and_not_echoed(self) -> None:
        path = "/home/owner/private/report.json"
        result = self.verify(
            evidence=make_detached(self.bundle, path=path),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("absolute path" in reason for reason in result.reasons))
        self.assertNotIn(path, result.to_json())

    def test_evidence_binding_mismatch_is_action_required(self) -> None:
        result = self.verify(
            evidence=make_detached(
                self.bundle, evidence_bundle_digest="sha256:" + "f" * 64
            ),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(
            any("does not match" in reason for reason in result.reasons)
        )

    def test_detached_signature_is_structurally_accepted_but_unavailable(self) -> None:
        result = self.verify(evidence=make_detached(self.bundle))
        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "unavailable")
        self.assertEqual(result.signature_format, "detached")
        self.assertFalse(result.cryptographic_trust)
        self.assertFalse(result.to_dict()["cryptographic_trust"])

    def test_valid_injected_signature_reports_verified(self) -> None:
        payload = gate_payload(self.bundle, self.permit)
        verifier = RecordingVerifier(
            payload=payload,
            signature="gate-signature",
            public_key="gate-public-key",
        )
        evidence = make_detached(self.bundle, signature="gate-signature")

        result = self.verify(
            evidence=evidence,
            verifier=verifier,
            public_key="gate-public-key",
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.signature_verification, "verified")
        self.assertEqual(result.signature_format, "detached")
        self.assertTrue(result.cryptographic_trust)
        self.assertTrue(result.to_dict()["cryptographic_trust"])
        self.assertEqual(
            verifier.calls,
            [(payload, "gate-signature", "gate-public-key")],
        )

    def test_callable_verifier_is_supported(self) -> None:
        payload = gate_payload(self.bundle, self.permit)
        evidence = make_detached(self.bundle, signature="gate-signature")

        def verifier(
            candidate: bytes, signature: str, public_key: str
        ) -> bool:
            return (
                candidate == payload
                and signature == "gate-signature"
                and public_key == "gate-public-key"
            )

        result = self.verify(
            evidence=evidence, verifier=verifier, public_key="gate-public-key"
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "verified")

    def test_invalid_injected_signature_is_blocking(self) -> None:
        payload = gate_payload(self.bundle, self.permit)
        verifier = RecordingVerifier(
            payload=payload,
            signature="expected-signature",
            public_key="gate-public-key",
        )
        evidence = make_detached(self.bundle, signature="other-signature")

        result = self.verify(
            evidence=evidence,
            verifier=verifier,
            public_key="gate-public-key",
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("gate signature verification failed", result.reasons)
        self.assertEqual(result.signature_verification, "failed")
        self.assertFalse(result.cryptographic_trust)

    def test_missing_signature_with_verifier_is_blocking(self) -> None:
        verifier = RecordingVerifier(
            payload=gate_payload(self.bundle, self.permit),
            signature="gate-signature",
            public_key="gate-public-key",
        )

        result = self.verify(
            evidence=dict(self.bundle),
            verifier=verifier,
            public_key="gate-public-key",
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(
            any("signature" in reason for reason in result.reasons),
            result.reasons,
        )
        self.assertEqual(result.signature_verification, "failed")
        self.assertEqual(verifier.calls, [])

    def test_tampered_bundle_with_valid_signature_is_blocking(self) -> None:
        payload = gate_payload(self.bundle, self.permit)
        verifier = RecordingVerifier(
            payload=payload,
            signature="gate-signature",
            public_key="gate-public-key",
        )
        evidence = make_detached(self.bundle, signature="gate-signature")
        tampered = dict(self.bundle)
        tampered["created_at"] = "2026-11-22T00:02:00Z"

        result = self.verify(
            bundle=tampered,
            evidence=evidence,
            verifier=verifier,
            public_key="gate-public-key",
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("gate signature verification failed", result.reasons)
        self.assertEqual(result.signature_verification, "failed")

    def test_wrong_public_key_is_blocking(self) -> None:
        payload = gate_payload(self.bundle, self.permit)
        verifier = RecordingVerifier(
            payload=payload,
            signature="gate-signature",
            public_key="trusted-public-key",
        )
        evidence = make_detached(self.bundle, signature="gate-signature")

        result = self.verify(
            evidence=evidence,
            verifier=verifier,
            public_key="other-public-key",
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("gate signature verification failed", result.reasons)
        self.assertEqual(result.signature_verification, "failed")

    def test_verifier_without_public_key_is_blocking(self) -> None:
        verifier = RecordingVerifier(
            payload=gate_payload(self.bundle, self.permit),
            signature="gate-signature",
            public_key="gate-public-key",
        )
        evidence = make_detached(self.bundle, signature="gate-signature")

        result = self.verify(evidence=evidence, verifier=verifier)

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(
            any("public key" in reason for reason in result.reasons),
            result.reasons,
        )
        self.assertEqual(result.signature_verification, "failed")

    def test_no_verifier_and_no_public_key_stays_unavailable(self) -> None:
        evidence = make_detached(self.bundle, signature="gate-signature")
        result = self.verify(evidence=evidence)
        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "unavailable")

    def test_private_key_material_is_rejected_and_not_echoed(self) -> None:
        secret = (
            "-----BEGIN PRIVATE KEY-----\n"
            "MIIBVwIBADANBgkqhkiG9w0BAQEFAASCAUEwggE9AgEAAiEA\n"
            "-----END PRIVATE KEY-----"
        )
        verifier = RecordingVerifier(
            payload=gate_payload(self.bundle, self.permit),
            signature="gate-signature",
            public_key=secret,
        )
        evidence = make_detached(self.bundle, signature="gate-signature")

        result = self.verify(
            evidence=evidence, verifier=verifier, public_key=secret
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(
            any("public key" in reason for reason in result.reasons),
            result.reasons,
        )
        self.assertNotIn(secret, result.to_json())
        self.assertNotIn("PRIVATE KEY", result.to_json())
        self.assertEqual(verifier.calls, [])

    def test_expired_permit_with_valid_signature_is_action_required(self) -> None:
        payload = gate_payload(self.bundle, self.permit)
        verifier = RecordingVerifier(
            payload=payload,
            signature="gate-signature",
            public_key="gate-public-key",
        )
        evidence = make_detached(self.bundle, signature="gate-signature")

        result = self.verify(
            evidence=evidence,
            verifier=verifier,
            public_key="gate-public-key",
            now=BUILT_AT + timedelta(minutes=11),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("permit is expired", result.reasons)
        self.assertEqual(result.signature_verification, "verified")
        self.assertFalse(result.cryptographic_trust)

    def test_replayed_permit_with_valid_signature_is_action_required(self) -> None:
        payload = gate_payload(self.bundle, self.permit)
        verifier = RecordingVerifier(
            payload=payload,
            signature="gate-signature",
            public_key="gate-public-key",
        )
        evidence = make_detached(self.bundle, signature="gate-signature")

        result = verify_publisher_input(
            self.bundle,
            self.permit,
            evidence,
            now=VALID_AT,
            seen_nonces=(self.bundle["nonce"],),
            verifier=verifier,
            public_key="gate-public-key",
            **scope(self.bundle),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("replay or duplicate signal", result.reasons)
        self.assertEqual(result.signature_verification, "verified")
        self.assertFalse(result.cryptographic_trust)

    def test_result_is_deterministic(self) -> None:
        first = self.verify()
        second = self.verify()
        self.assertEqual(first.to_json(), second.to_json())
        self.assertEqual(json.loads(first.to_json()), first.to_dict())

        reversed_bundle = dict(reversed(list(self.bundle.items())))
        third = self.verify(bundle=reversed_bundle)
        self.assertEqual(first.to_json(), third.to_json())


@unittest.skipUnless(root_custody.HAVE_NACL, "PyNaCl is an optional signer dependency")
class PublisherCryptographicTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle = make_bundle()
        self.permit = build_permit(self.bundle, now=BUILT_AT)
        self.key = root_custody.generate_root_key()
        self.payload = gate_payload(self.bundle, self.permit)

    def verify(
        self,
        evidence: object,
        *,
        verifier: object | None = custody_verifier,
        public_key: object = None,
        now: datetime | str | None = None,
        permit: object | None = None,
    ) -> PublisherResult:
        return verify_publisher_input(
            self.bundle,
            self.permit if permit is None else permit,
            evidence,
            now=VALID_AT if now is None else now,
            verifier=verifier,
            public_key=self.key.public_key_b64 if public_key is None else public_key,
            **scope(self.bundle),
        )

    def test_detached_ed25519_signature_verifies(self) -> None:
        evidence = signed_detached(self.bundle, self.payload, self.key)

        result = self.verify(evidence)

        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "verified")
        self.assertEqual(result.signature_format, "detached")
        self.assertTrue(result.cryptographic_trust)

    def test_public_key_only_uses_custody_primitive(self) -> None:
        evidence = signed_detached(self.bundle, self.payload, self.key)

        result = self.verify(evidence, verifier=None)

        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "verified")

    def test_dsse_ed25519_envelope_verifies_over_exact_pae(self) -> None:
        evidence = dsse.create_envelope(
            self.bundle,
            lambda pae_bytes: (
                self.key.key_id,
                root_custody.sign_payload(self.key, pae_bytes),
            ),
        )

        result = self.verify(evidence)

        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "verified")
        self.assertEqual(result.signature_format, "dsse")
        self.assertTrue(result.cryptographic_trust)

    def test_wrong_ed25519_key_is_blocking(self) -> None:
        evidence = signed_detached(self.bundle, self.payload, self.key)
        other = root_custody.generate_root_key()

        result = self.verify(evidence, public_key=other.public_key_b64)

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("gate signature verification failed", result.reasons)
        self.assertEqual(result.signature_verification, "failed")

    def test_tampered_ed25519_signature_is_blocking(self) -> None:
        evidence = dict(signed_detached(self.bundle, self.payload, self.key))
        evidence["signature"] = root_custody.sign_payload(self.key, b"other payload")

        result = self.verify(evidence)

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("gate signature verification failed", result.reasons)
        self.assertEqual(result.signature_verification, "failed")

    def test_tampered_permit_payload_is_blocking(self) -> None:
        evidence = signed_detached(self.bundle, self.payload, self.key)
        tampered = dict(self.permit)
        tampered["nonce"] = "q" * 16

        result = self.verify(evidence, permit=tampered)

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("gate signature verification failed", result.reasons)
        self.assertEqual(result.signature_verification, "failed")

    def test_dsse_ed25519_tampered_bundle_is_not_success(self) -> None:
        evidence = dsse.create_envelope(
            self.bundle,
            lambda pae_bytes: (
                self.key.key_id,
                root_custody.sign_payload(self.key, pae_bytes),
            ),
        )
        tampered = dict(self.bundle)
        tampered["created_at"] = "2026-11-22T00:02:00Z"

        result = verify_publisher_input(
            tampered,
            self.permit,
            evidence,
            now=VALID_AT,
            verifier=custody_verifier,
            public_key=self.key.public_key_b64,
            **scope(self.bundle),
        )

        self.assertFalse(result.ok)
        self.assertNotEqual(result.status, "success")
        self.assertIn(
            "publisher evidence does not match the evidence bundle", result.reasons
        )


class PublisherTrustAnchorTests(unittest.TestCase):
    """Anchor selection from a trusted policy, not a caller-chosen key."""

    def setUp(self) -> None:
        self.bundle = make_bundle()
        self.permit = build_permit(self.bundle, now=BUILT_AT)
        self.payload = gate_payload(self.bundle, self.permit)

    def verify(
        self,
        evidence: object,
        *,
        policy: object,
        loader: object = None,
        tenant: object = None,
        verifier: object = None,
        public_key: object = None,
        policy_verifier: object = None,
        now: datetime | str | None = None,
    ) -> PublisherResult:
        if verifier is None:
            verifier = RecordingVerifier(
                payload=self.payload,
                signature="c2ln",
                public_key=ANCHOR_PUBLIC_KEY,
            )
        return verify_publisher_input(
            self.bundle,
            self.permit,
            evidence,
            now=VALID_AT if now is None else now,
            verifier=verifier,
            public_key=public_key,
            trust_policy=policy,
            trust_policy_loader=loader,
            trust_policy_verifier=(
                root_verifier if policy_verifier is None else policy_verifier
            ),
            trust_policy_root_public_key=ROOT_PUBLIC_KEY,
            tenant=tenant,
            **scope(self.bundle),
        )

    def detached(self, **extra: object) -> dict:
        return make_detached(self.bundle, **extra)

    def test_select_trust_anchor_returns_the_policy_key(self) -> None:
        anchor = select_trust_anchor(
            trust_policy(),
            key_id=ANCHOR_KEY_ID,
            now=VALID_AT,
            verifier=root_verifier,
            root_public_key=ROOT_PUBLIC_KEY,
        )

        self.assertEqual(anchor.public_key, ANCHOR_PUBLIC_KEY)
        self.assertEqual(anchor.key_id, ANCHOR_KEY_ID)
        self.assertEqual(anchor.epoch, 1)
        self.assertEqual(anchor.epoch_floor, 1)
        self.assertEqual(anchor.valid_until.year, 2030)

    def test_valid_anchor_reports_verified(self) -> None:
        verifier = RecordingVerifier(
            payload=self.payload,
            signature="c2ln",
            public_key=ANCHOR_PUBLIC_KEY,
        )

        result = self.verify(self.detached(), policy=trust_policy(), verifier=verifier)

        self.assertTrue(result.ok)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.signature_verification, "verified")
        self.assertTrue(result.cryptographic_trust)
        self.assertEqual(
            verifier.calls, [(self.payload, "c2ln", ANCHOR_PUBLIC_KEY)]
        )
        self.assertNotIn(ANCHOR_PUBLIC_KEY, result.to_json())

    def test_injectable_loader_resolves_the_policy(self) -> None:
        seen: list[object] = []

        def loader(reference: object) -> dict:
            seen.append(reference)
            return trust_policy()

        result = self.verify(
            self.detached(),
            policy="root/trust-policy.json",
            loader=loader,
        )

        self.assertEqual(seen, ["root/trust-policy.json"])
        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "verified")

    def test_loader_failure_is_blocking_and_not_echoed(self) -> None:
        reference = "/home/owner/secret/trust-policy.json"

        def loader(_reference: object) -> dict:
            raise RuntimeError(reference)

        result = self.verify(self.detached(), policy=reference, loader=loader)

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("trust policy loader failed", result.reasons)
        self.assertEqual(result.signature_verification, "failed")
        self.assertNotIn(reference, result.to_json())

    def test_missing_trust_policy_keys_is_blocking(self) -> None:
        result = self.verify(
            self.detached(), policy=trust_policy(keys=[])
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("trust policy has no publisher keys", result.reasons)
        self.assertEqual(result.signature_verification, "failed")

    def test_missing_public_key_is_blocking(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(keys=[anchor_key(public_key="")]),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "trust anchor public key is missing or malformed", result.reasons
        )

    def test_revoked_key_id_is_blocking(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(revoked_key_ids=[ANCHOR_KEY_ID]),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("trust anchor key is revoked", result.reasons)
        self.assertEqual(result.signature_verification, "failed")

    def test_revoked_key_flag_is_blocking(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(keys=[anchor_key(revoked=True)]),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("trust anchor key is revoked", result.reasons)

    def test_expired_key_is_blocking(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(
                keys=[anchor_key(valid_until="2020-01-01T00:00:00Z")]
            ),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("trust anchor is expired", result.reasons)
        self.assertEqual(result.signature_verification, "failed")

    def test_expired_policy_is_blocking(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(valid_until="2020-01-01T00:00:00Z"),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("trust policy is expired", result.reasons)

    def test_key_epoch_below_floor_is_blocking(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(epoch_floor=2, epoch=2, keys=[anchor_key(epoch=1)]),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "trust anchor epoch is below the epoch floor", result.reasons
        )
        self.assertEqual(result.signature_verification, "failed")

    def test_policy_epoch_below_floor_is_blocking(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(epoch=1, epoch_floor=2, keys=[anchor_key(epoch=2)]),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "trust policy epoch is below the epoch floor", result.reasons
        )

    def test_duplicate_key_ids_are_ambiguous(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(keys=[anchor_key(), anchor_key()]),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "trust policy has duplicate publisher key ids",
            result.reasons,
        )

    def test_multiple_active_keys_without_key_id_is_ambiguous(self) -> None:
        evidence = self.detached()
        evidence.pop("key_id")

        result = self.verify(
            evidence,
            policy=trust_policy(
                keys=[
                    anchor_key(),
                    anchor_key(
                        key_id="second-key",
                        public_key="second-public-key",
                    ),
                ]
            ),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "trust policy has multiple active keys; selection is ambiguous",
            result.reasons,
        )

    def test_multiple_active_keys_with_key_id_selects_one(self) -> None:
        second = anchor_key(
            key_id="second-key", public_key="second-public-key"
        )
        verifier = RecordingVerifier(
            payload=self.payload,
            signature="c2ln",
            public_key=ANCHOR_PUBLIC_KEY,
        )

        result = self.verify(
            self.detached(),
            policy=trust_policy(keys=[anchor_key(), second]),
            verifier=verifier,
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "verified")
        self.assertEqual(
            verifier.calls, [(self.payload, "c2ln", ANCHOR_PUBLIC_KEY)]
        )

    def test_signing_key_not_in_policy_is_blocking(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(
                keys=[anchor_key(key_id="other-key")]
            ),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "gate signature key is not trusted by the trust policy",
            result.reasons,
        )
        self.assertEqual(result.signature_verification, "failed")

    def test_wrong_repo_scope_is_blocking(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(repo="other/repo"),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "trust policy repo does not match the event", result.reasons
        )

    def test_wrong_tenant_scope_is_blocking(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(tenant="tenant-a"),
            tenant="tenant-b",
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "trust policy tenant does not match the event", result.reasons
        )

    def test_matching_tenant_scope_succeeds(self) -> None:
        result = self.verify(
            self.detached(),
            policy=trust_policy(tenant="tenant-a"),
            tenant="tenant-a",
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "verified")

    def test_invalid_signature_under_a_valid_anchor_is_blocking(self) -> None:
        verifier = RecordingVerifier(
            payload=self.payload,
            signature="expected-signature",
            public_key=ANCHOR_PUBLIC_KEY,
        )

        result = self.verify(
            self.detached(), policy=trust_policy(), verifier=verifier
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("gate signature verification failed", result.reasons)
        self.assertEqual(result.signature_verification, "failed")

    def test_malformed_signature_under_an_anchor_is_blocking(self) -> None:
        evidence = self.detached()
        evidence["signature"] = {}

        result = self.verify(evidence, policy=trust_policy())

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(
            any("signature" in reason for reason in result.reasons),
            result.reasons,
        )
        self.assertEqual(result.signature_verification, "failed")

    def test_binding_mismatch_is_not_reported_as_verified(self) -> None:
        evidence = self.detached(
            evidence_bundle_digest="sha256:" + "f" * 64
        )

        result = self.verify(evidence, policy=trust_policy())

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn(
            "publisher evidence does not match the evidence bundle",
            result.reasons,
        )
        self.assertEqual(result.signature_verification, "failed")
        self.assertFalse(result.cryptographic_trust)

    def test_private_key_in_policy_is_blocking_and_not_echoed(self) -> None:
        secret = (
            "-----BEGIN PRIVATE KEY-----\n"
            "MIIBVwIBADANBgkqhkiG9w0BAQEFAASCAUEwggE9AgEAAiEA\n"
            "-----END PRIVATE KEY-----"
        )

        result = self.verify(
            self.detached(),
            policy=trust_policy(keys=[anchor_key(public_key=secret)]),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(
            any("secret" in reason for reason in result.reasons),
            result.reasons,
        )
        self.assertNotIn("PRIVATE KEY", result.to_json())
        self.assertNotIn(secret, result.to_json())

    def test_absolute_path_in_policy_is_blocking_and_not_echoed(self) -> None:
        path = "/home/owner/private/gate.pub"

        result = self.verify(
            self.detached(),
            policy=trust_policy(keys=[anchor_key(public_key=path)]),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("trust policy contains an absolute path", result.reasons)
        self.assertNotIn(path, result.to_json())

    def test_embedded_root_key_without_a_pin_is_blocking(self) -> None:
        result = verify_publisher_input(
            self.bundle,
            self.permit,
            self.detached(),
            now=VALID_AT,
            verifier=RecordingVerifier(
                payload=self.payload,
                signature="c2ln",
                public_key=ANCHOR_PUBLIC_KEY,
            ),
            trust_policy=trust_policy(),
            trust_policy_verifier=root_verifier,
            **scope(self.bundle),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(
            any(
                "trust policy root key is not pinned" in reason
                for reason in result.reasons
            ),
            result.reasons,
        )
        self.assertEqual(result.signature_verification, "failed")

    def test_select_trust_anchor_requires_a_pinned_root_key(self) -> None:
        with self.assertRaises(TrustAnchorError) as caught:
            select_trust_anchor(
                trust_policy(),
                key_id=ANCHOR_KEY_ID,
                now=VALID_AT,
                verifier=root_verifier,
            )

        self.assertIn("trust policy root key is not pinned", str(caught.exception))

    def test_trust_anchor_failure_reason_is_a_trust_anchor_error(self) -> None:
        with self.assertRaises(TrustAnchorError):
            select_trust_anchor(
                trust_policy(revoked_key_ids=[ANCHOR_KEY_ID]),
                key_id=ANCHOR_KEY_ID,
                now=VALID_AT,
                verifier=root_verifier,
                root_public_key=ROOT_PUBLIC_KEY,
            )


@unittest.skipUnless(root_custody.HAVE_NACL, "PyNaCl is an optional signer dependency")
class PublisherTrustAnchorCryptographicTests(unittest.TestCase):
    def test_selected_policy_key_verifies_with_the_local_primitive(self) -> None:
        bundle = make_bundle()
        permit = build_permit(bundle, now=BUILT_AT)
        key = root_custody.generate_root_key()
        payload = gate_payload(bundle, permit)
        evidence = signed_detached(bundle, payload, key)
        policy = trust_policy(
            keys=[
                anchor_key(
                    key_id=key.key_id,
                    public_key=key.public_key_b64,
                )
            ]
        )

        result = verify_publisher_input(
            bundle,
            permit,
            evidence,
            now=VALID_AT,
            trust_policy=policy,
            trust_policy_verifier=root_verifier,
            trust_policy_root_public_key=ROOT_PUBLIC_KEY,
            **scope(bundle),
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "verified")
        self.assertTrue(result.cryptographic_trust)

    def test_root_policy_and_gate_signature_use_local_primitive_fallback(
        self,
    ) -> None:
        bundle = make_bundle()
        permit = build_permit(bundle, now=BUILT_AT)
        gate_key = root_custody.generate_root_key()
        root_key = root_custody.generate_root_key()
        payload = gate_payload(bundle, permit)
        evidence = signed_detached(bundle, payload, gate_key)
        policy: dict[str, object] = {
            "schema": "change-harness/publisher-trust-policy/v0.1",
            "epoch": 1,
            "epoch_floor": 1,
            "valid_until": ANCHOR_VALID_UNTIL,
            "keys": [
                anchor_key(
                    key_id=gate_key.key_id,
                    public_key=gate_key.public_key_b64,
                )
            ],
        }
        policy["root_signature"] = {
            "key_id": root_key.key_id,
            "public_key": root_key.public_key_b64,
            "signature": root_custody.sign_payload(
                root_key, canonical_trust_policy_bytes(policy)
            ),
        }

        result = verify_publisher_input(
            bundle,
            permit,
            evidence,
            now=VALID_AT,
            trust_policy=policy,
            trust_policy_root_public_key=root_key.public_key_b64,
            **scope(bundle),
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.signature_verification, "verified")
        self.assertTrue(result.cryptographic_trust)


class PublisherPinnedTrustPolicySourceTests(unittest.TestCase):
    """Publisher success from an immutable trust-policy source locator."""

    def setUp(self) -> None:
        self.bundle = make_bundle()
        self.permit = build_permit(self.bundle, now=BUILT_AT)
        self.payload = gate_payload(self.bundle, self.permit)

    def source(self, policy: object, **overrides: object) -> TrustPolicySource:
        fields: dict[str, object] = {
            "reference": "policy-store://publisher",
            "path": "root/trust-policy.json",
            "repo": self.bundle["repo"],
            "digest": "sha256:"
            + hashlib.sha256(canonical_trust_policy_bytes(policy)).hexdigest(),
            "root_public_key": ROOT_PUBLIC_KEY,
            "key_id": ANCHOR_KEY_ID,
            "epoch": 1,
        }
        fields.update(overrides)
        return TrustPolicySource(**fields)

    def loader(self, policy: object, *, path: str = "root/trust-policy.json"):
        def load(_reference: object) -> tuple[object, object, dict[str, object]]:
            return policy, None, {"path": path, "repo": self.bundle["repo"]}

        return load

    def verify(
        self,
        evidence: object,
        *,
        policy: object,
        source: TrustPolicySource,
        loader: object = None,
        verifier: object = None,
        tenant: object = None,
        now: datetime | str | None = None,
    ) -> PublisherResult:
        if verifier is None:
            verifier = RecordingVerifier(
                payload=self.payload,
                signature="c2ln",
                public_key=ANCHOR_PUBLIC_KEY,
            )
        return verify_publisher_input(
            self.bundle,
            self.permit,
            evidence,
            now=VALID_AT if now is None else now,
            verifier=verifier,
            trust_policy=policy,
            trust_policy_source=source,
            trust_policy_loader=self.loader(policy) if loader is None else loader,
            trust_policy_verifier=root_verifier,
            tenant=tenant,
            **scope(self.bundle),
        )

    def test_valid_pinned_source_reports_verified(self) -> None:
        policy = trust_policy()
        evidence = make_detached(self.bundle)

        result = self.verify(evidence, policy=policy, source=self.source(policy))

        self.assertTrue(result.ok)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.signature_verification, "verified")
        self.assertTrue(result.cryptographic_trust)

    def test_mapping_source_as_trust_policy_is_enforced(self) -> None:
        policy = trust_policy()
        source = self.source(policy)
        mapping = {
            "reference": source.reference,
            "path": source.path,
            "repo": source.repo,
            "digest": source.digest,
            "root_public_key": source.root_public_key,
            "key_id": source.key_id,
            "epoch": source.epoch,
        }

        result = verify_publisher_input(
            self.bundle,
            self.permit,
            make_detached(self.bundle),
            now=VALID_AT,
            verifier=RecordingVerifier(
                payload=self.payload,
                signature="c2ln",
                public_key=ANCHOR_PUBLIC_KEY,
            ),
            trust_policy=mapping,
            trust_policy_loader=self.loader(policy),
            trust_policy_verifier=root_verifier,
            **scope(self.bundle),
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "verified")

    def test_source_alone_resolves_through_the_loader(self) -> None:
        policy = trust_policy()
        source = self.source(policy)

        result = verify_publisher_input(
            self.bundle,
            self.permit,
            make_detached(self.bundle),
            now=VALID_AT,
            verifier=RecordingVerifier(
                payload=self.payload,
                signature="c2ln",
                public_key=ANCHOR_PUBLIC_KEY,
            ),
            trust_policy_source=source,
            trust_policy_loader=self.loader(policy),
            trust_policy_verifier=root_verifier,
            **scope(self.bundle),
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "verified")
        self.assertTrue(result.cryptographic_trust)

    def test_unsigned_policy_source_is_blocking(self) -> None:
        policy = trust_policy()
        policy.pop("root_signature")

        result = self.verify(
            make_detached(self.bundle), policy=policy, source=self.source(policy)
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("trust policy root signature is missing", result.reasons)
        self.assertEqual(result.signature_verification, "failed")

    def test_source_digest_mismatch_is_blocking(self) -> None:
        policy = trust_policy()
        source = self.source(policy, digest="sha256:" + "0" * 64)

        result = self.verify(make_detached(self.bundle), policy=policy, source=source)

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "trust policy source digest does not match the policy document",
            result.reasons,
        )

    def test_source_path_mismatch_is_blocking(self) -> None:
        policy = trust_policy()

        result = self.verify(
            make_detached(self.bundle),
            policy=policy,
            source=self.source(policy),
            loader=self.loader(policy, path="root/other-policy.json"),
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "trust policy source path does not match the pinned locator",
            result.reasons,
        )

    def test_source_repo_mismatch_is_blocking(self) -> None:
        policy = trust_policy()
        source = self.source(policy, repo="other/repo")

        def loader(_reference: object) -> tuple[object, object, dict[str, object]]:
            return policy, None, {"path": source.path, "repo": "other/repo"}

        result = self.verify(
            make_detached(self.bundle),
            policy=policy,
            source=source,
            loader=loader,
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "trust policy source repo does not match the event", result.reasons
        )

    def test_source_requires_the_gate_key_id(self) -> None:
        policy = trust_policy()
        evidence = make_detached(self.bundle)
        evidence.pop("key_id")

        result = self.verify(evidence, policy=policy, source=self.source(policy))

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn(
            "gate signature key id is required for a pinned trust policy",
            result.reasons,
        )

    def test_bad_gate_signature_under_source_is_blocking(self) -> None:
        policy = trust_policy()
        verifier = RecordingVerifier(
            payload=self.payload,
            signature="expected-signature",
            public_key=ANCHOR_PUBLIC_KEY,
        )

        result = self.verify(
            make_detached(self.bundle, signature="wrong-signature"),
            policy=policy,
            source=self.source(policy),
            verifier=verifier,
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertIn("gate signature verification failed", result.reasons)
        self.assertEqual(result.signature_verification, "failed")

    def test_binding_mismatch_is_not_reported_as_verified(self) -> None:
        policy = trust_policy()
        evidence = make_detached(
            self.bundle, evidence_bundle_digest="sha256:" + "f" * 64
        )

        result = self.verify(evidence, policy=policy, source=self.source(policy))

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn(
            "publisher evidence does not match the evidence bundle", result.reasons
        )
        self.assertEqual(result.signature_verification, "failed")
        self.assertFalse(result.cryptographic_trust)

    @unittest.skipUnless(
        root_custody.HAVE_NACL, "PyNaCl is an optional signer dependency"
    )
    def test_pinned_source_and_gate_use_local_fallback(self) -> None:
        gate_key = root_custody.generate_root_key()
        root_key = root_custody.generate_root_key()
        policy: dict[str, object] = {
            "schema": "change-harness/publisher-trust-policy/v0.1",
            "epoch": 1,
            "epoch_floor": 1,
            "valid_until": ANCHOR_VALID_UNTIL,
            "keys": [
                anchor_key(
                    key_id=gate_key.key_id,
                    public_key=gate_key.public_key_b64,
                )
            ],
        }
        policy["root_signature"] = {
            "key_id": root_key.key_id,
            "public_key": root_key.public_key_b64,
            "signature": root_custody.sign_payload(
                root_key, canonical_trust_policy_bytes(policy)
            ),
        }
        source = self.source(
            policy,
            root_public_key=root_key.public_key_b64,
            key_id=gate_key.key_id,
        )
        evidence = signed_detached(self.bundle, self.payload, gate_key)

        result = verify_publisher_input(
            self.bundle,
            self.permit,
            evidence,
            now=VALID_AT,
            trust_policy=policy,
            trust_policy_source=source,
            trust_policy_loader=self.loader(policy),
            **scope(self.bundle),
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.signature_verification, "verified")
        self.assertTrue(result.cryptographic_trust)



if __name__ == "__main__":
    unittest.main()
