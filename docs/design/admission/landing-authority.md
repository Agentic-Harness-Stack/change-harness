# Landing authority: exact-tree permits, landing groups, and the ledger

Status: **reviewed target design**, 2026-12-10. This document incorporates the
distributed-systems and security review of the competitor adoption drafts. It
is not a current implementation claim.

## 1. The authorization object

A permit authorizes a **landing object**, not a PR head:

```
landing_object (subject):
  repo, base_sha, base_tree, head_sha, head_tree,
  candidate_tree,        # candidate/landing tree at the queue position
  diff_digest, changed_paths,
  policy_digest,
  evidence_collection_digest, evidence_summary_digest,
  verifier_provenance_digest,
  review_attestation_digests,
  landing_group_id, members

permit_envelope (authorization/freshness):
  landing_object_id,
  seat_registry_digest, seat_registry_version, seat_registry_epoch,
  root_manifest_digest, epoch,
  root_checkpoint_seq, root_checkpoint_digest, root_checkpoint_state,
  freeze_seq, freeze_record_digest,
  ledger_checkpoint_seq, ledger_checkpoint_digest,
  decision_receipt_digest, audience,
  root_key_id, c0_approval_digest,
  threshold_proof: {role, payload_digest, key_ids, signatures},
  c0_authority_proof: {c0_approval_digest, expires_at,
                       root_threshold_proof, seat_threshold_proof (2 seats)} | null,
  evidence_expires_at, provenance_expires_at,
  nonce, issued_at, expires_at, consumption_slot, attempt
```

`landing_object_id = digest(canonical({repo, base_sha, base_tree, head_sha,
head_tree, candidate_tree, diff_digest, changed_paths, policy_digest,
evidence_collection_digest, evidence_summary_digest,
verifier_provenance_digest, review_attestation_digests, landing_group_id,
members}))`. Authorization/freshness envelope fields (`permit_id`, nonce,
timestamps, expiry, root/ledger checkpoint, seat/root epoch, threshold/C0
proofs, slot/attempt) are excluded; the permit carries them. A freshness
refresh or proof re-sign must not change the object identity. A permit/attempt
envelope must not change it either. The canonical schema is normative; the
permit, merger, ledger, and DecisionReceipt reference it.

For C0, the root-approval artifact's `c0_approval_digest` and `root_key_id` are
persisted in the permit and carried into ledger events (C0 `CONSUMED`/`MERGED`
must include `risk_class: C0`, `root_key_id`, and `c0_approval_digest`). The
root-approval builder and verifier MUST derive the policy/C0 scope from the PR
base tree and base harness, not a head-supplied policy, so an authored change
cannot redefine which paths or policy it is approved against.

Rules:

- `head_tree` is not `candidate_tree` unless the landing is a clean fast-forward
  with an unchanged base. A squash, rebase, or queue position produces a new
  candidate tree.
- The permit binds the base; a pure rebase can preserve the head tree but change
  the base, so base binding is mandatory.
- A permit is single-use, audience-bound, root/epoch/checkpoint-bound, and has
  a threshold proof. Replaying the same permit is the same landing object; it is
  refused by the single-use/consumed lease rule, not by making a new object.
- **One live permit/lease per `landing_object_id`.** A second permit for the same
  object is refused unless the first is `SUPERSEDED`, `ABANDONED`, `EXPIRED`, or
  `INVALIDATED`; `FROZEN` is an object state, and the permit is `INVALIDATED`
  before a reissue. A landed mismatch is `INCIDENT`, not `FAILED`. The ledger
  records the transition, not just the attempt.
- `LEASE_ACQUIRED` is the pre-merge authorization gate. It checks the
  landing_object_id, root manifest digest, epoch, root checkpoint
  seq/digest/state, ledger checkpoint seq/digest, threshold proof, evidence
  collection/summary digest, verifier provenance digest, seat registry
  digest/version/epoch, current freeze record (`freeze_seq`/digest), candidate
  tree, and every expiry atomically. It resolves current
  registry/revocation/freeze from a pinned channel; a permit-embedded stale
  value is not enough. Any mismatch/freeze is `INVALIDATED`/`INCOMPLETE`, and no
  lease is acquired.
- `CONSUMED` is written only after forge confirmation (or reconciliation
  confirms landing) and records the landed tree/member set; a post-merge
  mismatch is `INCIDENT`/`REVERT_PENDING`, not a pre-merge rejection.
