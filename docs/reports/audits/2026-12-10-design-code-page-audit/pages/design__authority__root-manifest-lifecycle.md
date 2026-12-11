# Page audit: docs/design/authority/root-manifest-lifecycle.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (enforce-mode only; ADR 0046 is Proposed and the page says it is not a current implementation claim)
Audit state: design-judged
Doc reader: Kilo (batch4-target-3)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: explicit and correct. The header says "Status: **target design**,
2026-12-10", "**enforce-mode only**", and "not a current implementation claim:
the reference repository has no active root, and #672's verdict/root-approval
control is not live" (L3-7). The current/target boundary is repeated at L260-267.
The page does not present the RootManifest or any lifecycle object as current.
Observe mode is explicitly excluded (L6-7), consistent with ADR 0045.

Code evidence is read at base `2420fd8`; the working tree is `c632d80`.
Post-base changes are noted only where they move a dependency.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **target design**, 2026-12-10. ... It is **enforce-mode only** and not a current implementation claim: the reference repository has no active root, and #672's verdict/root-approval control is not live." (L3-7) | status/authority | target | Same page L3-7, L260-267; `docs/adr/status.json` 0046 (Proposed, implementation `none`, scope `target`); `docs/adr/0046-root-lifecycle.md:3`; `docs/program-status.md:8-10`; `root/authority.yaml:20-24`. | verified | Correct target label. |
| C02 | "TUF's core insight applies directly: the root is metadata that delegates trust to role keys; the root itself is versioned, thresholded, and expiring; a rotation is signed by a threshold of the old root and a threshold of the new root; ... Change Harness borrows the root/timestamp model, not TUF's targets/delegation machinery." (L20-34) | design/model | target | Page L20-34; `docs/adr/0046-root-lifecycle.md:19-25`; `docs/adr/0046-root-lifecycle.md:77` ("TUF is a model, not a v0.1 dependency"); no TUF runtime or targets/delegation implementation in `src/`/`spec/`. | verified | The scope limit is explicit; no TUF dependency is claimed. |
| C03 | Deployment profiles: Basic 1-of-1 offline root with annual rotation and risk acceptance; Standard 2-of-3 offline root/policy and 2-of-3 gate/verifier; Regulated 3-of-5 root and separated custody; Basic cannot claim "verified separation" or "constitutional" authority (L41-56). | authority/count | target | Page L41-56. Current data is solo 1-of-1 (`root/trustees.yaml:2-3`), no profile selector, no threshold consumer in `src/`/`spec/`; `root/trustees.yaml:20-21` says "Solo 1-of-1 root". | not-applicable | Target only. The current root is a single offline key, not a profile. |
| C04 | RootManifest shape: `schema`, deployment, profile, version, epoch, expires, previous, keys, role thresholds for root/policy/spec/gate/verifier/merger/ledger/checkpoint, revocations, successor, `checkpoint_seq`, `activation_epoch`; `key_id` is the SHA-256 of the RFC 7638 JWK thumbprint (L58-109). | schema/fields | target | Page L58-109. No `root-manifest` schema under `spec/admission/schemas/`, no RootManifest type/module under `src/change_harness/root/`; the current root approval uses a free-form `root_key_id` and a single signature (`spec/admission/schemas/root-approval.schema.json:7,20-29`); `root/trustees.yaml:7` uses `root-2026-01`, not a content-derived JWK thumbprint. | not-found | Target only. No manifest, no content-derived key id, no role thresholds. |
| C05 | Checkpoints are a separate signed object with `seq`, `issued_at`, `expires`, `manifest_digest`, `manifest_version`, `epoch`, `ledger_anchor`, signer key ids, and a detached signature; the manifest references only `checkpoint_seq`, avoiding a circular digest (L111-137). | schema/authority | target | Page L111-137. A ledger checkpoint exists (`src/change_harness/verification/ledger.py:26,324-395`), but its schema is `change-harness/ledger-checkpoint/v0.1` with `records_digest`, not a root-manifest digest/ledger anchor, and it is not tied to a RootManifest. | not-found | Target only. The existing ledger checkpoint is a different object; it cannot be cited as the root checkpoint. |
| C06 | "Root/policy/spec keys are offline; gate/verifier/merger/ledger keys are protected online/HSM/workload identity; checkpoint is online and short-lived. ... Signing algorithms are allowlisted (Ed25519, ECDSA P-256/P-384; RSA only with a documented exception). ... Private keys never enter the repository, control plane, agent context, logs, or CI cache." (L139-149) | custody/security | target | Page L139-149. Current root is an offline encrypted file (`root/trustees.yaml:10-11`); root signing code is Ed25519 (`src/change_harness/root/root_custody.py:88-110`); no HSM/workload identity path or algorithm registry was found. | not-applicable | Target-only custody rules. The current root custody is a single offline file, not a role-threshold set. |
| C07 | Lifecycle `GENESIS -> ACTIVE -> ROTATING -> ACTIVE`, plus `FROZEN`, `RECOVERING`, and `SUPERSEDED`; `ROOT_ACTIVATED`/`ROOT_FROZEN` ledger events; a rotation drains open permits/leases (L151-173, L187-192). | lifecycle/events | target | Page L151-173. No lifecycle state machine or `ROOT_ACTIVATED`/`ROOT_FROZEN` producer was found; the ledger event enum is only `CONSUMED`, `MERGED`, `FAILED` (`spec/admission/schemas/ledger-event.schema.json:36-49`). | not-found | Target only. No root lifecycle events exist. |
| C08 | Rotation: manifest N+1 with `previous = digest(N)`, `epoch + 1`, `activation_epoch > current`; signatures from the old root threshold and the new root threshold are verified separately; threshold/key-set reductions require a C0 out-of-band digest; at activation old permits/approvals/leases are invalid and re-permitted (L175-194). | rotation/authority | target | Page L175-194. No RootManifest or two-sided rotation implementation; the existing `TrustPolicyRotation` is a publisher trust-policy rotation, not root rotation (`src/change_harness/verification/trust_policy.py:94,1146-1182`). | not-found | Target only. The current "rotation" is a different artifact. |
| C09 | Revocation removes the key and bumps the epoch; freeze emits `ROOT_FROZEN` and stops issuance/consumption; rollback/freeze detection compares version/epoch/previous/expires/checkpoint; recovery uses the ADR 0033 external record; succession requires proof-of-possession and acceptance (L196-211). | lifecycle/security | target | Page L196-211. `root/revocations.json` has `epoch: 1` and `revoked: []`; no freeze/checkpoint state; ADR 0033 is Deferred/experimental (`docs/adr/0033...:3`; `docs/adr/status.json` 0033), and ADR 0028 is Deferred. | not-applicable | Target only. The ADR 0033 recovery dependency is not an accepted v0.1 authority, so the recovery half is blocked independently of the manifest code. |
| C10 | Root manifest/fingerprint are pinned in signed releases/Git tags/offline bundle; bootstrap requires operator fingerprint confirmation, deployment-id pinning, and a contiguous chain walk; archived manifests are retained (L213-226). | distribution/process | target | Page L213-226. No root manifest or chain walk exists; `root/gates.lock` contains a root fingerprint, but the base file is not valid YAML because of committed conflict markers at lines 35-41 (`git show 2420fd8:root/gates.lock`), so it cannot be a trusted manifest chain input. | not-found | Target only. The existing lock carries one fingerprint, not a contiguous manifest chain; the malformed lock is a separate C0 integrity defect. |
| C11 | Integration: C0 approval carries a threshold proof `{manifest_digest, epoch, key_ids, signatures >= threshold}`; standing grants carry epoch/scope; permits carry `root_manifest_digest`, `epoch`, `checkpoint_seq`, `threshold_proof`, `verifier_provenance_digest`, `evidence_collection_digest`; ledger events carry manifest digest/version/epoch/checkpoint seq and threshold proof; DecisionReceipt/ACA record coverage (L228-242). | schema/integration | target | Page L228-242. `root-approval.schema.json:7,20-29` is a single `root_key_id` plus one signature; `merge-permit.schema.json:7,24-30` has `root_key_id`, `epoch`, `revocation_digest`, and `ledger_seq` but no root manifest/checkpoint/threshold/provenance/collection fields; `ledger-event.schema.json:8-42` has no root manifest/checkpoint fields; no `DecisionReceipt`/ACA type was found in `src/` or `spec/` (repository search returns no implementation). | not-applicable | Target-only integration contract; the current objects lack every named field. This is a schema-change dependency, not a current-state overclaim. |
| C12 | Failure modes: missing/expired manifest => INCOMPLETE/no permit; lower version or non-contiguous chain => rollback/refused; previous mismatch => incident; old/new threshold not met or duplicate key => refused; revoked key => refused; singleton root approval for C0 => refused; epoch mismatch => re-verify; checkpoint missed => stop consumption (L244-258). | failure/authority | target | Page L244-258. No manifest/checkpoint/threshold verifier exists; current root approval verification is a single-key signature with epoch/revocation checks (`src/change_harness/verification/root_approval.py:455-539`). | not-applicable | Target only. The singleton-refusal rule is not active because the current root is 1-of-1 and accepts one signature. |
| C13 | "Current: no active root; C0 approval exists as a design/runbook but #672 is closed without the live ruleset control." / "Target: RootManifest profiles, thresholds, two-sided rotation, revocation/freeze/checkpoint, successor/recovery, epoch-bound permits." / "Do not call this live until the root ceremony, #672, a C0 drill, and a rotation/revocation drill have evidence." (L260-267) | status | current/target | Same page L260-267; `docs/program-status.md:8-10`; `root/authority.yaml:20-24`; `root/trustees.yaml:2-3`; no live root key tracked. | verified | Correctly not live. |
| C14 | Open questions: Basic/Standard/Regulated thresholds and custody defaults; whether a TUF-backed root is worth it; checkpoint cadence/max-staleness/external anchor; successor activation; Managed/BYOK assurance; artifact snapshot analogue for policy/spec/gate consistency (L269-278). | open design questions | target | Page L269-278; ADR 0046 remains Proposed (`docs/adr/status.json` 0046). No owner decision record resolves them. | not-applicable | These are unresolved design inputs, not current behavior. They are a deferral reason. |

