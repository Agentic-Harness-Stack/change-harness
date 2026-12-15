from __future__ import annotations

import json
import unittest

from change_harness.hosts.identity import (
    ADJUDICATOR_PROFILE,
    MERGER_PROFILE,
    ConsentError,
    HostCapabilities,
    IdentityResult,
    MemoryConsentStore,
    MemorySecretStore,
    PermissionGrant,
    SecretReference,
    code_challenge,
    identity_secret_reference,
    new_consent_transaction,
    role_profile,
    validate_loopback_redirect,
    verify_grants,
)


def grant(capability: str, level: str) -> PermissionGrant:
    return PermissionGrant(capability, level)


class RoleProfileTests(unittest.TestCase):
    def test_adjudicator_can_publish_but_cannot_merge_or_write(self) -> None:
        assessment = ADJUDICATOR_PROFILE.check(
            (
                grant("publish_verdict", "write"),
                grant("read_contents", "read"),
                grant("read_changes", "read"),
                grant("read_metadata", "read"),
                grant("merge", "none"),
                grant("write_contents", "none"),
            )
        )
        self.assertTrue(assessment.ok)
        self.assertEqual(assessment.missing, ())
        self.assertEqual(assessment.overbroad, ())

    def test_merger_can_merge_but_cannot_publish(self) -> None:
        assessment = MERGER_PROFILE.check(
            (
                grant("merge", "write"),
                grant("write_contents", "write"),
                grant("read_contents", "read"),
                grant("read_changes", "write"),
                grant("read_metadata", "read"),
                grant("publish_verdict", "read"),
            )
        )
        self.assertTrue(assessment.ok)

    def test_adjudicator_with_contents_write_is_overbroad(self) -> None:
        assessment = ADJUDICATOR_PROFILE.check(
            (
                grant("publish_verdict", "write"),
                grant("read_contents", "read"),
                grant("read_changes", "read"),
                grant("read_metadata", "read"),
                grant("write_contents", "write"),
            )
        )
        self.assertFalse(assessment.ok)
        self.assertIn("write_contents", assessment.overbroad)

    def test_merger_with_checks_write_is_overbroad(self) -> None:
        assessment = MERGER_PROFILE.check(
            (
                grant("merge", "write"),
                grant("write_contents", "write"),
                grant("read_contents", "read"),
                grant("read_changes", "write"),
                grant("read_metadata", "read"),
                grant("publish_verdict", "write"),
            )
        )
        self.assertFalse(assessment.ok)
        self.assertIn("publish_verdict", assessment.overbroad)

    def test_missing_required_grant_is_reported(self) -> None:
        assessment = MERGER_PROFILE.check(
            (
                grant("write_contents", "write"),
                grant("read_contents", "read"),
                grant("read_changes", "write"),
                grant("read_metadata", "read"),
                grant("publish_verdict", "read"),
            )
        )
        self.assertFalse(assessment.ok)
        self.assertIn("merge", assessment.missing)

    def test_duplicate_grants_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            verify_grants(
                ADJUDICATOR_PROFILE,
                (grant("publish_verdict", "write"), grant("publish_verdict", "read")),
            )

    def test_role_profile_lookup_rejects_unknown_roles(self) -> None:
        with self.assertRaises(ValueError):
            role_profile("reviewer")


class IdentityResultTests(unittest.TestCase):
    def test_serializes_references_not_material(self) -> None:
        reference = SecretReference("local", "github/adjudicator/1/private-key")
        result = IdentityResult(
            role="adjudicator",
            host="github",
            status="created",
            metadata={"app_id": "1", "install_requires_human": True},
            secret_refs={"private_key": reference},
            permissions=(grant("publish_verdict", "write"),),
            installation_id="42",
            consent_url="https://github.com/apps/example/installations/new",
            callback_url="http://127.0.0.1:8765/cb",
            blockers=("human install click required",),
        )
        payload = json.loads(result.to_json())
        self.assertEqual(payload["schema"], "change-harness/host-identity/v0.1")
        self.assertEqual(payload["secret_refs"]["private_key"]["name"], reference.name)
        self.assertEqual(payload["installation_id"], "42")
        self.assertNotIn("PRIVATE KEY", result.to_json())

    def test_rejects_metadata_that_carries_raw_secret_values(self) -> None:
        for metadata in (
            {"private_key": "x"},
            {"note": "-----BEGIN RSA PRIVATE KEY-----"},
            {"note": "ghs_abcdefghijklmnop"},
        ):
            with self.subTest(metadata=metadata):
                with self.assertRaises(ValueError):
                    IdentityResult(
                        role="merger",
                        host="github",
                        status="error",
                        metadata=metadata,
                    )

    def test_rejects_unknown_status_and_role(self) -> None:
        with self.assertRaises(ValueError):
            IdentityResult(role="adjudicator", host="github", status="ready")
        with self.assertRaises(ValueError):
            IdentityResult(role="reviewer", host="github", status="missing")

    def test_metadata_is_read_only(self) -> None:
        result = IdentityResult(
            role="adjudicator",
            host="github",
            status="missing",
            metadata={"app_id": "1"},
        )
        with self.assertRaises(TypeError):
            result.metadata["app_id"] = "2"  # type: ignore[index]


