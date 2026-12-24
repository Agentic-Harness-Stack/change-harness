"""Provider-neutral host adapters shared by the core and the control plane.

Each adapter verifies or accepts a host event, normalizes it to the
provider-neutral :class:`~change_harness.hosts.host_contract.HostEvent`, and builds a
provider-specific status request from
:class:`~change_harness.hosts.host_contract.Decision`.  Every adapter requires an
explicit expected repository/project binding and rejects events from any other
host target.  Event adapters are pure: they never call the host API, and this
package imports only the standard library and
:mod:`change_harness.hosts.host_contract`; it never imports the control-plane
service, FastAPI, or a forge SDK.  The pure forge ports and the GitHub/GitLab
forge adapters also live here, next to the event adapters.  Publishing a check,
commit status, or label vote is a separate service action that is not
implemented yet.

The identity provisioners are a separate onboarding boundary in
:mod:`change_harness.hosts.identity`.  ``github_identity`` performs a manifest
exchange through an injected HTTP transport and writes credential material only
through an injected :class:`~change_harness.hosts.identity.SecretStore`.
``gitlab_identity`` and ``gerrit_identity`` expose contract-only or unsupported
capability models; they do not claim a live flow.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from .host_contract import Decision, HostEvent

from . import reviewer_providers
from .ci_binding import (
    CheckRunObservationResult,
    CheckRunObserver,
    CheckRunRecord,
    CiBindingError,
    CiBindingTarget,
    GitHubCheckRunObserver,
    host_ci_support,
)
from .gerrit import (
    GerritHostAdapter,
    GerritObservation,
    GerritWebhookError,
    parse_observation,
)
from .gerrit_events import GerritEventStore, GerritEventStoreError
from .gerrit_forge import (
    GerritCapabilityReport,
    GerritForge,
    GerritForgeError,
    decode_json_response,
    strip_xssi,
)
from .gerrit_identity import (
    GERRIT_CAPABILITIES,
    GerritIdentityError,
    GerritIdentityProvisioner,
)
from .gerrit_poller import GerritPollReport, GerritReconciler
from .gerrit_stream import GerritStreamParser, GerritStreamResult
from .gerrit_preflight import (
    REPORT_SCHEMA as GERRIT_PREFLIGHT_SCHEMA,
    UrllibGerritTransport,
    preflight_document,
)
from .gerrit_remote import (
    GerritRemote,
    GerritRemoteError,
    looks_like_gerrit_remote,
    parse_gerrit_remote,
    parse_gitreview,
    read_gitreview,
    resolve_gerrit_remote,
)
from .github import GitHubHostAdapter, GitHubWebhookError
from .environment_sync import (
    ADMISSION_APP_SECRET_NAMES,
    ADMISSION_ENVIRONMENT,
    ADMISSION_ENVIRONMENT_VARIABLE_NAMES,
    ADMISSION_PROVIDER_SECRET_NAMES,
    ADMISSION_SECRET_NAMES,
    ADMISSION_SIGNING_SECRET_NAMES,
    AdminAuthStatus,
    AdmissionAppIdentity,
    DEFAULT_PROVIDER_SECRET_REFERENCES,
    DEFAULT_PROVIDER_VARIABLE_SETTINGS,
    DEFAULT_SIGNING_SECRET_REFERENCES,
    DeploymentBranchPolicy,
    EnvironmentAdminTransport,
    EnvironmentState,
    EnvironmentSyncError,
    EnvironmentSyncPlan,
    EnvironmentVariableSetting,
    SecretMappingEntry,
    SecretMaterial,
    build_admission_secret_mapping,
    confirm_environment_sync,
    preview_environment_sync,
    resolve_environment_sync_plan,
)
from .github_admin import (
    GhCliGitHubAdminTransport,
    GhCommandResult,
    GhCommandRunner,
    GitHubAdminError,
    SubprocessGhRunner,
)
from .github_identity import (
    GITHUB_CAPABILITIES,
    GitHubAppManifest,
    GitHubIdentityError,
    GitHubIdentityProvisioner,
    build_github_manifest,
)
from .gitlab import GitLabHostAdapter, GitLabWebhookError
from .gitlab_identity import (
    GITLAB_CAPABILITIES,
    GitLabIdentityError,
    GitLabIdentityProvisioner,
)
from .identity import (
    ADJUDICATOR_PROFILE,
    MERGER_PROFILE,
    BeginIdentity,
    ConsentTransaction,
    HostCapabilities,
    HostIdentityProvisioner,
    IdentityCallback,
    IdentityRequest,
    IdentityResult,
    MemoryConsentStore,
    MemorySecretStore,
    PermissionGrant,
    RoleProfile,
    SecretReference,
    SecretStore,
    role_profile,
)
from .webhook import WebhookVerificationError

__all__ = [
    "ADJUDICATOR_PROFILE",
    "ADMISSION_APP_SECRET_NAMES",
    "ADMISSION_ENVIRONMENT",
    "ADMISSION_ENVIRONMENT_VARIABLE_NAMES",
    "ADMISSION_PROVIDER_SECRET_NAMES",
    "ADMISSION_SECRET_NAMES",
    "ADMISSION_SIGNING_SECRET_NAMES",
    "AdminAuthStatus",
    "AdmissionAppIdentity",
    "BeginIdentity",
    "CheckRunObservationResult",
    "CheckRunObserver",
    "CheckRunRecord",
    "CiBindingError",
    "CiBindingTarget",
    "ConsentTransaction",
    "DEFAULT_PROVIDER_SECRET_REFERENCES",
    "DEFAULT_PROVIDER_VARIABLE_SETTINGS",
    "DEFAULT_SIGNING_SECRET_REFERENCES",
    "DeploymentBranchPolicy",
    "EnvironmentAdminTransport",
    "EnvironmentState",
    "EnvironmentSyncError",
    "EnvironmentSyncPlan",
    "EnvironmentVariableSetting",
    "GERRIT_CAPABILITIES",
    "GITHUB_CAPABILITIES",
    "GITLAB_CAPABILITIES",
    "GerritCapabilityReport",
    "GerritEventStore",
    "GerritEventStoreError",
    "GerritForge",
    "GerritForgeError",
    "GerritHostAdapter",
    "GerritIdentityError",
    "GerritIdentityProvisioner",
    "GerritObservation",
    "GERRIT_PREFLIGHT_SCHEMA",
    "GerritPollReport",
    "GerritReconciler",
    "GerritStreamParser",
    "GerritStreamResult",
    "UrllibGerritTransport",
    "preflight_document",
    "GerritRemote",
    "GerritRemoteError",
    "GerritWebhookError",
    "GhCliGitHubAdminTransport",
    "GhCommandResult",
    "GhCommandRunner",
    "GitHubAdminError",
    "GitHubAppManifest",
    "GitHubCheckRunObserver",
    "GitHubHostAdapter",
    "GitHubIdentityError",
    "GitHubIdentityProvisioner",
    "GitHubWebhookError",
    "GitLabHostAdapter",
    "GitLabIdentityError",
    "GitLabIdentityProvisioner",
    "GitLabWebhookError",
    "HostAdapter",
    "HostCapabilities",
    "HostIdentityProvisioner",
    "IdentityCallback",
    "IdentityRequest",
    "IdentityResult",
    "MERGER_PROFILE",
    "MemoryConsentStore",
    "MemorySecretStore",
    "PermissionGrant",
    "RoleProfile",
    "SecretMappingEntry",
    "SecretMaterial",
    "SecretReference",
    "SecretStore",
    "SubprocessGhRunner",
    "WebhookVerificationError",
    "build_admission_secret_mapping",
    "build_github_manifest",
    "host_ci_support",
    "looks_like_gerrit_remote",
    "parse_gerrit_remote",
    "parse_gitreview",
    "parse_observation",
    "read_gitreview",
    "resolve_gerrit_remote",
    "strip_xssi",
    "decode_json_response",
    "confirm_environment_sync",
    "preview_environment_sync",
    "resolve_environment_sync_plan",
    "reviewer_providers",
    "role_profile",
]


class HostAdapter(Protocol):
    """The small surface the service needs from every host adapter."""

    provider: str

    def parse_event(
        self, headers: Mapping[str, str], body: Any
    ) -> HostEvent:
        ...

    def build_status(
        self, event: HostEvent, decision: Decision
    ) -> dict[str, Any]:
        ...
