from __future__ import annotations

import json
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from change_harness import dsse
from change_harness import root_custody
from change_harness.permit import build_permit
from change_harness.publisher import (
    PublisherResult,
    gate_signing_payload,
    verify_publisher_input,
)
from change_harness.verify import digest

# `python -m unittest tests.test_<name>` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded bootstrap
# lets the shared `helpers` module resolve in BOTH discovery and
# package-style runs. See #317 for the layering change that would remove it.
sys.path.insert(0, str(Path(__file__).resolve().parent))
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


if __name__ == "__main__":
    unittest.main()
