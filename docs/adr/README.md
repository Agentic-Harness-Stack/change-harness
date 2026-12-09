# Architecture Decision Records

Status is the **decision state**; implementation is the evidence state. They are
deliberately separate: a Proposed decision can have shipped code, and an Accepted
target can be only partially operative. The table is generated from `status.json`.
Update both in the same PR; `tests/test_adr_index.py` checks coverage, IDs, links,
enums, and relations. If the table and the ADR body disagree, the body and the
implementation evidence win, and both files must be corrected.

Open proposals not in this tree: ADR 0038/0039 are Proposed in PRs #689/#692; add
them here when they land. ADR status is authoritative only when implementation and
truth documents agree.

| ADR | Title | Status | Implementation | Notes |
| --- | --- | --- | --- | --- |
| [0001](0001-layout.md) | Target layout and C0 migration | Accepted | partial | Target sketch; current tree is flat; Slice 0 is proposed in ADR 0039. |
| [0002](0002-agent-native-authority.md) | Agent-native authority for R0-R3 | Accepted | partial | Target architecture; current operational containment is R0-only. |
| [0003](0003-reuse-proven-primitives.md) | Reuse proven primitives and standards | Accepted | partial | Primitives adopted in part; not all proposed standards are in use. |
| [0004](0004-c0-minimization.md) | C0 minimization to gate, root, and security boundaries | Accepted | partial | Amended by ADR 0036; the C0 path list is superseded. |
| [0005](0005-human-minimal-operating-policy.md) | Human-minimal operating policy | Accepted | partial | Target operating policy; the README index previously said Proposed; current containment is R0-only. |
| [0006](0006-local-agent-trust-boundary.md) | Local agent trust boundary | Accepted | shipped | Local agent and operator share a user; a file path is not a secret boundary. |
| [0007](0007-root-is-per-deployment.md) | The root of trust belongs to each deployment | Accepted | partial | Root per deployment; the reference repo has no active root key (ADR 0037); consumer names conflict with ADR 0035. |
| [0008](0008-gh-aw-agent-execution-adoption.md) | Adopt gh-aw as GitHub Agent Execution Substrate | Proposed | none | gh-aw adoption decision record in Chinese; no implementation claim. |
| [0009](0009-author-agnostic-admission.md) | Author-agnostic admission and reviewer-only independence | Proposed | none | Amends identity/self-review rules in ADR 0005; author identity is outside admission. |
| [0010](0010-managed-root-and-reviewer-connectors.md) | Managed Root Custody and Reviewer Connectors | Proposed | none | Managed root/connector defaults conflict with ADR 0006; Chinese decision record. |
| [0011](0011-third-party-integrations.md) | Third-party integrations are adapters and a registry | Accepted | partial | Integration layout slice; manifests and registry exist. |
| [0012](0012-cli-c0-boundary.md) | The CLI is C0 only where it carries gate authority | Superseded | shipped | Superseded by ADR 0036; the README index previously said Proposed. |
| [0013](0013-c0-change-approval-path.md) | The C0 approval path — one signed file, two read sites, zero new capabilities | Accepted | shipped | Implemented by #378; the root path is not exercised in the reference repo (ADR 0037). |
| [0014](0014-consumer-risk-policy-ownership.md) | The consumer owns its risk policy, and the root signs it | Proposed | partial | Consumer risk-policy ownership; partial #510; amended by ADR 0030. |
| [0016](0016-structural-skips-are-not-failures.md) | Structural skips are classified out of the zero-skip rule, and the classification is data a PR cannot edit | Proposed | none | Body says the premise is false and the classification was not adopted; do not implement; ADR 0018 adopted the partition invariant. |
| [0018](0018-authorized-test-removals.md) | A test removal is a C0 decision with evidence, not a silent gate failure | Proposed | none | Test-removal approval; no authorized_removed_ids implementation found. |
| [0019](0019-new-module-gate-registration.md) | Registering a new `src/change_harness/*.py` module in the gate lists | Proposed | none | Gate module registration; stale against ADR 0036 and the current static allowlist; A1-A6 absent. |
| [0020](0020-receipt-trust-model.md) | A receipt names the signature it relies on, and never carries one | Proposed | shipped | Receipt signature model is implemented in the schema/receipt code; status remains Proposed. |
| [0022](0022-do-not-gate-the-ruler.md) | CI on main is required; infrastructure must not masquerade as a verdict | Accepted | none | Main CI requirement accepted; the settings change was not applied; #672 is the recurrence. |
| [0023](0023-live-root-placeholder-scope.md) | `ch doctor` rejects unfilled scaffold placeholders across every live root file | Accepted | shipped | Live-root placeholder scope. |
| [0024](0024-verdict-phase-supply-is-explicit.md) | A phase the gate cannot run must be declared externally satisfied; the verdict never executes it | Accepted | partial | Phase supply; D8.3/D8.4 remain open; 0024-rev-1 is an amendment. |
| [0024-rev-1](0024-rev-1-static-supply.md) | `static` is not "already produced by the same job"; the verdict never ran it | Accepted | partial | Amendment to ADR 0024; duplicate number; D8.3/D8.4 open; 0025 was promised but never written. |
| [0027](0027-evidence-tree-follows-pins.md) | The evidence tree takes the head's pinned files and the head's lock | Proposed | shipped | Evidence tree follows pins; shipped #558 while status remains Proposed. |
| [0028](0028-root-recovery.md) | A deployment whose root key is unavailable can recover its root | Proposed | shipped | Root recovery; shipped #599 while status remains Proposed. |
| [0029](0029-genesis-for-a-deployment-that-never-had-a-root.md) | Installing the first usable root on a deployment that never held one | Proposed | shipped | Genesis/never-held; shipped #622 while status remains Proposed. |
| [0030](0030-reuse-ref-is-a-floor.md) | `reuse.ref` is a floor, not a pin | Proposed | shipped | reuse.ref floor; Implemented #628; amends ADR 0014. |
| [0031](0031-recovery-when-the-ledger-predates-root-key-id.md) | Recovery when the ledger predates `root_key_id` | Proposed | none | Ledger predates root_key_id; amended by ADR 0033; no standalone implementation. |
| [0032](0032-layout-authority.md) | The root layout is an explicit input, not a derived fact | Proposed | partial | Consumer root layout authority; partial #638; not a repository-layout ADR. |
| [0033](0033-establishment-only-from-an-external-establishment-record.md) | An establishment is admitted only from a record outside the pull request | Proposed | shipped | Establishment record; shipped #640; amends ADR 0028/0029/0031; conflicts with ADR 0035. |
| [0034](0034-the-pin-that-reaches-the-establishment-path.md) | The pin move is a principal action, recorded against a reviewed pin line | Proposed | shipped | Pin move; shipped #643; amends ADR 0033; depends on real root custody. |
| [0035](0035-this-repository-carries-no-consumers-name.md) | This repository carries no consumer's name | Proposed | none | No consumer name; conflicts with ADR 0007, root/apps.yaml, and establishments/. |
| [0036](0036-minimal-c0-trust-base.md) | The minimal C0 trust base and pin-coupled changes | Accepted | shipped | Minimal C0 and pin-coupled changes; current policy. |
| [0037](0037-no-root-reference-bootstrap.md) | No-root bootstrap for the reference repository | Accepted | shipped | No-root owner bootstrap; explicit exception; #672 remains open. |

## Gaps and aliases

- **0015**: Withdrawn/never merged; ADR 0018 supersedes the proposal (branch only).
- **0017**: Reserved/unwritten; no file in this tree.
- **0021**: Reserved/unwritten; no file in this tree.
- **0025**: Promised by ADR 0024-rev-1 but never written.
- **0026**: Free; candidate renumber for ADR 0024-rev-1.

## Metadata contract

- `docs/adr/status.json` is the machine-readable index: `file`, `id`, `title`,
  `status`, `implementation`, `note`, optional `implemented_by`, `amends`,
  `amended_by`, `supersedes`, `superseded_by`, `amendment_of`.
- Status values: `Proposed`, `Accepted`, `Superseded`, `Withdrawn`, `Rejected`.
- Implementation values: `none`, `partial`, `shipped`.
- A new ADR file must be added to `status.json` and this table in the same PR.
- Do not use status to mean delivery; use the Implementation column for code/tests/PRs.
