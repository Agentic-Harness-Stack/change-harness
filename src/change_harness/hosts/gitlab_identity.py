"""GitLab identity contract.

GitLab has no GitHub App Manifest equivalent. A bot/service account is granted
a project or group access token, the token is stored in a protected variable or
secret manager, and a webhook drives change observation. Verdict publication is
a commit status; merge authority is a separate token and bot identity.

This adapter is deliberately *contract-only* at this HEAD. It returns the
manual provisioning plan and capability limitations instead of pretending a
live consent flow exists. No host API call is made.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

from .identity import (
    BeginIdentity,
    HostCapabilities,
    IdentityCallback,
    IdentityRequest,
    IdentityResult,
    MetadataValue,
    RoleProfile,
    SafeIdentityError,
    SecretReference,
    role_profile,
)

GITLAB_ROLE_CONTRACT_SCHEMA = "change-harness/gitlab-identity-contract/v0.1"

GITLAB_MANUAL_STEPS = (
    "Create a dedicated bot or service account; do not reuse a human account.",
    "Create a project or group access token with the api scope for that bot.",
    "Store the token as a protected variable or in the deployment secret manager.",
    "Configure the merge-request webhook and its signing token.",
    "Grant the adjudicator commit-status authority only; keep merge rights on "
    "a separate merger bot and protected-branch role.",
)


@dataclass(frozen=True)
class GitLabRoleContract:
    """The role/access model GitLab requires for one identity."""

    role: str
    access_level: str
    scopes: tuple[str, ...]
    can_publish_status: bool
    can_merge: bool
    enforcement: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        profile = role_profile(self.role)
        object.__setattr__(self, "role", profile.role)
        if not isinstance(self.access_level, str) or not self.access_level.strip():
            raise ValueError("access_level must be a non-empty string")
        if not self.scopes:
            raise ValueError("scopes must not be empty")
        for scope in self.scopes:
            if not isinstance(scope, str) or not scope.strip():
                raise ValueError("scopes must be non-empty strings")
        if not isinstance(self.can_publish_status, bool):
            raise ValueError("can_publish_status must be a bool")
        if not isinstance(self.can_merge, bool):
            raise ValueError("can_merge must be a bool")
        if self.role == "adjudicator" and self.can_merge:
            raise ValueError("the adjudicator contract must not allow merge")
        if self.role == "merger" and self.can_publish_status:
            raise ValueError("the merger contract must not publish statuses")

    def to_dict(self) -> dict[str, object]:
        return {
            "role": self.role,
            "access_level": self.access_level,
            "scopes": list(self.scopes),
            "can_publish_status": self.can_publish_status,
            "can_merge": self.can_merge,
            "enforcement": list(self.enforcement),
            "limitations": list(self.limitations),
        }


GITLAB_ROLE_CONTRACTS = MappingProxyType(
    {
        "adjudicator": GitLabRoleContract(
            role="adjudicator",
            access_level="developer",
            scopes=("api",),
            can_publish_status=True,
            can_merge=False,
            enforcement=(
                "Protected branch: only maintainers may merge.",
                "Separate adjudicator bot without maintainer access.",
                "Commit status API for change-harness/verdict.",
            ),
            limitations=(
                "GitLab token scopes are broad; the api scope can also merge "
                "where the bot has merge rights.",
                "Verdict-vs-merge separation is enforced by bot identity, role, "
                "and protected branches, not by token scope.",
            ),
        ),
        "merger": GitLabRoleContract(
            role="merger",
            access_level="maintainer",
            scopes=("api",),
            can_publish_status=False,
            can_merge=True,
            enforcement=(
                "Separate merger bot with maintainer/protected-branch rights.",
                "The merger bot is not given the status publisher workflow.",
            ),
            limitations=(
                "GitLab does not provide a checks:write-vs-contents:write split "
                "inside one token; both capabilities share the api scope.",
                "A compromised merger token may call the commit-status API unless "
                "the bot is not a member of the status publisher group.",
            ),
        ),
    }
)

GITLAB_CAPABILITIES = HostCapabilities(
    host="gitlab",
    identity_kind="service_account_access_token",
    manifest_flow=False,
    install_automation=False,
    permission_verification=False,
    revocation=False,
    live_support="contract_only",
    limitations=(
        "No live GitLab provisioning API is called at this HEAD; the adapter "
        "returns the manual token/webhook/protected-variable plan.",
        "GitLab has no OAuth App Manifest flow equivalent for this purpose.",
        "Token scopes cannot enforce the adjudicator/merger split by themselves.",
    ),
)


class GitLabIdentityError(SafeIdentityError):
    """A safe GitLab identity-contract failure."""


class GitLabIdentityProvisioner:
    """Contract-only GitLab adapter with explicit capability limits."""

    host = "gitlab"
    capabilities = GITLAB_CAPABILITIES

    def role_profile(self, role: str) -> RoleProfile:
        return role_profile(role)

    def role_contract(self, role: str) -> GitLabRoleContract:
        return GITLAB_ROLE_CONTRACTS[role_profile(role).role]

    def begin(self, request: IdentityRequest) -> BeginIdentity:
        if not isinstance(request, IdentityRequest):
            raise ValueError("request must be an IdentityRequest")
        contract = self.role_contract(request.role)
        metadata: dict[str, MetadataValue] = {
            "identity_kind": "service_account_access_token",
            "repository": request.repository,
            "access_level": contract.access_level,
            "token_scopes": ",".join(contract.scopes),
            "verdict_surface": "commit_status",
            "webhook_required": True,
            "protected_variables_required": True,
            "live_support": self.capabilities.live_support,
        }
        if request.owner is not None:
            metadata["group"] = request.owner
        result = IdentityResult(
            role=request.role,
            host=self.host,
            status="consent_pending",
            metadata=metadata,
            permissions=role_profile(request.role).required,
            callback_url=request.redirect_uri,
            blockers=GITLAB_MANUAL_STEPS
            + ("GitLab live provisioning is not implemented at this HEAD",),
        )
        return BeginIdentity(result=result, transaction=None)

    def complete(self, callback: IdentityCallback) -> IdentityResult:
        raise GitLabIdentityError(
            "GitLab has no manifest or installation callback; provision the "
            "bot token and webhook manually"
        )

    def verify(self, identity: IdentityResult) -> IdentityResult:
        if not isinstance(identity, IdentityResult):
            raise ValueError("identity must be an IdentityResult")
        if identity.host != self.host:
            raise ValueError("identity host does not match this provisioner")
        return IdentityResult(
            role=identity.role,
            host=self.host,
            status="error",
            metadata=dict(identity.metadata),
            secret_refs=identity.secret_refs,
            permissions=identity.permissions,
            installation_id=identity.installation_id,
            blockers=(
                "GitLab token/permission verification is contract-only at this HEAD",
            ),
        )

    def revoke(self, identity: IdentityResult) -> IdentityResult:
        if not isinstance(identity, IdentityResult):
            raise ValueError("identity must be an IdentityResult")
        if identity.host != self.host:
            raise ValueError("identity host does not match this provisioner")
        return IdentityResult(
            role=identity.role,
            host=self.host,
            status="error",
            metadata=dict(identity.metadata),
            secret_refs=identity.secret_refs,
            permissions=identity.permissions,
            blockers=(
                "GitLab token revocation is not implemented; revoke the access "
                "token in GitLab and delete the secret reference manually",
            ),
        )

    def secret_reference(
        self, role: str, repository: str, purpose: str
    ) -> SecretReference:
        """Build a non-secret pointer for a future GitLab credential."""

        from .identity import identity_secret_reference

        return identity_secret_reference(
            self.host, role, repository.replace("/", "-"), purpose
        )


__all__ = [
    "GITLAB_CAPABILITIES",
    "GITLAB_MANUAL_STEPS",
    "GITLAB_ROLE_CONTRACTS",
    "GITLAB_ROLE_CONTRACT_SCHEMA",
    "GitLabIdentityError",
    "GitLabIdentityProvisioner",
    "GitLabRoleContract",
]
