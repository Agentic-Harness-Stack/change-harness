# Merger Identity

## App

```text
slug: change-harness-merger
app_id: 5875157
client_id: Iv23libUsT5Lt077ibZO
installation_id: 184683283
```

Permissions:

```text
actions: read
checks: read
contents: write
metadata: read
pull_requests: write
```

It cannot create check-runs. The adjudicator (`change-harness-bot`) keeps `contents: read` and `checks: write`, so neither identity can both issue a verdict and merge.

## Secrets

- `CHANGE_HARNESS_MERGER_APP_ID`
- `CHANGE_HARNESS_MERGER_INSTALLATION_ID`
- `CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY`

The private key is stored only in Actions secrets and the offline key directory; never in the repository or agent context.

## Merge preconditions

`gate/github/merge_pr.mjs` requires:

1. a verify report with `verdict: PASS`;
2. `consumption.consumed: true`;
3. report head equal to the current PR head;
4. a successful `change-harness/verdict` check produced by the configured
   adjudicator App (`CHANGE_HARNESS_ADJUDICATOR_APP_ID`);
5. for non-R0 permits, a pre-merge predicted-tree check whose base is the
   current main, whose head is the authorized head, and whose predicted and
   authorized trees equal `result_tree_sha`; a missing, malformed, stale, or
   mismatched check refuses before `CONSUMED`;
6. merge with the expected head SHA.

R0 permits keep the legacy direct path (items 1-4 and 6).

It does not create checks, edit rulesets, or bypass the required check.

## Residual limits

- The verify report is signed with the evidence key and verified before merge.
- A ledger receipt is not yet attached to the report.
- The merger performs a direct squash merge with the expected head; repository auto-merge and merge queue are target and currently refused. `LocalLedger` is per-run, while the gate/merge path uses the shared `ledger` branch (known gap).
- The candidate-tree check is not atomic with the merge API call and there is
  no auto-revert. Without a native GitHub merge queue, a base move between the
  check and the merge, and a post-merge mismatch, remain residual risks. This
  is not a full merge queue.
