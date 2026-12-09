from __future__ import annotations

import hashlib
import unittest
from datetime import UTC, datetime

from change_harness import root_custody
from change_harness.publisher import TrustAnchorError, select_trust_anchor
from change_harness.trust_policy import (
    ROOT_SIGNATURE_SCHEMA,
    TRUST_POLICY_SCHEMA,
    TrustPolicy,
    TrustPolicyError,
    canonical_trust_policy_bytes,
    load_trust_policy,
)

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
VALID_UNTIL = "2030-01-01T00:00:00Z"
ROOT_PUBLIC_KEY = "root-public-key"
ROOT_KEY_ID = "root-key"
ROOT_SIGNATURE = "root-signature"
ANCHOR_PUBLIC_KEY = "anchor-public-key"
ANCHOR_KEY_ID = "gate-key"
REPO = "acme/widgets"
TENANT = "tenant-a"


def root_verifier(payload: bytes, signature: str, public_key: str) -> bool:
    return signature == ROOT_SIGNATURE and public_key == ROOT_PUBLIC_KEY


def root_envelope(**overrides: object) -> dict[str, object]:
    envelope: dict[str, object] = {
        "schema": ROOT_SIGNATURE_SCHEMA,
        "key_id": ROOT_KEY_ID,
        "public_key": ROOT_PUBLIC_KEY,
        "signature": ROOT_SIGNATURE,
    }
    envelope.update(overrides)
    return envelope


def anchor_key(**overrides: object) -> dict[str, object]:
    key: dict[str, object] = {
        "key_id": ANCHOR_KEY_ID,
        "public_key": ANCHOR_PUBLIC_KEY,
        "epoch": 1,
        "valid_until": VALID_UNTIL,
    }
    key.update(overrides)
    return key


def policy_document(*, keys: object = None, **overrides: object) -> dict[str, object]:
    document: dict[str, object] = {
        "schema": TRUST_POLICY_SCHEMA,
        "epoch": 1,
        "epoch_floor": 1,
        "issued_at": "2026-01-01T00:00:00Z",
        "expires_at": VALID_UNTIL,
        "repo": REPO,
        "tenant": TENANT,
        "keys": [anchor_key()] if keys is None else keys,
        "root_signature": root_envelope(),
    }
    document.update(overrides)
    return document


def load(document: object, **overrides: object) -> TrustPolicy:
    return load_trust_policy(
        document,
        verifier=root_verifier,
        now=NOW,
        **overrides,
    )


