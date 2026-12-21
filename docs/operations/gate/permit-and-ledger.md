# Permit and ledger semantics

Status: describes the v0.1 preview behavior. The code is authoritative; this page
records what each audit field means so a reader does not have to infer it.

## Permit fields

| Field | Source | Meaning |
|---|---|---|
| `app_id`, `installation_id` | workflow secrets for R1+; `0` for R0 | which adjudicator identity issued the decision; the gate merger refuses a verdict check or permit whose identity is missing or does not match the configured adjudicator App/installation |
| `epoch` | `root/gates.lock` | gate epoch the permit was issued under |
| `gate_digest` | sha256 of `root/gates.lock` bytes | exact gate state |
| `revocation_digest` | canonical digest of `root/revocations.json` | revocation list the issuer saw |
| `authority_set_hash` | gate quorum decision | which accepted seats authorized the change |
| `verification_digest` | verification report | report the decision rested on |
| `artifact_digest` | verification artifact | evidence of the checks that ran |
| `check_run_id` | optional | when non-zero, the exact App-owned verdict check-run the merger must find; the merger records the published check-run id on the ledger events |
| `ledger_seq` | optional, advisory | the sequence the issuer *expected*; `--ledger-events` derives it from a chain-verified events file (see below) |
| `result_tree_sha` | gate | the tree the permit authorizes to land |

A non-R0 permit that lacks `app_id`, `installation_id`, `gate_digest`, `epoch`,
or a validated revocation list is refused at issue time.

## Verdict provenance boundary

Only the configured adjudicator GitHub App/installation may author the accepted
`change-harness/verdict`. Reading a check run or status means checking all of:

- the check/status name is exactly `change-harness/verdict`;
- the authoring `app.id` is the positive configured adjudicator App id and, when
  configured, the installation id matches;
- the check is on the candidate head and repository;
- its `external_id` equals the signed report's external id, which hashes
  repo/base/head/head tree/result tree/decision/permit/bundle/app/installation;
- its output (when present) names the same report digest, decision, App, and
  installation and never claims merge authority;
- the detached report and permit bundles verify with the pinned keys.

Missing, malformed, mismatched, or unsigned provenance is a refusal with a
named reason. A same-named check from another App, or from a PR-controlled
`GITHUB_TOKEN` workflow, is not a verdict. The reusable shadow workflow publishes
`change-harness/shadow` with `neutral`, never the verdict context and never
`success`.

GitLab commit statuses and Gerrit labels include the same repo/base/head/tree
and decision binding string, but neither provider offers a GitHub App identity.
They are explicitly unsupported for App-bound verdict acceptance; a future
adapter must supply an equivalent authenticated author identity before it can be
accepted by the hosted merger.

## Sequence assignment

`ledger_seq` on a permit is advisory. The ledger's own sequence is assigned when
the merger consumes the permit:

1. `CONSUMED` records `seq` (the next ledger position), `permit_id`, and the
   published `check_run_id`. A permit that carries a non-zero id must name the
   same App-owned verdict check-run the merger selected.
2. `MERGED` records its own `seq`, `consumed_seq`, the merge commit, and the
   landed tree.
3. `FAILED` records `consumed_seq` and a reason.

No component treats a permit's `ledger_seq` as truth. It exists so an issuer can
state what it expected; the pair `CONSUMED.seq` / `MERGED.consumed_seq` is the
audit trail. To make the prediction a checked value, issue with
`--ledger-events ledger/events.jsonl`: the file must pass the chain/linkage
check first, and an explicit `--ledger-seq` must match its next position. Add
`--ledger-trusted-key` to require every existing event signature to verify.
`ch why` currently shows permit fields, not ledger events; a side-by-side ledger
view is target behavior.

## Ledger integrity

`scripts/check_ledger.py --repo . --events ledger/events.jsonl` verifies three
things from the file and repository (and signatures when
`--ledger-trusted-key` is supplied):

- each event's `prev` equals the sha256 of the text before that line, so any edit
  or reordering breaks the chain;
- `seq` starts at 1 and increases by one per line;
- every `MERGED` or `FAILED` references a `CONSUMED` at `consumed_seq` for the
  same `permit_id`, and no permit is merged twice.

