# Root lifecycle runbook (P1 implementation)

Status: **target runbook**, 2026-12-10. P0c is design-only: this page guides the
P1 implementation of ADR 0046 and
[the root lifecycle design](../../design/authority/root-manifest-lifecycle.md).
It does not create an active root, does not enable C0, and does not change code.
The canonical loss/re-adoption decision layer is
[../../design/authority/root-continuity.md](../../design/authority/root-continuity.md).

## 1. Profiles and thresholds

| Profile | Root/policy/spec | Gate/verifier/merger/ledger | RootCheckpoint | Use |
|---|---|---|---|---|
| Basic | 1-of-1 offline root/policy; risk acceptance | 1-of-1 protected key or workload identity; root separate from merger | 1-of-1 online, Git-tag anchor | Small team/pilot; no "verified separation" claim |
| Standard | 2-of-3 offline root; 2-of-3 policy/spec | 2-of-3 gate/verifier; merger/ledger separate | 2-of-2 online | Default for enforce |
| Regulated | 3-of-5 offline root; 2-of-3 policy/spec | 2-of-3 gate/verifier/merger/ledger, separate custody | 2-of-3 online + external anchor | C0/high assurance |

Rules: key ids are RFC 7638 SHA-256 JWK thumbprints; distinct public keys count
toward a threshold; revoked material is never re-added; a 1-of-1 root is never
described as "constitutional" or "verified separation".

## 2. Genesis ceremony

1. Record the deployment id, profile, operators, custody locations, and the
   external establishment record path (ADR 0033). Basic may not process
   C0-critical; it must upgrade to Standard/Regulated or defer.
2. Generate root/policy/spec/gate/verifier/merger/ledger/checkpoint keys in the
   approved offline/HSM environments. Record public keys and key ids; private
   keys never leave custody.
3. Build `RootManifest` version 1, epoch 1, `previous: null`, `expires` in the
   future, roles/thresholds, `successor` keys with proof-of-possession and
   acceptance, `activation_epoch: 1`, and `checkpoint_seq: 0`.
4. Sign the manifest with the root threshold. Publish the manifest and its
   fingerprint through the pinned channel (signed release/Git tag/offline
   bundle) and confirm the fingerprint out of band.
5. Bootstrap the gate with the pinned manifest, deployment id, and a contiguous
   chain walk. Refuse a version gap or an unknown fingerprint.
6. Sign the initial policy/spec/gates/trust-root artifacts under epoch 1. Write
   the first checkpoint; pin it as a Git tag/release asset.
7. Record the genesis transcript, manifest digest, key ids, checkpoint digest,
   and operator attestations in the deployment record.

## 3. Normal operation

- The gate/merger read the pinned manifest and checkpoint; a permit carries
  `root_manifest_digest`, `epoch`, `checkpoint_seq`, and a threshold proof.
- `CONSUMED` checks the manifest/epoch/checkpoint/threshold proof atomically
  with the landing object; a mismatch is `INVALIDATED`, not a merge.
- RootCheckpoints are written on a fixed cadence (recommend ≤15 minutes) and
  pinned externally; LedgerCheckpoints have their own sequence space. A
  checkpoint older than the max-staleness bound or with `state != active` blocks
  new permit consumption.
- A routine policy content edit that does not change keys/roles/thresholds is a
  policy-digest change, not an epoch bump. A key/role/threshold/checkpoint
  change bumps the epoch.

## 4. Rotation

1. Generate new keys for affected roles in the approved custody.
2. Build manifest N+1: `previous = digest(N)`, `epoch + 1`, `activation_epoch >
   current`, `expires` in the future; add new keys and update roles.
3. Verify **both sides separately**: old-root threshold over N+1 signatures, and
   new-root threshold over N+1 signatures. Keys outside each side do not count.
   A threshold/key-set reduction requires a C0 out-of-band digest.
4. Publish N+1 and the activation event to the pinned channel and checkpoint.
5. At `activation_epoch`: ledger `ROOT_ACTIVATED`; drain open permits/leases;
   invalidate old-epoch permits/approvals/grants; cap permit TTL by manifest
   expiry/checkpoint freshness.
