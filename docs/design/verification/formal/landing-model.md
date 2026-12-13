# Landing / permit / ledger formal model

Status: **executable bounded model**, 2026-12-13. This is a design-assurance
artifact, not production code, a TLA+ proof, or a conformance certificate. It
checks a small state space; it does not prove all deployments.

Related: [design contract](../../design-contract.md),
[landing authority](../../admission/landing-authority.md),
[ledger](../../permits/ledger.md),
[evidence collection](../evidence-collection.md),
[assurance plan](../../research/design-assurance-plan.md).

## 1. Purpose

Translate the authority/state rules into an executable transition system so the
design can be checked for contradictions and counterexamples before runtime
implementation. The model is deliberately small: subjects, permits, leases,
landing, consumption, freeze, reissue, and checkpoints.

## 2. State

- `subject`: repo/base/head/candidate/policy; `object_id` is the digest of only
  these subject fields.
- `permit`: id, object_id, active/superseded/consumed/invalidated, freeze_seq,
  expiry, attempt, fence.
- `lease`: object_id, permit_id, owner, attempt, fence, deadline.
- `landed`: object_id → landed tree.
- `consumed`: permit_id → object_id.
- `freeze_seq`, `frozen`, `epoch`, `checkpoint_seq`, events, incidents.

The envelope fields (root/ledger checkpoint, freeze, proofs, nonce, expiry,
attempt/slot) are not part of `object_id`; changing them must not create a new
landing object.

## 3. Actions

1. `issue(subject)` — reject under freeze or a second active permit for the same
   object.
2. `acquire(permit, owner)` — pre-merge authorization gate: permit active/
   unexpired, freeze current, no lease/landing; acquire attempt=1/fence=1.
3. `takeover(permit, owner)` — only after lease deadline; attempt+1 and higher
   fence; never extends permit expiry.
4. `land(permit, owner, tree)` — lease owner/fence valid, tree == authorized
   candidate; records a landing only.
5. `consume(permit, owner)` — only after landing; if landed tree != candidate,
   incident; second consume is idempotent; new consume on a consumed permit is
   replay.
6. `freeze()` — bump freeze_seq, invalidate older permits, clear leases, block
   new issuance/acquisition/landing/reissue.
7. `unfreeze()` — bump freeze_seq, not epoch; old permits stay invalid.
8. `reissue(permit)` — only unexpired, unchanged subject, unlanded; old
   `SUPERSEDED`, new permit id.
9. `checkpoint()` / `advance_ledger_checkpoint(digest)` / `truncate(seq)` —
   checkpoint seq monotonic; rollback is refused and cannot go below the root
   anchor.
10. `set_root_anchor(seq, digest)` — anchor must be at/before the current ledger
    checkpoint and match its digest.
11. `rotate_root()` — bump epoch, invalidate active permits, clear leases.

## 4. Invariants

| ID | Invariant | Design mapping |
|---|---|---|
| FM1 | One active permit per subject-only object | design-contract §7 I2 |
| FM2 | Lease requires an active/consumed permit for the same object | §7 I2/§10.6 |
| FM3 | Land requires a lease, owner, fence, and exact candidate tree | §7 I1/I3, §10.1 |
| FM4 | CONSUMED only after land; second same-owner consume is idempotent | §9/§10.6 |
| FM5 | Landed tree == authorized candidate; mismatch is incident | §7 I1/I3, §11 |
| FM6 | Takeover only after deadline and with a higher fence | §10.6, §11 |
| FM7 | Freeze invalidates older permits and blocks work | §7 I8, §10.7 |
| FM8 | SUPERSEDED only for unexpired, unchanged subject; expiry is invalid | §10.5/§13 |
| FM9 | object_id ignores envelope/freshness/proofs | §3, landing authority §1 |
| FM10 | Checkpoint sequence never rolls back | §7 I9 |
| FM11 | Root anchor seq/digest matches a ledger checkpoint; no anchor ahead | §7 I8/I9 |
| FM12 | Root rotation invalidates old permits | §7 I8 |

## 5. Negative traces

The model and tests cover:

- consume before landing → `NOT_LANDED`;
- wrong candidate tree → `WRONG_TREE`;
- takeover before deadline → `LEASE_NOT_EXPIRED`;
- freeze then issue/acquire → `FROZEN`/`PERMIT_NOT_ACTIVE`;
- expired permit reissue → `PERMIT_EXPIRED`;
- checkpoint rollback → `CHECKPOINT_ROLLBACK`;
- anchor digest mismatch/ahead → `ANCHOR_DIGEST_MISMATCH`/`ANCHOR_AHEAD`;
- truncate below anchor → `TRUNCATE_BELOW_ANCHOR`;
- root rotation → old permits invalidated;
- same owner/attempt/fence consume → `IDEMPOTENT`, no second event.

## 6. Execution

```
PYTHONPATH=src:services/control-plane python3.12 -m unittest tests.formal.test_landing_model -q
```

The test explores reachable states to depth 5 and asserts all invariants; it is
a bounded model, not a full proof. A production implementation must still be
tested against these traces and the external conformance vectors.

## 7. Limits

- No real cryptography, signatures, or network/forge behavior.
- No full root rotation/revocation or multi-writer ledger; only checkpoint
  monotonicity.
- No batch/partial landing or multi-tenant model.
- A TLA+/Alloy model and an independent reviewer are still assurance gates.
