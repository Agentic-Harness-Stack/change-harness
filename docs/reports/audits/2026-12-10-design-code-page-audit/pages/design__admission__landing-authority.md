# Page audit: docs/design/admission/landing-authority.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (reviewed target design, 2026-12-10; not a current implementation claim)
Audit state: design-judged
Doc reader: Kilo (batch4-target-4)
Code verifier: Kilo (same pass, read-only inspection at base; no tests executed)

Labeling: **correct**. The header says "Status: **reviewed target design**,
2026-12-10. ... It is not a current implementation claim" (L3-5). The page also
says landing authority depends on three target contracts and "must not be called
complete without them" (L193-206). The current permit and ledger are materially
different, and the page does not claim them as the landing object.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **reviewed target design**, 2026-12-10. ... It is not a current implementation claim." (L3-5) | status | target | Page L3-5, L193-206; ADR 0045/0046/0047/0048 are Proposed/none (`docs/adr/status.json:464-499`); no LandingPort/landing-object permit at base. | verified | Correct target label. |
| C02 | A permit authorizes a landing object with repo, base_sha/base_tree, head_sha/head_tree, candidate_tree, diff_digest, changed_paths, policy/evidence/verifier/review/root/epoch/checkpoint/threshold, nonce, and expiry (L9-23). | schema/authority | target | Page L11-23; base permit v0.1 has base/head/head_tree/result_tree, policy/evidence/root_key/epoch/revocation/ledger_seq/nonce/expiry, but no base_tree, diff, changed_paths, verifier provenance, root manifest, checkpoint, threshold, or review digests (`spec/admission/schemas/merge-permit.schema.json:7`; `src/change_harness/verification/permit.py:140-173`). | contradicted | Target contract is materially larger than the current permit; every field needs a consumer. |
| C03 | `head_tree` is not `candidate_tree` unless the landing is a clean fast-forward with an unchanged base; a squash/rebase/queue position produces a new candidate tree; the permit binds the base because a rebase can preserve the head tree but change the base (L27-31). | verification | target | Page L27-31; base permit sets `result_tree_sha` to the PR head tree and has no candidate tree (`src/change_harness/verification/permit.py:153`); base docs say the target schema adds candidate/landed tree (`docs/design/permits/ledger.md:48-50`). | not-found | Target only. A post-base commit adds a candidate-tree permit; it is outside the audit base (drift hint only). |
| C04 | A permit is single-use, audience-bound, root/epoch/checkpoint-bound, and has a threshold proof; replaying it is a different landing object and is refused (L32-33). | authority/replay | target | Page L32-33; base permit has `nonce`, `epoch`, `expires_at`, `consumption_slot`, but no audience/root manifest/checkpoint/threshold; `LocalLedger.consume` checks permit id/expiry/schema/request id (`src/change_harness/verification/ledger.py:41-88`). | contradicted | Replay primitives exist only partially; the landing-object binding is missing. |
| C05 | `CONSUMED(slot, attempt)` checks the root manifest digest, epoch, checkpoint seq, threshold proof, evidence collection digest, verifier provenance digest, and candidate tree atomically; a mismatch is INVALIDATED; the merger consumes for the landing object and records the result; the landed tree is recorded after the forge reports it (L34-39). | ledger/authority | target | Page L34-39; base ledger consume is local-only, checks permit id/expiry/schema/request id, and has no root/checkpoint/provenance/collection checks (`src/change_harness/verification/ledger.py:41-158`); the two-ledger preview is documented (`docs/design/permits/ledger.md:3-13`). | not-found | Target only. There is no atomic multi-object consume at base. |
| C06 | LandingPort is provider-neutral with opaque refs and capability flags: observe, candidate, enqueue, dequeue/invalidate, landing, revert, capabilities; core must not contain GitHub-shaped defaults (`merge_group_ref`, `main`, `app_id`, check-run ids) (L43-62). | architecture/port | target | Page L43-62. Base already has a provider-neutral `MergeQueuePort`/`SerialMergeQueue` with enqueue/plan/merge/advance_base and candidate-tree checks (`src/change_harness/review/merge_queue.py:174-295`), but no observe/landing/revert/capabilities. Base permit still defaults `merge_group_ref` to `refs/heads/gh-readonly-queue/main/...` and carries app_id/check_run_id (`src/change_harness/verification/permit.py:154,167,169`). | contradicted | The design says "introduce a port" but an existing `MergeQueuePort` is a partial foundation; the two abstractions must be reconciled. The current permit contains exactly the GitHub-shaped defaults the page says core must not contain. |
| C07 | Provider models: GitHub merge queue (candidate is queue tip, base advance invalidates), GitLab merge trains (train tip, failure drops/recreates), Gerrit submit (relation chains/topics, candidate may be unavailable), direct merge as explicitly weaker mode; if candidate/landing_observed are unavailable, the receipt states weaker coverage (L64-78). | provider behavior | target | Page L64-78; base hosts exist for GitHub, GitLab, Gerrit (`src/change_harness/hosts/`), but no landing-group/candidate-tree provider implementation; the merge queue is serial only. | not-found | Target only. Provider-neutral capability flags are not implemented. |
| C08 | State machine: OBSERVED → VERIFIED → ADJUDICATED → PERMITTED → QUEUED → LANDING → LANDED → VERIFIED_LANDING → REVERTED, with idempotency keys and fail-closed transitions; base advance invalidates pending permits and requires re-verification/re-permit (L82-104). | lifecycle | target | Page L82-104; no LandingPort/state machine; base merge queue has enqueue/plan/merge/advance_base only. | not-found | Target only. |
| C09 | Crash recovery: one authoritative gate ledger; local ledgers observation-only; CONSUMED is a lease `(permit_id, slot, attempt)`, not a one-shot irreversible write; retry same slot idempotent, different slot replay refused; reconcile ledger-first intent/forge-first outcome; rebuild queue state from ledger+forge (L94-104). | recovery | target | Page L94-104; base has two ledgers (branch and local) and the local one is not authoritative (`docs/design/permits/ledger.md:3-13`); base ledger has no slot/attempt/lease semantics. | contradicted | Target contract conflicts with the current two-ledger preview; the authoritative ledger/lease must land first. |
| C10 | Batch semantics: a batch landing group authorizes the batch candidate tree, not individual PR trees; per-PR permits cannot authorize a batch; a batch failure invalidates all members; auto-revert of one member is unsafe; revert is a new admitted change or root break-glass at batch granularity (L106-113). | batch/authority | target | Page L106-113; base merge queue has `batch_id` on `QueueEntry` but no batch landing/revert semantics (`src/change_harness/review/merge_queue.py:50-75`); no batch permit. | not-found | Target only. |
| C11 | Review evidence reuse: a queue position change does not invalidate review evidence if head tree/attestations are unchanged; a base change invalidates the candidate tree/permit, but review evidence may be reusable if bound to head tree and policy, not the base (L115-120). | evidence | target | Page L115-120; base evidence/permit binding is head-tree/policy; no explicit review-evidence reuse rule or candidate/base split. | not-found | Target only. |
| C12 | Minimal v0.1 ledger: one authoritative ledger on the gate/merge path; event envelope with seq/prev/type/repo/change/permit/slot/attempt/base/head/trees/merge_commit/digests/authority/root_key_id/actor/timestamp; Ed25519 signature pinned in the root registry; events CONSUMED/LANDED/VERIFIED_LANDING/FAILED/ABANDONED/REVERTED/CHECKPOINT; signed checkpoints; pointer evidence; ledger proves inclusion/order, not completeness (L124-142). | ledger/schema | target | Page L124-142; base branch/local ledgers are a v0.1 preview, not one authoritative ledger (`docs/design/permits/ledger.md:3-13,59-81`); base event enum is only CONSUMED/MERGED/FAILED (`spec/admission/schemas/ledger-event.schema.json:37-47`); base local ledger is unsigned (`src/change_harness/verification/ledger.py:29-158`). | contradicted | The "Minimal v0.1" heading is ambiguous: this is not the current v0.1 ledger, it is the target. Name it target to avoid an overclaim. |
| C13 | Determinism boundary: deterministic policy evaluation over policy/evidence/base/head/risk, quorum counting, permit construction, ledger reduction, receipt derivation, queue ordering, and tree prediction with pinned Git/merge algorithm; models may produce signed inputs but never authority (L146-157). | determinism | target | Page L146-157; base has deterministic policy/permit/merge-tree primitives, but no landing-object permit/ledger reduction; the design correctly says reviewer judgments are not reproducible. | verified | Sound boundary; target implementation still missing. |
| C14 | Security invariants: only a gate/root-signed permit bound to the landing object and consumed against the authoritative ledger authorizes; receipt/ACA/transcript/hook/vendor finding are claims; enforce never reads unsigned local observe artifacts; missing/expired/unknown/non-monotonic/base-tree mismatch fails closed; hooks are UX; no key material in repo/control plane/agent/logs; Cordum is BUSL design-only (L159-177). | security | target | Page L159-177; base has signed evidence/permit and keyless primitives, but no landing-object permit/authoritative ledger; `docs/design/permits/ledger.md:3-13` confirms local observe risk; no Cordum code was found. | verified | Invariants are sound; implementation is target-only. |
| C15 | Open items and prerequisites: cache candidate computation, decide batch permit shape (recommended batch envelope), pin Git/merge-tree versions with cross-version fixtures, decide external anchor (Git tag/release vs Rekor), build provider conformance and negative tests. Landing authority depends on root lifecycle (0046), verifier provenance (0047), and evidence collection (0048) (L179-206). | open/dependency | target | Page L179-206; ADR 0046/0047/0048 are Proposed/none; no provider conformance suite; no negative tests for forged local PASS, forged CONSUMED, truncation, stale queue base, replay, batch failure, batch-member revert. | not-applicable | Correctly unresolved/target-only. All three prerequisites are unready. |

