# Page audit: docs/operations/root/r1-design-partner-plan.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main; ledger base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`)
Lifecycle: target plan (selected path B; explicitly not executed)
Audit state: code-verified
Doc reader: Page Auditor (wave 2-1)
Code verifier: Page Auditor (wave 2-1)

This page is new since the ledger base. No ledger, source, or existing doc was edited.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **selected path B**, 2026-12-14. Not executed. This plan does not hold keys, enable enforcement, or authorize a live merge." (L3-L4) | status | current | root audit shows no active signer/new root; no Phase 0 transcript; `docs/operations/root/README.md:6` says selected path B, not executed | verified | none |
| C02 | "Deploy one R1 design-partner repository. R2/R3/C0 remain target. A C0 drill is included, so the root must be **Standard 2-of-3**, not the legacy solo 1-of-1." (L6-L9) | plan/authority | target | `docs/operations/root/new-deployment-root.md:5-18`; `docs/design/authority/root-continuity.md:58-60`; `docs/design/authority/root-manifest-lifecycle.md:43-55` | verified | Design is consistent. |
| C03 | In scope: one protected repo, R1 only; signed evidence/permit/ledger and one registered reviewer seat; 2-of-3 trustees, root checkpoint/freeze, two C0-scoped seats; observe→shadow→enforce + freeze/rollback drill (L15-L18) | plan | target | no design-partner repo, root, seats, or rollout evidence at HEAD | not-found | All scope items are future work. |
| C04 | Out of scope: R2/R3 production routing, public C0 claims, managed custody, external conformance (L20-L21) | plan | target | matches `phase0-implementation-spec.md:171-177` non-goals | verified | none |
| C05 | Roles: 3 trustees (threshold 2), 2 C0-scoped seats, 1 R1 reviewer, implementation owner, operator (L23-L31) | plan | target | no named people/owners; Phase 0 owner is `<to be named>` (`phase0-implementation-spec.md:21`); setup generator requires exactly three reviewers (`src/change_harness/setup.py:59-67`) | not-found | Roles are unfilled. |
| C06 | "No private key enters the repository, CI, or agent context." (L33) | security | current | no private key tracked (`git ls-files` only public `.pem` fixtures); `docs/operations/root/root-limitations.md:5-12` | verified | none |
| C07 | Phase 0 code readiness: C0Approval v2 + no `c0_delegation`; root-approval schema replaced; nonce replay store; persistent lease/fencing; isolated test channel; root-pinned ledger key/default signing; DSSE receipts; R1 routing/candidate tree; freeze/rollback (L39-L46) | plan | target | C0Approval primitive unwired; `c0_delegation` branch remains; lease/fencing model-only; isolation partial; ledger key not root-pinned; receipts v0.1 only; R1 blocked; freeze/rollback absent | not-found | All eight Phase 0 gates remain open. |
| C08 | "Until these pass, B is a plan, not a live deployment. The implementation acceptance detail is in [Phase 0 spec]" (L48-L50) | status | current | no Phase 0 evidence; `phase0-implementation-spec.md` is design-only | verified | none |
| C09 | Phase 1: Standard 2-of-3 ceremony (name trustees, generate offline keys, collect public keys, replace trustees in one C0 change, publish RootManifest/checkpoint, record transcript) (L54-L63) | plan | target | `docs/operations/root/new-deployment-root.md:20-70` provides the runbook; not executed | not-found | Ceremony not executed. |
| C10 | Phase 2: C0 drill (deny root-less/two-seat failures; allow root threshold + two seats; deny singleton; freeze/unfreeze; wrong tree/replay/stale epoch; replayable receipt/rollback) (L67-L76) | plan | target | no drill; `tests/unit/root/test_c0_approval.py` only 4 unit tests; no production wiring | not-found | Not executed. |
| C11 | Phase 3: R1 observe/shadow with non-required check, evidence/permit/ledger in shadow, false allow/deny + latency, real seat/producers, freeze drill (L80-L86) | plan | target | live ceiling is R0-only (`docs/status.md:50`); no R1 shadow run | not-found | Not executed. |
| C12 | Phase 4: enforce `change-harness/verdict`, R1 permit + candidate tree + signed evidence + one registered seat, block unauthorized merges, freeze/disable/rollback, monitor (L90-L97) | plan | target | live main ruleset lacks `change-harness/verdict`; R1+ admission blocked (`scripts/trusted_evidence.py:1650-1660`) | not-found | Not executed. |
| C13 | Rollback: disable required check, freeze issuance/consumption, preserve ledger/receipts, root-signed unfreeze/reissue after incident review, record evidence (L101-L105) | plan | target | no freeze/rollback implementation or drill; root approval target | not-found | Not implemented. |
| C14 | Inputs still required: R1 repo/protected branch, three trustees/custody, two C0 seats + one R1 reviewer, implementation owner, optional external reviewer (L109-L113) | plan | current | none named; owner decisions pending | not-found | Execution cannot start. |
| C15 | Links to new deployment root and C0 approval runbook (L8-L9) | dependency | current | both paths exist | verified | none |

