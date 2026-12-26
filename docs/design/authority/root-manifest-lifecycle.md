# Root lifecycle

Status: **target design**, 2026-12-10. This page incorporates the TUF teardown
and ADR 0046. It is **enforce-mode only** and not a current implementation claim:
the reference repository has no active root, and #672's verdict/root-approval
control is not live. Observe mode does not use a RootManifest or any object on
this page.

Related: [C0 and root](../authority/c0-and-root.md),
[ADR 0002](../../adr/0002-agent-native-authority.md),
[ADR 0007](../../adr/0007-root-is-per-deployment.md),
[ADR 0013](../../adr/0013-c0-change-approval-path.md),
[ADR 0033](../../adr/0033-establishment-only-from-an-external-establishment-record.md),
[ADR 0040](../../adr/0040-v0-1-authority-decisions.md),
[ADR 0045](../../adr/0045-local-first-evidence-observation.md),
[ADR 0046](../../adr/0046-root-lifecycle.md).

## 1. The problem

"Human-held root" is not a key; it is a lifecycle. Without a lifecycle,
rotation, revocation, freeze, loss, compromise, and operator succession become
ad-hoc ceremonies or silent bypasses. TUF's core insight applies directly:

- the root is metadata that delegates trust to role keys;
- the root itself is versioned, thresholded, and expiring;
- a rotation is signed by a threshold of the **old** root and a threshold of the
  **new** root;
- revocation is removing a key from a role, not asking holders to forget it;
- freshness (timestamp/expiry) is what makes freeze and rollback detectable.

Change Harness borrows the root/timestamp model, not TUF's targets/delegation
machinery. Cross-artifact mix-and-match is handled by the epoch plus policy/
evidence digests, not by a full TUF snapshot/targets role in v0.1. That limit is
stated in §9.

## 2. Deployment profiles

A single 2-of-3 matrix for every role is a regulated profile, not a default. The
supported profiles are:

| Profile | Root/policy/spec | Gate/verifier/merger/ledger | RootCheckpoint | Intended use |
|---|---|---|---|---|
| **Basic** | 1-of-1 offline key, annual rotation, documented risk acceptance | 1-of-1 protected key or workload identity | 1-of-1 online, Git-tag anchor | Small team, local/self-hosted pilot; no strong separation claim |
| **Standard** | 2-of-3 offline root, 2-of-3 policy/spec | 2-of-3 gate/verifier; merger/ledger separate | 2-of-2 online, release/Git-tag anchor | Production team; default for enforce |
| **Regulated** | 3-of-5 offline root; 2-of-3 policy/spec | 2-of-3 gate/verifier/merger/ledger, separate custody | 2-of-3 online + external anchor | C0/high-assurance deployments |

Rules:

- Basic must record a risk acceptance; it must not claim "verified separation"
  or "constitutional" authority.
- Root/policy/spec thresholds cannot be lowered from Standard/Regulated without
  a C0 out-of-band change.
- Thresholds may vary by risk class: R0 can use a single gate key under Basic;
  C0 (C0-C or C0-S) requires **at least Standard profile** and the profile's root
  threshold, never a singleton. Basic may not process any C0; it must upgrade
  or defer.
- A 1-of-1 offline root is a single point of sovereignty. It is allowed only as
  Basic, with a successor/recovery plan; it cannot be represented as Standard or
  Regulated.

## 3. RootManifest

The root of trust is a signed, versioned manifest:

```
schema: change-harness/root-manifest/v1
deployment: <opaque deployment id>
profile: basic | standard | regulated
version: <monotonic integer>
epoch: <monotonic authority epoch>
expires: <ISO-8601>
previous: <digest of previous manifest, or null at genesis>
keys: { <key_id>: <JWK + keytype/scheme> }
roles:
  root:       { keyids: [...], threshold: N }
  policy:     { keyids: [...], threshold: N }
  spec:       { keyids: [...], threshold: N }
  gate:       { keyids: [...], threshold: N }
  verifier:   { keyids: [...], threshold: N }
  merger:     { keyids: [...], threshold: N }
  ledger:     { keyids: [...], threshold: N }
  checkpoint: { keyids: [...], threshold: N }
revocations: [ { key_id, reason, effective_epoch } ]
successor: { keyids: [...], threshold: N, proof_of_possession, acceptance }
checkpoint_seq: <last checkpoint sequence this manifest is bound to>
activation_epoch: <epoch at which this manifest becomes authoritative>
```

Rules:

- `key_id` is the SHA-256 of the RFC 7638 JWK thumbprint. The key object states
  `keytype`/`scheme`; the verifier recomputes the id and rejects a mismatch.
