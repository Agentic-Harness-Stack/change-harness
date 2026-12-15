# Page audit: docs/adr/0051-host-identity-provisioner.md

Base: `8e426fa98acdb3d1fb48dc30cf7a6f248d603340`
Lifecycle: current (implementation partial: GitHub implemented offline, GitLab contract-only, Gerrit unsupported)
Audit state: page-first audit pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| A1 | "GitHub App Manifest adapter implemented offline" | implementation | current | `src/change_harness/hosts/github_identity.py`; `tests/unit/hosts/test_github_identity_provisioner.py` | verified | Named "offline" because no live network test exists. |
| A2 | "Installation still requires a human click" | platform limit | current | `GITHUB_CAPABILITIES.install_automation == False`; result blocker in `GitHubIdentityProvisioner._complete_manifest` | verified | Not a defect; GitHub exposes no install endpoint. |
| A3 | "GitLab contract-only; Gerrit unsupported" | implementation | current | `GITLAB_CAPABILITIES.live_support == "contract_only"`; `GERRIT_CAPABILITIES.live_support == "unsupported"` | verified | Adapters return manual plans/errors, not live API calls. |
| A4 | "Result schema carries secret references only" | security | current | `IdentityResult` metadata validation and `to_dict`; secret values live in `SecretStore` | verified | No raw key or token field exists. |
| A5 | "No private key or token is returned by the adapter" | security | current | `ManifestConversion` has `repr=False` secret fields; result construction receives references | verified | Unit tests assert PEM/token absence from JSON/repr. |

## Findings

- The ADR deliberately labels GitHub `implemented_unverified` in the adapter
  capability descriptor; this page should not be read as a live claim.
- GitLab and Gerrit limitations are contract statements, not implementation
  claims. No live API call exists.
- The install click and App registration deletion remain manual platform steps;
  the ADR does not claim otherwise.

## Proposed disposition

- `drift_type`: none for the stated partial/current labels.
- `design_disposition`: evaluate-design; owner decision on live rollout remains
  separate from this implementation.
- `repair_target`: none.
