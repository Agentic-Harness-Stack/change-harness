# R1 Readiness

## Current state

- R0 docs gate: ready.
- Environment wiring canary: passed (PR #175).
- Environment secrets canary: passed (PR #181); repo fallback deleted; doctor PASS.
- Expected/actual test IDs: wired, but actual IDs still come from the tested process; hidden oracle remains required.
- Admission authority -> permit: wired.
- R1 profile: defined as tests-only; autonomy ceiling is R1.
- R1 live gate: blocked.

## Blocking items

| Item | Status | Owner |
|---|---|---|
| Protected environment `admission` | created; deployment branch policy `main`; no reviewers; admin bypass false | done |
| Environment secrets | all 10 required names uploaded; values not read by doctor | done |
| Repository-scoped secrets | deleted; no copies remain | done |
| Environment canary | passed; ledger updated | done |
| Root-signed seat registry | not created | root |
| Per-agent cosign keys/attestations | not created | agent/root |
| Admission-input verdict tool | `scripts/check_admission_inputs.py` implemented and tested; `trusted_evidence --admission-inputs` validates and binds the verdict (authority set hash, registry digest, attestation set digest) into evidence | engineering |
| R1+ gate authority | implemented: `trusted_evidence` runs `admission_gate` with a signed registry, attestations, quorum policy, per-seat key verification and a verification report; shadow admission cannot pass a non-R0 change; `permit_issue` and `verify_documents` reject shadow authority | engineering |
| Main-controlled hidden tests | not implemented | root/owner |
| Verification report as required CI | builder exists; not wired | engineering |
| R1 tests-only gate | wired: `profiles/change-harness.json` and `profiles/doc-harness.json` require only `tests` for R1; static/docs stay separate CI/R0 checks and are not R1 merge authority; report producer/validator accept a tests-only R1 report | engineering |
| Merge queue candidate tree | non-R0 default: `scripts/merge_pr.mjs` runs the predicted-tree check (`scripts/merge_tree_check.py`) before `CONSUMED` and refuses a missing, malformed, stale-base, stale-head, or mismatched candidate; R0 keeps the legacy direct path. `--require-merge-queue` still fails closed, and the post-merge landed-tree check remains. Without a native GitHub merge queue there is still a race between the check and the merge API call and no auto-revert on a post-merge mismatch; this is not a full queue. | engineering |

## One-time root/admin actions

1. Enable secret scanning/private vulnerability reporting.
2. Create environment `admission`, restrict deployment to `main`, no required reviewers.
3. Move App/evidence/permit/merger secrets; delete repository copies; rotate keys.
4. Root-sign the seat registry and policy; keep the root key offline.
5. Approve the main-controlled hidden-test location and owners.

## Engineering sequence

1. Privileged jobs use `environment: admission`; doctor PASS.
2. Load risk ceiling and seats from root-owned config; remove hardcoded R0.
3. Add hidden-test runner and expected IDs to trusted tests.
4. Make verification report a required verdict input.
5. Implement R1 tests-only admission with one signed agent.
6. Run positive, negative, replay, stale, and hidden-test-deletion canaries.
7. Keep R2/R3 closed.

## Residual limits

- No native GitHub merge queue or `merge_group` is wired. The predicted-tree
  check and the merge API call are not atomic, so a base move in that window
  remains a race, and a post-merge tree mismatch is recorded as `FAILED` but not
  auto-reverted. Do not describe this as a full merge queue.

## Acceptance

- R0 docs gate regression passes.
- R1 positive canary passes with one registered agent.
- Missing registry, unsigned/expired/wrong-tree attestation, self-review, missing hidden tests, missing verification, and test deletion all fail closed.
- Stale permit/replay refused.
- No repository-scoped privileged secrets.
- `check_trust_policy` passes.

ADR 0006: local agent is outside the root/CI signing boundary. Do not run secret bootstrap or root signing from the agent session.

## R1 tests-only boundary

R1 merge authority is the `tests` phase produced from main-controlled trusted
tests. Static analysis, docs, lint, link, and build remain separate CI/R0
checks; they are not required for R1 admission. R2/R3 still require the
stronger `static`/`docs`/`tests` set and stay closed by the autonomy ceiling.
