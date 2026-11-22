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

`scripts/merge_pr.mjs` requires:

1. a verify report with `verdict: PASS`;
2. `consumption.consumed: true`;
3. report head equal to the current PR head;
4. a successful `change-harness/verdict` check produced by app id `5871655`;
5. merge with the expected head SHA.

It does not create checks, edit rulesets, or bypass the required check.

## Residual limits

- The verify report is consumed from a workflow artifact; it is not yet independently signed.
- A ledger receipt is not yet attached to the report.
- Auto-merge workflow is not enabled; the script is manual until the report/ledger binding is signed.
