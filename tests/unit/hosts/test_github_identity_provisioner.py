from __future__ import annotations

import json
import unittest
from urllib.parse import parse_qs, urlsplit

from change_harness.hosts.github_identity import (
    ADJUDICATOR_APP_PERMISSIONS,
    GITHUB_CAPABILITIES,
    MERGER_APP_PERMISSIONS,
    GitHubIdentityProvisioner,
    InstallationAccess,
    ManifestConversion,
    build_github_manifest,
    build_manifest_create_url,
    github_grants,
    github_permissions_for_role,
)
from change_harness.hosts.github_settings import HttpResponse, TransportError
from change_harness.hosts.identity import (
    MERGER_PROFILE,
    ConsentError,
    IdentityCallback,
    IdentityRequest,
    MemorySecretStore,
    SafeIdentityError,
    SecretReference,
)

REDIRECT = "http://127.0.0.1:8765/callback"
PEM = (
    "-----BEGIN RSA PRIVATE KEY-----\n"
    "PRIVATE-KEY-MATERIAL-DO-NOT-LEAK\n"
    "-----END RSA PRIVATE KEY-----\n"
)
CLIENT_SECRET = "client-secret-material-do-not-leak"
WEBHOOK_SECRET = "webhook-secret-material-do-not-leak"


def manifest_response(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": 12345,
        "slug": "repo-change-harness-adjudicator",
        "client_id": "Iv1.client",
        "client_secret": CLIENT_SECRET,
        "webhook_secret": WEBHOOK_SECRET,
        "pem": PEM,
        "html_url": "https://github.com/apps/repo-change-harness-adjudicator",
        "owner": {"login": "owner"},
        "permissions": {
            "checks": "write",
            "contents": "read",
            "metadata": "read",
            "pull_requests": "read",
        },
    }
    payload.update(overrides)
    return payload


