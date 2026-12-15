# Page audit: docs/design/hosts/identity-provisioner.md

Base: `8e426fa98acdb3d1fb48dc30cf7a6f248d603340`
Lifecycle: current (GitHub implemented offline, GitLab contract-only, Gerrit unsupported)
Audit state: page-first audit pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| I1 | "GitHub App Manifest provisioning is implemented offline" | implementation | current | `src/change_harness/hosts/github_identity.py`; `tests/unit/hosts/test_github_identity_provisioner.py` | verified | No live github.com run is claimed. |
| I2 | "The result schema is `change-harness/host-identity/v0.1`" | contract | current | `SCHEMA` in `hosts/identity.py`; `IdentityResult.to_dict` | verified | Schema has no raw-secret field. |
| I3 | "The create URL and install URL carry an unguessable one-time state" | security | current | `new_consent_transaction`; `MemoryConsentStore.consume`; `build_github_manifest` setup URL | verified | State is consume-once and TTL-bound. |
| I4 | "Redirects are loopback-only" | security | current | `validate_loopback_redirect`; `IdentityRequest`; manifest validation | verified | `https` and public hosts are rejected. |
| I5 | "GitHub does not provide an endpoint that installs an App" | platform limit | current | Adapter stops at `created`; `install_automation=False`; result blocker | verified | Human click remains. |
| I6 | "Permission verification depends on an injected signer/installation-token inspector" | architecture | current | `InstallationInspector`; `GitHubIdentityProvisioner.verify` | verified | Without inspector the status stays `installed`. |
| I7 | "GitLab token scopes are broad; separation requires distinct bots/roles/protected branches" | limitation | current | `GITLAB_ROLE_CONTRACTS`; `GITLAB_CAPABILITIES.limitations` | verified | Contract-only, not a live verification. |
| I8 | "Gerrit every operation reports unsupported" | implementation | current | `GerritIdentityProvisioner`; `GERRIT_CAPABILITIES.live_support` | verified | No manifest/install flow exists. |

## Findings

- The page is a current implementation/contract page, not a live rollout claim.
  GitHub is deliberately `implemented_unverified`; GitLab is contract-only;
  Gerrit is unsupported.
- The local console identity wizard remains unchanged; this page documents the
  backend/domain layer only.
- The install click, App registration deletion, and production HSM/KMS custody
  remain outside this implementation.

## Proposed disposition

- `drift_type`: none for the stated current/contract labels.
- `design_disposition`: keep-current; live rollout requires the security review
  and signer path from ADR 0044.
- `repair_target`: none.