## Findings

- The page is accurately labeled target and "not executed". The current root audit, live ruleset, and Phase 0 state corroborate that no Phase 0-4 work has started.
- The Phase 0 gate list is a useful single view of the open code blockers. At HEAD: C0Approval v2 is merged but unwired; `c0_delegation` remains in the verifier; persistent lease/fencing exists only in the formal model; hidden/trusted test isolation is partial; ledger signing is not root-pinned; DecisionReceipt/LandingReceipt are not implemented; R1 live admission is blocked; freeze/rollback is target.
- No design contradiction was found in the plan itself. The missing inputs (repo, trustees, seats, implementation owner) are owner decisions, not doc drift.
- The plan's "C0 drill is included, so the root must be Standard 2-of-3" is consistent with the canonical root-continuity design and the new-deployment-root runbook.

## Proposed disposition

- `drift_type`: valid-unimplemented.
- `design_disposition`: implement-later / evaluate-design; keep the plan.
- `repair_target`: none for the page; implementation for Phase 0-4.
- `owner_decision`: yes — name the R1 repository, three trustees, two C0-scoped seats, one R1 reviewer, implementation owner, and operator; authorize the Standard 2-of-3 ceremony and C0 drill only after Phase 0 passes.
- Next action: keep the plan as the execution contract; do not start the ceremony or enforce until the Phase 0 transcript and the C0 drill are attached.

## Post-merge revalidation 2026-12-17

Basis: current main `5d98d0fd` in `/tmp/kilo/ch-wave3`; re-read the updated
plan, `design-contract.md`, `current-todo.md`,
`phase0-implementation-spec.md`, `new-deployment-root.md`, `c0_approval.py`,
`verify.py`, `policies/*.json`, and `root/trustees.yaml`; ran targeted unit
tests (C0 approval 13 tests; helper/validator/setup/demo total 34 OK). No
source/doc/ledger edits.

### Fixed claims

- The page was updated after the base report and now matches
  design-contract/D47/D51/root-continuity on: tests-only + docs/non-runtime R1
  scope with same-operator residual risk (`:15-17`); C0 seat 2 verified as a
  different operator/trust domain and root-signed seat registry (`:30`);
  root/C0 vs delegated key custody (`:35-37`); root-signed seat registry and
  independent-review gates (`:52,108-109`); ADR 0037 owner-bootstrap
  establishment of the first 2-of-3 root with the old root unable to approve
  (`:65-69`); rollback to evidence-only observe (`:119-124`). No design
  contradiction was found in the plan itself.
- C01/C08/C12/C14 remain accurate: not executed; live ceiling R0-preview; no R1
  shadow/enforce; inputs unfilled.

### Remaining contradictions / target gaps

- Phase 0 gates remain open or partial (page checklist `:43-52`;
  `current-todo.md:50-63`): the C0Approval target branch + two-seat/root route
  wired (#1001/#1039/#1037, no shipped policy enables `c0_approval`), durable
  nonce store #1045 (`c0_approval.py:51-71`), but `c0_delegation` remains
  (`verify.py:1630,1999`), the root-approval schema is still v0.1 root-only,
  lease/fencing + root-pinned ledger + receipts are pending, test isolation is
  partial, R1 routing/candidate permit is pending, root-signed seat registry is
  pending, and independent review is pending.
- Phase 1-4 remain target/not executed: no Standard 2-of-3 ceremony
  (`root/trustees.yaml:2-3` solo/1), no C0 drill, no shadow/enforce, no real
  landing. The link to `new-deployment-root.md` inherits that runbook's
  C06/C09/C12 contradictions, but this page itself has no new design
  contradiction.
- `design-contract.md:1063-1090` still lists `c0_delegation`/root-only schema,
  lease/fencing, root-pin, receipts, and R1 routing as not live.

### Eligibility and owner decisions

- Move from `blocked-decision` to `design-judged`: **no** — the design is
  consistent/target, but remaining is not only target/deferred: it requires
  owner naming/authorization of execution inputs (repo/branch, trustees/custody,
  C0 seats, R1 reviewer, implementation owner, operator, independent reviewer or
  defer) and go/no-go before ceremony/enforce (`:126-134`,
  `current-todo.md:65-72,84-88`).
- Owner decisions: name all path-B inputs; assign the implementation owner;
  authorize Phase 0 completion/ceremony/C0 drill/observe-shadow-enforce only
  after Phase 0 and the review gate pass.

### Close verdict

- `blocked-decision` (remains open): design valid target, blocked on owner
  inputs/authorization + Phase 0 gates; not eligible for design-judged close.
