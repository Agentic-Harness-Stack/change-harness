# R1 Readiness

## 2026-12-18 sync

- **Current state:** R1 live remains blocked on external owner inputs and the
  remaining Phase 0 gates; no live enforcement claim.
- **ECS CI:** operational on three self-hosted runners; required checks
  `test`, `test-311`, `ledger-integrity`. `ui-browser` passed on main #1090;
  `evidence`/`verdict` and most other workflows remain disabled; coverage
  ratchet is manual-acceptance-only.
- **C0/R3 updates:** old `c0_delegation` branch and policy field are rejected;
  standing grants are R3-only (C0/C0-scoped/C0-critical rejected in
  load/authority/admission); C0Approval per-change binding and durable
  `FileNonceStore` primitive are merged; no shipped `c0_approval` policy is
  active. See [current TODO](current-todo.md) for the running gate table.
- The 2026-12-08 sections below are the historical baseline and may be stale
  where superseded by the current TODO (notably C0 delegation, grant scope,
  and test/CI gate status).

## 2026-12-08 update

- **R1 registry/attestation machinery**: `scripts/ops/r1/r1_e2e.py` passed with ephemeral keys; two seats, signed registry, per-agent attestations, and all fail-closed negatives. Production root-signed registry/per-agent keys are still missing.
- **Merge queue**: `change-harness-merge-group.yml` + `scripts/merge_group_check.py` now check the synthetic candidate tree with a three-way rebuild; ruleset required-check and auto-revert remain open.
- **Transparency**: `tools/verify_sigstore_bundle.py` makes offline/online explicit; online Rekor inclusion and timestamp remain open.
- **OPA**: shadow is 50/50 and `scripts/ops/opa_bundle.py` can build/sign/verify; authority switch and rollback rehearsal remain root-owned.
- Full readiness evidence: [`docs/reports/audits/2026-12-08-overnight-readiness.md`](../../reports/audits/2026-12-08-overnight-readiness.md).

## Current state

