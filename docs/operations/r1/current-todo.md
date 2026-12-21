# R1 current status and TODO

Status: **working snapshot**, 2026-12-20 (synced after ADR 0053 acceptance). This is a coordination checklist, not
an authorization, root ceremony, or live-enforcement claim.

Related: [R1 plan](../root/r1-design-partner-plan.md),
[R1 checklist](../root/r1-execution-checklist.md),
[R1 onboarding](../root/r1-repo-onboarding.md),
[Phase 0 spec](../../design/verification/phase0-implementation-spec.md),
[design contract](../../design/design-contract.md),
[public profile](../../../spec/public/profile.md).

## 1. Design and assurance (merged)

- unified design contract + R1–R3/C0 authority model;
- public v1 draft: `spec/public/profile.md` + EvidenceCollection/Policy/Summary/
  DecisionReceipt/LandingReceipt/VerificationBundle/DSSE-envelope schemas;
- R2 positive/negative fixtures and dependency-free schema validation;
- bounded formal landing/permit/ledger/root model;
- external review packet + benchmark/conformance protocol;
- path B previously chosen for the optional threshold profile: single R1 design
  partner, Standard 2-of-3 root, C0 drill, observe → shadow → enforce; ADR 0053
  makes the minimal single-owner profile current and keeps threshold optional.

## 2. Implementation and CI (merged)

- `ci.yml` Linux PR jobs target ECS self-hosted runners; no hosted fallback;
- `CI_RUNNER_LABELS=["self-hosted","Linux","X64","ecs"]`;
- `evidence.yml` / `verdict.yml` remain disabled; docs-only coverage is
  prepared in the workflows (no path filter on `evidence.yml`; `verdict.yml`
  handles `R0` without a verification report), but the required check and
  bypass removal remain open;
- `ui-browser` / `ui-cross-browser` use a venv and are push-only (no manual dispatch);
- verdict provenance / signed permits, required-check App binding, host-neutral
  identity provisioner, and UI/identity flows merged;
