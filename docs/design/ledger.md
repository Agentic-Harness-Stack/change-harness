# Persistent Merge Ledger

## v0.1 preview baseline

- Ledger is a protected `ledger` branch with `ledger/events.jsonl`.
- The merger App creates the branch from `main` if absent.
- After a successful merge, it appends one JSON event with `seq`, `prev` hash, PR, permit, head/base, result tree, merge commit, report digest, evidence digest, and timestamp.
- Contents API `sha` provides compare-and-swap; conflicts retry up to 5 times.
- The file is append-only by convention; branch protection is required before stable v0.1.

## Event schema

```json
{"schema":"change-harness/ledger-event/v0.1","seq":1,"prev":"sha256:...","type":"MERGED","repo":"...","pr":1,"permit_id":"...","base_sha":"...","head_sha":"...","result_tree_sha":"...","merge_commit_sha":"...","report_digest":"sha256:...","evidence_bundle_digest":"sha256:...","at":"..."}
```

## Remaining for stable

- Apply a ruleset to `ledger`: no deletion, no force-push, merger App bypass only.
- Persist the pre-merge `CONSUMED` receipt, not only post-merge `MERGED`.
- `merge_pr.mjs` now requires PR base == current main head and head/result tree match before merge.
- Move from a growing JSONL file to Tessera/Postgres when volume grows.
