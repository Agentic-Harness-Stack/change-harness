# Design-system v2 audit — 2026-12-10

Status: **complete design-system audit (design-level; v2 record + v3 closure).**
It covers all 65 inventory pages, the 44 registered ADRs, the seat-registry and
conformance/standards/decision registers, the root runbook, the Tier 0–2
first-value design, per-page logic/status/authority dispositions, core-page
technical correctness, layer/page advancedness scores, a four-role review, and
the targeted fixes below.
Non-core pages are consistency-level checks; accepted ADRs are not rewritten.
This is design evidence, not a current implementation claim or a new contract.
It deliberately excludes code-vs-design drift; other agents own that.

Base: `origin/main` `2420fd8` plus the docs-only audit branch. Scope is the
design-document system: logic, technical correctness, and advancedness.

## Method

- Read the active layer in order: authority → admission → evidence →
  permit/ledger → landing → adoption → research. Historical pages are boundary
  checks, not current guidance.
- For each page, check: threat model, authority boundary, data/state model,
  failure modes, current/target label, standards mapping, and external-reference
  mode.
- Do not inspect code to resolve a design semantic. Do not “fix” a target design
  to match current implementation.
- Apply only docs changes; record accepted gaps as target notes.

## Page matrix (new pages)

| Page | Lifecycle | Classification | Disposition |
|---|---|---|---|
| [admission/landing-authority.md](../../design/admission/landing-authority.md) | target | consistent | Landing object, candidate-tree binding, LandingPort, state machine, ledger lease/checkpoint, crash recovery, batch semantics are defined. Current/target boundary explicit. |
| [authority/root-manifest-lifecycle.md](../../design/authority/root-manifest-lifecycle.md) | target | consistent | Profiles, thresholds, key ids, two-sided rotation, checkpoint/freshness, revocation/freeze, recovery/succession, activation/drain, and the no-snapshot scope limit are defined. |
| [research/authority-philosophy.md](../../design/research/authority-philosophy.md) | target | consistent | “Proof of authorization” is distinguished from correctness/safety; “constitutional” is gated; model/no-model boundary is deterministic adjudication, not a blanket ban. |
| [research/competitor-design-adoption.md](../../design/research/competitor-design-adoption.md) | target | consistent | Split objects, coverage, TraceProvider, ACA, EvidencePort, policy loop, source-reuse modes, and standards claim register are explicit. |
| [research/external-design-register.md](../../design/research/external-design-register.md) | research | consistent | Every external source has an adopt/borrow/reference/defer/reject mode; no row grants a runtime dependency. |
| [verification/evidence-collection.md](../../design/verification/evidence-collection.md) | target | consistent | Enforce-only EvidenceCollection/Policy, JCS collection digest, per-item binding, functionaries, strict Rego, coverage/multiplicity, retention/offline staleness, and non-goals are defined. |
| [verification/verifier-provenance.md](../../design/verification/verifier-provenance.md) | target | consistent | Observer separation, no signing key in the sandbox, immutable inputs, candidate tree/root/epoch/checkpoint/nonce, builder derivation, hosted-runner coverage, decision ordering, and minimum v0 are defined. |
| [admission/seat-registry.md](../../design/admission/seat-registry.md) | target | consistent | Added to fill the identity gap: root/policy-signed seats/keys, provenance claims, claimed vs verified independence, revocation, and functionary mapping. |
| [adoption/adoption-experience.md](../../design/adoption/adoption-experience.md) | target | consistent for scope | Tier ladder/observe-enforce alignment checked; advancedness depth and the Tier 0 consumer demo remain separate. |

## Full page matrix

Legend: `v2-fixed` changed in this pass; `v2-new` added in this pass;
`v3-new` added in the v3 backlog; `v2-consistent` re-read, no new design-level contradiction; `research-reference`
reference, not a contract; `historical-boundary` historical only; `index`
navigation. `Adv` is a 0–3 design-completeness score, not an implementation
claim. This is a logic/status/authority sweep, not a code-drift audit.