Exit 0 means consistent, 1 lists the problems, and 2 means usage or file-read
failure. The output reports `signatures: verified` only when a trusted key was
supplied; otherwise it is `not-checked`, so an unsigned ledger cannot be read as
signature-verified.
The CI job `ledger-integrity` runs it against the `ledger` branch on every PR and
main push. Events from before the `CONSUMED` protocol began are grandfathered:
a `MERGED` with no `consumed_seq` is counted as legacy while it precedes the
first `CONSUMED`, and is an error after it.

Signatures are verified when `--ledger-trusted-key` is supplied. The merger
signs new events only when `GH_LEDGER_SIGNING_KEY` and `GH_LEDGER_KEY_ID` are
both set; provisioning that key as a root-pinned secret remains D-07.

v0.2 permits can carry `candidate_tree_sha`; the live verdict/enforce path still
issues v0.1 permits and `result_tree_sha` remains the PR head tree. Candidate-tree
binding is not a live merge guarantee yet.

## Landing receipt

After a merge, `scripts/receipt_issue.py` builds the `receipt/v0.1` document from
the permit and the ledger:

```bash
python3 scripts/receipt_issue.py --permit permit.json \
  --events ledger/events.jsonl --out receipt.json \
  --merge-commit <merge-sha> --landed-tree <landed-tree> \
  --permit-bundle-digest sha256:<detached-permit-bundle-digest> \
  [--ledger-trusted-key "<key-id>=<base64-public-key>"] [--checkpoint checkpoint.json]
```

It refuses a ledger that does not validate and an event whose permit, repo, PR,
head, result tree, or merge commit does not match the permit/landing. The
receipt records the permit digest, consumption slot, authorized and landed
trees, `consumed_seq`, merge style, and checkpoint `records_digest`; the new
fields are optional when reading older receipts. The receipt is evidence, not
authority: it carries no signature and cannot authorize a merge.

## Gate coverage

The ledger records merges the gate authorized. Merges made with a bypass (an
operator unblocking the factory, or history from before the gate) leave no event.
`scripts/reconcile_ledger.py` compares first-parent squash merges on the branch
with the ledger's `MERGED` events and reports the ratio:

```bash
python3 scripts/reconcile_ledger.py --repo . --branch origin/main --events ledger/events.jsonl
```

It validates the ledger chain (and signatures with `--ledger-trusted-key`)
before counting; an invalid ledger is refused instead of producing a ratio. It
prints `squash_merges`, `recorded`, `gate_authorized`, `bypass_recorded`,
`unrecorded`, `gate_authorized_ratio`, and `bypass_ratio`, and lists up to twenty
unrecorded commits. A `MERGED` event whose permit id starts with `root-bypass-`
counts as a labelled bypass, never as gate authority; `gate_authorized_ratio`
therefore measures only decisions the gate made. The CI ledger job prints the
report in its step summary. This is a measurement, not a gate:
`--fail-on-unrecorded` exists for a consumer that wants it enforced.

## Recording a root bypass

A merge made with a root bypass leaves no event, so the ledger understates what
happened. After such a merge, record it:

```bash
python3 scripts/ledger_record.py --events ledger/events.jsonl \
  --repo owner/repo --pr 42 \
  --merge-commit <sha> --result-tree <tree> \
  --reason "operator unblocked a base-tree defect" \
  --at 2026-11-25T00:00:00Z \
  --head-sha <pr-head-sha> --merge-style squash
```

It appends one `CONSUMED` and one `MERGED` with a `root-bypass-<pr>-<sha12>`
permit id and the reason, but only after validating the existing chain; it refuses
a broken chain, a malformed object id, or a merge it already records. Pass
`--ledger-key-file`/`--ledger-passphrase-env` to sign the appended events, and
`--ledger-trusted-key` to validate the existing ledger. A ledger that already
carries signatures is never appended to unsigned.
`--head-sha` is the PR head the forge recorded and `--merge-style` is how the
forge merged. Both go on the `MERGED` event: `scripts/check_ledger.py --repo`
ties every `MERGED` event to its commit through `head_sha`, and a single-parent
commit can only be tied by naming the style. An event written without them
passes the file-only chain check and fails the anchored one (the first write of
LegacyPilot's nine recorded bypasses, seq 17–34, was exactly that). The
coverage report then counts that merge as recorded while the permit id keeps it
distinguishable from a gate decision.

## Post-merge checks

The allowed tree is compared twice: before the merge, `scripts/merge_tree_check.py`
predicts it from current main and the authorized head and refuses a mismatch; after
the merge, the landed tree is compared to the permit again. A post-merge mismatch
records `FAILED` and stops; there is no automatic revert (see D-06).