- One public key cannot appear under multiple key ids or roles, except an
  explicitly declared shared role approved by C0. Distinct **public keys** count
  toward a threshold, not distinct key-id strings.
- A revoked key id/key material is never re-added under the same id. Revocation
  is permanent for the deployment.
- `version` is strictly increasing; a lower version is a rollback and is refused.
- `expires` bounds freeze attacks; an expired manifest is not trusted.
- `previous` chains rotations; a missing/invalid previous digest fails closed
  **except** an explicit recovery/establishment manifest (§8), which is accepted
  only with the ADR 0033 external record and a pinned fingerprint.
- `epoch` increments on every root/policy/spec/trust-root/gate/verifier/merger/
  ledger/checkpoint authority change. Freeze/unfreeze is a separate
  `FreezeRecord` generation and does not bump the authority epoch. A routine
  policy content edit that does not change keys/roles/thresholds is a
  policy-digest change, not an epoch bump.
- `activation_epoch` pre-publishes the next manifest; it is not active before
  that epoch, and the ledger records the activation.
- `checkpoint_seq` is the last checkpoint sequence this manifest is bound to. It
  is **not** a checkpoint digest; the checkpoint is a separate signed object
  (§4), avoiding a circular digest.
- `successor` includes proof-of-possession and a signed acceptance at
  commitment; an unproven successor is not a recovery path.

## 4. RootCheckpoint object

The **RootCheckpoint** is a separate signed object, not embedded in the manifest.
It must not be confused with the **LedgerCheckpoint** defined by the landing
authority; they are different signed objects with different sequence spaces.

```
schema: change-harness/root-checkpoint/v1
seq: <monotonic root-checkpoint sequence>
issued_at: <ISO-8601>
expires: <ISO-8601>
state: active | frozen | recovering
manifest_digest: <digest of the current RootManifest payload>
manifest_version: <integer>
epoch: <integer>
ledger_anchor: {seq, digest}
freeze_seq: <integer>
freeze_record_digest: <digest or null>
signer_key_ids: [...]
signature_bundle_digest: <detached DSSE bundle digest>
```

Rules:

- The checkpoint signs the manifest payload digest; the manifest references only
  `checkpoint_seq`, so there is no circular digest.
- `state` is mandatory. The **authority epoch is root-signed and changes only
  by root rotation/policy**, not by an emergency freeze. Freeze/unfreeze
  advances `freeze_seq` and changes `FreezeRecord.state`; the RootCheckpoint
  binds `freeze_record_digest`/`freeze_seq`, and a fresh `state=frozen` blocks
  new permits and consumption.
- Root checkpoint `expires`/`max_age` is the freshness bound. A missing,
  expired, non-monotonic, or frozen checkpoint is INCOMPLETE/FROZEN, never a
  pass.
- Basic may use a 1-of-1 online checkpoint with a recorded risk acceptance;
  Standard uses 2-of-2; Regulated uses 2-of-3 plus an external anchor.
- The merger must not consume a permit after the checkpoint freshness bound or
  when `state != active`; it checks the bound checkpoint digest/state at
  `LEASE_ACQUIRED`, not only at issuance.
- The permit/DecisionReceipt carry both `root_checkpoint_seq`/`digest`/`state`
  and `ledger_checkpoint_seq`/`digest`; the two sequence spaces are not compared
  directly, but the root checkpoint’s `ledger_anchor` must be at or before the
  presented ledger checkpoint; equal seq implies equal digest, and a later
  checkpoint needs a checkpoint-chain/inclusion proof from the anchor.

## 5. Roles and key handling

- Root/policy/spec keys are offline; gate/verifier/merger/ledger keys are
  protected online/HSM/workload identity; checkpoint is online and short-lived.
- The same key cannot hold root and gate/merger/verifier/ledger roles in
  Standard/Regulated. Basic must still keep root offline and separate from the
  merger.
- Signing algorithms are allowlisted (Ed25519, ECDSA P-256/P-384; RSA only with a
  documented exception). Unknown algorithms are refused.
- Private keys never enter the repository, control plane, agent context, logs,
  or CI cache. The root ceremony uses offline media and a recorded transcript.

### Signed-object envelopes and domain separation

Every signed object is a DSSE envelope with a unique `payloadType`; signatures
are over the PAE and the `signatures` field is excluded from the signed payload.
This prevents cross-object/cross-role signature replay.