class TrustPolicyLoadingTests(unittest.TestCase):
    def test_valid_policy_loads_root_verified_keys(self) -> None:
        document = policy_document()

        policy = load(document, repo=REPO, tenant=TENANT)

        self.assertIsInstance(policy, TrustPolicy)
        self.assertTrue(policy.signature_verified)
        self.assertEqual(policy.epoch, 1)
        self.assertEqual(policy.epoch_floor, 1)
        self.assertEqual(policy.repo, REPO)
        self.assertEqual(policy.tenant, TENANT)
        self.assertEqual(policy.root_key_id, ROOT_KEY_ID)
        self.assertEqual(policy.root_public_key, ROOT_PUBLIC_KEY)
        self.assertEqual(len(policy.keys), 1)
        self.assertEqual(policy.keys[0].key_id, ANCHOR_KEY_ID)
        self.assertEqual(policy.keys[0].public_key, ANCHOR_PUBLIC_KEY)
        self.assertEqual(policy.document["schema"], TRUST_POLICY_SCHEMA)

    def test_active_keys_returns_the_current_anchor(self) -> None:
        policy = load(policy_document(), repo=REPO, tenant=TENANT)

        active = policy.active_keys(now=NOW, repo=REPO, tenant=TENANT)

        self.assertEqual(tuple(key.key_id for key in active), (ANCHOR_KEY_ID,))

    def test_select_returns_exactly_one_anchor(self) -> None:
        policy = load(policy_document(), repo=REPO, tenant=TENANT)

        selected = policy.select(
            key_id=ANCHOR_KEY_ID, repo=REPO, tenant=TENANT, now=NOW
        )

        self.assertEqual(selected.key_id, ANCHOR_KEY_ID)
        self.assertEqual(selected.public_key, ANCHOR_PUBLIC_KEY)

    def test_injectable_loader_resolves_document_and_signature(self) -> None:
        seen: list[object] = []
        document = dict(policy_document())
        envelope = document.pop("root_signature")

        def loader(reference: object) -> tuple[dict[str, object], object]:
            seen.append(reference)
            return document, envelope

        policy = load("policy-store://publisher", loader=loader)

        self.assertEqual(seen, ["policy-store://publisher"])
        self.assertTrue(policy.signature_verified)

    def test_loader_failure_is_fail_closed_and_not_echoed(self) -> None:
        reference = "/home/owner/secret/trust-policy.json"

        def loader(_reference: object) -> object:
            raise RuntimeError(reference)

        with self.assertRaises(TrustPolicyError) as caught:
            load(reference, loader=loader)

        self.assertIn("trust policy loader failed", str(caught.exception))
        self.assertNotIn(reference, str(caught.exception))

    def test_missing_root_signature_fails_closed(self) -> None:
        document = policy_document()
        document.pop("root_signature")

        with self.assertRaises(TrustPolicyError) as caught:
            load(document)

        self.assertIn("trust policy root signature is missing", str(caught.exception))

    def test_malformed_root_signature_fails_closed(self) -> None:
        document = policy_document(root_signature={})

        with self.assertRaises(TrustPolicyError) as caught:
            load(document)

        self.assertIn("trust policy root signature is malformed", str(caught.exception))

    def test_bad_root_signature_fails_closed(self) -> None:
        def reject(payload: bytes, signature: str, public_key: str) -> bool:
            return False

        with self.assertRaises(TrustPolicyError) as caught:
            load_trust_policy(
                policy_document(), verifier=reject, now=NOW
            )

        self.assertIn("trust policy root signature is invalid", str(caught.exception))

    def test_root_signature_fingerprint_mismatch_fails_closed(self) -> None:
        document = policy_document(
            root_signature=root_envelope(
                fingerprint="sha256:" + "0" * 64
            )
        )

        with self.assertRaises(TrustPolicyError) as caught:
            load(document)

        self.assertIn(
            "trust policy root signature fingerprint does not match the document",
            str(caught.exception),
        )

    def test_root_signature_fingerprint_must_match_canonical_bytes(self) -> None:
        document = policy_document()
        document.pop("root_signature")
        fingerprint = "sha256:" + hashlib.sha256(
            canonical_trust_policy_bytes(document)
        ).hexdigest()
        document["root_signature"] = root_envelope(fingerprint=fingerprint)

        policy = load(document)

        self.assertTrue(policy.signature_verified)

    def test_wrong_root_public_key_fails_closed(self) -> None:
        with self.assertRaises(TrustPolicyError) as caught:
            load_trust_policy(
                policy_document(),
                verifier=root_verifier,
                root_public_key="other-root-key",
                now=NOW,
            )

        self.assertIn(
            "trust policy root public key does not match the signature envelope",
            str(caught.exception),
        )

    def test_expired_policy_fails_closed(self) -> None:
        document = policy_document(
            issued_at="2020-01-01T00:00:00Z",
            expires_at="2020-02-01T00:00:00Z",
        )

        with self.assertRaises(TrustPolicyError) as caught:
            load(document)

        self.assertIn("trust policy is expired", str(caught.exception))

    def test_not_yet_valid_policy_fails_closed(self) -> None:
        document = policy_document(
            issued_at="2030-01-01T00:00:00Z",
            expires_at="2031-01-01T00:00:00Z",
        )

        with self.assertRaises(TrustPolicyError) as caught:
            load(document)

        self.assertIn("trust policy is not yet valid", str(caught.exception))

    def test_policy_epoch_below_floor_is_stale(self) -> None:
        document = policy_document(epoch=1, epoch_floor=2)

        with self.assertRaises(TrustPolicyError) as caught:
            load(document)

        self.assertIn(
            "trust policy epoch is below the epoch floor", str(caught.exception)
        )

    def test_policy_epoch_below_caller_minimum_is_stale(self) -> None:
        with self.assertRaises(TrustPolicyError) as caught:
            load(policy_document(), minimum_epoch=2)

        self.assertIn("trust policy epoch is stale", str(caught.exception))

    def test_malformed_schema_fails_closed(self) -> None:
        document = policy_document(schema="change-harness/trust-policy/v9")

        with self.assertRaises(TrustPolicyError) as caught:
            load(document)

        self.assertIn("trust policy schema is not supported", str(caught.exception))

    def test_missing_epoch_fails_closed(self) -> None:
        document = policy_document()
        document.pop("epoch")

        with self.assertRaises(TrustPolicyError) as caught:
            load(document)

        self.assertIn("trust policy epoch is malformed", str(caught.exception))

    def test_malformed_keys_fail_closed(self) -> None:
        with self.assertRaises(TrustPolicyError) as caught:
            load(policy_document(keys="not-a-list"))

        self.assertIn("trust policy keys are malformed", str(caught.exception))

    def test_empty_keys_fail_closed(self) -> None:
        with self.assertRaises(TrustPolicyError) as caught:
            load(policy_document(keys=[]))

        self.assertIn("trust policy has no publisher keys", str(caught.exception))

    def test_malformed_key_entry_fails_closed(self) -> None:
        with self.assertRaises(TrustPolicyError) as caught:
            load(policy_document(keys=["not-an-object"]))

        self.assertIn("trust policy key entry is malformed", str(caught.exception))

    def test_missing_public_key_fails_closed(self) -> None:
        with self.assertRaises(TrustPolicyError) as caught:
            load(policy_document(keys=[anchor_key(public_key="")]))

        self.assertIn(
            "trust anchor public key is missing or malformed", str(caught.exception)
        )

    def test_duplicate_key_ids_fail_closed(self) -> None:
        with self.assertRaises(TrustPolicyError) as caught:
            load(policy_document(keys=[anchor_key(), anchor_key()]))

        self.assertIn(
            "trust policy has duplicate publisher key ids", str(caught.exception)
        )

    def test_duplicate_public_keys_fail_closed(self) -> None:
        second = anchor_key(key_id="second-key")

        with self.assertRaises(TrustPolicyError) as caught:
            load(policy_document(keys=[anchor_key(), second]))

        self.assertIn(
            "trust policy has duplicate publisher public keys", str(caught.exception)
        )

    def test_wrong_repo_scope_fails_closed_on_load(self) -> None:
        document = policy_document(keys=[anchor_key(repo="other/repo")])

        with self.assertRaises(TrustPolicyError) as caught:
            load(document, repo=REPO)

        self.assertIn(
            "trust anchor repo does not match the event", str(caught.exception)
        )

    def test_wrong_tenant_scope_fails_closed_on_load(self) -> None:
        document = policy_document(keys=[anchor_key(tenant="tenant-b")])

        with self.assertRaises(TrustPolicyError) as caught:
            load(document, tenant=TENANT)

        self.assertIn(
            "trust anchor tenant does not match the event", str(caught.exception)
        )

    def test_private_key_material_is_refused_and_not_echoed(self) -> None:
        secret = (
            "-----BEGIN PRIVATE KEY-----\n"
            "MIIBVwIBADANBgkqhkiG9w0BAQEFAASCAUEwggE9AgEAAiEA\n"
            "-----END PRIVATE KEY-----"
        )

        with self.assertRaises(TrustPolicyError) as caught:
            load(policy_document(keys=[anchor_key(public_key=secret)]))

        message = str(caught.exception)
        self.assertIn("secret", message)
        self.assertNotIn("PRIVATE KEY", message)
        self.assertNotIn(secret, message)

    def test_absolute_path_value_is_refused_and_not_echoed(self) -> None:
        path = "/home/owner/private/gate.pub"

        with self.assertRaises(TrustPolicyError) as caught:
            load(policy_document(keys=[anchor_key(public_key=path)]))

        message = str(caught.exception)
        self.assertIn("absolute path", message)
        self.assertNotIn(path, message)

    def test_absolute_path_field_is_refused(self) -> None:
        document = policy_document(source_file="/home/owner/policy.json")

        with self.assertRaises(TrustPolicyError) as caught:
            load(document)

        self.assertIn("absolute path", str(caught.exception))

    def test_secret_bearing_field_is_refused_and_not_echoed(self) -> None:
        token = "ghp_" + "a" * 30
        document = policy_document(token=token)

        with self.assertRaises(TrustPolicyError) as caught:
            load(document)

        message = str(caught.exception)
        self.assertIn("secret", message)
        self.assertNotIn(token, message)


