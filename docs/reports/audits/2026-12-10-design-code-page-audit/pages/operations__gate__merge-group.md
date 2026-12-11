# Page audit: docs/operations/gate/merge-group.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (operational gate description plus enforcement gap)
Audit state: code-verified
Doc reader: batch3-doc-2 (Doc Reader)
Code verifier: independent (batch3-verify-3)

## Verification basis

- Read: `docs/operations/gate/merge-group.md`, `.github/workflows/change-harness-merge-group.yml`, `scripts/merge_group_check.py`, `tests/test_merge_group_check.py`, `tests/workflows/test_merge_group_workflow.py`, `docs/reports/audits/2026-12-08-overnight-readiness.md`, `docs/operations/r1/r1-readiness.md`.
- Tests run (read-only): `python3 -m unittest tests.test_merge_group_check -v` -> 7 tests OK; workflow tests are static file checks in `tests/workflows/test_merge_group_workflow.py`.
- Live control read on 2026-12-10: repository rulesets. The only rulesets are `ledger protection` (empty rules, `refs/heads/ledger`) and `main protection` (required checks `test`, `test-311`, `ledger-integrity`; no merge-queue rule, no `exact-tree` required check). No `merge_queue` ruleset exists.
- The page, workflow, and checker are unchanged between base `2420fd8a` and working tree `c632d80`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "The workflow `.github/workflows/change-harness-merge-group.yml` runs on the GitHub `merge_group` event." (L3-L4) | path/trigger | current | `.github/workflows/change-harness-merge-group.yml:1-4` declares the workflow and `on: merge_group:`; `tests/workflows/test_merge_group_workflow.py:18-19` asserts the trigger. | verified | Workflow is present and triggered; live repository has no merge-queue rule yet (see C09). |
| C02 | "It checks out the trusted queue base (never the candidate), fetches the synthetic candidate commit as data, and runs `scripts/merge_group_check.py` from the base tree:" (L4-L6) | behavior/order | current | Workflow `:13-19` checks out `${{ github.event.merge_group.base_sha }}` with `fetch-depth: 0`; `:20-21` fetches `head_sha`; `:22-26` runs `scripts/merge_group_check.py` with `--fetch-pr-head` from the checkout. `tests/workflows/test_merge_group_workflow.py:22-30` asserts base checkout, candidate fetch, and checker use. | verified | Checker code is the base tree's copy. |
| C03 | "Parse `merge_group.head_ref` (`gh-readonly-queue/<base>/pr-<n>`) and require `base_ref` to match the queue base." (L8-L9) | field/validation | current | `scripts/merge_group_check.py:27-30` regex accepts `gh-readonly-queue/<base>/pr-<n>` and also optional `refs/heads/` prefix and `-<40-hex>` suffix; `:95-115` parses `head_ref` and requires `base_ref` in `refs/heads/<base>` or `<base>`. `tests/test_merge_group_check.py:100-116` covers valid parse, non-queue ref, and mismatched base. | verified | Accepted ref syntax is broader than the page's minimal shape; not contradictory. |
| C04 | "Fetch `refs/pull/<n>/head`." (L10) | behavior/path | current | `scripts/merge_group_check.py:190-195` runs `git fetch --no-tags origin refs/pull/<pr>/head`; CLI `--fetch-pr-head` at `:270-271`; workflow passes it at `:24-26`. | verified | None. |
| C05 | "Rebuild the expected clean merge tree with a three-way `git read-tree -m` of the merge base, the queue base, and the PR head." (L11-L12) | command/behavior | current | `scripts/merge_group_check.py:157-187` `expected_tree()` first runs `git merge-tree --write-tree <base> <pr_head>` (`:165-173`) and only falls back to `_merge_base` + `git read-tree -m <common> <base> <pr_head>` on old Git (`:175-187`). `docs/reports/audits/2026-12-08-overnight-readiness.md:41` records the preference for `merge-tree --write-tree` with read-tree as fallback. | contradicted | The page names the fallback as the method. Wording should be "git merge-tree --write-tree (ort), with the read-tree -m fallback", or be labeled version-dependent. |
| C06 | "Compare that tree with `head_sha^{tree}`." (L13) | behavior/field | current | `scripts/merge_group_check.py:222-223` computes `expected = expected_tree(...)` and `observed = _rev_parse(repo, group.head_sha, "^{tree}")`; `:226-234` compares them and returns failure on mismatch. `tests/test_merge_group_check.py:132-140` covers mismatch. | verified | None. |
| C07 | "A conflict, malformed event, stale/mismatched ref, or tree mismatch fails the job." (L15) | behavior/failure | current | `scripts/merge_group_check.py:85-124` raises on malformed/missing event fields and base-ref mismatch; `:190-195` raises when the PR-head fetch fails; `:165-173` raises on `merge-tree` conflict; `:175-187` raises on read-tree conflict; `:226-234` returns failure on tree mismatch; `:285` exits 1 on any failed result. Tests `test_conflict_fails`, `test_mismatched_tree_fails`, `test_reject_non_queue_ref`, `test_reject_mismatched_base_ref`. | verified | Four failure classes are implemented and covered. |
| C08 | "The job never merges and has only `contents: read`." (L16) | permissions/authority | current | Workflow `:6-7` sets `permissions: contents: read`; the only job has no other permissions and no merge command (`:10-27`); the checker only runs git plumbing/read operations (`merge_group_check.py:127-195`). `tests/workflows/test_merge_group_workflow.py:33-34` asserts the permissions block. | verified | None. |
| C09 | "To enforce it, add the `exact-tree` job's check to the repository merge-queue ruleset as a required check." (L18-L19) | enforcement/target | target (operational step) | Live rulesets on 2026-12-10: `main protection` requires only `test`, `test-311`, `ledger-integrity`; no merge-queue rule and no `exact-tree` check. `docs/operations/r1/r1-readiness.md:6,41` says the ruleset required-check and post-merge auto-revert remain open; `docs/reports/audits/2026-12-08-overnight-readiness.md:112-113` says the same. | not-applicable | Target instruction, not a claim that enforcement exists. It is a valid-unimplemented operational gap. |
| C10 | "The workflow is a gate outcome, not a merge permit; the separate merge/ledger path still has to authorize the write." (L19-L20) | authority | current | The merge-group workflow has only `contents: read` and no merge step (`change-harness-merge-group.yml:6-27`). The actual merge path is separate: `verdict.yml:836` runs `scripts/permit_issue.py`, `verdict.yml:1013` runs `gate/github/merge_pr.mjs`; `merge_pr.mjs:342-464` reads/writes the ledger and refuses without a permit. | verified | None. |