| Page | Lifecycle | Layer | v2 disposition | Adv | Finding / action |
|---|---|---|---|---|---|
| `inventory.md` | index | Index/audit | index | n/a | Navigation/index only. |
| `README.md` | index | Index/audit | index | n/a | Navigation/index only. |
| | | `admission/README.md` | index | Admission | index | n/a | Navigation/index only. |
| `admission/author-principal-mapping.md` | current | Admission | v2-consistent | 2 | Current overlay; author-agnostic base and optional exclusion are coherent. |
| `admission/c0-standing-grants.md` | target | Admission | v2-fixed | 3 | Audited. |
| `admission/landing-authority.md` | target | Admission | v2-fixed | 3 | Audited. |
| `admission/r1-live-admission.md` | target | Admission | v2-fixed | 3 | Audited. |
| `admission/reviewer-onboarding.md` | target | Admission | v2-consistent | 2 | Target; seat/registry/onboarding path aligned with seat-registry. |
| `admission/role-contract.md` | mixed | Admission | v2-fixed | 3 | Audited. |
| `admission/seat-registry.md` | target | Admission | v2-new | 3 | Design evidence added in this pass; not a contract. |
| `adoption/README.md` | index | Adoption | index | n/a | Navigation/index only. |
| `adoption/adoption-experience.md` | target | Adoption | v2-consistent | 2 | Tier ladder checked; advancedness depth/consumer demo remains separate. |
| `adoption/first-value.md` | target | Adoption | v3-new | 3 | Tier 0–2 flow, demo report contract, metrics, upgrade boundaries. |
| `adoption/local-ui.md` | current | Adoption | v2-consistent | 2 | Current UI boundary checked; no new design-level contradiction. |
| `adoption/new-project-bootstrap.md` | current | Adoption | v2-consistent | 2 | Current scaffold scope checked; no new design-level contradiction. |
| `adoption/provisioning-and-onboarding.md` | target | Adoption | v2-consistent | 2 | Target; onboarding model checked against seat/root contracts. |
| `architecture/README.md` | index | Architecture | index | n/a | Navigation/index only. |
| `architecture/directory-structure.md` | historical | Architecture | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `architecture/factory-product-consumer.md` | mixed | Architecture | v2-consistent | 2 | Mixed page; current/target boundary checked. |
| `architecture/repository-layout.md` | current | Architecture | v2-consistent | 2 | Current layout contract checked; no new design-level contradiction. |
| `architecture/runtime-contract.md` | current | Architecture | v2-consistent | 2 | Current runtime contract checked; no new design-level contradiction. |
| `architecture/source-layout.md` | transitional | Architecture | v2-consistent | 2 | Transitional; ADR 0039 remains Proposed. |
| `authority/README.md` | index | Authority | index | n/a | Navigation/index only. |
| `authority/c0-and-root.md` | current | Authority | v2-consistent | 3 | Current C0 authority checked; root target linked to RootManifest. |
| `authority/root-manifest-lifecycle.md` | target | Authority | v2-fixed | 3 | Audited. |
| `control-plane/README.md` | index | Control plane | index | n/a | Navigation/index only. |
| `control-plane/final-control-plane-service.md` | target | Control plane | v2-consistent | 2 | Target service checked; must not become gate authority. |
| `coverage-matrix.md` | governance | Governance | v2-fixed | 3 | Audited. |
| `history/README.md` | index | Historical | index | n/a | Navigation/index only. |
| `history/a1-evidence.md` | historical | Historical | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `history/branch-hygiene.md` | historical | Historical | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `history/console-ia.md` | historical | Historical | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `history/lightweight-enforce.md` | historical | Historical | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `history/production-secrets.md` | historical | Historical | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `history/r0-smoke.md` | historical | Historical | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `history/retirement-without-key.md` | historical | Historical | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `history/root-establishment.md` | historical | Historical | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `history/root-lifecycle.md` | historical | Historical | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `history/setup-experience.md` | historical | Historical | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `history/signature-choice.md` | historical | Historical | historical-boundary | n/a | Dated record/historical guidance; not a contract. |
| `hosts/README.md` | index | Hosts | index | n/a | Navigation/index only. |
| `hosts/gh-aw-integration.md` | target | Hosts | v2-consistent | 2 | Target; execution substrate vs admission authority boundary checked. |
| `hosts/host-adapters.md` | mixed | Hosts | v2-consistent | 2 | Mixed; host neutrality and no-verdict-injection boundary checked. |
| `permits/README.md` | index | Permits/ledger | index | n/a | Navigation/index only. |
| `permits/ledger.md` | current | Permits/ledger | v2-fixed | 3 | Audited. |
| `permits/mechanism-token.md` | current | Permits/ledger | v2-consistent | 2 | Current token precedence checked; no design-level contradiction. |
| `permits/merger-identity.md` | current | Permits/ledger | v2-fixed | 3 | Audited. |
| `permits/permit-signing.md` | current | Permits/ledger | v2-fixed | 3 | Audited. |
| `research/README.md` | index | Research | index | n/a | Navigation/index only. |
| `research/authority-philosophy.md` | target | Research | v2-consistent | 3 | Reviewed target philosophy; proof-of-authorization and non-goals checked. |
| `research/competitor-design-adoption.md` | target | Research | v2-fixed | 3 | Audited. |
| `research/design-references.md` | research | Research | research-reference | 2 | UI research reference; no authority claim. |
| `research/external-design-register.md` | research | Research | v2-fixed | 3 | Audited. |
| `research/oss-integration-backlog.md` | research | Research | research-reference | 2 | Research backlog; not a contract; deferred/rejected modes noted. |
| `research/prior-art.md` | research | Research | research-reference | 2 | Research registry; decisions checked against external register. |
| `research/standards-claim-register.md` | research | Research | v3-new | 2 | Uses/aligns/partial/none; no uncertified conformance. |
| `research/design-decision-register.md` | research | Research | v3-new | 3 | Single owner/status/dependency register for all open decisions. |
| `research/upstream-adoption.md` | research | Research | v2-fixed | 3 | Research; pin/license/conformance gates checked. |
| `verification/README.md` | index | Verification | index | n/a | Navigation/index only. |
| `verification/evidence-collection.md` | target | Verification | v2-fixed | 3 | Audited. |
| `verification/keyless-signing-mode.md` | current | Verification | v2-fixed | 3 | Audited. |
| `verification/transparency-modes.md` | current | Verification | v2-consistent | 2 | Current transparency modes checked; offline coverage semantics noted. |
| `verification/trusted-verifier.md` | current | Verification | v2-fixed | 3 | Audited. |
| `verification/verification-profile.md` | current | Verification | v2-consistent | 2 | Current profile contract checked; candidate-tree verification remains target. |
| `verification/verifier-provenance.md` | target | Verification | v2-fixed | 3 | Audited. |
| `verification/conformance-vectors.md` | target | Verification | v3-new | 3 | JSON fixtures and negative cases for provenance/evidence/landing. |

