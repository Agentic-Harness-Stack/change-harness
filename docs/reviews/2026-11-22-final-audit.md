# Final Multi-Role Audit — 2026-11-22 (Historical)

> Historical pre-remediation audit. See `2026-11-22-trusted-verifier-p0.md` for fixes and residual limits.

## Verdict

**NOT ACHIEVED as an authorization boundary.** The happy path exists, but the gate runs PR-controlled code while holding privileged keys and loads its policy/trust anchors from the PR head.

Five independent roles reviewed the repository and live GitHub state: architecture, governance/security, QA, adversarial red team, and release/documentation consistency.

## P0 findings

1. **PR-head code executes with all private keys.** `verdict.yml` checks out the PR head, materializes adjudicator, evidence, permit, and merger keys in the same runner, then executes head `scripts/**` and tests. A same-repo PR can exfiltrate keys or forge a verdict.
2. **Policy and trust anchors come from the PR head.** `ci_evidence.py` loads the head policy; `verdict.yml` reads head `root/gates.lock`. A PR can set `c0: []` or alter the trust keys and downgrade itself.
3. **The verdict and permit are self-attested.** `check_run.mjs`, `ci_evidence.py`, and `verify.py` run from the head; the report is unsigned; the ledger is `$RUNNER_TEMP` and does not survive a run.
4. **Separation of duties is nominal.** Both App keys are co-resident in one PR-triggered job; the merger script runs from the head.
5. **Required-check and docs claims are inconsistent.** Several design docs still say required/auto-merge are disabled; release notes claim they are complete.

## What is real

- Adjudicator and merger Apps exist with distinct declared permissions.
- `test` and `change-harness/verdict` were required; root bypass exists.
- Docs-only success and C0 failure were observed.
- PR #33 and #34 were merged by the merger bot.
- 35 tests pass; root trust policy bundle verifies.

## Immediate mitigation applied

- Removed `pull_request` trigger from the privileged verdict workflow.
- Removed the `Merge on success` step.
- Removed the required `change-harness/verdict` check from the ruleset.
- This restores observe/demo mode; no auto-merge.

## Required before v0.1 can be called complete

1. Run the gate from trusted base code; never execute PR code with secrets.
2. Load policy, C0 list, `gates.lock`, and trust policy from the base/protected ref.
3. Verify a signed report/receipt; persist the ledger on a protected ref.
4. Keep merger credentials out of PR-triggered workflows.
5. Bind base/result tree and add `merge_group` re-gating.
6. Add adversarial tests for key exfiltration, policy downgrade, modified scripts, retarget, stale checks, and replay.
7. Reconcile README, SECURITY, status, design docs, and release notes.
8. Rotate keys if any untrusted PR ran under the old workflow.

## Current status

v0.1 is **HOLD / demo-only**. Do not present it as a production or untrusted-contributor merge gate.
