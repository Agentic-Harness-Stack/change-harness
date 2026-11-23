# Program Status

## North star

Provider-neutral, agent-native change admission: any human/agent/service may submit; independent agents review; deterministic verifier produces evidence; root grants authority; humans do not approve every PR.

## Completion view

Percentages are weighted against the target architecture, not the preview.

| Workstream | Weight | Complete | Notes |
|---|---:|---:|---|
| Trusted admission core | 25% | 60% | main OIDC, keyless tests, R0 gate, evidence/permit binding |
| Agent collaboration | 20% | 30% | routing/quorum/registry primitives; not gate-wired |
| Verification framework | 15% | 55% | cadence/profile/execution/artifact digest; no merge queue/scheduler |
| Provider neutrality | 15% | 20% | ForgePort primitive; no real GitLab/Gerrit adapter |
| Secrets/root governance | 15% | 20% | repo secrets blocking; grants primitive only |
| Pilot/adoption | 5% | 10% | zeren/doc-harness profiles are examples |
| Operations/observability | 5% | 10% | no scheduler, why/observe, cost/budget |

**Weighted target completion: ~35%.**  
**R0-only preview completeness: ~75%.**  
**L5 target: not achieved.**

## Active review accounting (2026-11-23)

From `docs/reviews/README.md`, after this pass:

- Resolved/closed: D-01 design choice (ADR 0002), I-02 ledger binding.
- Partial: D-02 registry (not mandatory), D-03 attestation bindings (policy/evidence/tree/grant now bound; seat uniqueness/gate wiring open), D-05 runtime env/JUnit, I-03 env scrub, I-04 JUnit skipped.
- Open: D-04 gate wiring, D-06 merge queue, D-07 permit fields, D-08 secrets/root, D-09 upstream, D-10 doc lifecycle, D-11 observability, I-01 rename, I-05 negative tests, I-06 pins.
- Count: **10 open, 5 partial, 2 closed** (D-01 treated as design-closed; R3 gate wiring remains part of D-04).

## What already works

- PR code never runs with signing keys after key materialization.
- Main-run OIDC binds verdict workflow, repository, ref, run id, workflow ref, expiry.
- Trusted tests run keyless against head src; skipped/zero tests fail.
- R0-only auto-merge; default C0; NUL path classification.
- Verification profile cadences (verify/merge/daily/weekly), execution, artifact manifest/digest.
- Verification report/artifact digest can be bound into evidence/permit (optional path).
- Role routing, attestation/quorum, seat registry and standing-grant checks exist as primitives.

## Remaining order

1. Mandatory seat registry + attestation policy/evidence/tree/grant bindings.
2. Wire quorum/role plan/verification report into admission and permit.
3. Move secrets to protected environment/external signer.
4. Add merge queue (`merge_group`) candidate-tree recheck.
5. Make permit audit fields real (epoch/revocation/authority/check-run/ledger).
6. Adopt profiles in zeren/doc-harness; add daily/weekly schedulers.
7. Close I-01/I-05/I-06 and upstream/adoption gaps.

## Evidence

- Main: `09e1b9b` plus this change.
- Tests: 156.
- No L5 claim; R0-only is containment.