## T2 architecture/hosts/control-plane audit

| Page | Lifecycle | Disposition |
|---|---|---|
| `architecture/README.md` | index | Navigation only. |
| `architecture/directory-structure.md` | historical | Historical layout; not current guidance. |
| `architecture/factory-product-consumer.md` | mixed | Factory/product/consumer modes and root custody checked; managed mode remains target. |
| `architecture/repository-layout.md` | current | Current repository layout checked; no new design-level contradiction. |
| `architecture/runtime-contract.md` | current | Observe vs runtime evidence, candidate-tree verification, and no merge authority checked. |
| `architecture/source-layout.md` | transitional | ADR 0039 remains Proposed; no target presented as current. |
| `hosts/README.md` | index | Navigation only. |
| `hosts/gh-aw-integration.md` | target | Execution substrate vs admission controller boundary checked; signing stays main-controlled. |
| `hosts/host-adapters.md` | mixed | Pure host adapters; control plane does not merge; injected Decision is not target authority. |
| `control-plane/README.md` | index | Navigation only. |
| `control-plane/final-control-plane-service.md` | target | Publisher/UX-only boundary, signer custody, no merge/root/reviewer keys, target gates checked. |

Findings: the gate import closure never depends on the service/FastAPI/forge SDK;
the service publishes/UX only; the merger is a separate identity; the control
plane never becomes admission authority. No design-level contradiction found.

## T3 permits/ledger current-vs-target audit

| Page | Lifecycle | Disposition |
|---|---|---|
| `permits/README.md` | index | Navigation only. |
| `permits/permit-signing.md` | current | Current detached-signing preview vs target split objects checked; permit signer clarified as gate-authorized, not per-PR root. |
| `permits/mechanism-token.md` | current | Token precedence/read-only checkout checked; no authority claim. |
| `permits/merger-identity.md` | current | Current direct-merge limits and target landing-object consumer role checked. |
| `permits/ledger.md` | current | Current local/preview ledger vs target authoritative signed/checkpoint ledger checked. |
| `verification/trusted-verifier.md` | current | Current verifier limits and target candidate-tree/coverage section checked. |
| `admission/landing-authority.md` | target | Canonical landing object/ledger lease/checkpoint checked. |

Findings: current pages label the preview and do not claim target fields as live;
the target split keeps receipt/ACA/permit separate; only a gate-authorized permit
+ ledger consumption authorizes. No receipt-as-permit contradiction found.

## T4 ADR 0001–0044 deep consistency sweep

- 44 registered ADRs checked; accepted decisions were not rewritten.
- ADR 0002/0005 terminology notes align “independent attestations” with distinct
  claimed seats and registry-verified independence.
- ADR 0009 clarifies that trust-domain/credential collusion controls are outside
  the current `Attestation` schema.
