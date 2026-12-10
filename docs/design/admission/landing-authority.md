# Landing authority: exact-tree permits, landing groups, and the ledger

Status: **reviewed target design**, 2026-12-10. This document incorporates the
distributed-systems and security review of the competitor adoption drafts. It
is not a current implementation claim.

## 1. The authorization object

A permit authorizes a **landing object**, not a PR head:

```
(repo,
 base_sha, base_tree,
 head_sha, head_tree,
 candidate_tree,          # predicted/observed tree at the landing position
 diff_digest, changed_paths,
 policy_digest,
 evidence_collection_digest,
 verifier_provenance_digest,
 review_attestation_digests,
 root_manifest_digest, epoch, checkpoint_seq, threshold_proof,
 nonce, issued_at, expires_at)
```

Rules:

- `head_tree` is not `candidate_tree` unless the landing is a clean fast-forward
  with an unchanged base. A squash, rebase, or queue position produces a new
  candidate tree.
- The permit binds the base; a pure rebase can preserve the head tree but change
  the base, so base binding is mandatory.
- A permit is single-use, audience-bound, root/epoch/checkpoint-bound, and has
  a threshold proof. Replaying it is a different landing object and is refused.
- `CONSUMED(slot, attempt)` checks the root manifest digest, epoch, checkpoint
  seq, threshold proof, evidence collection digest, verifier provenance digest,
  and candidate tree atomically. Any mismatch is `INVALIDATED`, not a merge.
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
  candidate(landing_group) -> {candidate_tree, strategy} | unsupported
  enqueue(permit, landing_group) -> entry_ref
  dequeue/invalidate(entry_ref)
  landing(entry_ref) -> {landed_commit, landed_tree, members}
  revert(landing_ref) -> new_change_ref | unsupported
  capabilities() -> {
    serial | batch,
    candidate_tree_computable,
    landing_observed,
    batch_enumerable,
    revert_supported
  }
```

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
| `VERIFIED` | evidence bundle valid, bound, unexpired | `(bundle_digest)` | fail/incomplete → `OBSERVED`/`CLOSED` |
| `ADJUDICATED` | deterministic policy + quorum → PASS/FAIL/INCOMPLETE | `(policy_digest, authority_set_hash, evidence_digest)` | FAIL/INCOMPLETE → `OBSERVED`/`CLOSED` |
| `PERMITTED` | issue signed permit with landing object, TTL, slot, queue epoch | `permit_id` | expiry → `EXPIRED` |
| `QUEUED` | `LandingPort` accepts entry; base advance → `INVALIDATED`, re-verify/re-permit | `(entry_ref, epoch)` | base move → `INVALIDATED` |
| `LANDING` | ledger `CONSUMED(slot, attempt)` is a lease; merge idempotency `(permit_id, slot)` | slot | crash/refusal → `FAILED`/`ABANDONED` |
| `LANDED` | forge reports landed commit + tree | `(merge_commit)` | no report → reconcile |
| `VERIFIED_LANDING` | landed tree == candidate tree | `(merge_commit, tree)` | mismatch → `INCIDENT`/`REVERT_PENDING` |
| `REVERTED` | a new admitted revert change or root break-glass | new permit | — |

Crash recovery:

- One authoritative gate ledger; local ledgers are observation-only.
- `CONSUMED` is a lease with `(permit_id, slot, attempt)`, not a one-shot
  irreversible write. A retry with the same slot is idempotent; a different slot
  is replay and is refused.
- Reconcile against the forge: landed + tree match → `VERIFIED_LANDING`; landed
  + mismatch → `INCIDENT`; not landed + expired → `ABANDONED`; not landed +
  valid → resume only with the same slot.
- Ledger-first for intent, forge-first for outcome; rebuild queue state from
  ledger + forge, never from memory.

Batch semantics:

- A batch landing group authorizes the batch candidate tree, not individual PR
  trees. Per-PR permits cannot authorize a batch.
- A batch failure invalidates all members.
- Auto-revert of one member after a batch landing is unsafe; revert is a new
  admitted change or root break-glass at batch granularity. Never rewrite history
  silently.

Review evidence reuse:

- A queue position change does not invalidate review evidence if the head tree
  and attestations are unchanged.
- A base change invalidates the candidate tree and the permit; review evidence
  may be reusable if it is bound to the head tree and policy, not the base.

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