class FakeTransport:
    def __init__(
        self,
        *,
        response: HttpResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        self.response = response or HttpResponse(201, manifest_response())
        self.error = error
        self.calls: list[tuple[str, str, str | None, object]] = []

    def request(
        self,
        method: str,
        url: str,
        token: str | None,
        payload: object = None,
    ) -> HttpResponse:
        self.calls.append((method, url, token, payload))
        if self.error is not None:
            raise self.error
        return self.response


class FakeInspector:
    def __init__(
        self,
        permissions: dict[str, str] | None = None,
        *,
        repositories: tuple[str, ...] = ("owner/repo",),
        selection: str | None = "selected",
    ) -> None:
        self.permissions = permissions or dict(ADJUDICATOR_APP_PERMISSIONS)
        self.repositories = repositories
        self.selection = selection
        self.calls: list[str] = []

    def inspect(self, installation_id: str) -> InstallationAccess:
        self.calls.append(installation_id)
        return InstallationAccess(
            permissions=self.permissions,
            repository_selection=self.selection,
            repositories=self.repositories,
        )


class FakeAdmin:
    def __init__(self, *, result: bool = True) -> None:
        self.result = result
        self.deleted: list[str] = []

    def delete_installation(self, installation_id: str) -> bool:
        self.deleted.append(installation_id)
        return self.result


class FailingStore(MemorySecretStore):
    def __init__(self, fail_on: int) -> None:
        super().__init__()
        self.fail_on = fail_on
        self.calls = 0

    def store(self, reference: SecretReference, material: str) -> None:
        self.calls += 1
        if self.calls == self.fail_on:
            raise RuntimeError("store unavailable")
        super().store(reference, material)


def identity_request(role: str = "adjudicator", **overrides: object) -> IdentityRequest:
    values: dict[str, object] = {
        "role": role,
        "repository": "owner/repo",
        "redirect_uri": REDIRECT,
    }
    values.update(overrides)
    return IdentityRequest(**values)


def provisioner(
    *,
    transport: FakeTransport | None = None,
    inspector: FakeInspector | None = None,
    admin: FakeAdmin | None = None,
    secrets: MemorySecretStore | None = None,
    clock=None,
    ttl_seconds: int = 900,
) -> tuple[GitHubIdentityProvisioner, MemorySecretStore, FakeTransport]:
    fake_transport = transport or FakeTransport()
    store = secrets if secrets is not None else MemorySecretStore()
    client = GitHubIdentityProvisioner(
        secrets=store,
        transport=fake_transport,
        inspector=inspector,
        admin=admin,
        clock=clock,
        ttl_seconds=ttl_seconds,
    )
    return client, store, fake_transport


class ManifestTests(unittest.TestCase):
    def test_role_manifests_keep_checks_and_contents_apart(self) -> None:
        adjudicator = build_github_manifest(
            "adjudicator", identity_request("adjudicator"), state="s" * 32
        )
        merger = build_github_manifest(
            "merger", identity_request("merger"), state="s" * 32
        )
        self.assertEqual(dict(adjudicator.permissions), dict(ADJUDICATOR_APP_PERMISSIONS))
        self.assertEqual(dict(merger.permissions), dict(MERGER_APP_PERMISSIONS))
        self.assertEqual(adjudicator.permissions["checks"], "write")
        self.assertNotEqual(adjudicator.permissions["contents"], "write")
        self.assertEqual(merger.permissions["contents"], "write")
        self.assertEqual(merger.permissions["checks"], "read")

    def test_permissions_helpers_match_the_manifests(self) -> None:
        self.assertEqual(
            dict(github_permissions_for_role("adjudicator")),
            dict(ADJUDICATOR_APP_PERMISSIONS),
        )
        self.assertEqual(
            dict(github_permissions_for_role("merger")),
            dict(MERGER_APP_PERMISSIONS),
        )

    def test_long_repository_name_is_shortened_below_github_limit(self) -> None:
        request = IdentityRequest(
            role="adjudicator",
            repository="ralf003/PPTForge",
            owner="ralf003",
            owner_kind="user",
            redirect_uri=REDIRECT,
        )
        manifest = build_github_manifest("adjudicator", request, state="s" * 32)
        self.assertLessEqual(len(manifest.name), 34)
        self.assertEqual(manifest.name, "PPTForge-ch-adjudicator")
        payload = manifest.to_payload()
        self.assertEqual(payload["url"], "https://github.com/ralf003/PPTForge")

    def test_manifest_payload_is_prefilled_and_has_no_webhook(self) -> None:
        manifest = build_github_manifest(
            "adjudicator", identity_request("adjudicator"), state="s" * 32
        )
        payload = manifest.to_payload()
        self.assertFalse(payload["public"])
        self.assertEqual(payload["default_events"], [])
        self.assertFalse(payload["request_oauth_on_install"])
        self.assertEqual(
            payload["hook_attributes"],
            {"url": "https://github.com/owner/repo", "active": False},
        )
        self.assertIn("state=" + "s" * 32, manifest.setup_url)

    def test_create_url_encodes_state_and_manifest(self) -> None:
        manifest = build_github_manifest(
            "merger", identity_request("merger"), state="state-value-12345678"
        )
        url = build_manifest_create_url(
            manifest,
            owner=None,
            owner_kind="user",
            state="state-value-12345678",
        )
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        self.assertEqual(parts.path, "/settings/apps/new")
        self.assertEqual(query["state"], ["state-value-12345678"])
        payload = json.loads(query["manifest"][0])
        self.assertEqual(payload["default_permissions"], dict(MERGER_APP_PERMISSIONS))

    def test_organization_create_url_requires_an_owner(self) -> None:
        manifest = build_github_manifest(
            "merger", identity_request("merger"), state="state-value-12345678"
        )
        with self.assertRaises(ValueError):
            build_manifest_create_url(
                manifest,
                owner=None,
                owner_kind="organization",
                state="state-value-12345678",
            )
        url = build_manifest_create_url(
            manifest,
            owner="my-org",
            owner_kind="organization",
            state="state-value-12345678",
        )
        self.assertEqual(
            urlsplit(url).path,
            "/organizations/my-org/settings/apps/new",
        )

    def test_non_loopback_redirect_is_rejected_at_request_validation(self) -> None:
        with self.assertRaises(ValueError):
            IdentityRequest(
                role="adjudicator",
                repository="owner/repo",
                redirect_uri="https://example.com/callback",
            )


class ManifestExchangeTests(unittest.TestCase):
    def test_begin_binds_state_and_pkce_without_returning_material(self) -> None:
        client, _store, _transport = provisioner()
        begun = client.begin(identity_request())
        self.assertEqual(begun.result.status, "consent_pending")
        self.assertIsNotNone(begun.transaction)
        assert begun.transaction is not None
        self.assertEqual(begun.transaction.phase, "manifest")
        self.assertEqual(len(begun.transaction.verifier or ""), 64)
        self.assertNotIn(begun.transaction.verifier or "", repr(begun.transaction))
        self.assertIn("manifest=", begun.result.consent_url or "")

    def test_complete_exchanges_code_and_keeps_secrets_out_of_the_result(self) -> None:
        client, store, transport = provisioner()
        begun = client.begin(identity_request())
        assert begun.transaction is not None
        result = client.complete(
            IdentityCallback(
                state=begun.transaction.state,
                code="manifest-code",
                code_verifier=begun.transaction.verifier,
            )
        )
        self.assertEqual(result.status, "created")
        self.assertEqual(result.installation_id, None)
        self.assertIn("/apps/repo-change-harness-adjudicator/installations/new", result.consent_url or "")
        self.assertEqual(set(result.secret_refs), {"private_key", "client_secret", "webhook_secret"})
        self.assertEqual(
            store.read(result.secret_refs["private_key"]), PEM
        )
        self.assertEqual(
            store.read(result.secret_refs["client_secret"]), CLIENT_SECRET
        )
        self.assertEqual(
            store.read(result.secret_refs["webhook_secret"]), WEBHOOK_SECRET
        )
        serialized = result.to_json()
        for material in (PEM, CLIENT_SECRET, WEBHOOK_SECRET):
            self.assertNotIn(material, serialized)
            self.assertNotIn(material, repr(result))
        self.assertEqual(transport.calls[0][0], "POST")
        self.assertIsNone(transport.calls[0][2])
        self.assertTrue(transport.calls[0][1].endswith("/app-manifests/manifest-code/conversions"))

    def test_conversion_repr_is_redacted(self) -> None:
        conversion = ManifestConversion(
            app_id="1",
            slug="example",
            client_id="client",
            client_secret=CLIENT_SECRET,
            private_key_pem=PEM,
            webhook_secret=WEBHOOK_SECRET,
        )
        rendered = repr(conversion)
        for material in (PEM, CLIENT_SECRET, WEBHOOK_SECRET):
            self.assertNotIn(material, rendered)

    def test_state_mismatch_is_rejected_before_any_exchange(self) -> None:
        client, _store, transport = provisioner()
        client.begin(identity_request())
        with self.assertRaises(ConsentError):
            client.complete(
                IdentityCallback(state="x" * 32, code="code", code_verifier="v" * 64)
            )
        self.assertEqual(transport.calls, [])

    def test_verifier_mismatch_consumes_the_state(self) -> None:
        client, _store, _transport = provisioner()
        begun = client.begin(identity_request())
        assert begun.transaction is not None
        with self.assertRaises(ConsentError):
            client.complete(
                IdentityCallback(
                    state=begun.transaction.state,
                    code="manifest-code",
                    code_verifier="v" * 64,
                )
            )
        with self.assertRaises(ConsentError):
            client.complete(
                IdentityCallback(
                    state=begun.transaction.state,
                    code="manifest-code",
                    code_verifier=begun.transaction.verifier,
                )
            )

    def test_expired_callback_is_rejected(self) -> None:
        now = [1000.0]
        client, _store, _transport = provisioner(
            clock=lambda: now[0], ttl_seconds=10
        )
        begun = client.begin(identity_request())
        assert begun.transaction is not None
        now[0] = 1011.0
        with self.assertRaises(ConsentError):
            client.complete(
                IdentityCallback(
                    state=begun.transaction.state,
                    code="manifest-code",
                    code_verifier=begun.transaction.verifier,
                )
            )

    def test_both_code_and_installation_id_are_rejected(self) -> None:
        client, _store, _transport = provisioner()
        begun = client.begin(identity_request())
        assert begun.transaction is not None
        with self.assertRaises(SafeIdentityError):
            client.complete(
                IdentityCallback(
                    state=begun.transaction.state,
                    code="manifest-code",
                    code_verifier=begun.transaction.verifier,
                    installation_id="42",
                )
            )

    def test_transport_failure_is_a_safe_result(self) -> None:
        client, store, _transport = provisioner(
            transport=FakeTransport(error=TransportError("network down"))
        )
        begun = client.begin(identity_request())
        assert begun.transaction is not None
        result = client.complete(
            IdentityCallback(
                state=begun.transaction.state,
                code="manifest-code",
                code_verifier=begun.transaction.verifier,
            )
        )
        self.assertEqual(result.status, "error")
        self.assertIn("could not be completed", " ".join(result.blockers))
        self.assertEqual(len(store), 0)

    def test_secret_store_failure_rolls_back_earlier_writes(self) -> None:
        store = FailingStore(fail_on=2)
        client, _store, _transport = provisioner(secrets=store)
        begun = client.begin(identity_request())
        assert begun.transaction is not None
        result = client.complete(
            IdentityCallback(
                state=begun.transaction.state,
                code="manifest-code",
                code_verifier=begun.transaction.verifier,
            )
        )
        self.assertEqual(result.status, "error")
        self.assertIn("rolled back", " ".join(result.blockers))
        self.assertEqual(len(store), 0)
        self.assertEqual(dict(result.secret_refs), {})

    def test_error_callback_returns_a_safe_error(self) -> None:
        client, _store, _transport = provisioner()
        begun = client.begin(identity_request())
        assert begun.transaction is not None
        result = client.complete(
            IdentityCallback(
                state=begun.transaction.state,
                code_verifier=begun.transaction.verifier,
                error="access_denied",
            )
        )
        self.assertEqual(result.status, "error")
        self.assertIn("access_denied", " ".join(result.blockers))


class InstallationTests(unittest.TestCase):
    def begun_created(self, role: str = "adjudicator", **kwargs):
        inspector = kwargs.pop("inspector", FakeInspector())
        client, store, transport = provisioner(inspector=inspector, **kwargs)
        begun = client.begin(identity_request(role))
        assert begun.transaction is not None
        created = client.complete(
            IdentityCallback(
                state=begun.transaction.state,
                code="manifest-code",
                code_verifier=begun.transaction.verifier,
            )
        )
        self.assertEqual(created.status, "created")
        return client, store, inspector, begun.transaction

    def test_install_callback_verifies_permissions(self) -> None:
        client, _store, inspector, transaction = self.begun_created()
        verified = client.complete(
            IdentityCallback(
                state=transaction.state,
                installation_id="98765",
                setup_action="install",
            )
        )
        self.assertEqual(verified.status, "verified")
        self.assertEqual(verified.installation_id, "98765")
        self.assertEqual(inspector.calls, ["98765"])
        self.assertEqual(verified.metadata["permission_check"], "verified")
        self.assertEqual(verified.metadata["repository_selection"], "selected")

    def test_install_without_inspector_stays_installed(self) -> None:
        client, _store, _transport = provisioner()
        begun = client.begin(identity_request())
        assert begun.transaction is not None
        client.complete(
            IdentityCallback(
                state=begun.transaction.state,
                code="manifest-code",
                code_verifier=begun.transaction.verifier,
            )
        )
        installed = client.complete(
            IdentityCallback(
                state=begun.transaction.state,
                installation_id="98765",
                setup_action="install",
            )
        )
        self.assertEqual(installed.status, "installed")
        self.assertIn("inspector", " ".join(installed.blockers))

    def test_verify_detects_missing_merge_authority(self) -> None:
        inspector = FakeInspector(
            {
                "checks": "read",
                "contents": "read",
                "metadata": "read",
                "pull_requests": "read",
            }
        )
        client, _store, _inspector, transaction = self.begun_created(
            role="merger", inspector=inspector
        )
        result = client.complete(
            IdentityCallback(
                state=transaction.state,
                installation_id="98765",
                setup_action="install",
            )
        )
        self.assertEqual(result.status, "error")
        self.assertIn("merge", " ".join(result.blockers))

    def test_verify_detects_overbroad_adjudicator_permissions(self) -> None:
        inspector = FakeInspector(
            {
                "checks": "write",
                "contents": "write",
                "metadata": "read",
                "pull_requests": "write",
            }
        )
        client, _store, _inspector, transaction = self.begun_created(
            inspector=inspector
        )
        result = client.complete(
            IdentityCallback(
                state=transaction.state,
                installation_id="98765",
                setup_action="install",
            )
        )
        self.assertEqual(result.status, "error")
        self.assertIn("overbroad", " ".join(result.blockers))

    def test_verify_rejects_a_installation_for_another_repository(self) -> None:
        inspector = FakeInspector(repositories=("other/repo",))
        client, _store, _inspector, transaction = self.begun_created(
            inspector=inspector
        )
        result = client.complete(
            IdentityCallback(
                state=transaction.state,
                installation_id="98765",
                setup_action="install",
            )
        )
        self.assertEqual(result.status, "error")
        self.assertIn("target repository", " ".join(result.blockers))

    def test_revoke_deletes_secrets_and_the_installation(self) -> None:
        admin = FakeAdmin()
        client, store, _inspector, transaction = self.begun_created(admin=admin)
        verified = client.complete(
            IdentityCallback(
                state=transaction.state,
                installation_id="98765",
                setup_action="install",
            )
        )
        revoked = client.revoke(verified)
        self.assertEqual(revoked.status, "missing")
        self.assertEqual(revoked.metadata["revoked"], True)
        self.assertEqual(admin.deleted, ["98765"])
        self.assertEqual(len(store), 0)
        self.assertEqual(revoked.installation_id, None)

    def test_revoke_without_admin_reports_a_manual_blocker(self) -> None:
        client, store, _inspector, transaction = self.begun_created()
        verified = client.complete(
            IdentityCallback(
                state=transaction.state,
                installation_id="98765",
                setup_action="install",
            )
        )
        revoked = client.revoke(verified)
        self.assertEqual(revoked.status, "error")
        self.assertIn("manually", " ".join(revoked.blockers))
        self.assertEqual(len(store), 0)


class CapabilityAndGrantTests(unittest.TestCase):
    def test_github_capabilities_do_not_claim_install_automation(self) -> None:
        self.assertFalse(GITHUB_CAPABILITIES.install_automation)
        self.assertTrue(GITHUB_CAPABILITIES.manifest_flow)
        self.assertEqual(GITHUB_CAPABILITIES.live_support, "implemented_unverified")
        self.assertTrue(any("no API" in item for item in GITHUB_CAPABILITIES.limitations))

    def test_github_grants_map_the_two_write_scopes_to_the_two_roles(self) -> None:
        adjudicator = {
            grant.capability: grant.level
            for grant in github_grants(dict(ADJUDICATOR_APP_PERMISSIONS))
        }
        merger = {
            grant.capability: grant.level
            for grant in github_grants(dict(MERGER_APP_PERMISSIONS))
        }
        self.assertEqual(adjudicator["publish_verdict"], "write")
        self.assertEqual(adjudicator["write_contents"], "none")
        self.assertEqual(adjudicator["merge"], "none")
        self.assertEqual(merger["merge"], "write")
        self.assertEqual(merger["write_contents"], "write")
        self.assertEqual(merger["publish_verdict"], "read")
        self.assertEqual(merger["read_contents"], "read")
        assessment = MERGER_PROFILE.check(
            [
                grant
                for grant in github_grants(dict(MERGER_APP_PERMISSIONS))
            ]
        )
        self.assertTrue(assessment.ok, assessment.blockers())


if __name__ == "__main__":
    unittest.main()