- ADR 0013/0018 carry target notes that `result_tree_sha` is the candidate/
  landing tree for a queue landing, not merely the PR head.
- ADR 0020 carries the DecisionReceipt/LandingReceipt split note; receipts still
  never embed signatures and never authorize.
- ADR 0028/0029/0031/0033 are Deferred root/ledger recovery/establishment
  decisions: boundaries, not current contracts; ADR 0046 is the target root
  lifecycle.
- ADR 0038 is Experimental control-plane boundary; ADR 0041–0044 are accepted
  final-state targets; ADR 0045–0048 are Proposed targets.
- No accepted ADR contradicts a current design page. Remaining differences are
  target/deferred decisions, explicitly labeled.

## T5 standards claim register v2

- Added `research/standards-claim-register.md` as the single claim vocabulary
  (`uses/aligns/partial/none`; no uncertified `conforms`) and removed the
  duplicate table from competitor adoption.
- Flagged the high-risk claims: messageSignature-over-PAE is compatibility-only,
  TUF snapshot/targets are not implemented, Witness step graph is not
  implemented, AIBOM mapping is partial, A2A is none, SCITT/Rekor/TSA are
  deferred.
- Every external source in the external register has an adopt/borrow/reference/
  defer/reject mode; the standards register does not add a dependency.

## T6 design decision register

- Added `research/design-decision-register.md` with 42 decisions and
  `decided/recommended/open/deferred/blocked-on-root` status, owner, dependency,
  next action, and source links.
- Consolidated the duplicated “Open questions/decisions/items” sections in
  authority philosophy, competitor adoption, root lifecycle, landing authority,
  verifier provenance, evidence collection, seat registry, and reviewer
  onboarding into one canonical pointer.
- No unresolved decision is duplicated across pages; page sections now record
  context only.

## T7 verifier/evidence conformance design

- Added `verification/conformance-vectors.md` with illustrative JSON vectors for
  verifier provenance, raw EvidenceCollection, EvidenceSummary, and
  EvidencePolicy.
- Added negative cases V-N1–V-N9, E-N1–E-N10, L-N1–L-N4 (missing provenance,
  unpinned builder, tree/epoch/checkpoint mismatch, replay, frozen root, raw/
  claimed evidence, duplicate/conflict, expiry, Rego error, redaction/retention,
  landed-tree mismatch, double permit, stale lease, partial batch).
- No executable tests or runtime dependency; P1 maps these to schema/conformance
  fixtures.

## T8 root lifecycle runbook integration

- PR #779 (root runbook) is merged into the P0b branch, not `main`; its runbook
  was copied into this docs branch as a design deliverable without touching code.
- Linked the runbook from root operations, coverage matrix, and root-manifest
  lifecycle.
- Reconciled RootCheckpoint vs LedgerCheckpoint sequence spaces, freeze state/
  epoch, threshold proof role/payload, and C0-critical requiring at least
  Standard profile.
- The runbook remains target/P1; no root ceremony or code is claimed live.

## T9 Tier 0 first-value design

- Added `adoption/first-value.md`: `ch demo` (60s) report contract, Tier 1
  observe, Tier 2 shadow, upgrade boundaries, success metrics, negative
  acceptance, and non-goals.
- Demo must show forged-check, stale/rebase, replay, and tamper denials, with
  real/synthetic labels and `authorizes_merge: false`.
- Observe is a risk summary, not admission; shadow never publishes
  `change-harness/verdict` success; no App/root/secret below its tier.
- Metrics are local/opt-in; no telemetry by default.

## T10 final v3 closure

| Task | Deliverable | Commit / evidence |
|---|---|---|
| T1 Adoption/consumer | Tier necessity matrix + page dispositions | `4995f83` |
| T2 Architecture/hosts/control-plane | Boundary audit + dispositions | `b5ee345` |
| T3 Permits/ledger | Current-vs-target audit + signer clarification | `2db2278` |
| T4 ADR sweep | 44 ADRs + amendment notes | `f1b3cc0` |
| T5 Standards | Single claim register | `0e633e4` |
| T6 Decisions | 42-decision register + canonical pointers | `d4ae136` |
| T7 Conformance | Provenance/evidence vectors + 23 negative cases | `ae45bd8` |
| T8 Root runbook | Runbook imported/linked/reconciled | `18c02bb` |
| T9 First value | Tier 0–2 flow, metrics, upgrade boundaries | `ab904f3` |
| T10 Closure | Full matrix/ADR/technical/advancedness + PR merge-main reconciliation | this commit |

