# Page audit: docs/design/architecture/factory-product-consumer.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (current boundary + managed final-state target)
Audit state: claims-extracted
Doc reader: Kilo (batch1-doc-3, group 3)
Code verifier: unassigned

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C1 | "Status: active product boundary (2026-12-08)." (L3) | status/date | current | docs metadata | — | pending | — |
| C2 | "Managed mode is the final-state target (ADR 0041/0044), not live in v0.1" (L5) | capability status | target + current | `services/`, control-plane code | — | pending | Two claims: target mode and current non-live status. |
| C3 | "the reference repository remains the R0-only factory" (L5-6) | live status/risk | current | repository ruleset, `root/` | — | pending | R0 only. |
| C4 | "There is no managed reviewer pool in either the current or target model." (L6-7) | authority/scope | current + target | product boundary | — | pending | — |
| C5 | "`change-harness` is developed as a factory, released as a product, and consumed as an independent deployment. The three modes have different trust rules." (L9-10) | behavior/authority | current | product boundary; release/deploy code | — | pending | Count: three modes. |
| C6 | "Consumer operator ... yes ... install/connect, choose repo, configure reviewers/grant, create root, enable checks" (L18) | role/authority | current | `src/change_harness/cli/onboard.py`, `src/change_harness/local_ui/` | — | pending | Five responsibilities. |
| C7 | "Reviewer / author ... no ... produce attestations and changes; receive verdicts" (L19) | role/authority | current | admission, attestations | — | pending | — |
| C8 | "Change-harness maintainer ... managed service only ... operate the official App/control-plane" (L20) | role/authority | target | managed service | — | pending | Managed service is target, so role is target-dependent. |
| C9 | "Self-hosted platform admin ... advanced deployment only ... run the control-plane and host adapters" (L21) | role/authority | current | control-plane image, host adapters | — | pending | — |
| C10 | "There is no separate 'ordinary user' console. The consumer operator is the only person who operates the control plane; advanced deployment controls are folded into the same flow." (L23-25) | UI/authority | current | `src/change_harness/local_ui/`, control plane | — | pending | Whether "folded into the same flow" is current or target is ambiguous. |
| C11 | "**Factory**: `change-harness` `main`. Fast development, direct pushes and admin bypass are allowed; the repository does not claim it is protected." (L29-31) | live control/authority | current | repository ruleset | — | pending | — |
| C12 | "**Product**: immutable release tags. Wheel/container digests, manifests, release notes and rollback are required. Consumers pin a release, never `main`." (L32-33) | release/policy | current | release pipeline, `publish_check.py` | — | pending | — |
| C13 | "**Consumer**: a separate deployment with its own root, review policy, standing grant, reviewers and evidence. The consumer does not inherit the factory or managed-service root." (L34-36) | authority/deployment | current | consumer bootstrap, `scripts/init_consumer_root.py` | — | pending | — |
| C14 | "**Managed (final-state target, not live in v0.1):** the project owns the Managed App and hosted control-plane in this same product repository (one version/release/SBOM/chart; ADR 0041/0043)" (L40-42) | capability/scope | target | `services/`, `deploy/`, release pipeline | — | pending | Counts: one version, release, SBOM, chart. |
| C15 | "the consumer installs the App and configures the repository" (L42-43) | behavior | target | managed App onboarding | — | pending | — |
| C16 | "Root private keys remain local to the consumer." (L43) | authority/custody | target | root custody | — | pending | — |
| C17 | "The local `ch ui` console is distinct from the service Remote UI." (L43-44) | UI/architecture | target | `src/change_harness/local_ui/`, Remote UI | — | pending | — |
| C18 | "**Self-hosted:** the consumer runs the control-plane image/container and creates its own App via the GitHub App Manifest flow." (L45-46) | behavior/deployment | current | `deploy/`, `services/`, GitHub App manifest flow | — | pending | — |
| C19 | "GitLab/Gerrit use their webhook/token equivalents." (L47) | behavior | current | `src/change_harness/hosts/gitlab.py`, `hosts/gerrit.py` | — | pending | — |
| C20 | "Both modes use the same host-neutral `ch` core and host adapters." (L49) | architecture | current + target | `src/change_harness/`, `src/change_harness/hosts/` | — | pending | — |
| C21 | "There is **no** managed reviewer pool: reviewers and their keys/tokens/runners are user-owned (ADR 0041/0044); self-hosted deployments supply reviewers themselves." (L49-51) | authority/scope | current + target | product boundary, reviewer setup | — | pending | — |
| C22 | "The consumer operator decides only: 1. install/connect mode; 2. repository and branch; 3. reviewer seats (user-owned self-supplied; no managed pool, per ADR 0041/0044); 4. local root creation; 5. enablement." (L55-61) | authority/contract | current | onboarding flow, `src/change_harness/onboard.py` | — | pending | Count: five decisions. |
| C23 | "Required checks, base-ref verification, sandbox/runtime, merge mode, evidence retention, and break-glass rules are change-harness policy defaults owned by the project's policy/security owners. Consumers do not freely choose them." (L63-65) | authority/policy | current | `policies/`, `profiles/`, `src/change_harness/policy/` | — | pending | — |
| C24 | "A root-signed, time-bounded waiver is the only override." (L66) | authority | current | grants/waiver code, `src/change_harness/grants.py` | — | pending | — |
| C25 | "Public root documents live in the consumer repository." (L70) | path/authority | current | `root/` | — | pending | — |
| C26 | "Private root keys are generated locally or by an external/offline signer" (L71) | custody | current | root ceremony, `src/change_harness/root_custody.py` | — | pending | — |
| C27 | "an OS keychain is a convenience seal, not a boundary against a same-user agent (ADR 0006/0042), and production roots use high-assurance custody." (L71-73) | authority/custody | current + target | `src/change_harness/root_custody.py` | — | pending | — |
| C28 | "Managed control-plane and Remote UI read public root documents and draft repo/reviewer/grant requests" (L74-75) | behavior/authority | target | managed service, Remote UI | — | pending | — |
| C29 | "the root signs grants" (L75) | authority | target | root signing, grants | — | pending | — |
| C30 | "They never hold root, reviewer, App, or GitLab keys (ADR 0043)." (L75-76) | authority/custody | target | managed service boundary | — | pending | — |
| C31 | "A consumer scenario not covered by policy is handled by adding a rule, test, parity case and release in `change-harness`; it is not a permanent consumer bypass." (L78-82) | policy/behavior | current | policy/parity/release process, `scripts/policy_parity.py` | — | pending | — |

## Scope notes

- Lifecycle is mixed. Managed mode and the Managed App/Remote UI are explicitly final-state target, not live in v0.1 (C2, C14-C17, C28-C30). Factory, self-hosted, and consumer modes are presented as current.
- Ambiguities flagged:
  - C10's "advanced deployment controls are folded into the same flow" does not say whether this is current or target.
  - C20 says both modes use the same core and adapters; this spans a current self-hosted mode and a target managed mode.
  - C27 mixes a current custody warning with a target production-custody requirement.
  - C2, C4, C20, C21 are phrased for both current and target and should not be treated as purely current.
- Candidate implementation surfaces are hypotheses for the Code Verifier, not verification results. No source or existing docs were modified.
