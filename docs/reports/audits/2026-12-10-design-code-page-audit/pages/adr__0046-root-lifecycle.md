# Page audit: docs/adr/0046-root-lifecycle.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (Proposed; implementation `none`; enforce-mode only)
Audit state: design-judged
Doc reader: Kilo (batch4-target-4)
Code verifier: Kilo (same pass, read-only inspection at base; no tests executed)

Labeling: **correct**. The page says `Status: Proposed, **Target**` (L3) and
`This is a design decision, not an implementation claim. It does not create an
active root or enable C0` (L105-107). The index records ADR 0046 Proposed /
implementation `none` / scope `target` (`docs/adr/status.json:473-480`;
`docs/adr/README.md:72`). The page is correctly not presented as current.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: Proposed, **Target**, 2026-12-10." / "This is a design decision, not an implementation claim. It does not create an active root or enable C0." (L3, L105-107) | status/authority | target | Page L3, L105-112; `docs/adr/status.json:473-480`; `docs/adr/README.md:72`; no active root signer in CI. | verified | Correct target label. |
| C02 | The current design says the root is human-held/offline but does not define versioning, rotation, revocation, freeze, recovery, or handover; the C0 path binds result tree, policy, and epoch without a root manifest that makes them fresh (L12-17). | problem/gap | current | Page L12-17; current root is solo 1-of-1 (`root/trustees.yaml:2-3,7`); root approval is one signature (`spec/admission/schemas/root-approval.schema.json:7,20-24`); permit has epoch/root key but no manifest (`spec/admission/schemas/merge-permit.schema.json:7`). | verified | Problem is real; the current objects have no manifest freshness. |
| C03 | TUF model: root metadata delegates to role keys, is versioned/expiring/rotated with old and new thresholds, revokes by key removal, and uses snapshot/timestamp freshness to detect freeze/rollback (L19-21). | design model | target | Page L19-21; no TUF runtime/dependency in the tree; `docs/design/authority/root-manifest-lifecycle.md:20-34` repeats the model and scope limit. | verified | TUF is a model, not a dependency (C14). |
| C04 | Root is a signed, versioned `RootManifest` carrying `version`, `epoch`, `expires`, `previous`, key ids, role thresholds, revocations, successor, `activation_epoch`, and `checkpoint_seq`; the checkpoint is a separate signed object and the manifest does not embed its digest (L25-29). | schema | target | Page L25-29; no RootManifest schema/module exists; `src/change_harness/root/` has custody/sign/pin/establishment modules only; no `root-manifest` schema under `spec/admission/schemas/`. | not-found | Target only; correctly not implemented. |
| C05 | Thresholded roles with deployment profiles: Basic may use 1-of-1 root/policy with a recorded risk acceptance; Standard 2-of-3 root/policy and 2-of-3 online roles; Regulated 3-of-5 root and separated custody; a 1-of-1 root is never a public "verified separation" claim (L31-34). | authority/profile | target | Page L31-34; current root is solo 1-of-1, no profile selector or threshold consumer (`root/trustees.yaml:2-3`); `root-manifest-lifecycle.md:41-53` repeats the profiles. | not-applicable | Target only. The current 1-of-1 root is not a profile. |
| C06 | Two-sided rotation: N+1 is signed by a threshold of the old root and a threshold of the new root; old signatures check against the old role, new against the new role; distinct keys count once; threshold/key-set reduction needs a C0 out-of-band digest; an unsatisfied rotation is recovery/establishment (L36-40). | rotation/authority | target | Page L36-40; no RootManifest/rotation code; no `ROOT_ACTIVATED` or rotation event producer. | not-found | Target only. |
| C07 | Key ids are content-derived: SHA-256 of the RFC 7638 JWK thumbprint; keytype/scheme allowlisted; one public key cannot hold multiple ids/roles; revoked material is never re-added (L42-43). | identity/schema | target | Page L42-43; current trustee key id is `root-2026-01` (`root/trustees.yaml:7`), not content-derived. | not-found | Target only; current root identity would need migration. |
| C08 | Epoch-bound authority: a root/policy/spec/trust-root/gate/verifier/merger/ledger/checkpoint key/role change increments the epoch; permits/approvals/grants/leases carry `root_manifest_digest`, `epoch`, `checkpoint_seq`, and a threshold proof; `CONSUMED` checks them atomically; a routine policy edit is a policy-digest change, not an epoch bump (L45-48). | authority/schema | target | Page L45-48; base permit has `nonce`, `epoch`, `root_key_id`, `revocation_digest`, `ledger_seq` but no `root_manifest_digest`/`checkpoint_seq`/`threshold_proof` (`merge-permit.schema.json:7`; `src/change_harness/verification/permit.py:140-173`); base ledger `consume` checks only permit id/expiry/schema/request id (`ledger.py:41-88`). | contradicted | Target contract does not match current objects; every permit/approval/ledger/lease consumer must change. |
| C09 | Revocation, freeze, rollback, and expiry fail closed: revoked keys are removed and recorded; `ROOT_FROZEN` is a ledger/checkpoint event; a partitioned merger is caught by epoch/checkpoint; version/previous/expiry mismatches are refused or INCOMPLETE (L50-52). | lifecycle/security | target | Page L50-52; no `ROOT_FROZEN` producer; base ledger event enum is only CONSUMED/MERGED/FAILED (`spec/admission/schemas/ledger-event.schema.json:37-47`); no manifest/version/previous checks. | not-found | Target only. |
| C10 | Checkpoint freshness is a separate signed object `(seq, issued_at, expires, manifest_digest, ledger_anchor)` published at a fixed cadence and pinned externally (release/Git tag, later Rekor); missing/expired/stale checkpoint blocks consumption; Basic may be 1-of-1 with risk acceptance; Standard/Regulated 2-of-2/2-of-3 (L54-57). | freshness/schema | target | Page L54-57; no root checkpoint object; base `LocalLedger` has consume/lookup only and no checkpoint (`ledger.py:29-158`). A post-base commit adds a ledger checkpoint, but it is not the root checkpoint (see drift hint). | not-found | Target only. Do not conflate a future ledger checkpoint with the root checkpoint. |
| C11 | Rotation has an activation/drain window: N+1 is pre-published with `activation_epoch`; the ledger records `ROOT_ACTIVATED`; open permits/leases are drained and re-verified/re-permitted under the new epoch; permit TTL is capped by manifest expiry and checkpoint freshness (L59-61). | lifecycle | target | Page L59-61; no `ROOT_ACTIVATED` event or activation window code; permit TTL is bounded by `expires_at`, not manifest/checkpoint. | not-found | Target only. |
| C12 | C0 approvals carry a threshold proof `{manifest_digest, epoch, key_ids, signatures >= threshold}`; a singleton root approval for C0 is rejected (L62-64). | authority | target | Page L62-64; current root approval is a single `root_key_id` + one `signature` (`root-approval.schema.json:7,20-24`). | contradicted | The current 1-of-1 model accepts a single signature. The page also says Basic may use 1-of-1 (C05), so "a singleton root approval for C0 is rejected" is internally ambiguous/contradictory: does Basic ever approve C0? |
| C13 | Recovery/succession are explicit: a recovery manifest has no valid old-threshold chain and is accepted only with the ADR 0033 external record and a pinned fingerprint; successor keys prove possession and accept at commitment; the public "constitutional" claim stays gated on the drills (L65-68). | recovery/succession | target | Page L65-68; ADR 0033 is Deferred/shipped and conflicts with ADR 0035 (`docs/adr/status.json:284-296,310-316`); no recovery manifest/successor code. | contradicted | Recovery depends on a Deferred/quarantined authority (ADR 0033). ADR 0042 says 0033/0034 stay deferred for v1; this dependency is unresolved. |
| C14 | Distribution is out-of-band: the root manifest and fingerprint are pinned in signed releases/Git tags/offline bundles; clients never fetch a root from the change or an untrusted mirror; bootstrap walks a contiguous chain from the pinned root. Scope limit: Change Harness borrows TUF root/timestamp, not targets/delegations or a full snapshot role; residual mix-and-match risk is stated. TUF is a model, not a v0.1 dependency (L70-78). | distribution/scope | target | Page L70-78; no root manifest/chain walk; base `root/gates.lock` has conflict markers at lines 35-41 and is not valid YAML; no TUF/Tekton dependency in `pyproject.toml`. | not-found | Target only. The malformed lock is a separate C0 integrity defect and cannot be a trusted chain input. |
| C15 | Consequences and alternatives: root becomes a maintained artifact with ceremony/drills; permits/approvals carry epoch/root key; receipts record manifest digest/epoch/checkpoint; public constitutional claim gated; managed/BYOK needs risk acceptance. Rejected: single key + procedure only, hosted KMS root, TUF runtime now, new-key-only rotation. Review record: four-role review APPROVE WITH CHANGES; remains Proposed (L82-112). | consequence/alternatives/review | target | Page L82-112; current status is no active root, no #672, no ceremony/rotation drill (`docs/program-status.md:7-10`; `root/trustees.yaml:2-3`); no separate review artifact. | verified | Target only; correctly gated. The review record is self-asserted, not independently evidenced. |