Acceptance: all T1–T10 are DONE; 67 inventory pages have dispositions; 44
registered ADRs are swept; core pages have technical checks; advancedness is
scored by layer/page; registers and runbook/first-value are linked; docs tests
pass; no code/workflow/pin changes.

## Post-T10 decision closure

- Decision register resolved 33 `decided`, 5 `recommended`, 0 `open`:
  D1 category, D6 ACA home, D8 first external producer/consumer, and D16
  managed/BYOK assurance now carry recommendations; D12 default root is
  recommended. 3 `deferred` (D3 permit budgets, D21 SLSA level, D34
  trust-domain source), and 1 `blocked-on-root` (D5 public “constitutional”).
- Added the V3 resolved defaults for root profiles/checkpoint cadence, verifier
  observer/builder/hosted coverage, evidence retention/storage/multiplicity,
  landing serial/batch/cache/pinning, seat registry signer/multiplicity/cadence,
  reviewer onboarding, and observe receipt signing.
- These are design defaults; lowering a security threshold requires a C0.

## Design assurance plan

- Added `research/design-assurance-plan.md`: independent review, formal model,
  conformance/interoperability, adversarial benchmark, and standards/neutral-home
  phases, with acceptance gates and current status.
- It keeps the audit honest: design docs are internal evidence; external
  review/formal/conformance/benchmark are still required before “advanced” or
  conformance-adjacent public claims.

## T1 adoption/consumer audit

| Page | Lifecycle | Disposition |
|---|---|---|
| `adoption/README.md` | index | Navigation only. |
| `adoption/adoption-experience.md` | target | Added the Tier necessity matrix; Tier 0/1 gap and Tier 4 blocked state remain explicit. |
| `adoption/local-ui.md` | current | Read-only local console; no App/secret/root creation and no merge authority; consistent. |
| `adoption/new-project-bootstrap.md` | current | Scaffold only; no reviewer authority/root/secrets; consistent. |
| `adoption/provisioning-and-onboarding.md` | target | Tier mapping and handoff boundary checked against role/root contracts; target-only. |

Findings: no adoption page presents target automation as current. The Tier 0
demo and Tier 1 observe metrics remain target; Tier 2 must not publish
`change-harness/verdict` success; Tier 3 is R0-only; Tier 4 remains blocked.

## Corrections applied in this pass

1. `docs/glossary.md` defined ACA twice; removed the duplicate and kept the
   richer definition (line attribution/model/tool trace/redaction/coverage).
2. `docs/design/admission/c0-standing-grants.md` said “independent reviewer
   attestations/seats”; aligned with `role-contract.md`: distinct **claimed**
   seats, independence verified only with supporting evidence.
3. `docs/design/permits/merger-identity.md` listed `epoch` twice in the landing
   object; removed the duplicate.
4. `docs/design/verification/trusted-verifier.md` still said “no hidden-test
   oracle” after documenting that one exists; corrected the status sentence to
   the same-interpreter residual (D-15) and the missing live receipt producer.
5. This v2 record closes the first audit's explicit coverage gap: the seven pages
   added after `3472a07` are now inventoried and swept, and the new seat
   registry is included. The first audit links here instead of implying full
   coverage.
6. Added a target seat/identity registry contract to connect the role contract,
   functionary mapping, and “verified independence”; the prior design named the
   registry as a blocker without defining it.

### Correction re-check

| Page | Correction | Re-read |
|---|---|---|
| `docs/glossary.md` | ACA duplicate removed; landing/evidence/checkpoint terms aligned | yes |
| `admission/c0-standing-grants.md` | “independent reviewer” → distinct claimed seats | yes |
| `permits/merger-identity.md` | duplicate `epoch` removed; canonical landing object referenced | yes |
| `verification/trusted-verifier.md` | stale “no hidden-test oracle” status corrected | yes |

## ADR consistency sweep

All 44 registered ADRs (the 0001–0048 sequence has gaps) were checked against
the current design pages. Accepted
ADRs were not rewritten; where terminology changed, an amendment note was added.

