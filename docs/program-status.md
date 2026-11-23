# Program Status

Last updated against `0ff46f3` with 376 tests.

## North star

Provider-neutral, agent-native change admission: any human/agent/service may submit; independent agents review; deterministic verifier produces evidence; root grants authority; humans do not approve every PR.

## Completion view

Percentages are weighted against the target architecture, not the preview.

| Workstream | Weight | Complete | Notes |
|---|---:|---:|---|
| Trusted admission core | 25% | 72% | main OIDC, keyless tests, R0 gate, evidence/permit binding, provenance rebuild |
| Agent collaboration | 20% | 58% | routing/quorum/registry/admission primitives; gate wiring open |
| Verification framework | 15% | 68% | cadence/profile/execution/artifact digest; no merge queue/scheduler |
| Provider neutrality | 15% | 50% | ForgePort + GitHub/GitLab adapters; no Gerrit/integration |
| Secrets/root governance | 15% | 25% | repo secrets blocking; grants primitive only |
| Pilot/adoption | 5% | 10% | zeren/doc-harness profiles are examples |
| Operations/observability | 5% | 10% | no scheduler, why/observe, cost/budget |
| Prior art / standards adoption | 5% | 45% | ADR + in-toto/DSSE/identity/merge-queue/parity primitives |

**Weighted target completion: ~54%.**  
**R0-only preview completeness: ~75%.**  
**L5 target: not achieved.**

Branch state: only `main` and protected `ledger`; `delete_branch_on_merge` enabled.

## Active review accounting (2026-11-23)

From `docs/reviews/README.md`, after this pass:

- Resolved/closed: D-01 design choice (ADR 0002), I-01 rename-safe paths, I-02 ledger binding, I-06 gate script/workflow pins.
- Partial: D-02 registry mandatory/gate wiring, D-03 attestation binding/gate wiring, D-05 runtime POSIX escape and env-value leakage, D-07 permit fields (real inputs now supported, defaults remain placeholders), I-03 env/process-tree hardening, I-04 JUnit skipped/HEAD verification breadth.
- Open: D-04 gate wiring, D-06 merge queue, D-08 secrets/root, D-09 upstream, D-10 doc lifecycle, D-11 observability, I-05 negative tests.
- Count: **7 open, 6 partial, 4 resolved/closed** (reviewer confirmation pending for some).

## What already works

- PR code never runs with signing keys after key materialization.
- Main-run OIDC binds verdict workflow, repository, ref, run id, workflow ref, expiry.
- Trusted tests run keyless against head src; skipped/zero tests fail.
- R0-only auto-merge; default C0; NUL + rename-safe path classification.
- Verification profile cadences (verify/merge/daily/weekly), execution, artifact manifest/digest.
- Verification report/artifact digest can be bound into evidence/permit (optional path).
- Role routing, attestation/quorum, seat registry, standing-grant checks, admission composition, GitHub/GitLab ForgePort adapters, in-toto Statement, DSSE envelope, identity normalization, merge-queue primitive, OPA parity corpus, recursive gate pins, end-to-end admission composition test.

## Remaining order

1. Mandatory seat registry + attestation policy/evidence/tree/grant bindings.
2. Wire quorum/role plan/verification report into admission and permit.
3. Move secrets to protected environment/external signer.
4. Add merge queue (`merge_group`) candidate-tree recheck.
5. Make permit audit fields real (epoch/revocation/authority/check-run/ledger).
6. Adopt profiles in zeren/doc-harness; add daily/weekly schedulers.
7. Close I-01/I-05/I-06 and upstream/adoption gaps.
8. Execute the prior-art matrix: SLSA/in-toto, OPA/Conftest, SPIFFE, TUF, SBOM/CVE, merge-queue comparison.

## Evidence

- Main: `09e1b9b` plus this change.
- Tests: 156.
- No L5 claim; R0-only is containment.

Prior-art execution: in-toto Statement wrapper implemented; OPA/SPIFFE/TUF/merge-queue decisions recorded in ADR 0003 and prior-art.md.

Latest integration: prior-art primitives (in-toto, DSSE, IdentityPort, MergeQueuePort, policy parity) merged; gate still R0-only.

Recent integration: community/spec/docs baselines; recursive gate pins; end-to-end admission composition test (test-only trust port, no merge authority).

VS-1 prerequisites landed: expected/actual test IDs, admission authority bound into permit, and an R1 tests-only profile defined while ceiling stays R0.