- C0 per-change target branch wired (#1001), two-reviewer + root routing added
  (#1039), and approval binding/nonce/replay hardening added (#1037); shipped
  policy now enables `c0_approval` 2/2, still fail-closed without root/seat/live binding;
- policy allowlist includes `runner_capability.py`;
- ECS CI now has 3 online runners and a required-checks run passed on ECS
  (`run 49956444437`: test/test-311/ledger-integrity/quality/node-gate/
  service-authority/promotion-check all success).

## 3. Current blockers

### Infrastructure

- admission environment doctor passes read-only (2026-12-21): all 10 required
  environment secret names are present, deployment branch policy is exactly
  `main`, and no repository-level copies exist;
- ECS CI is operational on `ecs-anolis-1/2/3`; required checks passed on ECS
  (`run 49956444437`);
- earlier `actions/checkout` GitHub timeouts are resolved/monitor-only now;
  if they recur, check ECS proxy/egress before touching workflow code;
- rapid consecutive main pushes still cancel older `ci` runs via concurrency.

### Phase 0 code gates

**Profile decision (ADR 0053, Accepted 2026-12-20):** the **minimal single-owner
C0 profile** is the current default: protected `main`, required trusted
`change-harness/verdict`, human approval by a principal outside the agent's
write/approval scope, and no bypass. The 2-of-3 root + two C0-scoped seats +
root-signed registry/ceremony profile is **optional** and valid only with at
least three independent custodians, an independent security seat, out-of-band
fingerprints, and an unbypassable merge path. Do not run a production ceremony
with shared/local/dev custody; live enforcement is still 0%.

| Gate | Status |
|---|---|
| C0Approval v2 target branch + two-seat/root route + binding | **policy enabled, live inputs pending**: #1001/#1039/#1037/#1045/#1110/#1121/#1138/#1145/#1152 merged; #1119 enables shipped `c0_approval` 2/2; no live root-signed seat registry/binding yet |
| C0-Critical manifest validator | **done**: #1061/#1078 merged; read-only dual-lock #1103; manifest is not root-signed/live |
| standing C0 grant authority | **done**: C0/C0-scoped grants rejected by load/authority/admission; grants are R3-only |
| remove `c0_delegation` / old root-only approval path | **done**: policy load rejects `c0_delegation`; verifier legacy branch removed |
| nonce replay store for C0 approval | **done in code**: durable file-backed `FileNonceStore` #1045; policy enables 2/2 (#1119); live binding/root pending |
| docs-only verdict coverage | **workflow prepared**: `evidence.yml` runs on every PR and `verdict.yml` accepts R0; workflows remain disabled and `change-harness/verdict` is not yet required |
| persistent lease/fencing + takeover/reconcile | **done**: #1108 LeaseStore + #1113 validation + #1126/#1127 ledger/merger wiring and takeover/reconcile tests |
| isolated test result channel + base-controlled test/config inputs | partial; D-15 remains |
| root-pinned ledger key + default event signing | **partial**: #1128 root-pinned ledger anchors + #1142 trust-policy anchor validation; default event signing rollout pending |
| Decision/LandingReceipt DSSE wiring | **merged code**: #1096 DSSE helpers, #1125 error matrix, #1129 decision/landing receipts, #1148 decision and C0 approval digests in records, #1159 permit_issue digest binding, #1161 merge-event digest linkage, #1166 permit structure validation; live signing rollout pending |
| R1 routing + candidate-tree permit | **partial**: #1135 R1 pilot scope/seat guard; full R1 admission routing pending |
| root-signed seat registry (R1 + C0 seats) | **binding code merged**: #1138 registry identity binding + #1152 membership enforcement; actual root-signed registry pending owner inputs |
| independent security/distributed review gate | pending or explicit root defer |

### Current minimal-profile inputs (owner/operator)

- protected `main` branch and ruleset with required checks;
- enable `evidence`/`verdict` and configure required secrets/App;
- make `change-harness/verdict` a required check;
- remove the ruleset `always` bypass;
- designate a human approver/maintainer outside the agent's write/approval
  scope;
- run docs-only and C0 negative drills proving C0-without-approval is blocked.

### Optional threshold-profile inputs (only if owner chooses it)

- three independent root custodians with real custody (not one shared account);
- two C0-scoped seats, one verified independent/security seat;
- out-of-band root fingerprint publication;
- root-signed seat registry and split C0-C/R2 locks;
- root ceremony and C0 drill with external anchors.

## 4. Ordered TODO

### P0

1. Keep ECS CI green (currently operational); monitor checkout network after
   bulk main pushes.
2. Complete **minimal-profile live enforcement**: enable `evidence`/`verdict`
   (ECS-only) with required secrets, verify docs-only and C0 canaries, make
   `change-harness/verdict` required, remove the `always` bypass, and prove
   C0-without-approval is blocked.
3. Complete remaining Phase 0 code gates needed for the minimal profile and
   R1 observe/shadow/enforce: D-15 test isolation, root-pinned ledger/default
   signing rollout, receipts live signing, and R1 routing; threshold-only code
   remains optional.
4. If the owner later selects the **optional threshold profile**: provision
   three independent root custodians and two C0 seats (one independent/security),
   publish fingerprints out-of-band, run the 2-of-3 ceremony, then the C0 drill;
   no production ceremony with shared/local/dev custody.
5. Enable R1 observe → shadow → enforce only after code gates + review gate,
   with protection evidence recorded.

### P1

1. After ECS network is stable, enable `evidence` / `verdict` (ECS-only) and
   verify the product gate.
2. Decide whether platform/native/container/release workflows remain disabled
   or move to self-hosted/manual.
3. Public profile: add ACA schema, external producer/consumer, neutral home
   (D6/D8); independent review/formal TLA+/benchmark.
4. Refresh stale status pages: `docs/program-status.md` (2026-12-10) and
   `docs/operations/r1/r1-readiness.md` (2026-12-08).

## 5. Current completion snapshot

| Area | Snapshot |
|---|---:|
| Design contract/assurance | high; internal P0/P1 largely closed |
| Public v1 profile/schemas/fixtures | v1 draft published; no external adopter |
| ECS CI | operational on 3 ECS runners; required checks passed |
| Phase 0 code | minimal-profile default accepted by ADR 0053; threshold code merged/optional; live enforcement and test-isolation gates pending |
| R1 path B execution | plan/checklist/spec only; no ceremony/live |
| Live enforcement | 0% |
