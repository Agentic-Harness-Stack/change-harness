from __future__ import annotations

import unittest

from change_harness.hosts.gerrit_identity import (
    GERRIT_CAPABILITIES,
    GERRIT_ROLE_CONTRACTS,
    GerritIdentityError,
    GerritIdentityProvisioner,
    GerritRoleContract,
)
from change_harness.hosts.gitlab_identity import (
    GITLAB_CAPABILITIES,
    GITLAB_MANUAL_STEPS,
    GITLAB_ROLE_CONTRACTS,
    GitLabIdentityError,
    GitLabIdentityProvisioner,
    GitLabRoleContract,
)
from change_harness.hosts.identity import (
    IdentityCallback,
    IdentityRequest,
    IdentityResult,
    SecretReference,
)


def identity_request(role: str, host: str = "gitlab") -> IdentityRequest:
    return IdentityRequest(
        role=role,
        repository="group/project",
        owner="group",
        owner_kind="group" if host == "gitlab" else "project",
    )


class GitLabContractTests(unittest.TestCase):
    def test_role_contracts_keep_status_and_merge_authority_apart(self) -> None:
        adjudicator = GITLAB_ROLE_CONTRACTS["adjudicator"]
        merger = GITLAB_ROLE_CONTRACTS["merger"]
        self.assertTrue(adjudicator.can_publish_status)
        self.assertFalse(adjudicator.can_merge)
        self.assertFalse(merger.can_publish_status)
        self.assertTrue(merger.can_merge)
        self.assertEqual(adjudicator.access_level, "developer")
        self.assertEqual(merger.access_level, "maintainer")
        self.assertIn("api", adjudicator.scopes)
        self.assertIn("api", merger.scopes)

    def test_impossible_role_contracts_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            GitLabRoleContract(
                role="adjudicator",
                access_level="maintainer",
                scopes=("api",),
                can_publish_status=True,
                can_merge=True,
            )
        with self.assertRaises(ValueError):
            GitLabRoleContract(
                role="merger",
                access_level="maintainer",
                scopes=("api",),
                can_publish_status=True,
                can_merge=True,
            )

    def test_capabilities_are_honest_about_contract_only_support(self) -> None:
        self.assertEqual(GITLAB_CAPABILITIES.live_support, "contract_only")
        self.assertFalse(GITLAB_CAPABILITIES.manifest_flow)
        self.assertFalse(GITLAB_CAPABILITIES.install_automation)
        self.assertFalse(GITLAB_CAPABILITIES.permission_verification)
        self.assertTrue(
            any("scopes" in limitation for limitation in GITLAB_CAPABILITIES.limitations)
        )

    def test_begin_returns_the_manual_plan_without_a_consent_url(self) -> None:
        client = GitLabIdentityProvisioner()
        begun = client.begin(identity_request("adjudicator"))
        self.assertEqual(begun.result.status, "consent_pending")
        self.assertIsNone(begun.transaction)
        self.assertIsNone(begun.result.consent_url)
        self.assertEqual(begun.result.metadata["access_level"], "developer")
        self.assertEqual(begun.result.metadata["verdict_surface"], "commit_status")
        self.assertEqual(begun.result.metadata["protected_variables_required"], True)
        self.assertTrue(
            set(GITLAB_MANUAL_STEPS).issubset(set(begun.result.blockers))
        )
        self.assertTrue(
            any("not implemented" in blocker for blocker in begun.result.blockers)
        )

    def test_no_manifest_or_install_flow_is_exposed(self) -> None:
        client = GitLabIdentityProvisioner()
        self.assertFalse(hasattr(client, "manifest"))
        self.assertFalse(hasattr(client, "build_manifest"))
        with self.assertRaises(GitLabIdentityError):
            client.complete(IdentityCallback(state="s" * 32))

    def test_verify_and_revoke_are_contract_only(self) -> None:
        client = GitLabIdentityProvisioner()
        identity = IdentityResult(
            role="merger",
            host="gitlab",
            status="installed",
            secret_refs={
                "access_token": SecretReference("local", "gitlab/merger/token")
            },
        )
        verified = client.verify(identity)
        self.assertEqual(verified.status, "error")
        self.assertIn("contract-only", " ".join(verified.blockers))
        revoked = client.revoke(identity)
        self.assertEqual(revoked.status, "error")
        self.assertIn("revoke", " ".join(revoked.blockers))

    def test_secret_reference_is_host_scoped_and_non_secret(self) -> None:
        client = GitLabIdentityProvisioner()
        reference = client.secret_reference(
            "adjudicator", "group/project", "access-token"
        )
        self.assertEqual(reference.backend, "local")
        self.assertEqual(
            reference.name, "gitlab/adjudicator/group-project/access-token"
        )


class GerritContractTests(unittest.TestCase):
    def test_role_contracts_keep_verified_and_submit_apart(self) -> None:
        adjudicator = GERRIT_ROLE_CONTRACTS["adjudicator"]
        merger = GERRIT_ROLE_CONTRACTS["merger"]
        self.assertTrue(adjudicator.may_vote_verified)
        self.assertFalse(adjudicator.may_submit)
        self.assertFalse(merger.may_vote_verified)
        self.assertTrue(merger.may_submit)
        self.assertEqual(
            adjudicator.credential_kind,
            "http_password_or_service_account_token",
        )

    def test_impossible_gerrit_role_contracts_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            GerritRoleContract(
                role="adjudicator",
                credential_kind="http_password",
                may_vote_verified=True,
                may_submit=True,
            )
        with self.assertRaises(ValueError):
            GerritRoleContract(
                role="merger",
                credential_kind="http_password",
                may_vote_verified=True,
                may_submit=True,
            )

    def test_gerrit_is_marked_unsupported(self) -> None:
        self.assertEqual(GERRIT_CAPABILITIES.live_support, "unsupported")
        self.assertFalse(GERRIT_CAPABILITIES.manifest_flow)
        self.assertFalse(GERRIT_CAPABILITIES.install_automation)
        self.assertFalse(GERRIT_CAPABILITIES.permission_verification)
        self.assertTrue(
            any("not implemented" in item for item in GERRIT_CAPABILITIES.limitations)
        )

    def test_begin_reports_unsupported_without_a_fake_consent_url(self) -> None:
        client = GerritIdentityProvisioner()
        begun = client.begin(identity_request("merger", host="gerrit"))
        self.assertEqual(begun.result.status, "error")
        self.assertIsNone(begun.transaction)
        self.assertIsNone(begun.result.consent_url)
        self.assertTrue(
            any("not implemented" in blocker for blocker in begun.result.blockers)
        )
        self.assertFalse(hasattr(client, "manifest"))
        self.assertFalse(hasattr(client, "build_manifest"))

    def test_complete_verify_and_revoke_are_unsupported(self) -> None:
        client = GerritIdentityProvisioner()
        with self.assertRaises(GerritIdentityError):
            client.complete(IdentityCallback(state="s" * 32))
        identity = IdentityResult(role="adjudicator", host="gerrit", status="error")
        self.assertEqual(client.verify(identity).status, "error")
        revoked = client.revoke(identity)
        self.assertEqual(revoked.status, "error")
        self.assertIn("unsupported", " ".join(revoked.blockers))


if __name__ == "__main__":
    unittest.main()
