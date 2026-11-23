# Exact-diff bootstrap incident — 2026-11-23

## What happened

- `verdict.yml` used a `HEAD` shell variable and a pipeline for `git diff`.
- On PRs, `git fetch` did not resolve the intended head; `git diff` produced an empty/incorrect list.
- jq masked the git failure; classification fell back to R2.
- PR #61 (workflow change) and PR #62 (the fix itself) were auto-merged under the old main workflow.

## Fix

- Fetch exact `BASE` and `PR_HEAD` commits.
- `git cat-file -e` both commits.
- Write git diff to a file, no pipeline.
- Compare `TOTAL_FILES` to `changed_files`; reject >=3000.
- Use `PR_HEAD_SHA`, not `HEAD`.

## Verification

- PR #63 changed `.github/workflows/ci.yml` after the fix: verdict `failure`, not merged.
- Preview.1 (`b772ecd`) predates the fix and is superseded by preview.2.