class TrustPolicySelectionTests(unittest.TestCase):
    def test_revoked_key_id_is_blocking(self) -> None:
        policy = load(
            policy_document(revoked_key_ids=[ANCHOR_KEY_ID]),
            repo=REPO,
            tenant=TENANT,
        )

        with self.assertRaises(TrustPolicyError) as caught:
            policy.select(
                key_id=ANCHOR_KEY_ID, repo=REPO, tenant=TENANT, now=NOW
            )

        self.assertIn("trust anchor key is revoked", str(caught.exception))

    def test_revoked_flag_is_blocking(self) -> None:
        policy = load(
            policy_document(keys=[anchor_key(revoked=True)]),
            repo=REPO,
            tenant=TENANT,
        )

        with self.assertRaises(TrustPolicyError) as caught:
            policy.select(
                key_id=ANCHOR_KEY_ID, repo=REPO, tenant=TENANT, now=NOW
            )

        self.assertIn("trust anchor key is revoked", str(caught.exception))

    def test_unknown_signing_key_is_blocking(self) -> None:
        policy = load(policy_document(), repo=REPO, tenant=TENANT)

        with self.assertRaises(TrustPolicyError) as caught:
            policy.select(
                key_id="unknown-key", repo=REPO, tenant=TENANT, now=NOW
            )

        self.assertIn(
            "gate signature key is not trusted by the trust policy",
            str(caught.exception),
        )

    def test_expired_key_is_blocking(self) -> None:
        policy = load(
            policy_document(
                issued_at="2019-01-01T00:00:00Z",
                keys=[
                    anchor_key(
                        issued_at="2019-01-01T00:00:00Z",
                        valid_until="2020-01-01T00:00:00Z",
                    )
                ],
            ),
            repo=REPO,
            tenant=TENANT,
        )

        with self.assertRaises(TrustPolicyError) as caught:
            policy.select(
                key_id=ANCHOR_KEY_ID, repo=REPO, tenant=TENANT, now=NOW
            )

        self.assertIn("trust anchor is expired", str(caught.exception))

    def test_key_epoch_below_floor_is_blocking(self) -> None:
        policy = load(
            policy_document(
                epoch=2, epoch_floor=2, keys=[anchor_key(epoch=1)]
            ),
            repo=REPO,
            tenant=TENANT,
        )

        with self.assertRaises(TrustPolicyError) as caught:
            policy.select(
                key_id=ANCHOR_KEY_ID, repo=REPO, tenant=TENANT, now=NOW
            )

        self.assertIn(
            "trust anchor epoch is below the epoch floor", str(caught.exception)
        )

    def test_multiple_active_keys_without_key_id_are_ambiguous(self) -> None:
        policy = load(
            policy_document(
                keys=[
                    anchor_key(),
                    anchor_key(
                        key_id="second-key", public_key="second-public-key"
                    ),
                ]
            ),
            repo=REPO,
            tenant=TENANT,
        )

        with self.assertRaises(TrustPolicyError) as caught:
            policy.select(repo=REPO, tenant=TENANT, now=NOW)

        self.assertIn(
            "trust policy has multiple active keys; selection is ambiguous",
            str(caught.exception),
        )

    def test_multiple_keys_with_key_id_select_one(self) -> None:
        policy = load(
            policy_document(
                keys=[
                    anchor_key(),
                    anchor_key(
                        key_id="second-key", public_key="second-public-key"
                    ),
                ]
            ),
            repo=REPO,
            tenant=TENANT,
        )

        selected = policy.select(
            key_id=ANCHOR_KEY_ID, repo=REPO, tenant=TENANT, now=NOW
        )

        self.assertEqual(selected.public_key, ANCHOR_PUBLIC_KEY)

    def test_publisher_select_trust_anchor_requires_root_signature(self) -> None:
        document = policy_document()
        document.pop("root_signature")

        with self.assertRaises(TrustAnchorError) as caught:
            select_trust_anchor(
                document,
                key_id=ANCHOR_KEY_ID,
                repo=REPO,
                tenant=TENANT,
                now=NOW,
                verifier=root_verifier,
            )

        self.assertIn("trust policy root signature is missing", str(caught.exception))

    def test_publisher_select_trust_anchor_returns_verified_anchor(self) -> None:
        anchor = select_trust_anchor(
            policy_document(),
            key_id=ANCHOR_KEY_ID,
            repo=REPO,
            tenant=TENANT,
            now=NOW,
            verifier=root_verifier,
        )

        self.assertEqual(anchor.public_key, ANCHOR_PUBLIC_KEY)
        self.assertEqual(anchor.key_id, ANCHOR_KEY_ID)
        self.assertEqual(anchor.epoch, 1)
        self.assertEqual(anchor.epoch_floor, 1)


