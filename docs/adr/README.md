# Architecture Decision Records

Status is the **decision state**; implementation is the evidence state. They are
deliberately separate. The table is generated from `status.json`; update both in
the same PR. `tests/test_adr_index.py` checks coverage, IDs, links, enums, and
relations. If the table and an ADR body disagree, the body and implementation
evidence win, and both files must be corrected.

**Canonical C0 model:** [C0 definition](../design/authority/c0-definition.md) is normative for the optional threshold profile (C0-Critical/C0-Scoped both per-change root + two C0-scoped seats; no C0 grant; R2/R3). **ADR 0053 (Accepted 2026-12-20)** makes the minimal single-owner C0 profile the current default: protected branch, required trusted verdict, human approval outside agent scope, and no bypass; the 2-of-3 root/seat/ceremony profile requires real independent custodians and stays non-live otherwise. The policy/pin state below is the current conservative implementation.

**ADR 0040 is the effective v0.1 authority decision**: minimal C0 with the
default-C0 backstop, no-root preview, current experimental domain layout,
experimental control plane. See its entry for the status sweep.

**ADR 0041 records the owner's final-state target** (Managed GitHub + Remote UI
+ private GitLab), but v0.1 ADR 0040 remains current until ADR 0041's
implementation/security gates pass.

ADR 0038 is Experimental; ADR 0039 is Accepted as the framework for the current experimental domain layout, with Slice 0 normative.

**Scope:** ADR 0041/0042/0043/0044 are the final-state **target**;
ADR 0036/0037/0038/0039 and ADR 0040 remain **current/transitional** until cutover.

**Product/repository model:** `change-harness` is one product repository. The
final product builds one tool/image/chart from `src/change_harness` (core),
`services/control-plane` (server package), and `deploy/control-plane`
(Dockerfile/helm): one version/release/SBOM/manifest/chart. A separate Git
repository for the base service is not the target; commercial/enterprise is a
license-gated overlay in the same build system.