## Findings

- The page is correctly labeled target/enforce-only. No RootManifest, checkpoint,
  threshold proof, or lifecycle state machine exists at base, and the page does
  not claim otherwise.
- C04/C05/C11: the current objects are materially different. Root approval is a
  single-key, single-signature object (`root-approval.schema.json:7,20-29`);
  the permit has `root_key_id`/`epoch`/`revocation_digest`/`ledger_seq` but no
  `root_manifest_digest`/`checkpoint_seq`/`threshold_proof`/provenance/collection
  fields (`merge-permit.schema.json:7,24-30`); the ledger event enum is only
  CONSUMED/MERGED/FAILED (`ledger-event.schema.json:36-49`). The page's
  integration section is a target contract, not a description of current code.
- C05: a ledger checkpoint already exists, but it is not the page's checkpoint.
  `src/change_harness/verification/ledger.py:26,324-395` signs
  `{seq, records_digest, issued_at, expires_at}` over ledger records. It has no
  `manifest_digest`, `ledger_anchor`, or root/epoch binding. Reusing its name
  without distinguishing the objects will confuse readers and implementers.
- C06/C09: the current root is solo 1-of-1 with an offline encrypted file
  (`root/trustees.yaml:2-3,10-11`). There is no HSM/workload identity, no role
  threshold, no freeze, and no accepted recovery path. ADR 0033 (external
  establishment record) is Deferred/experimental and conflicts with ADR 0035;
  ADR 0028 (root recovery) is also Deferred. The page's recovery/succession
  rules depend on an authority that is not accepted for v0.1.
