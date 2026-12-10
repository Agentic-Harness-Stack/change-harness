# Landing authority: exact-tree permits, landing groups, and the ledger

Status: **reviewed target design**, 2026-12-10. This document incorporates the
distributed-systems and security review of the competitor adoption drafts. It
is not a current implementation claim.

## 1. The authorization object

A permit authorizes a **landing object**, not a PR head:

```
landing_object:
  repo, base_sha, base_tree, head_sha, head_tree,
  candidate_tree,        # candidate/landing tree at the queue position
  diff_digest, changed_paths,
  policy_digest,
  evidence_collection_digest, evidence_summary_digest,
  verifier_provenance_digest,
  review_attestation_digests,
  seat_registry_digest, seat_registry_version, seat_registry_epoch,
  root_manifest_digest, epoch,
  root_checkpoint_seq, root_checkpoint_digest, root_checkpoint_state,
  ledger_checkpoint_seq,
  threshold_proof: {role, payload_digest, key_ids, signatures},
  evidence_expires_at, provenance_expires_at,
  landing_group_id, members,
  nonce, issued_at, expires_at
```

`landing_object_id = digest(canonical(landing_object without permit_id,
nonce, expires_at))`. The canonical schema is normative here; the permit,
merger, ledger, and DecisionReceipt reference it instead of re-listing fields.

Rules:

- `head_tree` is not `candidate_tree` unless the landing is a clean fast-forward
  with an unchanged base. A squash, rebase, or queue position produces a new
  candidate tree.
- The permit binds the base; a pure rebase can preserve the head tree but change
  the base, so base binding is mandatory.
- A permit is single-use, audience-bound, root/epoch/checkpoint-bound, and has
  a threshold proof. Replaying it is a different landing object and is refused.
- **One live permit/lease per `landing_object_id`.** A second permit for the same
  object is refused unless the first is `FAILED`, `ABANDONED`, `EXPIRED`, or
  `INVALIDATED`; the ledger records the transition, not just the attempt.
- `CONSUMED(slot, attempt)` checks the landing_object_id, root manifest digest,
  epoch, root checkpoint seq/digest/state, ledger checkpoint seq, threshold
  proof, evidence collection/summary digest, verifier provenance digest, seat
  registry digest/version/epoch, candidate tree, and every expiry atomically.
  Any mismatch/freeze is `INVALIDATED`/`INCOMPLETE`, not a merge.
- Permit TTL is capped by the earliest of: root manifest expiry, root checkpoint
  freshness, evidence expiry, verifier-provenance expiry, and the permit TTL.
  Consumption re-checks the bound expiry; a pointer that cannot be re-resolved
  as current is INCOMPLETE.
- The merger consumes the permit for the landing object and records the result.
- The landed tree is recorded after the forge reports it; a mismatch is an
  incident, not a silent success.

## 2. LandingPort: provider-neutral integration

Core must not contain GitHub-shaped defaults (`merge_group_ref`, `main`,
`app_id`, check-run ids). Introduce a port with opaque refs and capability
flags:

```
LandingPort:
  observe(change_ref) -> {base_sha, head_sha, head_tree}
  reserve(change_id, idempotency_key) ->
    {entry_ref, candidate_tree, strategy, group_id} | unsupported
  activate(entry_ref, landing_object_id, permit_digest) -> entry_ref
  candidate(landing_group) -> {candidate_tree, strategy, members} | unsupported
  enqueue(landing_object_id, entry_ref, idempotency_key) -> entry_ref
  dequeue/invalidate(entry_ref)
  landing(entry_ref) -> {landed_commit, landed_tree, members}
  revert(landing_ref) -> new_change_ref | unsupported
  capabilities() -> {
    serial | batch,
    reservation_supported,
    candidate_tree_computable,
    landing_observed,
    batch_atomic,
    batch_enumerable,
    revert_supported
  }
```

`reserve` is the first idempotent step. It returns the queue entry and the
candidate tree without authorizing a merge. Verification/adjudication then
bind that candidate; `activate` marks the entry merge-eligible only after the
permit exists. `enqueue` is idempotent by `(landing_object_id, idempotency_key)`;
a crash after provider acceptance must return the same `entry_ref`, not create a
second entry. A queue reshuffle that changes the candidate tree without a base
advance moves the object to `REVERIFY`; a base advance moves it to
`INVALIDATED`.

Models:

- **GitHub merge queue:** a `merge_group` is a landing group; the candidate tree
  is the queue tip tree; a base advance invalidates pending permits and requires
  re-verification/re-permit.
- **GitLab merge trains:** the train tip is the landing group; a failure drops
  and recreates the train; members are enumerated.
- **Gerrit submit:** relation chains/topics; submit may rebase/cherry-pick; if
  the candidate tree cannot be exposed pre-landing, declare "direct/observed
  landing" with weaker guarantees instead of pretending exact-tree.
