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

1. a verify report with `verdict: ALLOW` (legacy `PASS` maps to ALLOW);
2. an active, unexpired `LEASE_ACQUIRED` for this landing object and attempt
   (not `consumption.consumed`; `CONSUMED` is written after forge confirmation);
3. report head equal to the current PR head;
4. a successful `change-harness/verdict` check produced by the configured
   adjudicator App (`CHANGE_HARNESS_ADJUDICATOR_APP_ID`); when the permit carries
   a non-zero `check_run_id`, it must name that same check-run;
5. for non-R0 permits, a pre-merge predicted-tree check whose base is the
   current main, whose head is the authorized head, and whose predicted and
   authorized trees equal `result_tree_sha`; a missing, malformed, stale, or
   mismatched check refuses before the lease/merge;
6. the current `(attempt, fencing_token)` from the ledger/queue equals the
   attempt/fence the merger holds, and the host refuses a stale fence; if the
   host cannot enforce a fence, the receipt records weaker coverage and must
   not claim exact-tree fencing;
7. merge with the expected head SHA.

R0 permits keep the legacy direct path (items 1-4 and 7; no fence claim).

It does not create checks, edit rulesets, or bypass the required check.

## Residual limits

- The verify report is signed with the evidence key and verified before merge.
- A ledger receipt is not yet attached to the report.
- The merger performs a direct squash merge with the expected head; repository auto-merge and merge queue are target and currently refused. `LocalLedger` is per-run, while the gate/merge path uses the shared `ledger` branch (known gap).
- The candidate-tree check is not atomic with the merge API call and there is
  no auto-revert. Without a native GitHub merge queue, a base move between the
  check and the merge, and a post-merge mismatch, remain residual risks. This
  is not a full merge queue.

## Reviewed target: landing authority (ADR 0045)

The merger is the consumer of a permit, not the authorizer. The reviewed target
changes the object from "PR head" to a landing object:

The landing object is the canonical schema in
[landing authority](../admission/landing-authority.md) §1:
`landing_object_id`, base/head/head_tree, candidate_tree, diff, policy,
evidence collection + summary digests, verifier provenance digest, review
attestations, root manifest/epoch, root checkpoint seq/digest/state, ledger
checkpoint seq, threshold proof, evidence/provenance expiry, landing
group/members, nonce, and expiry. The merger must not re-list or reinterpret
these fields.

- A provider-neutral `LandingPort` supplies the candidate tree from the merge
  queue/train/submit; a base advance invalidates pending permits and requires
  re-verification/re-permit.
- `LEASE_ACQUIRED` carries the bounded lease `(landing_object_id, slot, attempt, lease_owner,
  lease_deadline, fencing_token)`; crash recovery reconciles the ledger with the
  forge. A process crash must not permanently consume a permit without an
  `ABANDONED`/`INCIDENT` outcome; `FAILED` is not a target state.
- The merger records the landed commit/tree and member set in a
  `LandingReceipt` (or ledger event); a tree/member mismatch enters
  `INCIDENT`/`REVERT_PENDING`. Revert is a new admitted change or root
  break-glass, not a silent history rewrite.
- Batch landings authorize the batch candidate tree; per-PR permits cannot
  authorize a batch, and a batch failure invalidates all members.

The current direct-merge path and residual limits above remain true until the
LandingPort and ledger lease are wired. Do not call the current check an
"exact-tree queue binding".
