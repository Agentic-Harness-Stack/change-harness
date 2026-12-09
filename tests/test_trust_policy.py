from __future__ import annotations

import base64
import hashlib
import json
import unittest
from datetime import UTC, datetime

from change_harness import root_custody
from change_harness.evidence import dsse
from change_harness.publisher import TrustAnchorError, select_trust_anchor
from change_harness.trust_policy import (
    ROOT_SIGNATURE_SCHEMA,
    TRUST_POLICY_SCHEMA,
    TrustPolicy,
    TrustPolicyError,
    TrustPolicyKey,
    TrustPolicyRotation,
    TrustPolicyRotationState,
    TrustPolicySource,
    canonical_trust_policy_bytes,
    canonical_trust_policy_rotation_bytes,
    load_trust_policy,
    load_trust_policy_rotation,
    trust_policy_rotation_digest,
    validate_trust_policy_rotation,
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


def policy_digest(document: object) -> str:
    return "sha256:" + hashlib.sha256(
        canonical_trust_policy_bytes(document)
    ).hexdigest()


def pinned_source(document: object, **overrides: object) -> TrustPolicySource:
    fields: dict[str, object] = {
        "reference": "policy-store://publisher",
        "path": "root/trust-policy.json",
        "repo": REPO,
        "tenant": TENANT,
        "digest": policy_digest(document),
        "root_public_key": ROOT_PUBLIC_KEY,
        "key_id": ANCHOR_KEY_ID,
        "epoch": 1,
    }
    fields.update(overrides)
    return TrustPolicySource(**fields)


def source_loader(
    document: object,
    envelope: object = None,
    metadata: object = None,
):
    meta = dict(metadata or {})

    def loader(_reference: object) -> tuple[object, object, dict[str, object]]:
        return document, envelope, meta

    return loader


NEXT_PUBLIC_KEY = "next-public-key"
NEXT_KEY_ID = "next-gate-key"
NEXT_ISSUED_AT = "2026-06-01T00:00:00Z"
NEXT_VALID_UNTIL = "2031-01-01T00:00:00Z"
ROTATION_EXPIRES_AT = "2030-06-01T00:00:00Z"


def next_anchor_key(**overrides: object) -> dict[str, object]:
    key: dict[str, object] = {
        "key_id": NEXT_KEY_ID,
        "public_key": NEXT_PUBLIC_KEY,
        "epoch": 2,
        "issued_at": NEXT_ISSUED_AT,
        "valid_until": NEXT_VALID_UNTIL,
    }
    key.update(overrides)
    return key


def next_policy_document(**overrides: object) -> dict[str, object]:
    document: dict[str, object] = {
        "epoch": 2,
        "epoch_floor": 2,
        "issued_at": NEXT_ISSUED_AT,
        "expires_at": NEXT_VALID_UNTIL,
        "keys": [next_anchor_key()],
        "revoked_key_ids": [ANCHOR_KEY_ID],
    }
    document.update(overrides)
    return policy_document(**document)


def rotation(
    *,
    added_keys: object = None,
    revoked_key_ids: object = None,
    **overrides: object,
) -> TrustPolicyRotation:
    fields: dict[str, object] = {
        "current_epoch": 1,
        "next_epoch": 2,
        "added_keys": [next_anchor_key()] if added_keys is None else added_keys,
        "revoked_key_ids": (
            [ANCHOR_KEY_ID] if revoked_key_ids is None else revoked_key_ids
        ),
        "issued_at": NOW,
        "expires_at": ROTATION_EXPIRES_AT,
        "repo": REPO,
        "tenant": TENANT,
    }
    fields.update(overrides)
    return TrustPolicyRotation.build(**fields)  # type: ignore[arg-type]


def rotation_policies() -> tuple[TrustPolicy, TrustPolicy]:
    current = load(policy_document(), repo=REPO, tenant=TENANT)
    following = load(next_policy_document(), repo=REPO, tenant=TENANT)
    return current, following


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
                root_public_key=ROOT_PUBLIC_KEY,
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
            root_public_key=ROOT_PUBLIC_KEY,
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


class TrustPolicySourceTests(unittest.TestCase):
    """Pinned locator, root key/fingerprint, and DSSE root verification."""

    def load_source(
        self,
        document: object,
        *,
        source: TrustPolicySource | None = None,
        envelope: object = None,
        metadata: object = None,
        extra: dict[str, object] | None = None,
        use_verifier: bool = True,
    ) -> TrustPolicy:
        locator = source or pinned_source(document)
        arguments: dict[str, object] = {
            "loader": source_loader(document, envelope, metadata),
            "now": NOW,
            "repo": REPO,
            "tenant": TENANT,
        }
        if use_verifier:
            arguments["verifier"] = root_verifier
        if extra:
            arguments.update(extra)
        return load_trust_policy(locator, **arguments)

    def test_valid_pinned_source_loads(self) -> None:
        document = policy_document()
        source = pinned_source(document)
        metadata = {"path": source.path, "repo": REPO, "tenant": TENANT}

        policy = self.load_source(document, source=source, metadata=metadata)

        self.assertIsInstance(policy, TrustPolicy)
        self.assertTrue(policy.signature_verified)
        self.assertEqual(policy.source_reference, source.reference)
        self.assertEqual(policy.source_digest, source.digest)
        self.assertEqual(policy.keys[0].key_id, ANCHOR_KEY_ID)

    def test_source_can_be_passed_separately_from_the_policy(self) -> None:
        document = policy_document()
        source = pinned_source(document)

        policy = load_trust_policy(
            document,
            source=source,
            loader=source_loader(document),
            verifier=root_verifier,
            now=NOW,
            repo=REPO,
            tenant=TENANT,
        )

        self.assertTrue(policy.signature_verified)
        self.assertEqual(policy.source_digest, source.digest)

    def test_mapping_source_locator_is_enforced(self) -> None:
        document = policy_document()
        source = {
            "reference": "policy-store://publisher",
            "path": "root/trust-policy.json",
            "repo": REPO,
            "tenant": TENANT,
            "digest": policy_digest(document),
            "root_public_key": ROOT_PUBLIC_KEY,
            "key_id": ANCHOR_KEY_ID,
            "epoch": 1,
        }

        policy = load_trust_policy(
            source,
            loader=source_loader(document),
            verifier=root_verifier,
            now=NOW,
            repo=REPO,
            tenant=TENANT,
        )

        self.assertTrue(policy.signature_verified)
        self.assertEqual(policy.source_reference, "policy-store://publisher")

    def test_loader_returning_raw_json_matches_canonical_digest(self) -> None:
        document = policy_document()
        source = pinned_source(document)
        raw = json.dumps(document, indent=2, sort_keys=True)

        policy = load_trust_policy(
            source,
            loader=lambda _reference: raw,
            verifier=root_verifier,
            now=NOW,
            repo=REPO,
            tenant=TENANT,
        )

        self.assertTrue(policy.signature_verified)
        self.assertEqual(policy.source_digest, source.digest)

    def test_unsigned_policy_with_source_fails_closed(self) -> None:
        document = policy_document()
        document.pop("root_signature")

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document)

        self.assertIn("trust policy root signature is missing", str(caught.exception))

    def test_bad_root_signature_with_source_fails_closed(self) -> None:
        document = policy_document()
        document["root_signature"] = dict(root_envelope(signature="not-the-signature"))

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document)

        self.assertIn("trust policy root signature is invalid", str(caught.exception))

    def test_source_digest_mismatch_fails_closed(self) -> None:
        document = policy_document()
        source = pinned_source(document, digest="sha256:" + "0" * 64)

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document, source=source)

        self.assertIn(
            "trust policy source digest does not match the policy document",
            str(caught.exception),
        )

    def test_source_path_mismatch_fails_closed(self) -> None:
        document = policy_document()
        source = pinned_source(document)
        metadata = {"path": "root/other-policy.json"}

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document, source=source, metadata=metadata)

        self.assertIn(
            "trust policy source path does not match the pinned locator",
            str(caught.exception),
        )

    def test_source_reference_path_mismatch_fails_closed(self) -> None:
        document = policy_document()
        source = pinned_source(document, reference="root/other-policy.json")

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document, source=source)

        self.assertIn(
            "trust policy source path does not match the pinned locator",
            str(caught.exception),
        )

    def test_source_repo_mismatch_fails_closed(self) -> None:
        document = policy_document()
        source = pinned_source(document)
        metadata = {"repo": "other/repo"}

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document, source=source, metadata=metadata)

        self.assertIn(
            "trust policy source repo does not match the pinned locator",
            str(caught.exception),
        )

    def test_policy_repo_mismatch_fails_closed(self) -> None:
        document = policy_document(repo="other/repo")

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document)

        self.assertIn("trust policy repo does not match the event", str(caught.exception))

    def test_revoked_key_with_source_fails_closed(self) -> None:
        document = policy_document(revoked_key_ids=[ANCHOR_KEY_ID])
        policy = self.load_source(document)

        with self.assertRaises(TrustPolicyError) as caught:
            policy.select(
                key_id=ANCHOR_KEY_ID, repo=REPO, tenant=TENANT, now=NOW
            )

        self.assertIn("trust anchor key is revoked", str(caught.exception))

    def test_source_stale_epoch_fails_closed(self) -> None:
        document = policy_document()
        source = pinned_source(document, epoch=2)

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document, source=source)

        self.assertIn("trust policy epoch is stale", str(caught.exception))

    def test_key_epoch_behind_policy_is_stale(self) -> None:
        document = policy_document(epoch=2, epoch_floor=1, keys=[anchor_key(epoch=1)])
        source = pinned_source(document, epoch=2)
        policy = self.load_source(document, source=source)

        with self.assertRaises(TrustPolicyError) as caught:
            policy.select(
                key_id=ANCHOR_KEY_ID, repo=REPO, tenant=TENANT, now=NOW
            )

        self.assertIn("trust anchor epoch is stale", str(caught.exception))

    def test_expired_policy_with_source_fails_closed(self) -> None:
        document = policy_document(
            issued_at="2020-01-01T00:00:00Z",
            expires_at="2020-02-01T00:00:00Z",
        )

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document)

        self.assertIn("trust policy is expired", str(caught.exception))

    def test_source_without_a_digest_is_live_mutable(self) -> None:
        document = policy_document()
        source = pinned_source(document, digest="")

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document, source=source)

        self.assertIn(
            "trust policy source is not pinned to an immutable digest",
            str(caught.exception),
        )

    def test_source_without_a_root_pin_rejects_embedded_key(self) -> None:
        document = policy_document()
        source = pinned_source(document, root_public_key="")

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document, source=source)

        self.assertIn(
            "embedded keys are not trusted", str(caught.exception)
        )

    def test_source_root_fingerprint_pins_the_key(self) -> None:
        document = policy_document()
        fingerprint = "sha256:" + hashlib.sha256(
            ROOT_PUBLIC_KEY.encode("utf-8")
        ).hexdigest()
        source = pinned_source(
            document,
            root_public_key="",
            root_fingerprint=fingerprint,
        )

        policy = self.load_source(document, source=source)

        self.assertTrue(policy.signature_verified)
        self.assertEqual(policy.root_public_key, ROOT_PUBLIC_KEY)
        self.assertEqual(policy.root_fingerprint, fingerprint[7:])

    def test_source_root_fingerprint_mismatch_fails_closed(self) -> None:
        document = policy_document()
        source = pinned_source(
            document,
            root_public_key="",
            root_fingerprint="sha256:" + "f" * 64,
        )

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document, source=source)

        self.assertIn(
            "trust policy root public key does not match the pinned fingerprint",
            str(caught.exception),
        )

    def test_source_root_key_mismatch_fails_closed(self) -> None:
        document = policy_document()
        source = pinned_source(document, root_public_key="other-root-key")

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(document, source=source)

        self.assertIn(
            "trust policy root public key does not match the signature envelope",
            str(caught.exception),
        )

    def test_loader_failure_with_source_is_fail_closed(self) -> None:
        document = policy_document()
        source = pinned_source(document)
        reference = "/home/owner/secret/trust-policy.json"

        def loader(_reference: object) -> object:
            raise RuntimeError(reference)

        with self.assertRaises(TrustPolicyError) as caught:
            load_trust_policy(
                source,
                loader=loader,
                verifier=root_verifier,
                now=NOW,
                repo=REPO,
                tenant=TENANT,
            )

        self.assertIn("trust policy loader failed", str(caught.exception))
        self.assertNotIn(reference, str(caught.exception))

    def test_source_absolute_path_is_rejected(self) -> None:
        with self.assertRaises(TrustPolicyError) as caught:
            TrustPolicySource(
                reference="/home/owner/policy.json",
                digest="sha256:" + "0" * 64,
            )

        self.assertIn("absolute path", str(caught.exception))

    def test_source_traversal_path_is_rejected(self) -> None:
        with self.assertRaises(TrustPolicyError) as caught:
            TrustPolicySource(
                reference="policy-store://publisher",
                path="../policy.json",
                digest="sha256:" + "0" * 64,
            )

        self.assertIn("path traversal", str(caught.exception))

    def test_source_secret_reference_is_rejected(self) -> None:
        token = "ghp_" + "a" * 30

        with self.assertRaises(TrustPolicyError) as caught:
            TrustPolicySource(
                reference=token,
                digest="sha256:" + "0" * 64,
            )

        self.assertIn("secret", str(caught.exception))
        self.assertNotIn(token, str(caught.exception))

    def test_metadata_digest_mismatch_fails_closed(self) -> None:
        document = policy_document()

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(
                document,
                metadata={"digest": "sha256:" + "0" * 64},
            )

        self.assertIn(
            "trust policy loader digest does not match", str(caught.exception)
        )

    def test_dsse_root_envelope_verifies_without_a_verifier(self) -> None:
        if not root_custody.HAVE_NACL:
            self.skipTest("PyNaCl is an optional signer dependency")
        root_key = root_custody.generate_root_key()
        document = policy_document()
        document.pop("root_signature")
        body = canonical_trust_policy_bytes(document)
        envelope = {
            "payloadType": "application/vnd.in-toto+json",
            "payload": base64.b64encode(body).decode("ascii"),
            "signatures": [
                {
                    "keyid": root_key.key_id,
                    "sig": root_custody.sign_payload(
                        root_key, dsse.pae("application/vnd.in-toto+json", body)
                    ),
                }
            ],
        }
        source = TrustPolicySource(
            reference="policy-store://publisher",
            path="root/trust-policy.json",
            repo=REPO,
            tenant=TENANT,
            digest=policy_digest(document),
            root_public_key=root_key.public_key_b64,
            key_id=ANCHOR_KEY_ID,
            epoch=1,
        )

        policy = self.load_source(
            document, source=source, envelope=envelope, use_verifier=False
        )

        self.assertTrue(policy.signature_verified)
        self.assertEqual(policy.root_key_id, root_key.key_id)

    def test_dsse_root_payload_mismatch_fails_closed(self) -> None:
        if not root_custody.HAVE_NACL:
            self.skipTest("PyNaCl is an optional signer dependency")
        root_key = root_custody.generate_root_key()
        document = policy_document()
        document.pop("root_signature")
        other = canonical_trust_policy_bytes({**document, "epoch": 2})
        envelope = {
            "payloadType": "application/vnd.in-toto+json",
            "payload": base64.b64encode(other).decode("ascii"),
            "signatures": [
                {
                    "keyid": root_key.key_id,
                    "sig": root_custody.sign_payload(
                        root_key, dsse.pae("application/vnd.in-toto+json", other)
                    ),
                }
            ],
        }
        source = TrustPolicySource(
            reference="policy-store://publisher",
            path="root/trust-policy.json",
            repo=REPO,
            tenant=TENANT,
            digest=policy_digest(document),
            root_public_key=root_key.public_key_b64,
            key_id=ANCHOR_KEY_ID,
            epoch=1,
        )

        with self.assertRaises(TrustPolicyError) as caught:
            self.load_source(
                document, source=source, envelope=envelope, use_verifier=False
            )

        self.assertIn(
            "trust policy root signature payload does not match the document",
            str(caught.exception),
        )


