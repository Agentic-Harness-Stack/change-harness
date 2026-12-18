# R1 current status and TODO

Status: **working snapshot**, 2026-12-18 (synced after #1108/#1110). This is a coordination checklist, not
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
- path B chosen: single R1 design partner, Standard 2-of-3 root, C0 drill,
  observe → shadow → enforce.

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

- ECS CI is operational on `ecs-anolis-1/2/3`; required checks passed on ECS
  (`run 49956444437`);
- earlier `actions/checkout` GitHub timeouts are resolved/monitor-only now;
  if they recur, check ECS proxy/egress before touching workflow code;
- rapid consecutive main pushes still cancel older `ci` runs via concurrency.

### Phase 0 code gates

| Gate | Status |
|---|---|
| C0Approval v2 target branch + two-seat/root route + binding | **partial**: #1001/#1039/#1037/#1045 merged; verified independent C0 seat added #1110; shipped policy enables 2/2, no live root/seat registry |
| C0-Critical manifest validator | **done**: #1061/#1078 merged; read-only dual-lock #1103; manifest is not root-signed/live |
| standing C0 grant authority | **done**: C0/C0-scoped grants rejected by load/authority/admission; grants are R3-only |
| remove `c0_delegation` / old root-only approval path | **done**: policy load rejects `c0_delegation`; verifier legacy branch removed |
| nonce replay store for C0 approval | durable file-backed `FileNonceStore` merged in #1045; policy enables 2/2 but live binding/root pending |
| docs-only verdict coverage | **workflow prepared**: `evidence.yml` runs on every PR and `verdict.yml` accepts R0; workflows remain disabled and `change-harness/verdict` is not yet required |
| persistent lease/fencing + takeover/reconcile | **primitive landed**: #1108 LeaseStore; merger/ledger wiring pending |
| isolated test result channel + base-controlled test/config inputs | partial; D-15 remains |
| root-pinned ledger key + default event signing | pending |
| Decision/LandingReceipt DSSE wiring | **primitive landed**: #1096 module; permit/ledger/gate wiring pending |
| R1 routing + candidate-tree permit | pending |
| root-signed seat registry (R1 + C0 seats) | pending |
| independent security/distributed review gate | pending or explicit root defer |

### R1 path B inputs (owner)

- R1 repo + protected branch;
- implementation owner for Phase 0;
- three root trustees (Standard 2-of-3);
- two C0-scoped seats (one verified independent/security);
- one R1 reviewer seat;
- independent reviewer (or explicit root defer).

## 4. Ordered TODO

### P0

1. Keep ECS CI green (currently operational); monitor checkout network after
   bulk main pushes.
2. Assign implementation owner and complete Phase 0 gates in
   [Phase 0 spec](../../design/verification/phase0-implementation-spec.md):
   enable only the target C0Approval policy, lease/fencing, test isolation,
   root-pinned ledger, receipts, R1 routing (R3-only grant rejection is done).
3. Provide R1 repo/trustees/C0 seats/reviewer inputs.
4. Run 2-of-3 root ceremony (ADR 0037 bootstrap), then C0 drill.
5. Enable R1 observe → shadow → enforce only after code gates + review gate.
6. Ruleset: require verdict/root-approval, remove `always` bypass, prove
   C0-without-approval is blocked.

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
| Phase 0 code | C0 target branch/routing/binding merged; key gates pending |
| R1 path B execution | plan/checklist/spec only; no ceremony/live |
| Live enforcement | 0% |
