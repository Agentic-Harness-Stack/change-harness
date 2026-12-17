# R1 current status and TODO

Status: **working snapshot**, 2026-12-17. This is a coordination checklist, not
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
- `evidence.yml` / `verdict.yml` moved to ECS but remain disabled;
- `ui-browser` / `ui-cross-browser` use a venv and are push/manual;
- verdict provenance / signed permits, required-check App binding, host-neutral
  identity provisioner, and UI/identity flows merged;
- policy allowlist includes `runner_capability.py`.

## 3. Current blockers

### Infrastructure

- ECS runners are online and can run full tests (~2209 tests in ~55s observed);
- ECS egress to `github.com` is intermittent: many jobs fail at
  `actions/checkout` with `Connection timed out`/`Empty reply`;
- required checks passed once on ECS (`run 49256837722`), but main CI runs can
  still fail at checkout; infrastructure fix is required (proxy/egress).

### Phase 0 code gates

| Gate | Status |
|---|---|
| C0Approval v2 (root threshold + two C0 seats, verified independence) | pending |
| remove `c0_delegation` / old root-only approval path | pending |
| nonce replay store for C0 approval | pending |
| persistent lease/fencing + takeover/reconcile | pending |
| isolated test result channel + base-controlled test/config inputs | partial; D-15 remains |
| root-pinned ledger key + default event signing | pending |
| Decision/LandingReceipt DSSE wiring | pending |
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

1. Fix ECS egress/proxy; verify with `curl -I https://github.com` and
   `git ls-remote`; rerun main CI.
2. Assign implementation owner and complete Phase 0 gates in
   [Phase 0 spec](../../design/verification/phase0-implementation-spec.md).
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
| ECS CI | works when network works; network is flaky |
| Phase 0 code | partial primitives; key gates pending |
| R1 path B execution | plan/checklist/spec only; no ceremony/live |
| Live enforcement | 0% |