- Permit TTL is capped by the earliest of: policy expiry, root manifest expiry,
  root checkpoint freshness, ledger checkpoint freshness, evidence/summary
  expiry, verifier-provenance expiry, seat-registry validity, C0 approval
  expiry, and the permit TTL.
  Lease acquisition re-checks the bound expiry; a pointer that cannot be
  re-resolved as current is INCOMPLETE.
- The merger acquires a lease for the permit/landing object; CONSUMED is written
  after the forge confirms the result.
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
  enqueue(entry_ref, landing_object_id, permit_digest, idempotency_key) -> entry_ref
  dequeue/invalidate(entry_ref)
  landing(entry_ref, attempt, fencing_token) -> {landed_commit, landed_tree, members}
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
second entry. A queue reshuffle or base advance that changes any subject field
invalidates the old object (`INVALIDATED`) and creates a new subject/object in
`REVERIFY`; `REVERIFY` never reuses the old `landing_object_id`.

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
| `ADJUDICATED` | deterministic policy + quorum → ALLOW/DENY/INCOMPLETE | `(policy_digest, authority_set_hash, evidence_digest)` | DENY/INCOMPLETE → `OBSERVED`/`CLOSED` |
| `PERMITTED` | issue signed permit with landing_object_id, TTL, threshold proof, and `decision_receipt_digest`; issuance is recorded/CAS-guarded | `(landing_object_id, permit_id, decision_receipt_digest)` | expiry → `EXPIRED` |
| `ACTIVE` | `LandingPort.activate(entry_ref, landing_object_id, permit_digest)` | `(landing_object_id, entry_ref, permit_digest)` | queue reshuffle → `REVERIFY`; base move → `INVALIDATED`; permit re-issue → `SUPERSEDED` |
| `REVERIFY` | subject changed after reservation; old object `INVALIDATED`; re-run verifier/adjudicator and compute a new `landing_object_id` | `(old_landing_object_id, new_subject_digest)` | fail → `INVALIDATED`/`CLOSED`; pass → `ADJUDICATED`/`PERMITTED` |
| `QUEUED` | provider queue entry only; no ledger lease (ledger `LEASE_ACQUIRED` happens at `LANDING`) | `(landing_object_id, entry_ref, permit_digest)` | wait → `LANDING`; provider queue loss → re-enqueue idempotently; permit expiry → `EXPIRED`; dequeue → `ABANDONED` |
| `LANDING` | `LEASE_ACQUIRED(slot, attempt, lease_owner, lease_deadline, fencing_token)`; `CONSUMED` is written only after forge confirmation of merge (or reconciliation confirms landed) | `(landing_object_id, slot, attempt, fencing_token)` | crash → reconcile; lease expiry before merge → `LEASE_EXPIRED`; not landed + permit expired → `ABANDONED`; landed mismatch → `INCIDENT`; freeze → `FROZEN` |
| `LANDED` | forge reports landed commit + tree | `(merge_commit, landing_object_id)` | no report → reconcile |
| `VERIFIED_LANDING` | landed tree == candidate tree; member set matches | `(merge_commit, tree, members)` | mismatch → `INCIDENT`/`REVERT_PENDING` |
| `REVERTED` | a new admitted revert change or root break-glass | new permit | — |
| `INVALIDATED` | base/candidate/epoch/checkpoint/expiry mismatch | `(landing_object_id, reason_digest)` | re-verify/re-permit |
| `SUPERSEDED` | unexpired permit envelope/queue refresh with unchanged candidate/evidence/policy; old permit invalid, new permit_id/generation; expired freshness → `EXPIRED`/re-verify; subject change → new object | `(landing_object_id, old_permit_id)` | activate/update under new permit |
| `EXPIRED` | permit TTL/freshness elapsed before consumption | `(landing_object_id, expires_at)` | new permit only after re-verify |
| `ABANDONED` | reconcile confirms not landed and permit expired; lease expiry alone is `LEASE_EXPIRED` | `(landing_object_id, attempt)` | new permit after re-verify |
| `INCIDENT` | landed result cannot be verified/matched | `(landing_object_id, landed_tree)` | freeze/revert/incident |
| `REVERT_PENDING` | incident requires a new admitted revert | revert change | new permit |
| `RECEIPT_PENDING` | `VERIFIED_LANDING` but signed receipt missing; owner/receipt producer retries | `(landing_object_id, merge_commit, receipt_attempt)` | retry; timeout → `INCIDENT`/escalation |
| `RECEIPTED` | signed **LandingReceipt** digest recorded after landing | `(landing_object_id, receipt_digest)` | — |
| `PARTIAL_LANDING` | batch provider landed only a prefix | `(landing_group_id, prefix_digest)` | incident; no per-PR success |
| `CLOSED` | change withdrawn/superseded before landing | `(repo, change_ref, head_sha)` | invariant invalidation |
| `FROZEN` | root/checkpoint/freeze record says frozen | `(landing_object_id, freeze_seq)` | no merge; drain; unfreeze → `REVERIFY`/`INVALIDATED`, old permit invalid |