- **Direct merge:** supported only as an explicitly weaker mode, never as
  exact-tree.

If a provider cannot supply `candidate_tree` and `landing_observed`, the receipt
must state the weaker coverage; it cannot claim landing authority.

## 3. State machine

| State | Guard / transition | Idempotency key | Failure |
|---|---|---|---|
| `OBSERVED` | forge event; compute base/head trees | `(repo, change_ref, head_sha)` | malformed/force-push → new observation |
| `RESERVED` | `LandingPort.reserve` returns entry_ref + candidate tree; no permit yet | `(change_id, reserve_key)` | unsupported → `OBSERVED`/`CLOSED` |
| `VERIFIED` | candidate-bound evidence/provenance valid, unexpired | `(candidate_tree, collection_digest, provenance_digest)` | fail/incomplete → `OBSERVED`/`CLOSED` |
| `ADJUDICATED` | deterministic policy + quorum → PASS/FAIL/INCOMPLETE | `(policy_digest, authority_set_hash, evidence_digest)` | FAIL/INCOMPLETE → `OBSERVED`/`CLOSED` |
| `PERMITTED` | issue signed permit with landing_object_id, TTL, threshold proof | `(landing_object_id, permit_id)` | expiry → `EXPIRED` |
| `ACTIVE` | `LandingPort.activate(entry_ref, landing_object_id, permit_digest)` | `(landing_object_id, entry_ref)` | queue reshuffle → `REVERIFY`; base move → `INVALIDATED` |
| `REVERIFY` | candidate/policy/evidence changed after reservation; re-run verifier/adjudicator | `(landing_object_id, candidate_tree)` | fail → `INVALIDATED`/`CLOSED` |
| `QUEUED` | entry is merge-eligible; ledger/queue lease acquired | `(entry_ref, landing_object_id, epoch)` | base move → `INVALIDATED`; candidate change → `REVERIFY` |
| `LANDING` | `CONSUMED(slot, attempt, lease_owner, lease_deadline)`; fencing token | `(landing_object_id, slot, attempt)` | crash/refusal → `FAILED`/`ABANDONED`; freeze → `FROZEN`/`INCIDENT` |
| `LANDED` | forge reports landed commit + tree | `(merge_commit, landing_object_id)` | no report → reconcile |
| `VERIFIED_LANDING` | landed tree == candidate tree; member set matches | `(merge_commit, tree, members)` | mismatch → `INCIDENT`/`REVERT_PENDING` |
| `REVERTED` | a new admitted revert change or root break-glass | new permit | — |
| `INVALIDATED` | base/candidate/epoch/checkpoint/expiry mismatch | `(landing_object_id, reason_digest)` | re-verify/re-permit |
| `FROZEN` | root/checkpoint says frozen | `(landing_object_id, freeze_epoch)` | no merge; drain |

Crash recovery:

- One authoritative gate ledger; local ledgers are observation-only.
- `CONSUMED` is a bounded lease with `(landing_object_id, slot, attempt,
  lease_owner, lease_deadline, fencing_token)`, not a one-shot irreversible
  write. A retry with the same slot/attempt/fencing token is idempotent; a
  different slot or a stale fencing token is replay and is refused. A crashed
  owner's lease is taken over only after the deadline, with a higher fencing
  token; `LEASE_ACQUIRED`/`LEASE_RENEWED`/`LEASE_EXPIRED`/`ABANDONED` are
  ledger events.
- Reconcile against the forge: landed + tree match → `VERIFIED_LANDING`; landed
  + mismatch → `INCIDENT`; not landed + expired → `ABANDONED`; not landed +
  valid → resume only with the same slot.
- Ledger-first for intent, forge-first for outcome; rebuild queue state from
  ledger + forge, never from memory.

Batch semantics:

- **v0.1 is serial.** Batch landing is target-only until a batch envelope exists.
- A batch landing group authorizes the batch candidate tree, not individual PR
  trees. Per-PR permits cannot authorize a batch. The landing object must carry
  `landing_group_id` and the member digest set; `activate` must reject a permit
  presented under a different group.
- A batch failure invalidates all members; a provider that lands a prefix is a
  `PARTIAL_LANDING` incident, not a success. `batch_atomic` must be true for a
  batch authority claim; otherwise the receipt states the weaker coverage.
- Auto-revert of one member after a batch landing is unsafe; revert is a new
  admitted change or root break-glass at batch granularity. Never rewrite history
  silently.

Review evidence reuse:

- Review attestations bind **repo, change id, head_sha/head_tree, policy, nonce,
  and expiry**. Base is recorded as context, not as a reuse key.
- A queue position change does not invalidate review evidence if head_tree and
  policy are unchanged.
