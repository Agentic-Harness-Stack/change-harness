# ADR 0046: Root lifecycle is versioned, thresholded, and expiring

- Status: **Accepted (design)**, 2026-12-13; **Target**; implementation is none. Current root is absent; ADR 0037 bootstrap remains until a root is provisioned.
- Related: ADR 0002 (agent-native authority), ADR 0007 (root is per
  deployment), ADR 0013 (C0 approval), ADR 0033 (external establishment
  record), ADR 0040 (v0.1 authority), ADR 0045 (local-first evidence).
- Source: [TUF/Tekton/Witness teardown](../reports/audits/2026-12-10-tuf-tekton-witness-teardown.md),
  [root lifecycle design](../design/authority/root-manifest-lifecycle.md) and
  [root continuity design](../design/authority/root-continuity.md).

## Context

The current design says the root is human-held and offline, but it does not
define how the root is versioned, rotated, revoked, frozen, recovered, or handed
over. A single key with no lifecycle is a single point of sovereignty: loss is
unrecoverable, compromise is undetectable, and operator change is ad hoc. The
C0 approval path also binds the result tree, policy, and epoch without a root
manifest that makes those values fresh and authoritative.

TUF provides a proven model: root metadata delegates trust to role keys, carries
version/expiry, is rotated with old and new thresholds, revokes by key removal,
and relies on snapshot/timestamp freshness to detect freeze and rollback.

## Decision

1. **Root is a signed, versioned RootManifest**, not an unversioned key file. It
   carries `version`, `epoch`, `expires`, `previous`, key ids, role thresholds,
   revocations, successor, `activation_epoch`, and `checkpoint_seq`. The
   checkpoint is a separate signed object; the manifest does not embed a digest
   of it.
2. **Thresholded roles with deployment profiles.** Root/policy/spec/gate/
   verifier/merger/ledger are separate roles. Basic may use 1-of-1 root/policy
   with a recorded risk acceptance; Standard uses 2-of-3 root/policy and 2-of-3
   online roles; Regulated uses 3-of-5 root and separated custody. C0-critical
   requires at least Standard and never a singleton. A 1-of-1 root is never a
   public "verified separation" claim.
3. **Two-sided rotation, verified per side.** A new root manifest is signed by a
   threshold of the old root **and** a threshold of the new root; old signatures
   are checked against the old root role, new signatures against the new root
   role. Distinct public keys count once. A threshold/key-set reduction requires
   a C0 out-of-band digest; a rotation that cannot satisfy both sides is a
   recovery/establishment event.
4. **Key ids are content-derived.** `key_id` is the SHA-256 of the RFC 7638 JWK
   thumbprint; keytype/scheme are allowlisted; one public key cannot hold
   multiple ids/roles; revoked material is never re-added.
5. **Epoch-bound authority.** A root/policy/spec/trust-root/gate/verifier/
   merger/ledger/checkpoint key/role change increments the epoch. Permits,
   approvals, grants, and leases carry `root_manifest_digest`, `epoch`,
   `root_checkpoint_seq/digest/state`, `ledger_checkpoint_seq/digest`, and a
   threshold proof; `LEASE_ACQUIRED` checks them atomically; `CONSUMED` follows confirmation. A routine policy content
   edit is a policy-digest change, not an epoch bump.
6. **Revocation, freeze, rollback, and expiry fail closed.** Revoked keys are
   removed and recorded. Freeze/unfreeze is a separate `FreezeRecord` generation
   (`freeze_seq`, state, authority epoch) and does not bump the authority epoch;
   unfreeze requires a root threshold co-sign. A partitioned merger is caught by
   the pinned current freeze record and checkpoint state at `LEASE_ACQUIRED`.
7. **RootCheckpoint freshness is a separate object.** A signed
   RootCheckpoint `(seq, issued_at, expires, state, manifest_digest,
   freeze_seq, freeze_record_digest, ledger_anchor)` is published at a fixed
   cadence and pinned externally
   (release/Git tag, later Rekor). It is distinct from the LedgerCheckpoint and
   has its own sequence space. A missing/expired/frozen/stale checkpoint blocks
   consumption. Basic may use 1-of-1 with a risk acceptance; Standard uses
   2-of-2; Regulated uses 2-of-3.
8. **Rotation has an activation/drain window.** N+1 is pre-published with
   `activation_epoch`; the ledger records `ROOT_ACTIVATED`; open permits/leases
   are drained and re-verified/re-permitted under the new epoch. Permit TTL is
   capped by manifest expiry and checkpoint freshness.
9. **C0 approvals carry a threshold proof.** The approval/permit records the
   manifest digest/epoch and `{role, payload_digest, key_ids, signatures >=
   threshold}`; a singleton root approval for C0 is rejected.
10. **Recovery and succession are explicit.** A recovery manifest has no valid
    old-threshold chain; it is accepted only with the ADR 0033 external record
    and a pinned fingerprint. Successor keys prove possession and accept at
    commitment. The public "constitutional" claim stays gated on these drills.
11. **Distribution is out-of-band.** The root manifest and fingerprint are
    pinned in signed releases/Git tags/offline bundle; clients never fetch a root
    from the change or an untrusted mirror; bootstrap walks a contiguous chain
    from the pinned root.
12. **Scope limit.** Change Harness borrows TUF root/timestamp, not targets/
    delegations or a full snapshot role. Policy/spec/gate consistency is
    protected by the epoch + policy/evidence digests; the residual mix-and-match
    risk is stated, not claimed as TUF-equivalent.
13. **TUF is a model, not a v0.1 dependency.** A TUF-backed root later must pass
    the upstream pin/license/conformance gates.

## Consequences

- The root becomes a maintained artifact with a ceremony and drills, not a
  one-time key.
- Permits/approvals must carry the epoch and root key id; the gate/merger must
  verify them. Existing in-flight work is invalidated by rotation/revocation.
- The ledger and decision/landing receipts must record the root manifest digest,
  epoch, and checkpoint reference.
- The public "constitutional" claim remains gated until the root ceremony,
  #672, a C0 drill, and a rotation/revocation drill exist.
- A deployment that cannot afford an offline root must record a managed/BYOK
  risk acceptance; it cannot silently claim the same assurance.

## Alternatives

- **Keep a single offline key and document procedure only.** Rejected: no
  version/expiry/rotation semantics, no replay/freeze defense.
- **Use a hosted KMS key as root with no offline threshold.** Rejected as the
  default; it is a different trust model and needs explicit risk acceptance.
- **Adopt TUF runtime now.** Rejected for v0.1: package-update machinery is
  heavier than a RootManifest and not needed for the admission model.
- **Rotate with new keys only.** Rejected: breaks continuity and lets a captured
  new key set rewrite trust.

## Review record

This is an accepted design decision, not an implementation claim. It does not
create an active root or enable C0. Implementation requires the root ceremony,
#672, the C0 path, and a rotation/revocation drill. The 2026-12-10 four-role review
(security, distributed systems, standards, product) returned APPROVE WITH
CHANGES; this revision incorporates the profile, key-id, per-side rotation,
checkpoint, activation/drain, threshold-proof, recovery, and scope-limit
changes. The design is accepted; implementation remains none and the reference
repository remains on the ADR 0037 no-root bootstrap until a root is provisioned.