| ADR | Title | Status | Audit action |
|---|---|---|---|
| 0001 | Target layout and C0 migration | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0002 | Agent-native authority for R0-R3 | Accepted | Checked; terminology/amendment note where the ADR text predates claimed/verified, RootCheckpoint, or receipt/permit split. |
| 0003 | Reuse proven primitives and standards | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0004 | C0 minimization to gate, root, and security boundaries | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0005 | Human-minimal operating policy | Accepted | Checked; terminology/amendment note where the ADR text predates claimed/verified, RootCheckpoint, or receipt/permit split. |
| 0006 | Local agent trust boundary | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0007 | The root of trust belongs to each deployment | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0008 | Adopt gh-aw as GitHub Agent Execution Substrate | Proposed | Proposed/deferred; checked for conflict with current target pages. |
| 0009 | Author-agnostic admission and reviewer-only independence | Proposed | Checked; terminology/amendment note where the ADR text predates claimed/verified, RootCheckpoint, or receipt/permit split. |
| 0010 | Managed Root Custody and Reviewer Connectors | Withdrawn | Checked against current authority/design; no new design-level conflict. |
| 0011 | Third-party integrations are adapters and a registry | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0012 | The CLI is C0 only where it carries gate authority | Superseded | Historical/rejected decision; checked as boundary only. |
| 0013 | The C0 approval path — one signed file, two read sites, zero new capabilities | Accepted | Checked; terminology/amendment note where the ADR text predates claimed/verified, RootCheckpoint, or receipt/permit split. |
| 0014 | The consumer owns its risk policy, and the root signs it | Proposed | Proposed/deferred; checked for conflict with current target pages. |
| 0016 | Structural skips are classified out of the zero-skip rule, and the classification is data a PR cannot edit | Rejected | Historical/rejected decision; checked as boundary only. |
| 0018 | A test removal is a C0 decision with evidence, not a silent gate failure | Deferred | Checked; terminology/amendment note where the ADR text predates claimed/verified, RootCheckpoint, or receipt/permit split. |
| 0019 | Registering a new `src/change_harness/*.py` module in the gate lists | Superseded | Historical/rejected decision; checked as boundary only. |
| 0020 | A receipt names the signature it relies on, and never carries one | Accepted | Checked; terminology/amendment note where the ADR text predates claimed/verified, RootCheckpoint, or receipt/permit split. |
| 0022 | CI on main is required; infrastructure must not masquerade as a verdict | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0023 | `ch doctor` rejects unfilled scaffold placeholders across every live root file | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0024 | A phase the gate cannot run must be declared externally satisfied; the verdict never executes it | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0024-rev-1 | `static` is not "already produced by the same job"; the verdict never ran it | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0027 | The evidence tree takes the head's pinned files and the head's lock | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0028 | A deployment whose root key is unavailable can recover its root | Deferred | Proposed/deferred; checked for conflict with current target pages. |
| 0029 | Installing the first usable root on a deployment that never held one | Deferred | Proposed/deferred; checked for conflict with current target pages. |
| 0030 | `reuse.ref` is a floor, not a pin | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0031 | Recovery when the ledger predates `root_key_id` | Deferred | Proposed/deferred; checked for conflict with current target pages. |
| 0032 | The root layout is an explicit input, not a derived fact | Deferred | Proposed/deferred; checked for conflict with current target pages. |
| 0033 | An establishment is admitted only from a record outside the pull request | Deferred | Proposed/deferred; checked for conflict with current target pages. |
| 0034 | The pin move is a principal action, recorded against a reviewed pin line | Deferred | Proposed/deferred; checked for conflict with current target pages. |
| 0035 | This repository carries no consumer's name | Rejected | Historical/rejected decision; checked as boundary only. |
| 0036 | The minimal C0 trust base and pin-coupled changes | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0037 | No-root bootstrap for the reference repository | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0038 | The control plane is an optional service boundary, not a gate dependency | Experimental | Checked against current authority/design; no new design-level conflict. |
| 0039 | Break the verification cycle before any package move | Proposed | Proposed/deferred; checked for conflict with current target pages. |
| 0040 | v0.1 authority decisions — minimal C0, no-root preview, current layout, experimental control plane | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0041 | Final-state hosted control plane, Managed App, Remote UI, and private GitLab | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0042 | Final-state authority, target/current reconciliation, and rollout | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0043 | Hosted control-plane service contract, tenancy, Remote UI, and private GitLab | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0044 | Managed App key custody and merge authority | Accepted | Checked against current authority/design; no new design-level conflict. |
| 0045 | Local-first evidence is observation, not authorization | Proposed | Target contract updated; remains Proposed, not live. |
| 0046 | Root lifecycle is versioned, thresholded, and expiring | Proposed | Target contract updated; remains Proposed, not live. |
| 0047 | Enforce-mode evidence requires verifier-run provenance | Proposed | Target contract updated; remains Proposed, not live. |
| 0048 | Evidence collection is a signed policy over functionary-mapped attestations | Proposed | Target contract updated; remains Proposed, not live. |

## Core-page technical correctness