| ADR | Title | Status | Implementation | Notes |
| --- | --- | --- | --- | --- |
| [0001](0001-layout.md) | Target layout and C0 migration | Accepted | partial | Long-term target sketch; current experimental domain layout ratified 2026-12-11; no further moves without a new ADR. |
| [0002](0002-agent-native-authority.md) | Agent-native authority for R0-R3 | Accepted | partial | Accepted as target; current containment is R0-only (ADR 0040). No C0 standing grant; C0-C/C0-S require per-change root + two C0-scoped seats; R3 may use a standing grant. Do not enable `c0_delegation` before signature/quorum verification and the test boundary. |
| [0003](0003-reuse-proven-primitives.md) | Reuse proven primitives and standards | Accepted | partial | In-toto, merge queue, and upstream pins are current; OPA is shadow with the Python classifier as authority; SPIFFE/TUF are target/deferred. |
| [0004](0004-c0-minimization.md) | C0 minimization to gate, root, and security boundaries | Accepted | partial | Minimization principle and default-C0 backstop remain current; the §Decision C0 list is historical, superseded by ADR 0036/0040. 2026-12-11: services/deploy R3, templates/examples R2, service/template pins removed. ADR 0044 is target-only merge authority. Canonical C0: docs/design/authority/c0-definition.md. |
| [0005](0005-human-minimal-operating-policy.md) | Human-minimal operating policy | Accepted | partial | Accepted target policy; current containment R0-only; amended by ADR 0040 and the 2026-12-12 canonical C0 model. No C0 standing grant; C0-C/C0-S require per-change root + two C0-scoped seats; R3 may use a standing grant. ADR 0009 Proposed; root/C0 acceptance pending. |
| [0006](0006-local-agent-trust-boundary.md) | Local agent trust boundary | Accepted | partial | Policy boundary accepted; reference local agent shares the operator user and can read local key material. D-13 custody outside the agent account remains P0 open; R1 blocked until environment migration, hidden tests, and real agent attestations. |
| [0007](0007-root-is-per-deployment.md) | The root of trust belongs to each deployment | Accepted | partial | Amended by ADR 0040: reference repo has no active root; consumer deployments own root; ADR 0035 rejected as written. ADR 0041 qualifies per-deployment App identities for a Managed App installed per consumer. |
| [0008](0008-gh-aw-agent-execution-adoption.md) | Adopt gh-aw as GitHub Agent Execution Substrate | Proposed | none | gh-aw adoption decision record in Chinese; no implementation claim. |
| [0009](0009-author-agnostic-admission.md) | Author-agnostic admission and reviewer-only independence | Proposed | partial | Amends identity/self-review rules in ADR 0005; author identity is outside the base admission contract; author inputs retired, self-review CLI remains advisory; root/C0 acceptance pending. |
| [0010](0010-managed-root-and-reviewer-connectors.md) | Managed Root Custody and Reviewer Connectors | Withdrawn | none | Withdrawn by ADR 0040: managed root/keychain is not a v0.1 product. |
| [0011](0011-third-party-integrations.md) | Third-party integrations are adapters and a registry | Accepted | partial | Integration layout slice; manifests and registry exist. |
| [0012](0012-cli-c0-boundary.md) | The CLI is C0 only where it carries gate authority | Superseded | shipped | Superseded by ADR 0036; the README index previously said Proposed. |
| [0013](0013-c0-change-approval-path.md) | The C0 approval path — one signed file, two read sites, zero new capabilities | Accepted | shipped | Implemented by #378; accepted but unexercised in the reference repo (ADR 0037/0040). |
| [0014](0014-consumer-risk-policy-ownership.md) | The consumer owns its risk policy, and the root signs it | Proposed | partial | Consumer risk-policy ownership; partial #510; ADR 0030 accepted; broader adoption deferred by ADR 0040. |
| [0016](0016-structural-skips-are-not-failures.md) | Structural skips are classified out of the zero-skip rule, and the classification is data a PR cannot edit | Rejected | none | Rejected by ADR 0040; premise false; ADR 0018 adopted the partition invariant. |
| [0018](0018-authorized-test-removals.md) | A test removal is a C0 decision with evidence, not a silent gate failure | Deferred | none | Deferred by ADR 0040; no authorized_removed_ids implementation. |
| [0019](0019-new-module-gate-registration.md) | Registering a new `src/change_harness/*.py` module in the gate lists | Superseded | none | Superseded by ADR 0036/0040; the static allowlist is authoritative. |
| [0020](0020-receipt-trust-model.md) | A receipt names the signature it relies on, and never carries one | Accepted | shipped | Accepted by ADR 0040; shipped receipt schema/code. |
| [0022](0022-do-not-gate-the-ruler.md) | CI on main is required; infrastructure must not masquerade as a verdict | Accepted | none | Accepted; settings change not applied; #672 was closed without applying the control (ADR 0040). |
| [0023](0023-live-root-placeholder-scope.md) | `ch doctor` rejects unfilled scaffold placeholders across every live root file | Accepted | shipped | Live-root placeholder scope. |
| [0024](0024-verdict-phase-supply-is-explicit.md) | A phase the gate cannot run must be declared externally satisfied; the verdict never executes it | Accepted | partial | Amended by ADR 0026 (formerly 0024-rev-1); D8.3/D8.4 open. |
| [0026](0026-verdict-phase-supply-is-explicit.md) | `static` is not "already produced by the same job"; the verdict never ran it | Accepted | partial | Amendment to ADR 0024; renumbered from 0024-rev-1 on 2026-12-11; D8.3/D8.4 open. |
| [0027](0027-evidence-tree-follows-pins.md) | The evidence tree takes the head's pinned files and the head's lock | Accepted | shipped | Accepted by ADR 0040; shipped #558. |
| [0028](0028-root-recovery.md) | A deployment whose root key is unavailable can recover its root | Deferred | shipped | Deferred/experimental by ADR 0040; code is not a v0.1 authority claim; quarantine/delete pending. |
| [0029](0029-genesis-for-a-deployment-that-never-had-a-root.md) | Installing the first usable root on a deployment that never held one | Deferred | shipped | Deferred/experimental by ADR 0040; code is not a v0.1 authority claim; quarantine/delete pending. |
| [0030](0030-reuse-ref-is-a-floor.md) | `reuse.ref` is a floor, not a pin | Accepted | shipped | Accepted by ADR 0040; implemented #628; amends ADR 0014. |
| [0031](0031-recovery-when-the-ledger-predates-root-key-id.md) | Recovery when the ledger predates `root_key_id` | Deferred | none | Deferred by ADR 0040; amended by ADR 0033; rescue chain not accepted. |
| [0032](0032-layout-authority.md) | The root layout is an explicit input, not a derived fact | Deferred | shipped | Consumer-root layout only; deferred as repo-layout authority by ADR 0040; implemented #638. |
| [0033](0033-establishment-only-from-an-external-establishment-record.md) | An establishment is admitted only from a record outside the pull request | Deferred | shipped | Deferred/experimental by ADR 0040; shipped #640 but not an accepted v0.1 authority claim; conflicts with ADR 0035. |
| [0034](0034-the-pin-that-reaches-the-establishment-path.md) | The pin move is a principal action, recorded against a reviewed pin line | Deferred | shipped | Deferred/experimental by ADR 0040; shipped #643 but not an accepted v0.1 authority claim; depends on real root custody. |
| [0035](0035-this-repository-carries-no-consumers-name.md) | This repository carries no consumer's name | Rejected | none | Rejected as written by ADR 0040; root/apps.yaml and establishments/ name LegacyPilot/doc-harness. |
| [0036](0036-minimal-c0-trust-base.md) | The minimal C0 trust base and pin-coupled changes | Accepted | partial | Accepted; amends ADR 0004; amended by ADR 0040. Three-pattern C0 and C0-by-composition for remaining pins are current; 2026-12-11 services/deploy R3, templates/examples R2, service/template pins removed. Executable hooks, admission-import closure, pin operations, and required verdict/root-approval remain open. Reference has no active root; #672 not applied; D-13 open. Canonical C0: docs/design/authority/c0-definition.md. |
| [0037](0037-no-root-reference-bootstrap.md) | No-root bootstrap for the reference repository | Accepted | shipped | Accepted time-boxed exception per ADR 0040; #672 was closed without applying the ruleset control. |
| [0038](0038-control-plane-boundary.md) | The control plane is an optional service boundary, not a gate dependency | Experimental | partial | Owner direction ADR 0040: experimental service boundary; 58 tracked files at the 2026-12-11 checkpoint; not a gate dependency; quarantine/delete pending. Amended by ADR 0041/0043 for the final-state hosted service package/runtime target in this same repository (one version/release/SBOM/manifest/chart). |
| [0039](0039-source-and-test-layout.md) | Break the verification cycle before any package move | Accepted | partial | Slice 0 normative; owner-ratified current experimental domain layout (#694, #718); the 56-module/238-test map is non-normative; no further moves without a new ADR. |
| [0040](0040-v0-1-authority-decisions.md) | v0.1 authority decisions — minimal C0, no-root preview, current layout, experimental control plane | Accepted | partial | Owner-direction decision record: minimal C0, no-root preview, current layout, experimental control plane; Slice 0 landed and the current experimental domain layout is ratified (2026-12-11); services/deploy R3 and templates/examples R2 are explicitly tiered; 0024-rev-1 renumbered to 0026. #672 closed without the ruleset verdict/root-approval control. Amended by ADR 0041/0042 for the final-state target. Canonical C0: docs/design/authority/c0-definition.md. |
| [0041](0041-final-state-managed-control-plane.md) | Final-state hosted control plane, Managed App, Remote UI, and private GitLab | Accepted | none | Owner direction for the final-state target; amends ADR 0007/0038/0040. v0.1 no-root/quarantine remains current until implementation/security gates pass; full service is a separate package/runtime target in this repository (one version/release/SBOM/manifest/chart) with security review; open-source base includes core+service, enterprise is a license overlay in the same build. |
| [0042](0042-final-state-authority-and-rollout.md) | Final-state authority, target/current reconciliation, and rollout | Accepted | none | Target authority: final-state target vs current v0.1; service package/runtime target stays in this repository (one version/release/SBOM/manifest/chart); offline root; product supports R3; 2026-12-10 owner clarification allows a consumer with no R3 path to deploy at R2 (PPTForge Phase B), without claiming R3 and without lifting the release freeze; a real PPTForge R3 change live remains the release condition; root/pin gates. |
| [0043](0043-hosted-service-contract-and-security.md) | Hosted control-plane service contract, tenancy, Remote UI, and private GitLab | Accepted | none | Target hosted service package/runtime in this repository: one version/release/SBOM/manifest/chart; multi-tenant contract, OAuth/session/CSRF/RBAC, Remote UI reader/drafter, publisher permit verification, private GitLab custody, persistence/HA/security review; no separate Git repository. |
| [0044](0044-managed-app-key-custody-and-merge-authority.md) | Managed App key custody and merge authority | Accepted | none | Target Managed App: app-global signing key held in HSM/KMS; installation-scoped credentials; adjudicator/merger split, publisher/merger permit verification; no service-held keys; one image may contain CLI+server but neither process holds the key. |
| [0045](0045-local-first-evidence-observation.md) | Local-first evidence is observation, not authorization | Proposed | none | Target: observe/enforce with distinct evidence paths; split signed objects; coverage honesty; capture-only hooks + C0 tripwire; landing-object/queue binding and authoritative ledger as enforce prerequisites; source reuse via upstream gates (Cordum BUSL design-only). |
| [0046](0046-root-lifecycle.md) | Root lifecycle is versioned, thresholded, and expiring | Accepted | none | Accepted design target; implementation none. RootManifest thresholds/rotation/revocation/freeze/checkpoint/successor; current root absent, ADR 0037 bootstrap remains; see `docs/design/authority/root-continuity.md`. |
| [0047](0047-verifier-provenance.md) | Enforce-mode evidence requires verifier-run provenance | Proposed | none | Target: SLSA v1 verifier provenance; builder id/inputs/run details; signed/stored and bound into decision/permit/ledger; Chains model only. |
| [0048](0048-evidence-collection.md) | Evidence collection is a signed policy over functionary-mapped attestations | Proposed | none | Target: EvidenceCollection/Policy, functionaries, Rego deny, expiry/coverage, offline verification; Witness model only. |


| [0049](0049-upgrade-bootstrap-independent-of-the-gate.md) | Upgrade bootstrap is independent of the gate it replaces | Proposed | none | Target: deployment owner key + product release manifest + independent bootstrap verifier for pin moves; root recovery stays under ADR 0046; no consumer data in the product. |
| [0050](0050-verdict-provenance-and-merger-authorization.md) | Verdict checks are App-bound and merge needs a signed permit | Accepted | shipped | Current: accepted verdict requires the configured adjudicator App/installation, candidate binding, matching `external_id`/decision, and signed report/permit bundles; shadow publishes `change-harness/shadow` neutral; GitLab/Gerrit App binding unsupported. |
| [0051](0051-host-identity-provisioner.md) | Host-neutral identity provisioning for onboarding | Accepted | partial | GitHub App Manifest adapter implemented offline; human install click remains; GitLab contract-only; Gerrit unsupported; secret refs only, no raw keys in the schema. |
| [0052](0052-ci-binding-check-run-observation.md) | CI bindings observe provider check-runs without implying protection | Accepted | partial | GitHub read-only check-run observer uses injected transport/token provider and requires exact head/name/App identity; GitLab contract-only; Gerrit unsupported; bindings never claim protection or passing. |

| [0054](0054-trusted-self-hosted-runner.md) | Trusted admission gate can use an isolated self-hosted runner selected separately from untrusted CI | Proposed | partial | Optional trusted_runner input split, consumer_init rendering, doctor check, and ECS policy update; dedicated isolation bootstrap and UI checks follow. |
| [0056](0056-reviewer-provider-resilience.md) | Reviewer provider failures are an explicit, bounded failure domain | Proposed | partial | In-run failure taxonomy + bounded retries + same-provider fallback model + always-emitted attempts telemetry + job timeout; cross-provider fallback and cross-run health remain follow-ups. |

## Gaps and aliases

- **0015**: Withdrawn/never merged; ADR 0018 supersedes the proposal (branch only).
- **0017**: Reserved/unwritten; no file in this tree.
- **0021**: Reserved/unwritten; no file in this tree.
- **0025**: Promised by ADR 0026 (formerly 0024-rev-1) but never written.
- **0026**: Used by ADR 0026 (formerly 0024-rev-1).

## Metadata contract

- `status.json` fields: `file`, `id`, `title`, `status`, `implementation`,
  `note`, optional `implemented_by`, `amends`, `amended_by`, `supersedes`,
  `superseded_by`, `amendment_of`.
- Status values: `Proposed`, `Accepted`, `Superseded`, `Withdrawn`, `Rejected`,
  `Deferred`, `Experimental`.
- Implementation values: `none`, `partial`, `shipped`.
- A new ADR file must be added to `status.json` and this table in the same PR.
- Do not use status to mean delivery; use Implementation for code/tests/PRs.
| [0053](0053-c0-governance-proportionality.md) | C0 controls must be proportional to a named threat model and real independence | Accepted | none | Accepted 2026-12-20: minimal single-owner C0 profile is the current default (protected branch, required trusted verdict, human approval outside agent scope, no bypass); 2-of-3 root/ceremony/seat registry require real independent custody and stay optional/non-live otherwise. |
| [0055](0055-private-gerrit-event-authenticity-and-provenance.md) | Private Gerrit event authenticity, identity, and verdict provenance | Accepted | partial | Phase A default: authenticated read-only polling/stream ingestion, capability preflight, fail-closed Checks/Verified publication, no auto-submit, base-binding limit explicit; Phase B merger and private CI evidence wiring remain target. |