## Findings

- The design is advanced and the problem is real: the current root is a solo
  1-of-1 offline key with no RootManifest, no content-derived key id, no
  checkpoint, no rotation/freeze/recovery state, and no threshold proof.
  Target-only claims C04, C06-C11, C14 are correctly not implemented.
- **Internal contradiction (C05/C12).** Basic is allowed a 1-of-1 root/policy
  with risk acceptance, but decision 9 says "a singleton root approval for C0
  is rejected", and the design page says "C0-critical always requires the
  profile's root threshold, never a singleton"
  (`docs/design/authority/root-manifest-lifecycle.md:52`). For Basic the
  profile threshold is 1, so either Basic cannot approve C0 (and must be scoped
  to R0) or the singleton rule needs a profile exception. This must be
  clarified before implementation.
- **Recovery dependency (C13).** The recovery path requires the ADR 0033
  external record, but ADR 0033 is Deferred/shipped, not an accepted v0.1
  authority, and conflicts with ADR 0035. ADR 0042 says 0033/0034 stay
  deferred for v1. The lifecycle's recovery half therefore cannot be claimed
  until that dependency is resolved (reactivate 0033, replace it, or state
  recovery is out of scope).
- **Name collision risk (C10).** A future ledger checkpoint is not the root
  checkpoint. A post-base commit adds a signed local-ledger checkpoint (not in
  the audit base); the page's checkpoint object carries `manifest_digest` and
  `ledger_anchor`, which the ledger checkpoint does not. The docs must keep the
  two names distinct.