- C10: the base `root/gates.lock` is invalid YAML because of committed
  conflict markers at lines 35-41 (`git show 2420fd8:root/gates.lock`). Any
  RootManifest/checkpoint chain that needs a trusted lock input must first
  repair this C0 artifact. This is a repository-integrity defect, not a
  lifecycle design flaw.
- C11: grant epoch binding is missing in the grant schema
  (`standing-grant.schema.json:9-44` has no epoch), so the page's
  "Standing grants ... invalid after rotation" rule has no carrier. This is a
  cross-page integration gap with `design/admission/c0-standing-grants.md`.
- C03/C14: threshold profiles and the six open questions (checkpoint cadence,
  successor activation, TUF-backed root, BYOK, artifact snapshot) are unresolved.
  ADR 0046 is Proposed. Implementing a RootManifest now would freeze decisions
  the owner has not made.
- Target claims correctly not implemented (not stale): C03-C12. C11 is a
  target-vs-current schema mismatch, but the page labels the target; it is not a
  current-state overclaim.

## Dependencies and blockers

- ADR 0046 acceptance and owner decisions on the deployment profiles, checkpoint
  cadence, external anchor, successor activation, and Managed/BYOK assurance.
- A root ceremony and an active root; #672's verdict/root-approval control is
  not live (`docs/program-status.md:8-10`; `root/authority.yaml:20-24`).
