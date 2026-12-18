# Persistent Merge Ledger

> **Two different ledgers exist in v0.1. Know which one you are relying on.**
>
> | Path | Implementation | Where the record lives | Single-use across runners? |
> |---|---|---|---|
> | **Merge gate** (`gate/github/merge_pr.mjs`) | Append to `ledger/events.jsonl` on a `ledger` branch via the Contents API, with `sha` compare-and-swap and a 5-attempt retry | GitHub branch — **shared by every runner** | **Yes** — a `CONSUMED` event for a `permit_id` causes `refuse("permit was already consumed")` |
> | **Manual CLI** (`src/change_harness/verification/ledger.py` → `LocalLedger`) | Local files under a `root` directory you choose | Local filesystem — **one host only** | **No** — another host or temp directory has no visibility |
>
> If you admit changes through the merge gate, the permit replay defence holds.
> If you admit changes by running the CLI on your own machine — or across
> several machines — it does not. Pick the path you actually use before you
> rely on "single-use".
>
> Separately: `LocalLedger.consume()` takes `request_id` from the **caller**,
> not from the App at issuance time. On the CLI path any caller can present a
> fresh `request_id`. The gate path does not depend on `request_id` for replay
> protection; it keys on `permit_id` and the ledger branch contents.

## The real gap on the gate path

The gate-path replay defence is only as strong as the write protection on the
`ledger` branch. **Until a ruleset is applied, `ledger/events.jsonl` can be
written by anything holding `contents: write`**, which means:

- a forged `MERGED` event can make a permit look consumed when it was not;
- deleting a `CONSUMED` event re-opens a permit for replay;
- the `prev` hash chain is **evidence of tampering after the fact**, not a
  prevention mechanism — it cannot stop a write, only reveal one to a reader
  who checks the chain.

Applying that ruleset is the first item under "Remaining for stable" below.

## v0.1 preview baseline

- The intended ledger is a protected `ledger` branch with `ledger/events.jsonl`; write protection is **target/unverified** until the ruleset is applied.
- The merger App creates the branch from `main` if absent.
- It writes `CONSUMED` before the merge, then `MERGED` or `FAILED` after the merge attempt; events carry `seq`, `prev` hash, state, PR, permit, head/base, result tree, report/evidence digests, the published `check_run_id`, and timestamp. `MERGED` names `merge_style` so a single-parent squash/rebase commit can still be bound to the reviewed head.
- Contents API `sha` provides compare-and-swap; conflicts retry up to 5 times.
- The file is append-only by convention; branch protection is required before stable v0.1.

## Event schema

```json
{"schema":"change-harness/ledger-event/v0.1","seq":2,"prev":"sha256:...","type":"MERGED","state":"MERGED","consumed_seq":1,"permit_digest":"sha256:...","consumption_slot":"...","root_key_id":"...","repo":"...","pr":1,"permit_id":"...","check_run_id":123456,"merge_style":"squash","base_sha":"...","head_sha":"...","result_tree_sha":"...","merge_commit_sha":"...","report_digest":"sha256:...","evidence_bundle_digest":"sha256:...","at":"..."}
```

`permit_digest` and `consumption_slot` bind the event to the exact permit
document, not only its id. `check_ledger_text` requires a `MERGED`/`FAILED`
event to agree with its `CONSUMED` event on every identity field present on
both. They are optional for legacy events.

In the current v0.1 gate path, `result_tree_sha` is the **PR head tree**, not a
candidate/landing tree. v0.2 permits can carry `candidate_tree_sha`, but the
live verdict/enforce path still issues v0.1. The target schema adds
`candidate_tree`, `landed_tree`, slot/attempt, signature, and checkpoint fields.

## Remaining for stable

- Apply a ruleset to `ledger`: no deletion, no force-push, merger App bypass only (target; live ruleset is empty).
- The pre-merge `CONSUMED` event is now written and a receipt producer binds the
  landing to it; the remaining risk is ledger write protection and a live,
  root-pinned ledger key.
- `merge_pr.mjs` now requires PR base == current main head and head/result tree match before merge.
- Move from a growing JSONL file to Tessera/Postgres when volume grows.