## Findings

- The design is advanced and the problem is real: a PR-head permit cannot
  authorize a merge-queue/rebase/squash/batch landing. The landing object,
  base binding, candidate tree, replay/lease semantics, and weaker direct-mode
  coverage are the right shape.
- C06 is the most actionable design gap: the repository already has a
  provider-neutral `MergeQueuePort`/`SerialMergeQueue` with candidate-tree
  checks. The page says "introduce a port" without referencing it. The design
  should either extend that port or state why it is replaced; otherwise two
  queue abstractions will drift.
- C06 also exposes a current-code contradiction: the base permit defaults
  `merge_group_ref` to a GitHub queue ref and carries `app_id`/`check_run_id`,
  while §2 says core must not contain GitHub-shaped defaults. The page labels
  this as target, but the base code demonstrates the gap concretely.
- C02/C04/C05/C08/C09/C12 are target-only. The current permit/ledger lack the
  landing-object fields, authoritative ledger, lease/attempt semantics, and
  checkpoint/provenance binding. The page's "Minimal v0.1" ledger heading
  should say "target" because the current v0.1 has two ledgers and no
  authoritative one (`docs/design/permits/ledger.md:3-13`).
- A post-base commit adds a candidate-tree permit (permit v0.2) and a signed
  local-ledger checkpoint, but they are outside the audit base. They are useful
  as drift hints, not as base evidence; the target landing object is still
  absent.