class TrustPolicyRotationTests(unittest.TestCase):
    def test_valid_rotation_validates_against_both_policies(self) -> None:
        current, following = rotation_policies()
        batch = rotation()

        batch.validate(current=current, next_policy=following, now=NOW)

        self.assertEqual(batch.current_epoch, 1)
        self.assertEqual(batch.next_epoch, 2)
        self.assertEqual(
            tuple(key.key_id for key in batch.added_keys), (NEXT_KEY_ID,)
        )
        self.assertEqual(batch.revoked_key_ids, frozenset({ANCHOR_KEY_ID}))
        self.assertEqual(batch.repo, REPO)
        self.assertEqual(batch.tenant, TENANT)
        self.assertTrue(batch.digest().startswith("sha256:"))
        self.assertEqual(
            validate_trust_policy_rotation(
                batch, current=current, next_policy=following, now=NOW
            ),
            batch,
        )

    def test_rotation_payload_is_deterministic_and_signature_independent(
        self,
    ) -> None:
        first = rotation(added_keys=[next_anchor_key()])
        reordered_key = dict(reversed(list(next_anchor_key().items())))
        second = rotation(added_keys=[reordered_key])

        self.assertEqual(first.to_document(), second.to_document())
        self.assertEqual(first.canonical_payload(), second.canonical_payload())
        self.assertEqual(first.digest(), trust_policy_rotation_digest(second))

        document = first.to_document()
        reordered_document = dict(reversed(list(document.items())))
        signed_document = {
            **document,
            "root_signature": {"signature": "root-signature"},
        }
        payload = canonical_trust_policy_rotation_bytes(document)
        self.assertEqual(
            payload, canonical_trust_policy_rotation_bytes(reordered_document)
        )
        self.assertEqual(
            payload, canonical_trust_policy_rotation_bytes(signed_document)
        )
        parsed = load_trust_policy_rotation(json.dumps(document))
        self.assertEqual(parsed.to_document(), document)
        self.assertEqual(parsed.digest(), first.digest())

    def test_epoch_rollback_is_rejected(self) -> None:
        with self.assertRaises(TrustPolicyError) as caught:
            TrustPolicyRotation.build(
                current_epoch=2,
                next_epoch=1,
                added_keys=[next_anchor_key(epoch=1)],
                revoked_key_ids=[ANCHOR_KEY_ID],
                expires_at=ROTATION_EXPIRES_AT,
                repo=REPO,
                tenant=TENANT,
            )
        self.assertIn("next epoch must be greater", str(caught.exception))

        current, following = rotation_policies()
        ahead = rotation(
            current_epoch=2,
            next_epoch=3,
            added_keys=[next_anchor_key(epoch=3)],
        )
        with self.assertRaises(TrustPolicyError) as caught:
            ahead.validate(current=current, next_policy=following, now=NOW)
        self.assertIn(
            "current epoch does not match the current policy",
            str(caught.exception),
        )

        ahead_next = rotation(
            next_epoch=3, added_keys=[next_anchor_key(epoch=3)]
        )
        with self.assertRaises(TrustPolicyError) as caught:
            ahead_next.validate(current=current, next_policy=following, now=NOW)
        self.assertIn(
            "next epoch does not match the next policy", str(caught.exception)
        )

    def test_reused_key_material_is_rejected(self) -> None:
        current, following = rotation_policies()
        reused_id = rotation(
            added_keys=[
                anchor_key(
                    epoch=2,
                    issued_at=NEXT_ISSUED_AT,
                    valid_until=NEXT_VALID_UNTIL,
                )
            ],
            revoked_key_ids=[],
        )
        with self.assertRaises(TrustPolicyError) as caught:
            reused_id.validate(current=current, next_policy=following, now=NOW)
        self.assertIn("reuses a current key id", str(caught.exception))

        reused_material = rotation(
            added_keys=[
                anchor_key(
                    key_id="clone-key",
                    public_key=ANCHOR_PUBLIC_KEY,
                    epoch=2,
                    issued_at=NEXT_ISSUED_AT,
                    valid_until=NEXT_VALID_UNTIL,
                )
            ],
            revoked_key_ids=[],
        )
        with self.assertRaises(TrustPolicyError) as caught:
            reused_material.validate(
                current=current, next_policy=following, now=NOW
            )
        self.assertIn("reuses current key material", str(caught.exception))

    def test_revoked_key_cannot_be_added_or_reintroduced(self) -> None:
        with self.assertRaises(TrustPolicyError) as caught:
            rotation(revoked_key_ids=[ANCHOR_KEY_ID, NEXT_KEY_ID])
        self.assertIn("revokes an added key", str(caught.exception))

        current, _ = rotation_policies()
        following = load(
            next_policy_document(
                revoked_key_ids=[ANCHOR_KEY_ID, NEXT_KEY_ID]
            ),
            repo=REPO,
            tenant=TENANT,
        )
        with self.assertRaises(TrustPolicyError) as caught:
            rotation().validate(current=current, next_policy=following, now=NOW)
        self.assertIn("revokes an added key", str(caught.exception))

    def test_rotation_and_next_policy_must_overlap_and_extend(self) -> None:
        current, following = rotation_policies()

        late = rotation(
            issued_at="2030-01-01T00:00:00Z",
            expires_at="2030-06-01T00:00:00Z",
        )
        with self.assertRaises(TrustPolicyError) as caught:
            late.validate(current=current, next_policy=following, now=NOW)
        self.assertIn("does not overlap the current policy", str(caught.exception))

        short = rotation(expires_at="2029-01-01T00:00:00Z")
        with self.assertRaises(TrustPolicyError) as caught:
            short.validate(current=current, next_policy=following, now=NOW)
        self.assertIn("expires before the current policy", str(caught.exception))

        no_overlap = load_trust_policy(
            next_policy_document(issued_at="2030-01-01T00:00:00Z"),
            verifier=root_verifier,
            now="2030-06-01T00:00:00Z",
            repo=REPO,
            tenant=TENANT,
        )
        with self.assertRaises(TrustPolicyError) as caught:
            rotation().validate(current=current, next_policy=no_overlap, now=NOW)
        self.assertIn(
            "next policy does not overlap the current policy",
            str(caught.exception),
        )

        no_extension = load(
            next_policy_document(expires_at="2030-01-01T00:00:00Z"),
            repo=REPO,
            tenant=TENANT,
        )
        with self.assertRaises(TrustPolicyError) as caught:
            rotation(
                expires_at="2030-01-01T00:00:00Z",
                added_keys=[
                    next_anchor_key(valid_until="2030-01-01T00:00:00Z")
                ],
            ).validate(current=current, next_policy=no_extension, now=NOW)
        self.assertIn(
            "next policy does not extend the current policy",
            str(caught.exception),
        )

        too_long = rotation(expires_at="2031-06-01T00:00:00Z")
        with self.assertRaises(TrustPolicyError) as caught:
            too_long.validate(current=current, next_policy=following, now=NOW)
        self.assertIn("outlives the next policy", str(caught.exception))

    def test_expired_rotation_and_added_key_are_rejected(self) -> None:
        current, following = rotation_policies()
        expired = rotation(
            issued_at="2025-01-01T00:00:00Z",
            expires_at="2026-01-01T00:00:00Z",
            added_keys=[
                next_anchor_key(
                    issued_at="2025-01-01T00:00:00Z",
                    valid_until="2026-01-01T00:00:00Z",
                )
            ],
        )
        with self.assertRaises(TrustPolicyError) as caught:
            expired.validate(current=current, next_policy=following, now=NOW)
        self.assertIn("rotation is expired", str(caught.exception))

        expired_key = rotation(
            added_keys=[
                next_anchor_key(
                    issued_at="2025-01-01T00:00:00Z",
                    valid_until="2026-01-01T00:00:00Z",
                )
            ]
        )
        with self.assertRaises(TrustPolicyError) as caught:
            expired_key.validate(
                current=current, next_policy=following, now=NOW
            )
        self.assertIn("added key is expired", str(caught.exception))

    def test_revocation_completeness_is_enforced(self) -> None:
        current, _ = rotation_policies()
        missing_revocation = load(
            next_policy_document(revoked_key_ids=[]),
            repo=REPO,
            tenant=TENANT,
        )
        with self.assertRaises(TrustPolicyError) as caught:
            rotation().validate(
                current=current, next_policy=missing_revocation, now=NOW
            )
        self.assertIn(
            "next policy does not revoke a rotation-revoked key",
            str(caught.exception),
        )

        following = load(next_policy_document(), repo=REPO, tenant=TENANT)
        with self.assertRaises(TrustPolicyError) as caught:
            rotation(revoked_key_ids=[]).validate(
                current=current, next_policy=following, now=NOW
            )
        self.assertIn(
            "does not revoke a removed key", str(caught.exception)
        )

        extra_key = anchor_key(
            key_id="unannounced-key",
            public_key="unannounced-public-key",
            epoch=2,
            issued_at=NEXT_ISSUED_AT,
            valid_until=NEXT_VALID_UNTIL,
        )
        unannounced = load(
            next_policy_document(keys=[next_anchor_key(), extra_key]),
            repo=REPO,
            tenant=TENANT,
        )
        with self.assertRaises(TrustPolicyError) as caught:
            rotation().validate(
                current=current, next_policy=unannounced, now=NOW
            )
        self.assertIn("unannounced key", str(caught.exception))

    def test_multiple_active_next_keys_are_ambiguous(self) -> None:
        current, _ = rotation_policies()
        first = next_anchor_key(
            key_id="next-a",
            public_key="next-pk-a",
            issued_at="2026-06-01T00:00:00Z",
            valid_until="2026-07-01T00:00:00Z",
        )
        second = next_anchor_key(
            key_id="next-b",
            public_key="next-pk-b",
            issued_at="2026-07-02T00:00:00Z",
            valid_until="2027-01-01T00:00:00Z",
        )
        batch = rotation(
            added_keys=[first, second],
            issued_at="2026-06-01T00:00:00Z",
        )
        overlapping = load(
            next_policy_document(
                keys=[
                    next_anchor_key(key_id="next-a", public_key="next-pk-a"),
                    next_anchor_key(key_id="next-b", public_key="next-pk-b"),
                ]
            ),
            repo=REPO,
            tenant=TENANT,
        )

        with self.assertRaises(TrustPolicyError) as caught:
            batch.validate(
                current=current,
                next_policy=overlapping,
                now=datetime(2026, 6, 15, tzinfo=UTC),
            )
        self.assertIn("multiple active keys", str(caught.exception))

    def test_rotation_refuses_private_secret_path_and_root_claims(self) -> None:
        private_key = (
            "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----"
        )
        with self.assertRaises(TrustPolicyError) as caught:
            rotation(added_keys=[next_anchor_key(public_key=private_key)])
        self.assertNotIn("BEGIN PRIVATE KEY", str(caught.exception))

        document = rotation().to_document()
        with self.assertRaises(TrustPolicyError) as caught:
            load_trust_policy_rotation(
                {**document, "root_public_key": ROOT_PUBLIC_KEY}
            )
        self.assertIn("must not assert root key material", str(caught.exception))

        token = "ghp_" + "a" * 30
        with self.assertRaises(TrustPolicyError) as caught:
            load_trust_policy_rotation({**document, "deploy_token": token})
        self.assertIn("secret", str(caught.exception))
        self.assertNotIn(token, str(caught.exception))

        with self.assertRaises(TrustPolicyError) as caught:
            load_trust_policy_rotation(
                {**document, "source_path": "/home/owner/policy.json"}
            )
        self.assertIn("absolute path", str(caught.exception))

    def test_rotation_state_requires_public_key_material(self) -> None:
        private_key = (
            "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----"
        )
        unsafe_key = TrustPolicyKey(
            public_key=private_key,
            key_id="unsafe-key",
            epoch=2,
            issued_at=None,
            expires_at=datetime(2031, 1, 1, tzinfo=UTC),
        )
        state = TrustPolicyRotationState(
            epoch=1,
            epoch_floor=1,
            keys=(unsafe_key,),
            revoked_key_ids=frozenset(),
            repo=REPO,
            tenant=TENANT,
        )
        batch = rotation(
            added_keys=[
                next_anchor_key(
                    key_id="another-key", public_key="another-public-key"
                )
            ]
        )

        with self.assertRaises(TrustPolicyError) as caught:
            batch.validate(current=state, next_policy=None, now=NOW)
        self.assertIn("non-public key material", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