- R0 docs gate: ready.
- Environment wiring canary: passed (PR #175).
- Environment secrets canary: passed (PR #181); repo fallback deleted; doctor PASS.
- Expected/actual test IDs: wired, but actual IDs still come from the tested process; hidden oracle remains required.
- Admission authority -> permit: wired.
- R1 profile: defined. The reference repository's current authority is R0; the shipped profiles carry target ceilings (`profiles/change-harness.json` R3, `profiles/doc-harness.json` R1), not live-enforcement claims.
- R1 live gate: blocked.
- doc-harness trial: **blocked until R1 is live**; R0 shadow is engineering smoke, not a trial.

R1 quorum is reviewer-only. Author and fixer identity, vendor, model, framework, and context are not inputs; self-review prevention is out of scope (ADR 0009). The R1 policy minimum is **one registered reviewer** plus main-controlled admission tests and verification; the two-seat layout in `r1-canary.md` is a stronger canary configuration, not the R1 minimum. R2 remains two independent reviewers.

## Blocking items

| Item | Status | Owner |
|---|---|---|
| Protected environment `admission` | created; deployment branch policy `main`; no reviewers; admin bypass false | done |
| Environment secrets | all 10 required names uploaded; values not read by doctor | done |
| Repository-scoped secrets | deleted; no copies remain | done |
| Environment canary | passed; ledger updated | done |
| Root-signed seat registry | not created; e2e with ephemeral keys passes | root |
| Per-agent cosign keys/attestations | not created; public Kilo docs (2026-01) expose no independent content signer, so onboarding must provision a separate B/C key and register its public key; R1 remains blocked | agent/root |
| Admission-input verdict tool | `scripts/check_admission_inputs.py` implemented and tested; `trusted_evidence --admission-inputs` validates and binds the verdict (authority set hash, registry digest, attestation set digest) into evidence | engineering |
| R1+ gate authority | implemented: `trusted_evidence` runs `admission_gate` with a signed registry, attestations, quorum policy, per-seat key verification and a verification report; shadow admission cannot pass a non-R0 change; `permit_issue` and `verify_documents` reject shadow authority | engineering |
| Reviewer independence scope | the gate requires distinct principal/seat and, by default, distinct vendor, model family, framework, and context; a policy may waive a dimension explicitly. The gate does **not** check credential or trust-domain distinctness, because attestations carry no such fields — see D-20 before relying on the stronger claim in the design docs. | engineering |
| C0 routing | **partially implemented**: `roles.py` now routes C0 as per-change root + two reviewers; no shipped `c0_approval` policy or active root exists. No C0 standing grant; implement root/approval wiring and required verdict. | engineering/root |
| C0 approval verification | **not live**: no policy declares a per-change C0 approval path; the existing `c0_delegation` branch must not be used as a C0 grant; the verifier trusts policy-declared `signature_valid`/`quorum_ok`/`seats` instead of verifying attestations and recomputing quorum. Keep disabled. | engineering/root |
| C0 test boundary | **not enforced**: `tests/` is not in the protected-prefix table, so the C0 no-test-change rule is a target requirement, not a structural guarantee. | engineering |
| Permit audit fields | app id, installation id, epoch, and gate digest are derived from `root/gates.lock` at issue time; `revocation_digest` is derived from `root/revocations.json` after validating its schema and per-entry `key_id`/`reason`/`revoked_at`; a non-R0 permit missing any of them is refused; issued-time `ledger_seq` and report/ledger signatures remain open (D-07) | engineering |
| Main-controlled hidden tests | implemented and wired; results are main-computed but not yet an independent oracle (see D-15) | engineering |
| Verification report as required CI | wired: `verdict.yml` builds and signs the report, and `trusted_evidence --require-verification-report-signature` consumes it for non-R0 changes | engineering |
| R1 tests-only gate | wired: `verdict.yml` runs the main-controlled admission tests and `trusted_evidence` enforces `validate_r1_oracle`; evidence still needs a live canary | engineering |
| Merge queue candidate tree | `merge_group` exact-tree workflow + `scripts/merge_group_check.py` added; required-check and post-merge auto-revert remain | engineering |
| Required CI checks | live ruleset `main protection` requires only `test`, `test-311` (actually the full suite on the runner's Python 3.12), and `ledger-integrity`; `change-harness/verdict`/root-approval is **not** required, strict up-to-date is off, and an `always` bypass actor exists. #672 was closed without applying the control. Target: add the verdict/root-approval check, remove the bypass, and prove a C0-without-approval PR is BLOCKED. | target / #672 |
| Packaging | CI installs the package into a clean venv with `pip install .`, runs the `ch` console script, and requires `import change_harness` to resolve inside `site-packages` rather than the checkout | done |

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
5. Implement R1 tests-only admission with one registered signed reviewer plus hidden/verification; strong pairwise independence is not claimed.
6. Run positive, negative, replay, stale, and hidden-test-deletion canaries.
7. Keep R2/R3 closed.

## Acceptance

- R0 docs gate regression passes.
- R1 positive canary passes with one registered reviewer, under an explicit conditional risk acceptance: R1 is tests-only, R2 requires two reviewers before expansion, hidden/verification compensate test bypass but cannot prove a same operator did not control both author and reviewer, and the whole path remains auditable.
- Missing registry, unsigned/expired/wrong-tree attestation, duplicate reviewer seat or trust domain, missing hidden tests, missing verification, and test deletion all fail closed. Author identity is not an admission input.
- Stale permit/replay refused.
- No repository-scoped privileged secrets.
- `check_trust_policy` passes.

ADR 0006: local agent is outside the root/CI signing boundary. Do not run secret bootstrap or root signing from the agent session.

## Common failures

Every message below is a refusal that is working as intended; the fix is on the
change-branch side unless noted.

**Suite hygiene:** the trusted and hidden suites treat a skipped case as a
failure, because a skip is how a case disappears from the record. Never use
`skipUnless` for an optional binary; put that coverage in a dedicated CI job that
installs the dependency (`ceremony-dryrun` does this for cosign). The trusted run
executes the base tree, so a skip merged to main blocks every subsequent pull
request until it is removed.

| Symptom | Cause | Fix |
|---|---|---|
| `verdict` check is `failure`, run is `success` | the change is above R0, or touches an R3 path (`docs/design/**`, any `README.md` under a docs index, `docs/status.md`) | get the required review, or split the docs/index change out |
| `authorized tree no longer matches the merge result` | main moved after verification, so the predicted merge tree differs from the permit | re-run verification on the new base |
| `admission inputs authority_set_hash does not match the gate decision` | a sidecar verdict and the gate disagree | regenerate the sidecar from the same registry and attestations |
| `admission quorum inputs are required` | a quorum-bearing risk arrived without `--admission-inputs` | supply the verdict or run the gate path |
| `revocation list is required but missing` | non-R0 permit issued without `root/revocations.json` | create the list, or pass `--revocation-digest` |
| `gate-scripts` / `gate-workflows` failed in `check_trust_policy` | a pinned script or workflow changed without the pin | recompute `root/gates.lock` in the same change |
| `hidden test environment changed` | a hidden test added a `sys.path` entry or the run was not isolated | remove the path change; hidden tests must run under `-I` |
| `unittest machinery was modified` | a test patched `unittest`, `builtins.__import__`, or `sys.exit` | remove the patch; the gate will not read a forged run |
| `line N prev does not match the preceding text` | the ledger file was edited or reordered | restore the file; the ledger is append-only |
| `permit check_run_id does not match the published verdict` | the permit was issued for a different check-run | re-issue the permit for the current verdict |
| `trusted tests failed` with no failing test named | the trusted suite exceeded its time budget on a loaded runner | the run now allows 900s; if it still trips, inspect the `trusted-tests` artifact for the recorded duration before changing the budget again |