- **Current-object mismatch (C08/C12).** Current permits/approvals carry
  `epoch` and `root_key_id` but no manifest digest/checkpoint/threshold proof;
  root approval is one signature. The page labels this as target, but every
  consumer schema must change before the target is usable.
- **C0 integrity defect.** The base `root/gates.lock` contains committed
  conflict markers and is invalid YAML (`git show 2420fd8:root/gates.lock:35-41`).
  Any root manifest/checkpoint chain that pins a lock digest must repair this
  first. The line-based pin checker still passes, which makes the defect easy to
  miss.
- The four-role review record is self-contained and no review artifact was
  found. The ADR remains Proposed; that is the operative status.
- Target claims correctly not implemented: RootManifest, thresholds, rotation,
  revocation/freeze, checkpoint, activation/drain, recovery/succession, and
  distribution. Missing code is not stale documentation.

## Dependencies and blockers

- ADR 0046 acceptance and owner decisions on deployment profiles (Basic vs
  Standard/Regulated), the Basic/C0 singleton rule, checkpoint cadence/external
  anchor, successor activation, and Managed/BYOK assurance.
- A root ceremony and an active root signer; #672's verdict/root-approval check
  is not live (`docs/program-status.md:7-10`;
  `docs/operations/r1/r1-readiness.md:42`).
- Resolution of ADR 0033 (Deferred, conflicts with 0035) before any recovery or
  succession claim; ADR 0042 says 0033/0034 stay deferred for v1.
- RootManifest and checkpoint schemas plus a verifier that walks `previous`,
  enforces version/expiry/epoch, and verifies old/new thresholds.
- Threshold-proof fields in root approval, permit, grant, lease, ledger, and
  DecisionReceipt/ACA; content-derived key ids or a migration path from
  `root-2026-01`.