## Findings

- `C05` is the one material drift on this page: `expected_tree()` prefers `git merge-tree --write-tree` with ort semantics and uses `git read-tree -m` only as the old-Git fallback (`scripts/merge_group_check.py:157-187`). The behavior is still a three-way reconstruction, but the page names the fallback command as the current method. The prior readiness report already recorded the preference (`2026-12-08-overnight-readiness.md:41`).
- `C09` is a correctly labeled target. The live repository has no merge-queue ruleset and the `exact-tree` job is not a required check; the required checks are `test`, `test-311`, and `ledger-integrity` (`main protection` ruleset, live query). This is a valid-unimplemented operational item, not a contradiction.
- C01-C04 and C06-C08 are verified: base-tree checkout, candidate-as-data, PR-head fetch, ref/base validation, tree comparison, fail-closed paths, read-only permissions, and no merge in this workflow.
- C10 is verified: the workflow cannot substitute for permit/ledger authority; `permit_issue.py` and `gate/github/merge_pr.mjs` are the authorizing merge path.
- Target claim correctly not implemented: C09 (required check in the merge-queue ruleset).
- Unverifiable from this tree: when or whether the live merge queue will be enabled; the page's enforcement step is outside repository code.

## Proposed disposition

- `drift_type` (proposed): `sync-drift` for C05 (doc describes the fallback as the method); `valid-unimplemented` for C09 (target operational step); `none` for C01-C04, C06-C08, C10.
- `design_disposition` (proposed): `update-doc` for C05; `keep-current` for C09 as a target instruction, with the owner/roadmap tracking the live merge-queue required-check and auto-revert gap.
- `repair_target` (proposed): doc for C05; implementation/ops for C09.
- `owner_decision`: no for C05; yes for C09 (enable the merge queue, add `exact-tree` as required, and decide auto-revert).
- Next action: doc owner rewrites step 3 to name `git merge-tree --write-tree` (read-tree fallback); repo/root owner decides whether to enable and enforce the merge-queue ruleset.