| Page | Threat | Authority | Data/state | Failure | Crypto | Standards | Scope | Finding/action |
|---|---|---|---|---|---|---|---|---|
| `admission/role-contract.md` | yes | yes | yes | yes | n/a | yes | yes | Review binding changed to head_tree/policy; base is context. |
| `admission/landing-authority.md` | yes | yes | yes | yes | yes | yes | yes | Canonical landing object, two-phase reserve/activate, lease/fencing, freeze/expiry. |
| `admission/seat-registry.md` | yes | yes | yes | yes | yes | yes | yes | Added to define seat/identity/independence; target. |
| `authority/root-manifest-lifecycle.md` | yes | yes | yes | yes | yes | yes | yes | RootCheckpoint state/epoch, DSSE domain separation, C0-critical Standard. |
| `authority/c0-and-root.md` | yes | yes | yes | yes | yes | yes | yes | Checked; root target linked to RootManifest. |
| `verification/verifier-provenance.md` | yes | yes | yes | yes | yes | yes | yes | Observer separation, raw sandbox bytes, deterministic concurrency, expiry. |
| `verification/evidence-collection.md` | yes | yes | yes | yes | yes | yes | yes | Raw collection vs EvidenceSummary, trust ladder, digest/privacy. |
| `permits/ledger.md` | yes | yes | yes | yes | yes | yes | yes | landing_object_id, lease/fencing, Root/ledger checkpoints, threshold signing. |
| `permits/permit-signing.md` | yes | yes | yes | yes | yes | yes | yes | Canonical landing fields; receipt-not-authority separation. |
| `permits/merger-identity.md` | yes | yes | yes | yes | yes | yes | yes | Duplicate epoch removed; canonical landing reference; member-set check. |
| `research/authority-philosophy.md` | yes | yes | yes | n/a | n/a | yes | yes | Proof of authorization, what-it-does-not-prove, non-goals. |
| `research/external-design-register.md` | n/a | n/a | n/a | n/a | n/a | yes | yes | Modes normalized; no runtime dependency granted. |

“yes” means the section is present and consistent with the current design; it is
not a claim that the target is implemented.

## Layer advancedness

| Layer | Score | Evidence | Constraint / deferral |
|---|---|---|---|
| Authority/root | 3 | C0-scoped vs critical, thresholds, rotation/revocation/freeze, RootCheckpoint, recovery. | Root ceremony and operator drills are deployment gates. |
| Admission/identity | 2 | Author-agnostic base, optional overlay, seat registry, claimed/verified independence. | Registry is target; R1 remains blocked without it. |
| Evidence | 3 | Raw collection vs verifier summary, functionary/trust ladder, coverage, retention/privacy. | No evidence warehouse/graph dependency. |
| Landing | 3 | Canonical landing object, exact candidate tree, two-phase reservation, lease/fencing, batch target. | Batch/partial landing is target-only. |
| Verification | 3 | Observer provenance, no key in sandbox, immutable inputs, deterministic concurrency. | Hosted runner image is observed, not digest-pinned. |
| Standards/interop | 2 | DSSE/Sigstore/in-toto/SLSA/TUF model/Witness model/Git AI/OIDC; honest scope limits. | SCITT/Rekor/TSA deferred; A2A rejected; no conformance claim. |
| Adoption/consumer | 2 | Tier ladder, local UI boundary, onboarding; Tier 0 demo remains a gap. | Do not claim full human-out-of-loop before Tier 0. |
| Design governance | 2 | Inventory/status dimensions/audit v2/review record; full matrix now present. | Per-page advancedness is still area-level for non-core pages. |

## Advancedness scorecard

Scores are design-level (0–3), not implementation claims. A score ≤1 requires a
target note or a design fix; a new platform is never the fix.

| Area | Score | Evidence / boundary |
|---|---|---|
| Problem framing and non-goals | 3 | Agent change authorization, not review/firewall/sandbox/orchestrator; explicit non-goals across pages. |
| Authority and separation of powers | 3 | Gate/clerk/adjudicator/merger/root separation; C0-scoped/critical; threshold proof; no service merge authority. |
| Evidence independence and coverage | 3 | Evidence outside the PR; split envelopes; claimed/verified; executed/observed/unobserved; INCOMPLETE never passes. |
| Exact landing/queue model | 3 | Landing object, candidate tree, provider-neutral LandingPort, lease/checkpoint, landed-tree mismatch incident. |
| Root/crypto lifecycle | 3 | TUF-inspired profiles, two-sided rotation, revocation/freeze, checkpoint, recovery; no TUF runtime claim. |
| Verifier provenance | 3 | Observer outside sandbox; builder identity; immutable inputs; root/epoch/checkpoint/nonce binding; hosted-runner coverage. |
| Standards/interoperability | 2 | in-toto/SLSA/Sigstore/TUF model/Witness model/Git AI/OIDC mapped; SCITT/Rekor/TSA deferred; A2A rejected; no conformance overclaim. |
| Failure-mode/fail-closed completeness | 3 | Missing/stale/expired/conflicting/tampered/replayed/partitioned/unpinned states are specified as INCOMPLETE/BLOCKED. |
| Scope discipline | 2 | External register rejects full platforms and no vendor is a trust root, but the target surface still includes batch, root succession/operator change, multi-stage evidence policy, ACA neutral-home work, and onboarding automation. A v0 consumer slice is required. |
| Clarity and implementability | 2 | Target pages are dense and overlap in terminology; the glossary and v2 audit reduce this, but implementation handoff still needs a separate plan. |