6. Re-sign policy/spec/gates/trust-root artifacts under the new epoch.
7. Revoke removed keys with an effective epoch; record the ceremony and the new
   fingerprint.

If both thresholds cannot be met, this is recovery/establishment, not rotation.

## 5. Revocation and freeze

- **Revocation**: remove the key from the role, append `{key_id, reason,
  effective_epoch}`, bump the epoch. Permits/approvals under the old epoch are
  invalid; re-verify/re-permit before any new landing.
- **Freeze**: emit `ROOT_FROZEN` in the ledger/checkpoint; stop issuing permits
  and stop merger consumption; keep evidence/audit. A partition that missed the
  event is caught by the epoch/checkpoint check.
- **Unfreeze**: requires review and a new checkpoint; existing frozen permits
  are not revived; re-verify/re-permit.
- **Rollback/stale metadata**: lower version/epoch, broken `previous`, expired
  manifest/checkpoint, or a non-contiguous chain is refused; never fall back to
  a cached root.

## 6. Recovery and succession

- **Successor**: pre-committed keys/operators with proof-of-possession and
  signed acceptance. Activation requires the old threshold plus the external
  establishment record digest.
- **Threshold loss**: use the successor or the ADR 0033 external establishment
  record; publish a recovery manifest, bump the epoch, invalidate all old
  approvals, and record the incident.
- **Threshold compromise**: treat the old root as captured; freeze, rotate to
  new keys, publish an incident, and re-verify all in-flight work. Do not patch
  the old root with a key signed only by the compromised threshold.
- **Operator change**: signed handoff, rotate keys, revoke old operator keys,
  record the ceremony.

## 7. Negative tests / drills

Every P1 implementation PR must include or exercise:

1. Singleton root approval for C0 is refused; C0-critical requires at least
   Standard profile; threshold proof with duplicate public keys is refused.
2. Old-side-only or new-side-only rotation signatures are refused; two-sided
   threshold passes.
3. Threshold/key-set reduction without a C0 out-of-band digest is refused.
4. Revoked key signature is refused; epoch mismatch invalidates permit.
5. Version rollback, broken `previous`, expired manifest/checkpoint, and
   non-contiguous chain are refused.
6. `ROOT_FROZEN` stops issuance/consumption; a partitioned consumer is caught by
   epoch/checkpoint.
7. Recovery without the external record/fingerprint is refused; recovery with it
   invalidates old approvals.
8. Checkpoint truncation/reorder/missing freshness is not a pass.
9. Basic 1-of-1 is only accepted with the explicit profile/risk acceptance; it
   cannot be rendered as Standard/Regulated.

## 8. Deployment gates

Do not call the root lifecycle live until:

- #672 (verdict/root-approval control) is closed and wired;
- a real root ceremony has a recorded transcript/fingerprint;
- a C0 drill (approve/deny/expire/revoke) has evidence;
- a rotation drill (old+new thresholds, activation/drain) has evidence;
- a revocation/freeze drill has evidence;
- the checkpoint anchor is pinned in a release/Git tag;
- the P1 runbook and negative tests are reviewed.

## 9. Non-goals

- No TUF runtime, targets/delegations, or snapshot role in v0.1; the RootManifest
  model and checkpoint are the scope.
- No FROST/threshold-signature dependency; independent Ed25519 signatures meet
  the profile.
- No Rekor/Trillian service; the checkpoint is anchored locally/Git-tag first.
- No root code or ceremony is delivered by P0c; P0c is design-only.

## 10. Evidence to record

- Manifest versions/epochs, fingerprints, key ids, threshold proofs.
- Rotation/revocation/freeze/recovery transcripts and ledger events.
- Checkpoint files and their pinned Git tag/release digests.
- Negative-test outputs (singleton, wrong side, revoked, stale, freeze,
  recovery-without-record).
- Operator/incident approvals and timestamps.

## 11. References

- [Root lifecycle design](../../design/authority/root-manifest-lifecycle.md)
- [C0 and root](../../design/authority/c0-and-root.md)
- [Root key ceremony](root-ceremony.md), [root handoff](root-handoff.md),
  [root adoption after key loss](root-adoption.md)
- ADR 0046 (root lifecycle), ADR 0033 (external establishment record),
  ADR 0040 (v0.1 authority).