- C14 is security-correct and does not overclaim: only the permit authorizes,
  receipts/ACA are claims, unsigned local evidence is not read in enforce, and
  hooks are UX.
- Target claims correctly not implemented: LandingPort, state machine,
  batch/revert, authoritative ledger, provider conformance, and negative tests.
  Missing implementation is not stale documentation.

## Dependencies and blockers

- ADR 0045 (split objects/landing authority), ADR 0046 (root manifest/epoch/
  checkpoint), ADR 0047 (verifier provenance), and ADR 0048 (evidence
  collection) are all Proposed/none (`docs/adr/status.json:464-499`). The page
  itself says landing authority must not be called complete without them
  (L193-206).
- A root ceremony/active root, #672, and a valid `root/gates.lock`; the base
  lock has conflict markers at lines 35-41 and is not valid YAML.
- An authoritative ledger on the gate/merge path, with lease/attempt semantics
  and signed checkpoints; the base has two ledgers and a local-only CLI ledger.
- A landing-object permit schema/consumer; base permit v0.1 has no candidate
  tree or landing-object fields.
- A provider-neutral LandingPort or an explicit extension of the existing
  `MergeQueuePort`; GitHub/GitLab/Gerrit landing behavior and capability flags
  are missing.
- Evidence collection and verifier provenance objects; both are Proposed/none.
- Provider conformance fixtures and the negative tests named in §7.
- Pinned Git/merge-tree versions and an external checkpoint anchor decision.
- A batch-permit shape decision (single object vs member permits + batch
  envelope) and a revert policy.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | A PR-head permit cannot authorize a queue/rebase/squash/batch landing; the current GitHub-shaped defaults are a real portability problem. |