## Current-main revalidation 2026-12-10T15:10Z

Revalidated at `origin/main` `91e32e7` in clean worktree `/tmp/kilo/ch-audit-current`
(base `2420fd8`, audit working tree `c632d80`). The workflow/checker are unchanged
since `b90f071`/`451800c` (2026-12-08) and the page since `5cbe4cb` (2026-12-09);
live main moved to `dd7ea5e3` (#812), which does not touch these files; the page
file is byte-identical at both revisions. No source/page edit was made; only this addendum was appended.

Evidence at `91e32e7`:

- `scripts/merge_group_check.py:157-187`: `expected_tree()` calls
  `git merge-tree --write-tree <base> <pr_head>` first (`:165-173`) and falls
  back to `_merge_base` + `git read-tree -m <common> <base> <pr_head>` only on
  old Git (`:175-187`).
- `tests/integration/gate/test_merge_group_check.py` -> 7 tests OK (the old
  `tests.test_merge_group_check` path moved).
- `.github/workflows/change-harness-merge-group.yml:3-4` still triggers on
  `merge_group`; `:10-27` checks out `base_sha`, fetches `head_sha`, and runs the
  checker with `--fetch-pr-head`; `:6-7` remains `contents: read`.
- Live ruleset `main protection` (27826412, read 2026-12-10T15:25Z) still requires
  only `test`, `test-311`, `ledger-integrity`; it has no `merge_queue` rule and no
  `exact-tree` check. `strict_required_status_checks_policy` is false; the
  pull-request rule has `required_approving_review_count: 0`; the `always` bypass
  actor `User 206904126` remains.

| ID | Status at 91e32e7 | Evidence | Remaining gap |
|---|---|---|---|
| C01-C04 | verified (unchanged) | Trigger, base-tree checkout, candidate fetch, ref/base validation, and checker invocation above; tests 7 OK. | None. |
| C05 | contradicted (remaining) | Page L11-12 still names read-tree as the method; code prefers merge-tree ort (`merge_group_check.py:165-187`). | Rewrite step 3 to name `git merge-tree --write-tree` with read-tree fallback. |
| C06-C08 | verified (unchanged) | Tree comparison and fail-closed paths (`:226-234,285`); workflow `contents: read` (`:6-7`); tests cover conflict/mismatch. | None. |
| C09 | valid-unimplemented (remaining) | Live ruleset requires only `test`, `test-311`, `ledger-integrity`; no merge queue and no `exact-tree` required check. | Enable the merge queue, add `exact-tree` as required, and decide auto-revert; owner/ops action. |
| C10 | verified (unchanged) | Workflow has `contents: read` and no merge; the permit/merge path remains separate (`verdict.yml`, `gate/github/merge_pr.mjs`). | None. |

### Fixed

- None. The checker still prefers `merge-tree`, and the live ruleset still lacks the merge-queue required check.

### Remaining

- C05 doc wording; C09 operational enforcement (merge queue + required
  `exact-tree` + auto-revert). The live ruleset's review/bypass details are
  unchanged and are outside the page's claims.

### New issues

- Evidence-pointer move: `tests/test_merge_group_check.py` is now
  `tests/integration/gate/test_merge_group_check.py`; `tests/workflows/test_merge_group_workflow.py`
  is unchanged. Claim unchanged.

## Repair applied 2026-12-10T16:30Z

doc-only repair applied: merge-tree primary with read-tree fallback; live merge queue/required check still target.
