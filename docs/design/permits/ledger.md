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
{"schema":"change-harness/ledger-event/v0.1","seq":2,"prev":"sha256:...","type":"MERGED","state":"MERGED","consumed_seq":1,"root_key_id":"...","repo":"...","pr":1,"permit_id":"...","check_run_id":123456,"merge_style":"squash","base_sha":"...","head_sha":"...","result_tree_sha":"...","merge_commit_sha":"...","report_digest":"sha256:...","evidence_bundle_digest":"sha256:...","at":"..."}
```

In the current v0.1 gate path, `result_tree_sha` is the **PR head tree**, not a
candidate/landing tree. v0.2 permits can carry `candidate_tree_sha`, but the
live verdict/enforce path still issues v0.1. The target schema adds
`candidate_tree`, `landed_tree`, slot/attempt, signature, and checkpoint fields.

## Remaining for stable

- Apply a ruleset to `ledger`: no deletion, no force-push, merger App bypass only (target; live ruleset is empty).
- The pre-merge `CONSUMED` event is now written; the remaining risk is ledger write protection and receipt chaining.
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
  checkpoint seq, evidence/provenance expiry, actor role, timestamp.
- The event is signed by the **ledger role threshold** (DSSE, unique
  `payloadType`, signatures over PAE); Basic may use a single ledger key only
  with its recorded profile coverage. A shape-checked signature is not enough.
- **One live permit/lease per `landing_object_id`.** A second permit is refused
  unless the first is `FAILED`/`ABANDONED`/`EXPIRED`/`INVALIDATED`; the ledger
  records the transition, not just the attempt.
- Events: `LEASE_ACQUIRED`, `LEASE_RENEWED`, `LEASE_EXPIRED`, `CONSUMED`,
  `LANDED`, `VERIFIED_LANDING`, `FAILED`, `ABANDONED`, `REVERTED`,
  `ROOT_ACTIVATED`, `ROOT_FROZEN`, `ROOT_UNFROZEN`, `PARTIAL_LANDING`,
  `CHECKPOINT`.
- `CONSUMED` is a bounded lease `(landing_object_id, slot, attempt, lease_owner,
  lease_deadline, fencing_token)`, not a one-shot irreversible write; a stale
  fencing token is replay.
- **LedgerCheckpoint** is a separate signed object (`...ledger-checkpoint/v1`)
  over `(ledger_seq, records_digest, issued_at, expires, root_manifest_digest,
  epoch)`; it is distinct from the RootCheckpoint sequence. Both checkpoint
  seqs are bound in the permit/receipt; they are never compared to each other.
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

This signs the local permit ledger. The merge-event ledger now has an optional
Ed25519 signing path and a verifier:

```bash
ch ledger verify-events --events ledger/events.jsonl \
  --trusted-key "<key-id>=<base64-public-key>"
```

The merger signs new events only when both `GH_LEDGER_SIGNING_KEY` (an Ed25519
private-key file) and `GH_LEDGER_KEY_ID` are set; one without the other refuses.
Without both, events stay legacy-unsigned and a verifier with a trusted key
rejects them. The signature covers the canonical event without its `signature`
field, including `seq` and `prev`. Provisioning the ledger key as a root-pinned
merger secret is still D-07 work; the merge-event schema remains a preview until
signed pre-merge events, slot/attempt leases, and landed-tree verification exist.

See [landing authority](../admission/landing-authority.md), [root lifecycle](../authority/root-manifest-lifecycle.md), [verifier provenance](../verification/verifier-provenance.md), and [evidence collection](../verification/evidence-collection.md).
