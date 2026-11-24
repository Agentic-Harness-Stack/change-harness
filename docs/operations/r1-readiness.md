# R1 Readiness

## Current state

- R0 docs gate: ready.
- Environment wiring canary: passed (PR #175); repository secrets still used as fallback.
- Expected/actual test IDs: wired, but actual IDs still come from the tested process; hidden oracle remains required.
- Admission authority -> permit: wired.
- R1 profile: defined; autonomy ceiling is still R0.
- R1 live gate: blocked.

## Blocking items

| Item | Status | Owner |
|---|---|---|
| Protected environment `admission` | created; deployment branch policy `main`; no reviewers | root/admin |
| Environment secrets | **empty**; operator must upload in a trusted terminal | root/admin |
| Repository-scoped secrets | **still present**; workflow canary uses them as fallback until migration | root/admin |
| Root-signed seat registry | not created | root |
| Per-agent cosign keys/attestations | not created | agent/root |
| Main-controlled hidden tests | not implemented | root/owner |
| Verification report as required CI | builder exists; not wired | engineering |
| R1 tests-only gate | not wired | engineering |
| Merge queue candidate tree | primitive only | engineering |

## One-time root/admin actions

1. Enable secret scanning/private vulnerability reporting.
2. Create environment `admission`, restrict deployment to `main`, no required reviewers.
3. Move App/evidence/permit/merger secrets; delete repository copies; rotate keys.
4. Root-sign the seat registry and policy; keep the root key offline.
5. Approve the main-controlled hidden-test location and owners.

## Engineering sequence

1. Make privileged jobs use `environment: admission` only after environment secrets exist.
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