Crash recovery:

- One authoritative gate ledger; local ledgers are observation-only.
- A permit authorizes at most one eventual landing, but it may have bounded
  attempts. `CONSUMED` is the successful consumption record, not the first
  attempt: `LEASE_ACQUIRED` acquires `(landing_object_id, slot, attempt,
  lease_owner, lease_deadline, fencing_token)`, `LEASE_RENEWED` extends it, and
  a crash/takeover increments `attempt` and uses a strictly higher fencing
  token. A retry with the same owner/attempt/fencing token is idempotent and
  returns the recorded result. Before `lease_deadline`, a different owner is
  refused (replay/incident); after the deadline, the same permit may be taken
  over with `attempt+1` and a higher fence. A stale/foreign fence is replay; a
  new landing attempt on an already consumed permit is completed-permit replay.
- Takeover is allowed only after `lease_deadline`; before that, a second owner
  must be refused even with a higher fence. Before permit expiry, a takeover may
  reuse the same permit with `attempt+1` and a new fence; after permit expiry,
  the object goes `ABANDONED`/`EXPIRED` and needs a new permit after
  re-verification. Lease expiry alone is not `ABANDONED`; it starts a new
  attempt if the permit is still valid. The forge must reject a merge whose
  fence is below the current lease; the ledger and host check use the same
  fence. `lease_deadline <= permit.expires_at`; a takeover never extends the
  permit.
  `LEASE_ACQUIRED`/`LEASE_RENEWED`/`LEASE_EXPIRED`/`ABANDONED` are ledger
  events; `CONSUMED` is written only for the attempt that leads to a landing.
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
  and expiry** in the current schema. Base is recorded as context, not as a
  reuse key.
- A queue position change does not invalidate review evidence if head_tree and
  policy are unchanged.
- A base change invalidates the candidate tree and the permit; review evidence
  is reusable only when head_tree and policy are unchanged. The verifier
  re-gates the new candidate and issues a new permit. C0 approval remains
  candidate-bound and is never reused across a candidate change.
- **Target R2+:** exclude the author and any seat controlled by the same
  operator. **Target R3:** bind review to the candidate tree, or require a delta
  attestation when head_tree != candidate_tree. Current attestations are
  head-bound and author-agnostic; R2+ is blocked until the target binding exists.
- **C0 (profile-selected, ADR 0053):** `single-owner` binds per-change
  owner-signed root approval to the same candidate/policy/epoch/C0-path/evidence;
  `multi-custodian` binds per-change root threshold + two C0-scoped seat proofs
  to the same subject. No C0 standing grant in either profile.

## 4. Ledger

Minimal v0.1:

- **One authoritative ledger** on the gate/merge path.
- Event envelope: schema, `seq`, `prev` over exact prior bytes, type, repo,
  change ref, `permit_id`, `consumption_slot`, `attempt`, base/head/head_tree/
  candidate_tree/landed_tree/merge_commit, policy/evidence/report digests,
  authority set, `root_key_id`, actor role, timestamp.
- **Ed25519 signature** over canonical event bytes; key pinned in the root
  registry; verify on read and in CI.
- Events: `PERMIT_ISSUED`, `PERMIT_SUPERSEDED`, `LEASE_ACQUIRED`,
  `LEASE_RENEWED`, `LEASE_EXPIRED`, `CONSUMED`, `LANDED`, `VERIFIED_LANDING`,
  `ABANDONED`, `INCIDENT`, `REVERTED`, `RECEIPT_PENDING`, `RECEIPTED`,
  `CHECKPOINT`. `FAILED` is not used for a landed-tree mismatch.
- A DecisionReceipt is required before `PERMITTED`/`ACTIVE`; a missing/invalid
  DecisionReceipt is `INCOMPLETE` and no permit is issued. `RECEIPT_PENDING` and
  `RECEIPTED` refer only to the post-landing LandingReceipt.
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

Canonical status, owner, dependency, and next action are tracked in the
[design decision register](../research/design-decision-register.md). This page records context only; it does not
duplicate the open-decision list.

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
