# Branch Hygiene

> Historical/design snapshot. Not current enforcement; see ADR 0040/0041-0044 and the ADR index.


## 2026-11-23 retrospective

Observed: 14 remote branches; `main` and protected `ledger` were the only intended long-lived branches; there were no open PRs but 12 stale smoke/hardening branches. `delete_branch_on_merge` was false.

## Root causes

1. Every smoke/retrigger created a new branch instead of reusing the task branch.
2. Root-bypass merges skipped the normal merged-branch cleanup.
3. Parallel agents shared one checkout; branch switches and resets wiped uncommitted work and encouraged branch churn.
4. No same-session remote-branch deletion rule and no repository auto-delete.
5. Superseded/closed PR branches were not deleted with `superseded by <sha>` evidence.

## Rules

- One task branch per task. Reuse it for retriggers; do not create `-2`, `-3` smoke branches.
- After merge or close, delete the remote branch in the same session, including root-bypass merges.
- Close superseded PRs with `superseded by <sha>` and delete their branches.
- Parallel agents use separate Agent Manager worktrees or disjoint clones. Do not run `git reset`, `git checkout`, or `stash clean` in a shared worktree.
- Before handoff: list remote branches and PR state; delete every non-`main`/non-`ledger` branch with no open PR.
- Enable/keep `delete_branch_on_merge=true`; it is now enabled.

## Evidence

- 12 stale branches deleted: docs/final-trust-smoke, docs/ledger-protection-smoke, docs/program-status-refresh2, docs/r0-keyless-smoke, docs/r0-keyless-smoke-2, docs/r0-keyless-smoke-3, docs/trust-pin-smoke, docs/trusted-p0-hardening, docs/trusted-smoke, harden/download-trusted-tests, harden/h1-ci-pins2, harden/test-job-pythonpath.
- Intended long-lived branches remain: `main`, `ledger`.