| Object | `payloadType` | Signer role |
|---|---|---|
| RootManifest | `application/vnd.change-harness.root-manifest.v1+json` | root threshold |
| RootCheckpoint | `application/vnd.change-harness.root-checkpoint.v1+json` | checkpoint threshold |
| C0 approval | `application/vnd.change-harness.c0-approval.v1+json` | root threshold + C0 seat threshold |
| FreezeRecord | `application/vnd.change-harness.freeze-record.v1+json` | checkpoint/emergency role; unfreeze root threshold |
| Merge permit | `application/vnd.change-harness.merge-permit.v2+json` | gate threshold |
| EvidenceCollection | `application/vnd.change-harness.evidence-collection.v1+json` | observer/verifier per policy |
| DecisionReceipt | `application/vnd.change-harness.decision-receipt.v1+json` | gate threshold |
| Ledger event | `application/vnd.change-harness.ledger-event.v1+json` | ledger threshold |
| LandingReceipt | `application/vnd.change-harness.landing-receipt.v1+json` | merger identity |

A threshold proof is `{role, payload_digest, key_ids, signatures}`; the role and
signed payload are mandatory. Ledger events use the ledger role threshold;
a single ledger signature is allowed only under Basic and is recorded as that
profile's coverage, not as a Standard/Regulated claim.

The DSSE `dsseEnvelope` is the v1 interoperability format. A detached
`messageSignature` over PAE is a compatibility profile only; it must be labeled
non-interoperable and must not be described as standard Sigstore/DSSE
interoperability.

## 6. Lifecycle

```
GENESIS -> ACTIVE -> ROTATING -> ACTIVE
                    \-> FROZEN -> ACTIVE (after review)
                    \-> RECOVERING -> ACTIVE (new root)
                    \-> SUPERSEDED
```

- **GENESIS**: root manifest + keys created offline; public manifest/fingerprint
  published; no permits exist.
- **ACTIVE**: normal operation; checkpoint signs freshness; root signs policy/
  spec/authority changes.
- **ROTATING**: manifest N+1 is pre-published with `activation_epoch`; old and
  new thresholds sign; the ledger records `ROOT_ACTIVATED`; open permits/leases
  are drained and re-verified/re-permitted under the new epoch.
- **FROZEN**: `ROOT_FROZEN` ledger/checkpoint event; no new permits; existing
  leases are not acquired; the merger stops.
- **RECOVERING**: threshold loss/compromise or operator change; a recovery
  manifest is established via the ADR 0033 external record and pinned
  fingerprint; old approvals are invalid.
- **SUPERSEDED**: a new deployment root/authority model replaces this root; old
  manifests are archived and never accepted.

## 7. Rotation

1. Generate new keys for affected roles in approved custody.
2. Create manifest N+1: `previous = digest(N)`, `epoch + 1`,
   `activation_epoch > current`, `expires` in the future; add new keys, update
   roles.
3. Verify **two sides separately**:
   - signatures from the old manifest's `root` role meet its threshold;
   - signatures from the new manifest's `root` role meet its threshold;
   - keys outside each side do not count; count unique public keys.
   A reduction of threshold/key set requires a C0 out-of-band digest and is not
   a normal rotation.
4. Publish N+1 and the checkpoint/activation event to the pinned channel.
5. At `activation_epoch`: ledger `ROOT_ACTIVATED`; old permits/approvals/leases
   are invalid; drain open leases; permits TTL is capped by manifest expiry and
   checkpoint freshness.
6. Re-sign policy/spec/gates/trust-root artifacts under the new epoch.
7. Revoke removed keys with an effective epoch; record the ceremony.

If both thresholds cannot be met, this is recovery/establishment, not rotation.

## 8. Revocation, freeze, recovery, succession

- **Revocation**: remove the key from the role, append revocation, bump the
  epoch. Permits/approvals signed under the old epoch are invalid.
- **Freeze**: an emergency/checkpoint role writes a signed `FreezeRecord`
  (monotonic `freeze_seq`, state, authority epoch, expiry) so a 03:00 freeze does
  not require the offline root; emit `ROOT_FROZEN` and stop issuance/consumption.
  Unfreeze is a new `FreezeRecord` with a root threshold co-sign; it does not
  change the authority epoch, but permits bound to an older `freeze_seq` remain
  `INVALIDATED` and must be reissued. A partitioned consumer must read the
  pinned current freeze record at `LEASE_ACQUIRED`, not only the state embedded in
  the permit; the root checkpoint binds the freeze record digest/seq. If the
  current freeze record cannot be fetched or is older than the bound seq, the
  result is FROZEN/INCOMPLETE, never PASS.
- **Rollback/freeze detection**: compare version/epoch/previous/expires and the
  checkpoint seq with the last trusted values; older/expired is refused.
- **Recovery**: a recovery manifest has no valid old-threshold chain; it is
  accepted only with the ADR 0033 external record, a pinned fingerprint, and the
  C0 path. It bumps the epoch and invalidates all old approvals.
- **Succession**: successor keys prove possession and accept at commitment;
  activation requires the old threshold plus the external record digest.
