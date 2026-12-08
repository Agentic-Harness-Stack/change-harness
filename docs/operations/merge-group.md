# Merge-group exact-tree check

The workflow `.github/workflows/change-harness-merge-group.yml` runs on the
GitHub `merge_group` event. It checks out the trusted queue base (never the
candidate), fetches the synthetic candidate commit as data, and runs
`scripts/merge_group_check.py` from the base tree:

1. Parse `merge_group.head_ref` (`gh-readonly-queue/<base>/pr-<n>`) and require
   `base_ref` to match the queue base.
2. Fetch `refs/pull/<n>/head`.
3. Rebuild the expected clean merge tree with a three-way `git read-tree -m`
   of the merge base, the queue base, and the PR head.
4. Compare that tree with `head_sha^{tree}`.

A conflict, malformed event, stale/mismatched ref, or tree mismatch fails the
job. The job never merges and has only `contents: read`.

To enforce it, add the `exact-tree` job's check to the repository merge-queue
ruleset as a required check. The workflow is a gate outcome, not a merge permit;
the separate merge/ledger path still has to authorize the write.