## Reviewed target: authoritative ledger (ADR 0045)

The current branch/local ledgers are a v0.1 preview. The reviewed target is one
authoritative ledger on the gate/merge path; a local ledger is observation-only.

- Event envelope: schema, `seq`, `prev` over exact prior bytes, type, repo,
  change ref, `landing_object_id`, `permit_id`, `consumption_slot`, `attempt`,
  `lease_owner`, `lease_deadline`, `fencing_token`, base/head/head_tree/
  candidate_tree/landed_tree/merge_commit, policy/evidence/report digests,
  authority set, root manifest/epoch, root checkpoint seq/digest/state, ledger
  checkpoint seq/digest, evidence/provenance expiry, actor role, timestamp.
- The event is signed by the **ledger role threshold** (DSSE, unique
  `payloadType`, signatures over PAE); Basic may use a single ledger key only
  with its recorded profile coverage. A shape-checked signature is not enough.
- **One live permit/lease per `landing_object_id`.** A second permit is refused
  unless the first is `SUPERSEDED`/`ABANDONED`/`EXPIRED`/`INVALIDATED`; a landed-but-mismatched
  object is `INCIDENT`, not `FAILED`. The ledger records the transition, not
  just the attempt.
- Events: `PERMIT_ISSUED`, `PERMIT_SUPERSEDED`, `LEASE_ACQUIRED`,
  `LEASE_RENEWED`, `LEASE_EXPIRED`,
  `CONSUMED`, `LANDED`, `VERIFIED_LANDING`, `ABANDONED`, `INCIDENT`,
  `REVERTED`, `RECEIPT_PENDING`, `RECEIPTED`, `ROOT_ACTIVATED`, `ROOT_FROZEN`,
  `ROOT_UNFROZEN`,
  `PARTIAL_LANDING`, `CHECKPOINT`.
- `LEASE_ACQUIRED` is the attempt/lease event; `CONSUMED` records successful consumption after forge confirmation. A crash is reconciled against the forge, not
  treated as a terminal failure. The current gate still writes `CONSUMED`
  before merge and `FAILED` after a mismatch; that is a current gap to replace
  with `INCIDENT`/reconcile.
- `LEASE_ACQUIRED` carries the bounded lease `(landing_object_id, slot, attempt, lease_owner,
  lease_deadline, fencing_token)`, not a one-shot irreversible write; a stale
  fencing token is replay.
- **LedgerCheckpoint** is a separate signed object (`...ledger-checkpoint/v1`)
  over `(ledger_seq, records_digest, prev_checkpoint_digest, records_root,
  issued_at, expires, root_manifest_digest, epoch)`. `prev_checkpoint_digest`
  chains checkpoints; `records_root` is the Merkle root of the prefix and is
  used to prove later checkpoints from the root anchor. It is distinct from the
  RootCheckpoint sequence. Both checkpoint
  seqs are bound in the permit/receipt. Their sequence spaces are not compared
  directly, but the root checkpoint’s `ledger_anchor` must be at or before the
  presented ledger checkpoint; equal seq means equal digest.
- Pointer-based evidence: events carry `{uri, digest, media_type,
  retention_class, expires_at}`; raw evidence lives in CAS/object store, never
  inline. Expired evidence verifies as `INCOMPLETE`, never `PASS`.
- The ledger proves inclusion and order, not completeness. Every receipt must
  say so.

### Local signed checkpoint (implemented slice)

The local permit ledger can sign each `CONSUMED` record with an Ed25519 ledger
key and write a signed checkpoint over the canonical record set. The ledger key
is separate from the root key; the public key is the trust anchor. Operators
run:

```bash
# The passphrase is read from CHANGE_HARNESS_LEDGER_PASSPHRASE.
ch ledger checkpoint --ledger-dir .ch/ledger \
  --key-file .ch/ledger-key.json --out .ch/ledger-checkpoint.json

ch ledger verify --ledger-dir .ch/ledger \
  --checkpoint .ch/ledger-checkpoint.json \
  --trusted-key "<key-id>=<base64-public-key>"
```