- **Operator change**: signed handoff with old and new operators; rotate keys;
  revoke old keys; record the ceremony.

## 9. Bootstrap, distribution, and scope limits

- The root manifest and fingerprint are pinned in signed releases/Git tags and
  the offline bundle; clients never fetch a root from the change or an
  untrusted mirror.
- Bootstrap requires explicit operator fingerprint confirmation, deployment-id
  pinning, and a **contiguous chain walk** from the pinned root; a version gap is
  refused (except the documented recovery path).
- Archived manifests are retained for audit; only the current manifest is
  accepted for new permits.
- **Scope limit:** Change Harness does not implement TUF targets/delegations or
  a full snapshot role. Policy/spec/gate artifact consistency is protected by
  the epoch, policy digest, and evidence collection; the residual mix-and-match
  risk is stated, not claimed as TUF-equivalent.

## 10. Integration

- **C0 approval**: profile-selected (ADR 0053). Under `multi-custodian`, it
  carries a root threshold proof and a two-seat C0-scoped threshold proof, C0
  paths digest, policy digest, candidate/result tree, evidence
  collection/summary/provenance digests, TTL, nonce; a singleton/root-only
  approval is rejected and C0 requires at least Standard. Under `single-owner`,
  the per-change owner-signed root approval binds the same subject, TTL, nonce,
  policy/C0 paths and candidate tree; it claims no independent separation.
- **Standing grants**: root-signed, carry epoch/scope; R3 only; never C0;
  invalid after rotation.
- **Permit**: carries `root_manifest_digest`, `epoch`, `root_checkpoint_seq`,
  `root_checkpoint_digest`, `root_checkpoint_state`, `ledger_checkpoint_seq`, `ledger_checkpoint_digest`,
  `threshold_proof`, `evidence_collection_digest`,
  `verifier_provenance_digest`, `evidence_expires_at`,
  `provenance_expires_at`; TTL is the minimum of policy/manifest/root
  checkpoint/ledger checkpoint/evidence/provenance/seat-registry/C0-approval
  expiry.
- **Ledger**: events carry root manifest digest/version/epoch, root checkpoint
  seq/digest/state, ledger checkpoint seq/digest, and threshold proof;
  `LEASE_ACQUIRED` checks them atomically; `CONSUMED` records the confirmed landing.
- **DecisionReceipt/LandingReceipt**: coverage states whether root/epoch/
  checkpoint were verified; `verified` is not claimed for an expired/unknown
  root. ACA is an observation predicate, not a receipt or root proof.
- **Verifier provenance**: builder identity and root/policy digests are inputs;
  a missing root/epoch binding is INCOMPLETE.

## 11. Failure modes

| Condition | Result |
|---|---|
| Root manifest missing/expired/unknown schema | INCOMPLETE; no permit |
| Version lower than last seen / non-contiguous chain | Rollback; refused |
| `previous` mismatch | Refused; incident (except recovery path) |
| Old/new threshold not met / duplicate public key | Refused |
| Revoked key signs | Refused; incident |
| Singleton root approval for C0 | Refused |
| Epoch mismatch on approval/permit | Refused; re-verify/re-permit |
| `activation_epoch` not reached | N+1 not active |
| `checkpoint.state != active` | FROZEN; no permit/consumption |
| Frozen gate / missed freeze | FreezeRecord + freeze_seq; checkpoint state binds it |
| Checkpoint missing/expired/stale | INCOMPLETE; no pass |
| Evidence/provenance expiry before consumption | INCOMPLETE; re-collect/re-verify |
| Basic profile attempts C0 | Refused; upgrade/defer |
| Successor not proven/accepted | Refused; recovery required |

## 12. Current / target boundary

- **Current**: no active root; C0 approval exists as a design/runbook but #672 is
  closed without the live ruleset control.
- **Target**: RootManifest profiles, thresholds, two-sided rotation,
  revocation/freeze/checkpoint, successor/recovery, epoch-bound permits.
- Do not call this live until the root ceremony, #672, a C0 drill, and a
  rotation/revocation drill have evidence.

## 13. Open questions

Canonical status, owner, dependency, and next action are tracked in the
[design decision register](../research/design-decision-register.md). This page records context only; it does not
duplicate the open-decision list.

## 14. References

- [TUF teardown](../../reports/audits/2026-12-10-tuf-tekton-witness-teardown.md)
- [ADR 0046](../../adr/0046-root-lifecycle.md)
- TUF specification v1.0.37: roles, root/snapshot/timestamp, key management,
  client update workflow.
- python-tuf v7.0.1 `manual_repo/basic_repo.py` (threshold/rotation example).

- [Root lifecycle runbook](../../operations/root/root-lifecycle-runbook.md) — P1 implementation checklist and drills.
