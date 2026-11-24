# R1 Readiness

## Current state

- R0 docs gate: ready.
- Environment wiring canary: passed (PR #175).
- Environment secrets canary: passed (PR #181); repo fallback deleted; doctor PASS.
- Expected/actual test IDs: wired, but actual IDs still come from the tested process; hidden oracle remains required.
- Admission authority -> permit: wired.
- R1 profile: defined; autonomy ceiling is still R0.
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
| Permit audit fields | app id, installation id, epoch, and gate digest are derived from `root/gates.lock` at issue time; `revocation_digest` is derived from `root/revocations.json` after validating its schema and per-entry `key_id`/`reason`/`revoked_at`; a non-R0 permit missing any of them is refused; issued-time `ledger_seq` and report/ledger signatures remain open (D-07) | engineering |
| Main-controlled hidden tests | implemented and wired; results are main-computed but not yet an independent oracle (see D-15) | engineering |
| Verification report as required CI | builder exists; not wired | engineering |
| R1 tests-only gate | not wired | engineering |
| Merge queue candidate tree | pre-merge prediction: `scripts/merge_tree_check.py` recomputes the merge result tree from current main and the authorized head, and refuses the merge when it differs from the permit; post-merge check remains | engineering |
| Required CI checks | ruleset `main protection` requires `test`, `change-harness/verdict`, and `test-311` (full suite on Python 3.11); strict up-to-date branches; linear history; force-push and deletion blocked | done |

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

## Acceptance

- R0 docs gate regression passes.
- R1 positive canary passes with one registered agent.
- Missing registry, unsigned/expired/wrong-tree attestation, self-review, missing hidden tests, missing verification, and test deletion all fail closed.
- Stale permit/replay refused.
- No repository-scoped privileged secrets.
- `check_trust_policy` passes.

ADR 0006: local agent is outside the root/CI signing boundary. Do not run secret bootstrap or root signing from the agent session.
