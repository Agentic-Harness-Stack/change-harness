# Trusted Verifier — 2026-11-22

## Architecture

```text
evidence.yml (pull_request, no secrets)
  -> checkout PR head
  -> run tests and generate raw evidence
  -> upload evidence-raw artifact

verdict.yml (workflow_run, runs from main)
  -> checkout main only
  -> download raw artifact via API
  -> trusted_evidence.py:
       - validate raw repo/base/head
       - load policy/C0/gates from main
       - reject C0 and test-file changes
       - rebuild evidence with main policy
  -> sign evidence + permit with verifier keys
  -> consume ledger + ch verify
  -> publish App-owned verdict
  -> upload verdict report

merge job (separate)
  -> checkout main
  -> download verdict report
  -> materialize only merger key
  -> merge only if report conclusion is success
```

## P0 remediation

- PR code no longer runs in a job with secrets.
- Verifier runs from `main`, not PR head.
- Policy/C0 and `gates.lock` are loaded from `main`.
- Merger key is in a separate job and only reads the report.
- C0 changes fail closed; verified by a workflow-change PR.
- Required verdict and auto-merge were re-tested:
  - docs PR #38 auto-merged.
  - required-check docs PR #41 auto-merged.
  - C0 PR #39 verdict failure, not merged.

## Remaining limits (post-v0.1)

- Raw tests run in the unprivileged PR job; test results are not independently attested beyond run/artifact binding.
- Verify report is not separately signed; ledger is per-run, not persistent.
- No `merge_group` candidate-tree re-gating.
- Root bypass remains a manual admin bypass; no RootApproval automation.
- No hidden-test oracle for adversarial code.

## Gate

- `test` + `change-harness/verdict` required
- adjudicator creates verdict
- merger performs merge
- C0 requires root bypass
- v0.1 is an experimental trusted-verifier preview, not production-safe