class TrustPolicyVerifierFallbackTests(unittest.TestCase):
    def test_no_verifier_uses_pinned_root_key(self) -> None:
        if not root_custody.HAVE_NACL:
            self.skipTest("PyNaCl is an optional signer dependency")
        root_key = root_custody.generate_root_key()
        document = policy_document()
        document.pop("root_signature")
        signature = root_custody.sign_payload(
            root_key, canonical_trust_policy_bytes(document)
        )
        document["root_signature"] = {
            "schema": ROOT_SIGNATURE_SCHEMA,
            "key_id": root_key.key_id,
            "public_key": root_key.public_key_b64,
            "signature": signature,
        }

        policy = load_trust_policy(
            document,
            root_public_key=root_key.public_key_b64,
            now=NOW,
            repo=REPO,
            tenant=TENANT,
        )

        self.assertTrue(policy.signature_verified)
        self.assertEqual(policy.root_public_key, root_key.public_key_b64)

    def test_no_verifier_rejects_a_tampered_policy(self) -> None:
        if not root_custody.HAVE_NACL:
            self.skipTest("PyNaCl is an optional signer dependency")
        root_key = root_custody.generate_root_key()
        document = policy_document()
        document.pop("root_signature")
        signature = root_custody.sign_payload(
            root_key, canonical_trust_policy_bytes(document)
        )
        document["root_signature"] = {
            "key_id": root_key.key_id,
            "signature": signature,
        }
        document["epoch_floor"] = 2

        with self.assertRaises(TrustPolicyError) as caught:
            load_trust_policy(
                document,
                root_public_key=root_key.public_key_b64,
                now=NOW,
            )

        self.assertIn("trust policy root signature is invalid", str(caught.exception))

    def test_no_verifier_without_a_root_key_fails_closed(self) -> None:
        document = policy_document(
            root_signature=root_envelope(public_key="")
        )

        with self.assertRaises(TrustPolicyError) as caught:
            load_trust_policy(document, now=NOW)

        self.assertIn("trust policy root public key is missing", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