- A valid `root/gates.lock` and a pinned root fingerprint/release channel.
- C0, rotation/revocation, freeze, and recovery drills; the page says not to
  call it live without them (L108-111).
- An accepted definition of "active root" that distinguishes the offline key
  and signed trust policy from a usable CI/C0 signer.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | A single unversioned offline key is a single point of sovereignty; the lifecycle gap is real and well stated. |
| Authority/security fit | adequate | Thresholds, two-sided rotation, expiry/checkpoint, and fail-closed rules fit the trust model, but the Basic 1-of-1 vs "never singleton for C0" rule is unresolved. |
| Advancedness | strong | RootManifest, separate checkpoint, epoch-bound permits, and contiguous-chain bootstrap are advanced and standards-aligned. |
| Dependency readiness | very weak | ADR 0046 Proposed/none; no active root; #672 not live; ADR 0033/0028 Deferred; no manifest/checkpoint code; malformed lock. |
| Operability | weak | Ceremonies, profile defaults, checkpoint cadence, and rotation/revocation drills are undefined or unexercised. |
| Alternatives | strong | Single-key procedure, hosted KMS root, TUF runtime, and new-key-only rotation are rejected with sound reasons. |
| Cost/benefit | moderate (long-term) | A defensible root lifecycle is high value, but it needs a new schema/verifier, ceremonies, drills, cross-object changes, and an owner decision on Basic/C0. |

## Proposed disposition

- `recommendation`: **defer** (accept the direction in principle, but do not
  implement or cite the RootManifest lifecycle as authority until ADR 0046 is
  accepted and the root/#672/open questions are resolved).
- `drift_type`: `valid-unimplemented` target plus a design contradiction
  (Basic 1-of-1 vs singleton C0 rejection) and a deferred-authority dependency
  (ADR 0033 recovery).
- `repair_target`: design and implementation (schemas, verifier, integration
  fields), plus a C0 repair of `root/gates.lock`.
- `owner_decision`: yes (ADR 0046 acceptance, profiles, Basic/C0 rule,
  checkpoint cadence/anchor, successor activation, recovery authority, and root
  ceremony; #672 is an owner/repository control decision).
- Prerequisites: (a) accept ADR 0046 and resolve the Basic/C0 singleton rule;
  (b) resolve ADR 0033/0028 recovery status; (c) complete the root ceremony,
  #672, and the C0 drill; (d) add RootManifest/checkpoint schemas and verifier;
  (e) add manifest/checkpoint/threshold fields to root approval, permit,
  grant/lease, ledger, and DecisionReceipt/ACA; migrate or define content-derived
  key ids; (f) repair `root/gates.lock`; (g) run rotation/revocation/freeze
  drills.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T4-03.
- **Pages/claims**: `adr/0046` C04-C14; related `design/authority/root-manifest-lifecycle`,
  `adr/0033`, `adr/0028`, `design/admission/landing-authority`,
  `spec/admission/schemas/root-approval.schema.json`,
  `spec/admission/schemas/merge-permit.schema.json`,
  `spec/admission/schemas/ledger-event.schema.json`.
- **Decision requested**: Accept ADR 0046's RootManifest lifecycle and profiles
  (with the Basic/C0 rule clarified), or defer the lifecycle until the root
  ceremony/#672 and the ADR 0033 recovery decision?
- **Options**:
  - A. Defer implementation; keep the design as target, resolve Basic/C0 and
    ADR 0033, complete root/#672, and repair the lock.
  - B. Accept the direction and implement only the schema/verifier groundwork
    (RootManifest, checkpoint, threshold proof) without activating a root.
  - C. Reject the Lite RootManifest and adopt a TUF runtime/targets model
    (rejected by the ADR as heavier than v0.1 needs).
- **Evidence**: Proposed/none; solo 1-of-1 root; no manifest/checkpoint/
  threshold code; single-signature root approval; ADR 0033 Deferred/conflicting;
  #672 not applied; malformed base `gates.lock`.
- **Recommendation (proposed)**: A in v0.1; B is the only allowed engineering
  slice after ADR 0046 acceptance, and only with the Basic/C0 rule resolved.
  No live root claim before the drills.
- **Decision owner**: owner + architecture/security review; owner sign-off for
  profiles, root ceremony, #672, and recovery policy.
