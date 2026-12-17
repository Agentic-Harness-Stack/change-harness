# Page audit: docs/operations/root/r1-execution-checklist.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main)
Audit bundle base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`; this page entered after that base (ledger triage base `3de7b8bb`)
Lifecycle: current fill-in checklist / target execution (path B), not authorized
Audit state: code-verified
Doc reader: Kilo (wave2-2)
Code verifier: Kilo (wave2-2, same session; commands re-run read-only)

## Verification basis

- Read: `docs/operations/root/r1-execution-checklist.md`, `docs/operations/root/r1-design-partner-plan.md`, `docs/design/verification/phase0-implementation-spec.md`, `docs/design/adoption/live-enablement-decision.md`, `docs/design/authority/root-continuity.md`, `docs/design/authority/root-manifest-lifecycle.md`, `docs/operations/root/c0-approval-runbook.md`, `docs/design/design-contract.md`, `src/change_harness/root/c0_approval.py`, `src/change_harness/verification/verify.py`, `spec/admission/schemas/root-approval.schema.json`.
- Commands run (read-only): `PYTHONPATH=src python3 -m unittest tests.unit.root.test_c0_approval` (4 OK); `grep` for `c0_delegation`; inspect root-approval schema version/fields; inspect `root_state_audit.py` output.
- Current state: root is solo 1-of-1 (`root/trustees.yaml:2-3`), no active signer; live ceiling R0-preview (`root/authority.yaml:16-20`, `live-enablement-decision.md:18-19`).

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **fill-in checklist**, 2026-12-14. It prepares path B; it is not an authorization, key ceremony, or live-enforcement claim." (L3-5) | status | current | `r1-design-partner-plan.md:3` records selected path B, not executed; `live-enablement-decision.md:3` records the decision; no root ceremony has run. | verified | Status is honest. |
| C02 | "Never write private keys, passphrases, tokens, or secret values into this file." (L5-6) | security/policy | current | The checklist is a fill-in table with placeholders; no secret values are present. | verified | — |
| C03 | Related links: R1 plan, 2-of-3 root, C0 approval runbook, live decision, public profile. (L7-11) | path | current | All five target files exist; relative paths resolve from `docs/operations/root/`. | verified | The C0 approval runbook is the v0.1 root-only flow; see C14. |
| C04 | Named inputs: R1 repo, protected branch, implementation/rollback owners, root trustees A/B/C, C0 seats 1/2, R1 reviewer, optional external reviewer; all pending. (L15-27) | plan | current | Template table; current values are placeholders and status pending. | verified | — |
| C05 | "Root is **Standard 2-of-3**. A solo 1-of-1 root cannot process C0 and is not valid for this checklist." (L29-30) | authority/profile | target | `root-manifest-lifecycle.md:43-56` requires at least Standard for C0 and says Basic may not process C0; `root-continuity.md:166` says 1-of-1 cannot process C0-C. Current root is solo/1. | verified | Target rule is correct; current root must be upgraded before this checklist can be executed. |
| C06 | Phase 0 gates: C0Approval v2 root threshold + two seats; `c0_delegation` removed; root-approval schema v2 + nonce replay store; persistent lease/fencing + takeover deadline; post-forge reconciliation; isolated test result channel; base-controlled test/config inputs; root-pinned ledger key + default event signing; Decision/Landing receipt DSSE wiring; R1 routing + candidate-tree permit; freeze/unfreeze + disable/rollback. All marked `pending`. (L34-47) | implementation/status | current | Representative checks: `src/change_harness/root/c0_approval.py:3` says the new verifier is not wired; `verify.py:1532,1777` still has `c0_delegation`; `root-approval.schema.json` is v0.1 root-only; `design-contract.md:1062-1065,1077-1084` lists the remaining C0/lease/ledger/receipt gaps as not live. | verified | The `pending` statuses are accurate; this is not an implemented checklist. |
| C07 | "No ceremony starts while a Phase 0 gate is pending." (L48) | process | target | Consistent with `r1-design-partner-plan.md:35-50` and `phase0-implementation-spec.md:1-18` ("No root ceremony or enforce starts before that"). | verified | Correct sequencing. |
| C08 | Phase 1 root ceremony: three trustees/custody, three public keys, threshold 2-of-3 distinct, replace `root/trustees.yaml` in one C0 change, RootManifest/checkpoint, freeze/revocation documented, restore test, transcript outside repo, no private key in history. (L52-59) | process | target | Consistent with `new-deployment-root.md` and `root-manifest-lifecycle.md`; current root is solo and no new-deployment ceremony has run. | verified | Target process; not executed. |
| C09 | Phase 2 C0 drill matrix: deny C0 without root/seats; deny root-only/singleton; deny/INCOMPLETE one seat; allow root + two distinct seats; deny/INCOMPLETE wrong candidate; deny replay/nonce reuse + incident; frozen during C0; unfreeze/reissue invalidates old; rollback/disable restores observe/shadow. (L65-77) | behavior/drill | target | `tests/unit/root/test_c0_approval.py` covers valid two-root/two-seat, root-only/one-seat failure, duplicate seat/wrong payload, expiry/nonce replay (4 OK). The drill itself is target and requires the unwired verifier and a live root. | verified | Unit semantics exist; the drill is not live. |
| C10 | Phase 3 observe/shadow: non-required check, shadow window, evidence/permit/ledger for every PR, false allow/deny/INCOMPLETE review, verified seat/producers, freeze/disable drill, go/no-go. (L81-87) | process | target | Design/runbook steps; no shadow window has run. | not-applicable | Target. |
| C11 | Phase 4 R1 enforce: required `change-harness/verdict`, R1 permit + candidate tree + signed evidence + one registered seat, blocked merge without permit, one real R1 landing with receipt, one blocked adversarial case, false-deny/latency metrics, rollback; "R2/R3 remain target until a separate decision." (L91-99) | process/status | target | `design-contract.md:125` says the live ceiling is R0-preview; `live-enablement-decision.md:18-19` says R1+ routing is not live. | verified | Correctly target; no R1 enforcement exists. |
| C12 | Rollback: disable required check/return to observe/shadow; freeze issuance/consumption and preserve ledger/receipts; do not delete/rewrite audit evidence; root-signed unfreeze/reissue only after incident review; record rollback event/evidence. (L103-107) | process | target | Consistent with `landing-authority.md` freeze/incident rules and `root-manifest-lifecycle.md`; no drill has run. | not-applicable | Target. |
| C13 | Do not proceed if root private key/passphrase is in repo/CI/agent context; a solo 1-of-1 root is proposed for C0; Phase 0 gates are incomplete; the C0 drill has an unresolved P0; rollback/freeze has not been drilled; the R1 repo has no protected branch or real reviewer seat. (L111-116) | process/security | target | Consistent with the page's status and current root state; no live R1 repo exists. | verified | Correctly blocks execution today. |
| C14 | Link to the C0 approval runbook as related material. (L9; link text "C0 approval runbook") | dependency | current | `docs/operations/root/c0-approval-runbook.md:6-15` says it is verified against `origin/main` at `3f554b9` and covers ADR 0013's `root-approval` flow; it is the v0.1 root-only path. The checklist's Phase 0 requires C0Approval v2 with two seats (`L36-37`), which is not in that runbook. | verified | Link exists, but the runbook is v0.1/root-only and cannot implement the checklist's target C0Approval v2 step. |

## Findings

- `C14` — stale dependency. The checklist correctly says C0Approval v2 is pending, but its "Related" section links the ADR 0013 v0.1 root-approval runbook without qualification. That runbook was verified against commit `3f554b9` and documents a single root signature, not root threshold + two C0-scoped seats. After Phase 0, the runbook will be superseded; the link should be annotated "v0.1/root-only; do not use for C0Approval v2" or replaced by a new runbook when the verifier is wired.
- `C06`/`C09` — the pending statuses are accurate. The unit tests for `verify_c0_approval` cover the positive and negative seat/threshold/nonce semantics, but the module is explicitly not wired into admission (`c0_approval.py:3`), and `c0_delegation` remains in `verify.py`. The checklist does not overclaim a live drill.
- `C05`/`C15` — the checklist is a target path for a Standard 2-of-3 root; current root is solo 1-of-1 and cannot process C0. The page says it prepares path B and is not an authorization, so this is a correct target label, not a contradiction.
- `C07`/`C08` — sequencing is consistent with the R1 plan and Phase 0 implementation spec; no ceremony should start until the gates pass.
- `C09` — the drill matrix expects "root + two distinct seats -> ALLOW"; the unit test proves that logic in isolation, but until the verifier is wired and a root exists, the drill cannot be run. The checklist's exit criteria correctly say no production C0 claim.

## Proposed disposition

- `drift_type`: `valid-unimplemented` (the Phase 0 gates and R1 enforce path are target), with `doc-drift` for the stale v0.1 runbook dependency (`C14`).
- `design_disposition`: `keep-current` for the checklist structure and pending statuses; `update-doc` to annotate/replace the C0 approval runbook link.
- `repair_target`: doc (runbook link/annotation); implementation (Phase 0 gates) remains an engineering roadmap item.
- `owner_decision`: yes for the go/no-go after Phase 0 and for authorizing path B execution; no for the link annotation itself.
- Next action: doc owner annotates the C0 approval runbook as v0.1/root-only or replaces it after C0Approval v2 lands; implementation owner uses the checklist as the Phase 0 acceptance list and does not start the ceremony while any gate is pending. No source or ledger edits from this report.

## Post-merge revalidation 2026-12-17

Basis: current main `5d98d0fd` in `/tmp/kilo/ch-wave3`; re-read the updated
checklist, `c0-approval-runbook.md`, the R1 plan/current-todo,
`design-contract.md`, `verify.py`, `c0_approval.py`, and root state; ran
targeted unit tests (34 OK across C0 approval/helper/validator/setup/demo). No
source/doc/ledger edits.

### Fixed claims

- Doc updates after the base report align the checklist with current target:
  C0 seat 2 trust-domain text, independent reviewer/defer, root-signed seat
  registry gate, ADR 0037 establishment line, evidence-only observe rollback,
  and delegated key custody (`r1-execution-checklist.md:25-27,46-47,56-62,110-113`).
  C01-C05/C07/C08/C10-C13 remain verified as target/placeholder.
- C06/C09 pending statuses remain accurate in substance: code has partial
  progress (C0 approval target branch wired behind policy opt-in, durable
  `FileNonceStore` #1045; 13 C0-approval unit tests pass), but no shipped policy
  enables `c0_approval`, `c0_delegation` remains (`verify.py:1630,1999`), the
  schema remains root-approval v0.1, and no Phase 0 evidence transcripts/drill
  exist (`current-todo.md:50-63`). "No ceremony starts while a Phase 0 gate is
  pending" still holds.

### Remaining contradictions

- `C14` stale dependency persists: the checklist links unqualified
  [C0 approval runbook] (`:9`) to
  `docs/operations/root/c0-approval-runbook.md`, which remains verified against
  `3f554b9` and describes the v0.1 root-only single-signature ADR 0013 flow
  (`c0-approval-runbook.md:1-15`), not the checklist's C0Approval v2 root
  threshold + two seats (`:36-38`). No new v2 runbook exists and the link is
  still unannotated.
- The Phase 0 table still marks all gates pending (`:34-47`), while
  `current-todo.md:54-56` records partial C0-approval/nonce progress; this is
  not a false current claim (the checklist requires evidence transcripts and
  the gates are not complete), but it should record "partial" or link the
  code/tests if used as status.
- Phase 1/2 target wording references ADR 0037 bootstrap/old root and a
  RootManifest; those remain target/unimplemented (no RootManifest code; root
  solo/1).

### Eligibility and owner decisions

- Move from `blocked-decision` to `design-judged`: **no** — remaining includes
  doc drift (stale v0.1 runbook link) and owner go/no-go/authorization for path
  B execution, not only target/deferred.
- Owner decisions: doc owner annotates the C0 runbook link v0.1/root-only or
  replaces it after C0Approval v2 lands; product/root fill named inputs
  (`:15-27`); engineering attaches Phase 0 transcripts/gate evidence; owner
  records go/no-go and authorizes ceremony/enforce only after gates pass.

### Close verdict

- `blocked-decision` (remains open): annotate/replace the C14 link, fill
  inputs/transcripts, record owner go/no-go; not eligible for design-judged
  close.