| Authority/security fit | strong | Landing object, base binding, one authoritative ledger, fail-closed replay/lease, and "permit only" are the right authority shape. |
| Advancedness | strong | Candidate-tree authorization, batch/revert semantics, crash reconciliation, capability flags, and determinism boundary are advanced. |
| Dependency readiness | very weak | All four related ADRs are Proposed/none; no LandingPort, authoritative ledger, root manifest, provenance, or evidence collection. |
| Operability | weak | No provider landing implementation, state machine, crash recovery, batch revert, conformance suite, or negative tests. |
| Alternatives | adequate | The page rejects direct/observed exact-tree claims and per-PR batch permits, but does not evaluate extending the existing `MergeQueuePort` versus introducing a new LandingPort. |
| Cost/benefit | moderate | High value for enforce mode at scale, but high complexity across permit, ledger, providers, and tests; not a v0.1 authority change. |

## Proposed disposition

- `recommendation`: **implement-later**, staged: provider-neutral port and
  landing-object permit first; authoritative ledger/state machine/batch/revert
  after the root/verifier/evidence dependencies.
- `drift_type`: `valid-unimplemented` target; the design also has an
  implementation gap (existing MergeQueuePort not reconciled) and a current-code
  contradiction (GitHub-shaped permit defaults).
- `repair_target`: design and implementation (reconcile the port, label the
  ledger as target, add schemas/consumers).
- `owner_decision`: yes (landing-object authority, authority ledger, batch/
  revert policy, provider coverage, and the root/verifier/evidence gates).
- Prerequisites: (a) accept ADR 0045/0046/0047/0048; (b) complete the root
  ceremony/#672 and repair `gates.lock`; (c) add the landing-object permit
  schema and consumers; (d) extend or replace `MergeQueuePort` with the
  LandingPort capabilities; (e) implement the authoritative ledger with
  lease/attempt and signed checkpoints; (f) add evidence collection and
  verifier provenance binding; (g) pin Git/merge-tree and add provider
  conformance/negative tests; (h) decide batch permit shape and revert policy.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T4-04 (related to filed `AR-03`).
- **Pages/claims**: `design/admission/landing-authority` C02-C15; related
  `adr/0045`, `adr/0046`, `adr/0047`, `adr/0048`, `design/permits/ledger`,
  `src/change_harness/review/merge_queue.py`,
  `src/change_harness/verification/permit.py`.
- **Decision requested**: Keep the landing-object/LandingPort/lease/batch
  target and stage it, or narrow it to the existing merge-queue primitive and
  defer the full landing authority?
- **Options**:
  - A. Keep the target; implement a landing-object permit and a provider-neutral
    LandingPort first, then the authoritative ledger/state machine/batch/revert.
  - B. Narrow to the existing `MergeQueuePort` plus candidate-tree permit; drop
    batch/revert/landing-observed until a provider needs it.
  - C. Defer the whole landing authority until ADR 0045/0046/0047/0048 are
    accepted and the root/evidence/verifier objects exist.
- **Evidence**: reviewed target status; base permit v0.1 and two-ledger preview;
  existing MergeQueuePort; GitHub-shaped permit default; all related ADRs
  Proposed/none; malformed base `gates.lock`; no provider landing/conformance.
- **Recommendation (proposed)**: A, with B as the minimum first slice if the
  owner wants a narrower v0.1. Do not claim landing authority or exact-tree
  coverage until the landing object is consumed against one authoritative
  ledger.
- **Decision owner**: owner + architecture/security review; owner sign-off for
  the landing-object authority, ledger, and batch/revert policy.
