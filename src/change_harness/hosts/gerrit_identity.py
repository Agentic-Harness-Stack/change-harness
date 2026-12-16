"""Gerrit identity contract.

Gerrit has no App or install flow. An identity is a service account with HTTP
credentials (or an HTTP password token) that can vote the ``Verified`` label and
comment on a change. Submit authority belongs to a separate merger account or
group permission.

This adapter is *unsupported* at this HEAD: it exposes the contract and role
profiles, and every operation says so instead of fabricating a manifest or
consent URL.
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
    role_profile,
)

GERRIT_ROLE_CONTRACT_SCHEMA = "change-harness/gerrit-identity-contract/v0.1"


@dataclass(frozen=True)
class GerritRoleContract:
    """The credentials and labels one Gerrit identity needs."""

    role: str
    credential_kind: str
    may_vote_verified: bool
    may_submit: bool
    enforcement: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        profile = role_profile(self.role)
        object.__setattr__(self, "role", profile.role)
        if not isinstance(self.credential_kind, str) or not self.credential_kind.strip():
            raise ValueError("credential_kind must be a non-empty string")
        if not isinstance(self.may_vote_verified, bool):
            raise ValueError("may_vote_verified must be a bool")
        if not isinstance(self.may_submit, bool):
            raise ValueError("may_submit must be a bool")
        if self.role == "adjudicator" and self.may_submit:
            raise ValueError("the adjudicator contract must not allow submit")
        if self.role == "merger" and self.may_vote_verified:
            raise ValueError("the merger contract must not vote Verified")

    def to_dict(self) -> dict[str, object]:
        return {
            "role": self.role,
            "credential_kind": self.credential_kind,
            "may_vote_verified": self.may_vote_verified,
            "may_submit": self.may_submit,
            "enforcement": list(self.enforcement),
            "limitations": list(self.limitations),
        }


GERRIT_ROLE_CONTRACTS = MappingProxyType(
    {
        "adjudicator": GerritRoleContract(
            role="adjudicator",
            credential_kind="http_password_or_service_account_token",
            may_vote_verified=True,
            may_submit=False,
            enforcement=(
                "Adjudicator account votes the Verified label and comments.",
                "Submit permission is granted to a separate merger account/group.",
            ),
            limitations=(
                "Gerrit label permissions depend on the project's access rules; "
                "the adapter cannot verify them without a live API implementation.",
            ),
        ),
        "merger": GerritRoleContract(
            role="merger",
            credential_kind="http_password_or_service_account_token",
            may_vote_verified=False,
            may_submit=True,
            enforcement=(
                "Merger account has Submit permission on the target branch.",
                "The merger account is not a member of the Verified voter group.",
            ),
            limitations=(
                "Gerrit has no checks:write/contents:write split; separation is "
                "enforced by project access rules and separate accounts.",
            ),
        ),
    }
)

GERRIT_CAPABILITIES = HostCapabilities(
    host="gerrit",
    identity_kind="service_account_http_credentials",
    manifest_flow=False,
    install_automation=False,
    permission_verification=False,
    revocation=False,
    live_support="unsupported",
    limitations=(
        "Gerrit identity provisioning is not implemented at this HEAD.",
        "There is no App manifest, install flow, or token exchange to automate.",
        "The target shape is a service account plus HTTP credentials and "
        "Verified/Submit label permissions.",
    ),
)


class GerritIdentityError(SafeIdentityError):
    """A safe Gerrit identity-contract failure."""


class GerritIdentityProvisioner:
    """Unsupported Gerrit adapter that never fakes an App or consent flow."""

    host = "gerrit"
    capabilities = GERRIT_CAPABILITIES

    def role_profile(self, role: str) -> RoleProfile:
        return role_profile(role)

    def role_contract(self, role: str) -> GerritRoleContract:
        return GERRIT_ROLE_CONTRACTS[role_profile(role).role]

    def begin(self, request: IdentityRequest) -> BeginIdentity:
        if not isinstance(request, IdentityRequest):
            raise ValueError("request must be an IdentityRequest")
        contract = self.role_contract(request.role)
        metadata: dict[str, MetadataValue] = {
            "identity_kind": "service_account_http_credentials",
            "repository": request.repository,
            "credential_kind": contract.credential_kind,
            "may_vote_verified": contract.may_vote_verified,
            "may_submit": contract.may_submit,
            "live_support": self.capabilities.live_support,
        }
        result = IdentityResult(
            role=request.role,
            host=self.host,
            status="error",
            metadata=metadata,
            permissions=role_profile(request.role).required,
            callback_url=request.redirect_uri,
            blockers=(
                "Gerrit identity provisioning is not implemented at this HEAD",
                "There is no Gerrit App manifest or install callback; this "
                "adapter only records the service-account contract.",
            ),
        )
        return BeginIdentity(result=result, transaction=None)

    def complete(self, callback: IdentityCallback) -> IdentityResult:
        raise GerritIdentityError(
            "Gerrit has no manifest or installation callback; no fake consent "
            "flow is available"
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
            blockers=(
                "Gerrit credential and label verification is unsupported at this HEAD",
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
                "Gerrit credential revocation is unsupported; revoke the HTTP "
                "credential in Gerrit and delete the secret reference manually",
            ),
        )


__all__ = [
    "GERRIT_CAPABILITIES",
    "GERRIT_ROLE_CONTRACTS",
    "GERRIT_ROLE_CONTRACT_SCHEMA",
    "GerritIdentityError",
    "GerritIdentityProvisioner",
    "GerritRoleContract",
]