- ADR 0033/0028 are Deferred; the recovery/succession path needs an accepted
  external-establishment authority, not only code.
- RootManifest and checkpoint schemas plus a verifier that can walk
  `previous`, enforce version/expiry/epoch, and verify old/new thresholds.
- Permit/ledger/receipt/ACA schema changes for manifest, epoch, checkpoint, and
  threshold proof; grant `epoch`/revocation binding.
- A valid `root/gates.lock` (the base file has conflict markers) and a pinned
  root fingerprint/release channel.
- C0, rotation/revocation, freeze, and recovery drills. The page explicitly
  says not to call it live without them (L266-267).

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | A single unversioned offline key really is a single point of sovereignty; the lifecycle problem is real and well stated. |
| Authority/security fit | strong | Offline root, thresholded roles, two-sided rotation, expiry/checkpoint, and fail-closed rules fit the trust model. Basic 1-of-1 is properly bounded by risk acceptance and no "verified separation" claim. |
| Advancedness | strong | RootManifest, separate checkpoint, epoch-bound permits, and contiguous-chain bootstrap are advanced and standards-aligned. |
| Dependency readiness | very weak | ADR 0046 is Proposed, there is no active root, #672 is not live, ADR 0033/0028 are Deferred, and no manifest/checkpoint code exists. |
| Operability | weak | Ceremonies, checkpoint cadence, rotation/revocation drills, and successor activation are undefined or unexercised. |
| Alternatives | strong | Single-key procedure, hosted KMS root, TUF runtime, and new-key-only rotation are rejected with sound reasons. |
| Cost/benefit | high but long-term | The benefit is a defensible root lifecycle; the cost is a new schema/verifier, ceremonies, drills, and cross-object changes. |

## Proposed disposition

- `recommendation`: **defer** (accept the direction in principle, but do not
  implement or cite the RootManifest lifecycle as authority until ADR 0046 is
  accepted and the root ceremony/#672/open questions are resolved).
- `drift_type`: `valid-unimplemented` target; no current/target contradiction on
  the page. C11 is a target-vs-current schema mismatch, correctly labeled.
- `repair_target`: design and implementation (schemas, verifier, integration
  fields), plus a C0 repair of `root/gates.lock`.
- `owner_decision`: yes for ADR 0046 acceptance, deployment profiles, checkpoint
  cadence/anchor, successor activation, recovery authority, and the root
  ceremony. #672 is an owner/repository-control decision.
- Prerequisites: (a) accept ADR 0046 and resolve the six open questions; (b)
  complete the root ceremony, #672, and the C0 drill; (c) add RootManifest and
  checkpoint schemas/verifier; (d) add manifest/checkpoint/threshold fields to
  root approval, permit, ledger, DecisionReceipt/ACA, and an epoch field to
  grants; (e) resolve ADR 0033/0028's Deferred status before claiming recovery;
  (f) repair `root/gates.lock`; (g) run rotation/revocation/freeze drills.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-05.
- **Pages/claims**: `design/authority/root-manifest-lifecycle` C03-C12; related
  `adr/0046`, `adr/0033`, `adr/0028`, `design/admission/c0-standing-grants`,
  `spec/admission/schemas/root-approval.schema.json`,
  `spec/admission/schemas/merge-permit.schema.json`,
  `spec/admission/schemas/ledger-event.schema.json`,
  `src/change_harness/verification/ledger.py`.
- **Decision requested**: Accept ADR 0046 and the RootManifest lifecycle target,
  or defer the whole lifecycle until the root ceremony/#672/open questions are
  resolved?
- **Options**:
  - A. Defer implementation; use the time to accept ADR 0046, decide profiles
    and checkpoint cadence, complete the root ceremony/#672, and repair the lock.
  - B. Accept ADR 0046 but implement only the schema/verifier groundwork
    (RootManifest, checkpoint, threshold proof) without activating a root.
  - C. Adopt a TUF runtime/targets model instead of the lite RootManifest
    (rejected by ADR 0046 as heavier than v0.1 needs).
- **Evidence**: C04/C05 no manifest/checkpoint; C11 single-signature root
  approval and permit/ledger field gaps; C09 ADR 0033 Deferred; C10 malformed
  base gates.lock; R0-only authority and #672 not live.
- **Recommendation (proposed)**: A, with B as the only allowed engineering
  slice after ADR 0046 acceptance; no live root claim before the drills.
- **Decision owner**: owner + architecture/security review; owner sign-off for
  the root ceremony, profile thresholds, and #672.
