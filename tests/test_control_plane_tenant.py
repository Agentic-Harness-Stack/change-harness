from __future__ import annotations

import importlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

auth = importlib.import_module("control_plane.auth")
tenants = importlib.import_module("control_plane.tenants")

REPO = "acme/widgets"
PROJECT = "acme/platform/widgets"
TENANT = "tenant-acme"
OPERATOR = "operator-alice"
NOW = 1_700_000_000


def binding(**overrides: object) -> tenants.TenantBinding:
    values: dict[str, object] = {
        "tenant_id": TENANT,
        "provider": "github",
        "repo": REPO,
        "operator_id": OPERATOR,
    }
    values.update(overrides)
    return tenants.TenantBinding(**values)


def session(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "tenant_id": TENANT,
        "operator_id": OPERATOR,
        "provider": "github",
        "exp": NOW + 60,
    }
    values.update(overrides)
    return values


class BindingTests(unittest.TestCase):
    def test_repo_binding_exposes_one_exact_target(self) -> None:
        tenant = binding()
        self.assertEqual(tenant.tenant_id, TENANT)
        self.assertEqual(tenant.provider, "github")
        self.assertEqual(tenant.target, REPO)
        self.assertEqual(tenant.expected_repo, REPO)
        self.assertEqual(tenant.expected_project, REPO)
        self.assertFalse(tenant.is_wildcard)

    def test_project_binding_and_provider_normalization(self) -> None:
        tenant = tenants.TenantBinding(
            tenant_id=TENANT,
            provider="GitLab",
            project=PROJECT,
            operator_id=OPERATOR,
        )
        self.assertEqual(tenant.provider, "gitlab")
        self.assertEqual(tenant.target, PROJECT)

    def test_repo_and_project_must_agree(self) -> None:
        tenant = binding(project=REPO)
        self.assertEqual(tenant.target, REPO)
        with self.assertRaises(tenants.TenantConfigurationError):
            binding(project=PROJECT)

    def test_binding_requires_a_target(self) -> None:
        with self.assertRaises(tenants.TenantConfigurationError):
            tenants.TenantBinding(
                tenant_id=TENANT,
                provider="github",
                operator_id=OPERATOR,
            )

    def test_wildcards_are_rejected_everywhere(self) -> None:
        for overrides in (
            {"tenant_id": "*"},
            {"tenant_id": "tenant-*"},
            {"repo": "acme/*"},
            {"repo": "*"},
            {"operator_id": "operator-?"},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(tenants.TenantConfigurationError):
                    binding(**overrides)

    def test_malformed_targets_are_rejected(self) -> None:
        for target in (
            "/leading",
            "trailing/",
            "double//slash",
            "segment/../escape",
            "./relative",
            "back\\slash",
            "with space/repo",
        ):
            with self.subTest(target=target):
                with self.assertRaises(tenants.TenantConfigurationError):
                    binding(repo=target)

    def test_unknown_provider_is_rejected(self) -> None:
        with self.assertRaises(tenants.TenantConfigurationError):
            binding(provider="unknown-forge")

    def test_from_env(self) -> None:
        tenant = tenants.TenantBinding.from_env(
            {
                "CHANGE_HARNESS_TENANT_ID": TENANT,
                "CHANGE_HARNESS_TENANT_PROVIDER": "github",
                "CHANGE_HARNESS_EXPECTED_REPO": REPO,
                "CHANGE_HARNESS_OPERATOR_ID": OPERATOR,
            }
        )
        self.assertEqual(tenant.tenant_id, TENANT)
        self.assertEqual(tenant.target, REPO)

    def test_missing_tenant_id_is_rejected(self) -> None:
        with self.assertRaises(tenants.TenantConfigurationError):
            binding(tenant_id="")


class AuthorizationTests(unittest.TestCase):
    def test_matching_session_is_authorized(self) -> None:
        tenant = binding()
        self.assertTrue(
            tenant.authorize_session(session(), REPO, now=NOW)
        )

    def test_verified_auth_session_is_accepted(self) -> None:
        oauth = auth.GitHubOAuth(
            auth.GitHubOAuthConfig(
                "client-id", "https://example.test/cb", "state-secret"
            ),
            clock=lambda: NOW,
            random_bytes=lambda length: b"s" * length,
        )
        token = oauth.issue_session(OPERATOR, TENANT)
        verified = oauth.verify_session(token)
        self.assertTrue(
            binding().authorize_session(verified, REPO, now=NOW)
        )

    def test_nested_claims_are_accepted(self) -> None:
        tenant = binding()
        claims = {"claims": session()}
        self.assertTrue(tenant.authorize_session(claims, REPO, now=NOW))

    def test_cross_tenant_is_rejected(self) -> None:
        tenant = binding()
        with self.assertRaises(tenants.CrossTenantError):
            tenant.authorize_session(
                session(tenant_id="tenant-other"), REPO, now=NOW
            )

    def test_cross_repository_is_rejected(self) -> None:
        tenant = binding()
        with self.assertRaises(tenants.RepositoryMismatchError):
            tenant.authorize_session(
                session(), "acme/other", now=NOW
            )

    def test_project_binding_rejects_another_project(self) -> None:
        tenant = tenants.TenantBinding(
            tenant_id=TENANT,
            provider="gitlab",
            project=PROJECT,
            operator_id=OPERATOR,
        )
        with self.assertRaises(tenants.RepositoryMismatchError):
            tenant.authorize_session(
                session(provider="gitlab"),
                "acme/platform/other",
                now=NOW,
            )

    def test_case_mismatch_is_not_a_wildcard_match(self) -> None:
        tenant = binding()
        with self.assertRaises(tenants.RepositoryMismatchError):
            tenant.authorize_session(
                session(), "Acme/Widgets", now=NOW
            )

    def test_operator_mismatch_is_rejected(self) -> None:
        tenant = binding()
        with self.assertRaises(tenants.OperatorMismatchError):
            tenant.authorize_session(
                session(operator_id="operator-bob"), REPO, now=NOW
            )

    def test_provider_mismatch_is_rejected(self) -> None:
        tenant = binding()
        with self.assertRaises(tenants.ProviderMismatchError):
            tenant.authorize_session(
                session(provider="gitlab"), REPO, now=NOW
            )

    def test_missing_tenant_or_operator_is_rejected(self) -> None:
        tenant = binding()
        with self.assertRaises(tenants.TenantSessionError):
            tenant.authorize_session({"operator_id": OPERATOR}, REPO, now=NOW)
        with self.assertRaises(tenants.TenantSessionError):
            tenant.authorize_session({"tenant_id": TENANT}, REPO, now=NOW)

    def test_wildcard_session_claim_is_rejected(self) -> None:
        tenant = binding()
        with self.assertRaises(tenants.TenantAuthorizationError):
            tenant.authorize_session(
                session(tenant_id="*"), REPO, now=NOW
            )

    def test_expired_session_is_rejected(self) -> None:
        tenant = binding()
        with self.assertRaises(tenants.SessionExpiredError):
            tenant.authorize_session(session(exp=NOW), REPO, now=NOW)

    def test_wildcard_required_repo_is_rejected(self) -> None:
        tenant = binding()
        with self.assertRaises(tenants.TenantConfigurationError):
            tenant.authorize_session(session(), "acme/*", now=NOW)
        self.assertFalse(tenant.matches_target("*"))

    def test_required_repo_must_be_present(self) -> None:
        tenant = binding()
        with self.assertRaises(tenants.RepositoryMismatchError):
            tenant.authorize_session(session(), None, now=NOW)

    def test_authorizer_wrapper(self) -> None:
        authorizer = tenants.SingleTenantAuthorizer(binding())
        self.assertTrue(
            authorizer.authorize_session(session(), REPO, now=NOW)
        )

    def test_module_level_authorize_forms(self) -> None:
        tenant = binding()
        claims = session()
        self.assertTrue(
            tenants.authorize_session(claims, REPO, binding=tenant, now=NOW)
        )
        self.assertTrue(
            tenants.authorize_session(tenant, claims, REPO, now=NOW)
        )
        self.assertTrue(
            tenants.authorize_session(claims, REPO, tenant, now=NOW)
        )
        with self.assertRaises(tenants.TenantConfigurationError):
            tenants.authorize_session(claims, REPO, now=NOW)

    def test_no_secret_material_is_echoed(self) -> None:
        tenant = binding()
        token = "session-token-canary-value"
        with self.assertRaises(tenants.CrossTenantError) as caught:
            tenant.authorize_session(
                session(tenant_id="tenant-other", token=token),
                REPO,
                now=NOW,
            )
        self.assertNotIn(token, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