class SecretStoreTests(unittest.TestCase):
    def test_store_round_trip_and_repr_hides_material(self) -> None:
        store = MemorySecretStore()
        reference = identity_secret_reference(
            "github", "merger", "99", "private-key"
        )
        store.store(reference, "secret-material")
        self.assertEqual(store.read(reference), "secret-material")
        self.assertNotIn("secret-material", repr(store))
        store.delete(reference)
        self.assertIsNone(store.read(reference))

    def test_empty_material_is_rejected(self) -> None:
        store = MemorySecretStore()
        with self.assertRaises(ValueError):
            store.store(SecretReference("local", "x"), "")


class LoopbackAndPkceTests(unittest.TestCase):
    def test_loopback_redirects_are_accepted(self) -> None:
        for uri in (
            "http://127.0.0.1:8765/callback",
            "http://localhost:9000/oauth/callback",
            "http://[::1]:8080/cb",
        ):
            with self.subTest(uri=uri):
                self.assertEqual(validate_loopback_redirect(uri), uri)

    def test_public_or_https_redirects_are_rejected(self) -> None:
        for uri in (
            "https://127.0.0.1:8765/callback",
            "http://example.com:8765/callback",
            "http://127.0.0.1/callback",
            "http://127.0.0.1:8765/callback#fragment",
        ):
            with self.subTest(uri=uri):
                with self.assertRaises(ValueError):
                    validate_loopback_redirect(uri)

    def test_pkce_challenge_is_s256_base64url(self) -> None:
        challenge = code_challenge("verifier-value")
        self.assertEqual(len(challenge), 43)
        self.assertNotIn("=", challenge)
        self.assertEqual(challenge, code_challenge("verifier-value"))
        self.assertNotEqual(challenge, code_challenge("other-value"))


class ConsentStoreTests(unittest.TestCase):
    def transaction(self, now: float = 1000.0):
        return new_consent_transaction(
            "github",
            "adjudicator",
            "http://127.0.0.1:8765/cb",
            phase="manifest",
            now=now,
            ttl_seconds=60,
        )

    def test_public_dict_omits_the_verifier(self) -> None:
        transaction = self.transaction()
        self.assertNotIn("verifier", transaction.public_dict())
        self.assertNotIn(str(transaction.verifier), repr(transaction))

    def test_consume_once_and_replay_is_rejected(self) -> None:
        store = MemoryConsentStore()
        transaction = self.transaction()
        store.put(transaction)
        consumed = store.consume(
            transaction.state,
            verifier=transaction.verifier,
            now=1001.0,
        )
        self.assertEqual(consumed.state, transaction.state)
        with self.assertRaises(ConsentError):
            store.consume(
                transaction.state,
                verifier=transaction.verifier,
                now=1002.0,
            )

    def test_wrong_verifier_consumes_the_state(self) -> None:
        store = MemoryConsentStore()
        transaction = self.transaction()
        store.put(transaction)
        with self.assertRaises(ConsentError):
            store.consume(transaction.state, verifier="wrong", now=1001.0)
        self.assertEqual(store.pending_count(), 0)

    def test_expired_transaction_is_rejected(self) -> None:
        store = MemoryConsentStore()
        transaction = self.transaction()
        store.put(transaction)
        with self.assertRaises(ConsentError):
            store.consume(
                transaction.state,
                verifier=transaction.verifier,
                now=transaction.expires_at,
            )


class CapabilityTests(unittest.TestCase):
    def test_live_support_must_be_explicit(self) -> None:
        with self.assertRaises(ValueError):
            HostCapabilities(
                host="github",
                identity_kind="github_app",
                manifest_flow=True,
                install_automation=False,
                permission_verification=True,
                revocation=True,
                live_support="beta",
            )

    def test_capability_serialization(self) -> None:
        capabilities = HostCapabilities(
            host="gitlab",
            identity_kind="service_account_access_token",
            manifest_flow=False,
            install_automation=False,
            permission_verification=False,
            revocation=False,
            live_support="contract_only",
            limitations=("no live API",),
        )
        payload = capabilities.to_dict()
        self.assertEqual(payload["live_support"], "contract_only")
        self.assertEqual(payload["limitations"], ["no live API"])


if __name__ == "__main__":
    unittest.main()