**Upgrade list (design-level, justified):**
- Keep the split-object + coverage model; do not merge receipt/permit to simplify.
- Keep the external register as the gate for new references; no new dependency.
- For implementation handoff, use the existing target contracts; do not add a
  second policy/identity/evidence engine.
- If a future change adds a new authority decision, it needs a Proposed ADR and
  a threat/failure section, not just prose.
- Defer batch landing, root succession/operator-change drills, evidence stages
  beyond verifier/review, ACA neutral-home work, and Tier 3 onboarding automation
  until a Tier 0/1 consumer exists. The seat registry is the one new target
  contract required to make claimed/verified independence coherent.

## Four-role review

Reviewers: security/crypto, distributed systems, standards/agent safety,
product/architecture. Verdicts and required changes are recorded here after the
docs-only review.

| Role | Verdict | Required changes accepted |
|---|---|---|
| Security/crypto | APPROVE WITH CHANGES | Signed-object domain separation; freeze state/epoch; sandbox bytes are raw; collection digest preimage; canonical landing object/batch identity. |
| Distributed systems | APPROVE WITH CHANGES | `landing_object_id` + one live permit/lease; two-phase reserve→verify→activate; freeze/expiry at consumption; lease fencing; batch/partial landing; review-binding fix; deterministic provenance selection. |
| Standards/agent safety | APPROVE WITH CHANGES | Standard DSSE `dsseEnvelope` for v1; unify `raw/claimed/verified`; C0-critical requires Standard+; RootCheckpoint vs LedgerCheckpoint; retention/privacy/redaction rules. |
| Product/architecture | APPROVE WITH CHANGES | Review binding contradiction fixed; status dimensions defined; audit is now reviewed; seat-registry contract added; external-register modes normalized; coverage matrix updated. |

Changes incorporated in the pages above: split raw collection vs verifier
EvidenceSummary; `raw/claimed/verified` ladder; v1 DSSE `dsseEnvelope` with
messageSignature only as a labeled compatibility profile; RootCheckpoint state
and separate LedgerCheckpoint; C0-critical minimum Standard profile;
canonical landing object with `landing_object_id`, threshold proof, root/ledger
checkpoints, evidence/provenance expiry, and registry digest; two-phase
reserve/activate; bounded lease/fencing; batch explicitly target-only; seat
registry contract; status-dimension vocabulary; external-register modes.

## Validation

Result at the audit commit: 54 docs/ADR/layout/README contract tests pass;
`check_docs_integrity.py` and `check_encoding.py` pass; only `docs/**` changed.

```bash
PYTHONPATH=src python -m unittest \
  tests.contract.docs.test_design_inventory \
  tests.contract.docs.test_design_truth \
  tests.contract.docs.test_docs_index \
  tests.contract.docs.test_docs_layout \
  tests.contract.docs.test_docs_integrity \
  tests.contract.docs.test_adr_index \
  tests.contract.docs.test_readme_contract
python tools/check_docs_integrity.py --root .
python tools/check_encoding.py --root .
git diff --check
```

## Scope limits (what this audit does not claim)

- Code-vs-design drift is out of scope; other agents own implementation status.
- Non-core pages (adoption/UI, architecture, current permits/ledger, hosts/
  control-plane, research) are consistency-level checks, not full threat-model
  re-derivations.
- Accepted ADRs are checked at status/authority-relation level and are not
  rewritten; historical/rejected ADRs are boundaries, not current contracts.
- Advancedness scores are design-completeness scores, not market or
  implementation claims.

## Boundary

This completes the **design-level** v2 audit. It does not claim that ADR
0046–0048 are live, that the root ceremony is done, or that verifier provenance/
evidence collection are implemented. Implementation handoff and code-vs-design
drift remain separate work.