- A base change invalidates the candidate tree and the permit; review evidence
  is reusable only when head_tree and policy are unchanged. The verifier
  re-gates the new candidate and issues a new permit. C0 approval remains
  candidate-bound and is never reused across a candidate change.

## 4. Ledger

Minimal v0.1:

- **One authoritative ledger** on the gate/merge path.
- Event envelope: schema, `seq`, `prev` over exact prior bytes, type, repo,
  change ref, `permit_id`, `consumption_slot`, `attempt`, base/head/head_tree/
  candidate_tree/landed_tree/merge_commit, policy/evidence/report digests,
  authority set, `root_key_id`, actor role, timestamp.
- **Ed25519 signature** over canonical event bytes; key pinned in the root
  registry; verify on read and in CI.
- Events: `CONSUMED`, `LANDED`, `VERIFIED_LANDING`, `FAILED`, `ABANDONED`,
  `REVERTED`, `CHECKPOINT`.
- Signed checkpoints every N events and at day boundaries, pinned externally
  (Git tag, release asset, transparency log). Merkle inclusion proofs/Rekor can
  be added later; checkpoints are the v0.1 truncation/reorder defense.
- Pointer-based evidence: events carry `{uri, digest, media_type,
  retention_class}`; raw evidence lives in CAS/object store, never inline.
  Expired evidence verifies as `incomplete`, never `PASS`.
- The ledger proves inclusion and order, not completeness. State that in every
  receipt.

## 5. Determinism boundary

Deterministic means:

- policy evaluation over `(policy_digest, evidence_digest, base, head_tree,
  risk_class)`;
- quorum counting, permit construction, ledger reduction, receipt derivation;
- queue ordering given fixed state;
- tree prediction with a pinned Git version and merge algorithm (`merge-tree`
  output can differ across versions for renames/criss-cross).

Models may produce review attestations, risk suggestions, summaries, and
drafted fixes. Those are signed inputs, never authority. Reviewer judgments are
not reproducible; do not claim they are.

## 6. Security invariants

1. Only a gate/root-signed permit bound to the landing object and consumed
   against the authoritative ledger can authorize a landing.
2. A receipt, ACA, transcript, hook event, or vendor finding is a claim, never
   authority.
3. Enforce never reads unsigned local observe artifacts; it uses a distinct
   schema/predicate and registered collector/gate signers. A forged local PASS
   must be denied by test.
4. Missing required coverage, expired evidence, unknown schema/predicate,
   missing signature/key id, non-monotonic epoch, or a base/head/tree/policy/
   permit/ledger mismatch fails closed.
5. Hooks are UX/defense-in-depth; C0 is enforced server-side by rulesets,
   base-tree policy, and the gate.
6. No key material in the repo, control plane, agent context, or logs. Root is
   offline/hardware; gate keys are HSM/protected; merger uses a separate
   short-lived installation token.
7. Cordum is BUSL-1.1: design-only, no code or close paraphrase. Other source
   reuse follows the upstream pin/manifest/conformance/attribution rules.

## 7. Open items

- Cache the candidate tree computation and reuse it across queue positions where
  the base is unchanged.
- Decide whether a batch-level permit is one object or a set of member permits
  plus a batch envelope (recommended: batch envelope).
- Pin Git/merge-tree versions and add cross-version fixtures.
- Decide v0.1 external anchor: signed checkpoint in a Git tag/release vs Rekor.
- Conformance suite for GitHub merge queue, GitLab merge trains, Gerrit submit,
  and direct/observed landing.
- Negative tests: forged local PASS, forged CONSUMED, ledger truncation, stale
  queue base, check-run spoofing, replay with a different slot, batch partial
  failure, revert of a batch member.

## 8. Root, verifier, and evidence prerequisites

Landing authority depends on three target contracts and must not be called
complete without them:

- [Root lifecycle](../authority/root-manifest-lifecycle.md) (ADR 0046): the permit carries
  the root manifest digest/epoch; rotation/revocation invalidates in-flight
  permits.
- [Verifier provenance](../verification/verifier-provenance.md) (ADR 0047): the
  candidate tree is re-gated by a pinned builder with SLSA provenance; a missing
  or unpinned verifier run is INCOMPLETE.
- [Evidence collection](../verification/evidence-collection.md) (ADR 0048): the
  candidate tree's evidence is a signed, functionary-mapped collection; missing,
  expired, or cross-tree evidence is INCOMPLETE.

## 9. References

- [Authority philosophy](../research/authority-philosophy.md)
- [Competitor design adoption](../research/competitor-design-adoption.md)
- [Competitor teardown](../../reports/audits/2026-12-10-competitor-teardown.md)
- ADR 0045 (local-first evidence is observation)
- ADR 0046 (root lifecycle), ADR 0047 (verifier provenance), ADR 0048 (evidence collection)