`ch consume` and `python3 -m change_harness.admission_cli consume` accept the
same `--ledger-key-file` and `--ledger-trusted-key` options; `ch verify` and the
admission verifier accept `--ledger-checkpoint`. Unsigned legacy records remain
readable but are not authoritative when a trusted key is configured.

A root-pinned deployment can carry the ledger public key in the root-signed
trust policy as a `ledger` section:

```json
"ledger": {
  "public_key": "root/trusted-ledger.pub",
  "digest": "sha256:<digest of the public-key file>",
  "role": "ledger",
  "key_id": "<optional derived Ed25519 key id>"
}
```

`scripts/check_ledger.py --trust-policy root/trust-policy.json --root-dir .`
and `scripts/ledger_record.py --trust-policy ... --root-dir .` load that anchor
and fail closed if the section is partial, malformed, escapes the deployment
root, mismatches its digest, or reuses the evidence/permit key. Once trusted
keys are configured, unsigned events and unsigned new records are refused. The
live `root/trust-policy.json` does not carry a `ledger` section yet; adding it
requires a root-signed policy update during the root ceremony.

This signs the local permit ledger. The merge-event ledger now has an optional
Ed25519 signing path and two verifiers:

```bash
# Signature-only verification through the CLI.
ch ledger verify-events --events ledger/events.jsonl \
  --trusted-key "<key-id>=<base64-public-key>"

# Chain, linkage, git anchors, and signatures through the gate checker.
python3 scripts/check_ledger.py --events ledger/events.jsonl --repo . \
  --branch origin/main --ledger-trusted-key "<key-id>=<base64-public-key>"
```

With `--ledger-trusted-key`, every event must be signed by a trusted key; an
unsigned or tampered event fails. Without it the checker still validates the
chain and linkage but reports `signatures: not-checked`.

The merger signs new events only when both `GH_LEDGER_SIGNING_KEY` (an Ed25519
private-key file) and `GH_LEDGER_KEY_ID` are set; one without the other refuses.
Without both, events stay legacy-unsigned and a verifier with a trusted key
rejects them. `scripts/ledger_record.py` accepts the same
`--ledger-key-file`/`--ledger-passphrase-env` pair for recorded bypass events
and refuses to append unsigned events to a ledger that already carries
signatures. The signature covers the canonical event without its `signature` field,
including `seq` and `prev`. Provisioning the ledger key as a root-pinned merger
secret is still D-07 work; the merge-event schema remains a preview until that
key is pinned live, slot/attempt leases exist, and the receipt producer is wired
into the merger workflow.

### Landing receipt (implemented slice)

`scripts/receipt_issue.py` now produces a `change-harness/receipt/v0.1` document
from a permit and a verified ledger MERGED event:

```bash
python3 scripts/receipt_issue.py --permit permit.json \
  --events ledger/events.jsonl --out receipt.json \
  --merge-commit <sha> --landed-tree <tree> \
  --permit-bundle-digest sha256:<digest> \
  [--ledger-trusted-key "<key-id>=<base64-public-key>"] [--checkpoint checkpoint.json]
```

The receipt records `permit_digest`, `consumption_slot`, `pr`, `head_sha`,
`head_tree_sha`, the authorized `result_tree_sha`, the landed tree, the merge
commit, `consumed_seq`, `merge_style`, and the checkpoint
`ledger_records_digest` when supplied. Target Receipt v1 also binds
`ledger_checkpoint_seq`/`ledger_checkpoint_digest`, evidence/root coverage, and a
DSSE signature; the current v0.1 receipt does not, so it is not the
target public audit object. `receipt.binding_errors()` re-checks a loaded receipt
against the permit, event, and checkpoint. These fields are optional on read for
older receipts. The target receipt uses a DSSE envelope; the v0.1 detached
form is legacy. It does not authorize a merge.

See [landing authority](../admission/landing-authority.md), [root lifecycle](../authority/root-manifest-lifecycle.md), [verifier provenance](../verification/verifier-provenance.md), and [evidence collection](../verification/evidence-collection.md).
