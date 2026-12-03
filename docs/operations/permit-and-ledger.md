# Permit and ledger semantics

Status: describes the v0.1 preview behavior. The code is authoritative; this page
records what each audit field means so a reader does not have to infer it.

## Permit fields

| Field | Source | Meaning |
|---|---|---|
| `app_id`, `installation_id` | workflow secrets for R1+; `0` for R0 | which adjudicator identity issued the decision |
| `epoch` | `root/gates.lock` | gate epoch the permit was issued under |
| `gate_digest` | sha256 of `root/gates.lock` bytes | exact gate state |
| `revocation_digest` | canonical digest of `root/revocations.json` | revocation list the issuer saw |
| `authority_set_hash` | gate quorum decision | which accepted seats authorized the change |
| `verification_digest` | verification report | report the decision rested on |
| `artifact_digest` | verification artifact | evidence of the checks that ran |
| `check_run_id` | optional | when non-zero, the verdict check-run that must match at merge |
| `ledger_seq` | optional, advisory | the sequence the issuer *expected*; see below |
| `result_tree_sha` | gate | the tree the permit authorizes to land |

A non-R0 permit that lacks `app_id`, `installation_id`, `gate_digest`, `epoch`,
or a validated revocation list is refused at issue time.

## Sequence assignment

`ledger_seq` on a permit is advisory. The ledger's own sequence is assigned when
the merger consumes the permit:

1. `CONSUMED` records `seq` (the next ledger position), `permit_id`, and the
   verdict `check_run_id`.
2. `MERGED` records its own `seq`, `consumed_seq`, the merge commit, and the
   landed tree.
3. `FAILED` records `consumed_seq` and a reason.

No component treats a permit's `ledger_seq` as truth. It exists so an issuer can
state what it expected; the pair `CONSUMED.seq` / `MERGED.consumed_seq` is the
audit trail. `ch why` shows the permit's value and the ledger events side by
side, which makes a mismatch visible.

## Ledger integrity

`scripts/check_ledger.py --events ledger/events.jsonl` verifies three things from
the file alone:

- each event's `prev` equals the sha256 of the text before that line, so any edit
  or reordering breaks the chain;
- `seq` starts at 1 and increases by one per line;
- every `MERGED` or `FAILED` references a `CONSUMED` at `consumed_seq` for the
  same `permit_id`, and no permit is merged twice.

Exit 0 means consistent, 1 lists the problems, 2 means the file is unreadable.
The CI job `ledger-integrity` runs it against the `ledger` branch on every PR and
main push. Events from before the `CONSUMED` protocol began are grandfathered:
a `MERGED` with no `consumed_seq` is counted as legacy while it precedes the
first `CONSUMED`, and is an error after it.

Signatures on those events are not verified yet (D-07).

## Gate coverage

The ledger records merges the gate authorized. Merges made with a bypass (an
operator unblocking the factory, or history from before the gate) leave no event.
`scripts/reconcile_ledger.py` compares first-parent squash merges on the branch
with the ledger's `MERGED` events and reports the ratio:

```bash
python3 scripts/reconcile_ledger.py --repo . --branch origin/main --events ledger/events.jsonl
```

It prints `squash_merges`, `recorded`, `gate_authorized`, `bypass_recorded`,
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
a broken chain, a malformed object id, or a merge it already records.
`--head-sha` is the PR head the forge recorded and `--merge-style` is how the
forge merged. Both go on the `MERGED` event: `scripts/check_ledger.py --repo`
ties every `MERGED` event to its commit through `head_sha`, and a single-parent
commit can only be tied by naming the style. An event written without them
passes the file-only chain check and fails the anchored one (the first write of
Zeren's nine recorded bypasses, seq 17–34, was exactly that). The
coverage report then counts that merge as recorded while the permit id keeps it
distinguishable from a gate decision.

## Post-merge checks

The allowed tree is compared twice: before the merge, `scripts/merge_tree_check.py`
predicts it from current main and the authorized head and refuses a mismatch; after
the merge, the landed tree is compared to the permit again. A post-merge mismatch
records `FAILED` and stops; there is no automatic revert (see D-06).
