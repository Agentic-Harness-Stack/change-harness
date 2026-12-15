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

1. a verify report with `verdict: PASS`, `conclusion: success`, and
   `verification.signatures_verified: true`; legacy `ALLOW`-style prose is not
   accepted as a substitute for the signed report fields;
2. an active, unexpired `LEASE_ACQUIRED` for this landing object and attempt
   (not `consumption.consumed`; `CONSUMED` is written after forge confirmation);
3. report head equal to the current PR head;
4. the report and permit name the configured adjudicator App identity
   (`app_id`, and `installation_id` when configured), and the report's
   `external_id` binds repo/base/head/head tree/result tree/decision/permit;
5. a successful `change-harness/verdict` check whose `app.id` is exactly the
   configured adjudicator App id (`CHANGE_HARNESS_ADJUDICATOR_APP_ID`), whose
   `head_sha`/repository bind the candidate, whose `external_id` equals the
   signed report's `external_id`, and whose output (when present) names the same
   report digest and decision; when the permit carries a non-zero
   `check_run_id`, it must name that same check-run. A same-named check owned by
   another App, a missing App id, an installation mismatch, or an
   `external_id` that does not match fails closed. There is no context-name-only
   fallback;
6. the detached permit and verdict-report signature bundles verify with the
   pinned evidence/permit public keys and digests; the merger repeats
   `cosign verify-blob` itself, so a direct non-dry-run invocation cannot merge
   an unsigned or wrong-key file;
7. for non-R0 permits, a pre-merge predicted-tree check whose base is the
   current main, whose head is the authorized head, and whose predicted and
   authorized trees equal `result_tree_sha`; a missing, malformed, stale, or
   mismatched check refuses before the lease/merge;
8. the current `(attempt, fencing_token)` from the ledger/queue equals the
   attempt/fence the merger holds, and the host refuses a stale fence; if the
   host cannot enforce a fence, the receipt records weaker coverage and must
   not claim exact-tree fencing;
9. merge with the expected head SHA.

R0 permits keep the legacy direct path (items 1-5 and 9; no fence claim), but
still require the App-owned signed verdict. The shadow workflow publishes only
`change-harness/shadow` with a non-success conclusion; it cannot mint the
accepted verdict context.

It does not create checks, edit rulesets, or bypass the required check.

## Hosted merger service

`services/merger.Merger` has the same rule at the service boundary. Its
`PermitState` must report `signature_verified: true` and the expected positive
`app_id` (and `installation_id` when one is configured). A state with no App id,
a different App/installation, or an unverified signature is refused with
`permit_signature_not_verified`, `permit_app_id_missing`,
`permit_app_id_mismatch`, `permit_installation_id_missing`, or
`permit_installation_id_mismatch`. Refusals are written to the injected audit
sink as `merge_refused` events with the target, reason, error, and permit
identity.

The App-binding check is defined for GitHub. GitLab and Gerrit adapters publish
a neutral status/label binding, but their webhook/token model has no equivalent
GitHub App identity; the hosted merger therefore refuses to treat those
providers as App-bound (`adjudicator_app_binding_unsupported`) rather than
silently accepting a weaker provenance story.

## Residual limits

- The verify report and permit are signed with pinned keys; the merger verifies
  both detached bundles itself before any merge call.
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
[landing authority](../admission/landing-authority.md) §1. The merger references
that schema and must not re-list or reinterpret its fields; the permit binds the
permit envelope and proofs to the subject-only `landing_object_id`.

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
