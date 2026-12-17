# Page audit: docs/operations/root/root-lifecycle-runbook.md

Base: `74b3f6244283726798a613248e4259de9bccce66`
Lifecycle: target (target runbook for P1; the ledger triage says "current", which is wrong)
Audit state: design-judged (current-root checks included)
Doc reader: kilo (coverage-3)
Code verifier: kilo (same pass, read-only repo inspection)

Labeling: the header is explicit: "Status: **target runbook**, 2026-12-10. P0c
is design-only: this page guides the P1 implementation of ADR 0046 ... It does
not create an active root, does not enable C0, and does not change code."
(L3-6). The page is correctly target-labeled. The audit ledger records
`"lifecycle": "current"` for this page; that is a ledger label error, not a page
claim. The runbook depends on ADR 0033/0028 recovery authority and ADR 0046,
which are not accepted as v0.1 authority.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: **target runbook**, 2026-12-10. P0c is design-only: this page guides the P1 implementation of ADR 0046 ... It does not create an active root, does not enable C0, and does not change code." (L3-6) | status | target | Page L3-6; ADR 0046 is Proposed/target/none (`docs/adr/status.json` row 0046); no active root (`root/authority.yaml:19-24`; `root/trustees.yaml:2-3`) | verified | Correct target label; ledger lifecycle is wrong. |
| C2 | Profiles: Basic 1-of-1 offline root/policy + risk acceptance; Standard 2-of-3 offline root, 2-of-3 policy/spec, 2-of-3 gate/verifier, separate merger/ledger; Regulated 3-of-5 root, 2-of-3 policy/spec, 2-of-3 gate/verifier/merger/ledger, separate custody; checkpoint thresholds 1-of-1 / 2-of-2 / 2-of-3 + external anchor (L8-14). | authority/count | target | Page L8-14; design table matches (`docs/design/authority/root-manifest-lifecycle.md:41-47`); D12 records Basic/Standard/Regulated defaults (`design-decision-register.md:28`); current deployment is solo 1-of-1 (`root/trustees.yaml:2-3,20-21`) | not-applicable | Target profiles; no profile selector/consumer in code. |
| C3 | Key ids are RFC 7638 SHA-256 JWK thumbprints; distinct public keys count toward a threshold; revoked material is never re-added; a 1-of-1 root is never described as "constitutional" or "verified separation" (L16-18). | authority/security | target | Page L16-18; design rules match (`root-manifest-lifecycle.md:88-107`); current root key id is `root-2026-01`, not a content-derived JWK thumbprint (`root/trustees.yaml:7`); D5 blocked-on-root (`design-decision-register.md:21`) | not-applicable | Target only. Current root id/custody do not satisfy the rule. |
| C4 | Genesis ceremony: record deployment/profile/operators/custody/external establishment record (ADR 0033); Basic cannot process C0-critical; generate root/policy/spec/gate/verifier/merger/ledger/checkpoint keys offline; build `RootManifest` v1, epoch 1, previous null, future `expires`, roles/thresholds, successor PoP/acceptance, `activation_epoch: 1`, `checkpoint_seq: 0`; sign/publish fingerprint; bootstrap gate with pinned manifest/deployment id/contiguous chain; sign policy/spec/gates/trust-root under epoch 1; write first checkpoint; record transcript (L20-39). | ceremony/schema | target | Page L20-39; no RootManifest type/schema or ceremony transcript in the tree; `root/trustees.yaml` is a solo trustee list, not a manifest; no checkpoint sequence space tied to root | not-found | Target only. The ADR 0033 dependency is deferred, not accepted. |
| C5 | Normal operation: gate/merger read pinned manifest/checkpoint; permit carries `root_manifest_digest`, `epoch`, `checkpoint_seq`, and threshold proof; `CONSUMED` checks them atomically with the landing object; mismatch is `INVALIDATED`; RootCheckpoints on fixed cadence (≤15 min) and external pin; checkpoint older than max staleness or `state != active` blocks new consumption; routine policy content edit is a policy-digest change, not an epoch bump; key/role/threshold/checkpoint change bumps epoch (L41-53). | authority/runtime | target | Page L41-53; current permit has `epoch`/`revocation_digest`/`ledger_seq` but no `root_manifest_digest`/`checkpoint_seq`/threshold proof (`spec/admission/schemas/merge-permit.schema.json:7-30`); ledger events are only CONSUMED/MERGED/FAILED (`ledger-event.schema.json:37-49`); no RootCheckpoint type | not-applicable | Target only. Current objects do not carry the fields. |
| C6 | Rotation: generate new affected-role keys; manifest N+1 with previous digest, epoch+1, activation epoch, future expiry; verify old-root and new-root thresholds separately; threshold/key-set reduction requires a C0 out-of-band digest; publish/activate; ledger `ROOT_ACTIVATED`; drain permits/leases; invalidate old-epoch permits/approvals/grants; cap TTL; re-sign artifacts; revoke removed keys; record ceremony; if both thresholds cannot be met, it is recovery/establishment, not rotation (L55-71). | rotation/authority | target | Page L55-71; no rotation implementation/ledger event; current root is solo 1-of-1; no `ROOT_ACTIVATED` in the ledger enum | not-found | Target only. |
| C7 | Revocation/freeze: remove key from role, append `{key_id, reason, effective_epoch}`, bump epoch; old permits/approvals invalid; freeze emits `ROOT_FROZEN`, stops issuance/consumption, keeps evidence; partition caught by epoch/checkpoint; unfreeze needs review/new checkpoint and does not revive frozen permits; rollback/stale metadata refused; never fall back to cached root (L73-85). | lifecycle/security | target | Page L73-85; `root/revocations.json` is an empty v0.1 document and says an entry does not block anything until the gate checks it (`root/revocations.json:4`); no `ROOT_FROZEN` event; no root checkpoint/freeze consumer | not-applicable | Target only; current revocation is not a live root control. |
| C8 | Recovery/succession: pre-committed successor keys/operators with PoP and signed acceptance; activation needs old threshold + external establishment record digest; threshold loss uses successor or ADR 0033 record; threshold compromise freezes/rotates/incidents/re-verifies; operator change uses signed handoff/rotation/revocation/ceremony (L87-99). | recovery/authority | target | Page L87-99; ADR 0033 and ADR 0028 are both Deferred/Experimental, not accepted v0.1 authority (`docs/adr/0033-...md:3`; `docs/adr/0028-root-recovery.md:3`; `docs/adr/status.json` rows 0028/0033); no recovery code path is accepted | not-applicable | Blocked dependency: the runbook's recovery/succession half relies on deferred ADRs. |
| C9 | Negative tests/drills every P1 PR must include: singleton C0 refused; Basic cannot claim Standard/Regulated; old/new threshold rotation; threshold/key-set reduction refused without C0 digest; revoked key/epoch mismatch; version rollback/broken previous/expired/non-contiguous chain; ROOT_FROZEN stops issuance/consumption; recovery without external record refused; checkpoint truncation/reorder not a pass; Basic 1-of-1 only with explicit acceptance (L101-119). | test/acceptance | target | Page L101-119; no RootManifest/rotation/freeze/recovery test suite exists; the current root has no such lifecycle | not-applicable | Target test plan; not implemented. |
| C10 | Deployment gates: do not call the lifecycle live until #672 is closed and wired; a real root ceremony has a transcript/fingerprint; C0 drill evidence; rotation drill evidence; revocation/freeze drill evidence; checkpoint anchor in release/Git tag; P1 runbook and negative tests reviewed (L121-131). | gate/status | current | Page L121-131; `docs/program-status.md:8-10` says #672 was closed without applying the ruleset verdict/root-approval control; `docs/adr/status.json` row 0022 says #672 closed without the control; no ceremony/drill evidence found; G-02 remains open (`docs/operations/gate/launch-gates.md:28`) | verified | Gates are unmet; the page does not claim they are met. |
| C11 | Non-goals: no TUF runtime/targets/delegations/snapshot role; no FROST/threshold-signature dependency; no Rekor/Trillian; no root code or ceremony delivered by P0c (L133-140). | scope | target | Page L133-140; design/ADR 0046 repeats "TUF is a model, not a v0.1 dependency" (`docs/design/authority/root-manifest-lifecycle.md:20-34`); no TUF/FROST/Rekor dependency in `pyproject.toml` | verified | Correct scope guard. |
| C12 | Evidence to record: manifest versions/epochs/fingerprints/key ids/threshold proofs; rotation/revocation/freeze/recovery transcripts and ledger events; checkpoint files/pinned tag/release digests; negative-test outputs; operator/incident approvals/timestamps (L142-149). | evidence/process | target | Page L142-149; no root lifecycle evidence artifacts exist | not-applicable | Target evidence plan. |
| C13 | References: root-manifest-lifecycle, c0-and-root, root-ceremony, root-handoff, root-adoption, ADR 0046/0033/0040 (L151-158). | path/dependency | current | All named docs exist; ADR 0046 Proposed, ADR 0033 Deferred, ADR 0040 Accepted (`docs/adr/status.json`); `root-manifest-lifecycle.md:3-7,351` links back to this runbook | verified | Links resolve, but the ADR statuses are not all accepted. |
| C14 | "P1 implementation" framing; every P1 PR must exercise the negative tests; the P1 runbook and tests must be reviewed before live (L1-4, L103, L131). | status/plan | target | Page L1-4, L103, L131; no P1 implementation plan/owner acceptance record; ADR 0046 Proposed; no root code delivered by P0c | not-applicable | The plan is not approved/active; "P1" is a proposed phase, not a current implementation. |
| C15 | Current root state: the deployment is solo 1-of-1 offline; no RootManifest/RootCheckpoint; permit/ledger objects lack the target fields/events; revocation list is empty; #672 is not wired (L3-6, L10-18; current-state contrast) | status/current | current | `root/trustees.yaml:2-3,20-21` (solo 1-of-1); `root/authority.yaml:19-24` (R0-only-preview); `merge-permit.schema.json:7-30`; `ledger-event.schema.json:37-49`; `root/revocations.json:4`; `docs/program-status.md:8-10` | verified | Accurate current state; the runbook does not claim it is live. |

## Findings

- The page is correctly labeled target, but the ledger records it as `current`.
  That is a ledger-processing defect. The page itself says P0c is design-only and
  does not create an active root, enable C0, or change code.
- `C8` is the main dependency blocker: the recovery/succession path relies on
  ADR 0033 and ADR 0028, both Deferred/Experimental. The page cites ADR 0033 as
  the external establishment record without noting that it is not accepted v0.1
  authority and conflicts with ADR 0035. `root-manifest-lifecycle` flags the same
  dependency. A P1 implementation cannot claim an accepted recovery path until
  the owner accepts/replaces those ADRs.
- `C10`: the deployment gates are unmet. #672 was closed without applying the
  verdict/root-approval control (`docs/program-status.md:8-10`;
  `docs/adr/status.json` row 0022), there is no root ceremony transcript or
  drill evidence, and G-02 remains open. The runbook does not claim otherwise.
- `C5`/`C6`/`C7`: the current permit, ledger, and revocation objects do not carry
  the fields/events the runbook requires. The permit has no
  `root_manifest_digest`/`checkpoint_seq`/threshold proof; the ledger enum has no
  `ROOT_ACTIVATED`/`ROOT_FROZEN`; `root/revocations.json` is empty and says it
  does not block anything by itself. These are target dependencies, not
  current-state overclaims.
- `C2`/`C3`: the profile table and key-id rules match the root lifecycle design,
  but the current deployment is solo 1-of-1 with a static `root-2026-01` key id,
  not an RFC 7638 thumbprint. The page does not claim the current root satisfies
  the target.
- `C14`: "P1 implementation" is a proposed phase, not an approved plan. ADR
  0046 is Proposed, and no P1 owner acceptance is recorded. The runbook is
  useful as a checklist but must not be treated as an authorized implementation
  order.
- Design/implementation conflict: none in the page's labels; the target is ahead
  of every current object, as stated. The conflicts are dependency/authority
  (deferred ADRs) and the ledger lifecycle label.

## Proposed disposition

- `drift_type`: `valid-unimplemented` (target runbook) + `blocked` on ADR
  0033/0028/0046 acceptance and #672 wiring. The ledger lifecycle `current` is a
  processing error.
- `design_disposition`: keep the runbook as target/P1 planning material, but add
  an explicit dependency note: ADR 0046 is Proposed; ADR 0033 and ADR 0028 are
  Deferred/Experimental; #672 is closed without the live control. Do not
  implement the recovery path as accepted authority until those decisions
  change.
- `repair_target`: doc (dependency note and ledger lifecycle correction) +
  owner/architecture decision. No source change is authorized by this audit.
- `owner_decision`: yes. The owner must accept/replace ADR 0046 and the
  recovery/establishment ADRs, and decide whether P1 is an approved phase.
- Next action: correct the ledger label; add the deferred-ADR caveat; then, only
  after owner acceptance, run a real root ceremony and the C0/rotation/
  revocation drills required by section 8.

## Post-merge revalidation 2026-12-17

Target: `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98`.

### Fixed claims
- ADR 0046 is now Accepted (design, implementation none) (`docs/adr/status.json` row 0046; `docs/adr/0046-root-lifecycle.md:3`), so the report's C1/C13/C14 "ADR 0046 Proposed" evidence is fixed.
- The page now links the canonical loss/re-adoption layer (`docs/operations/root/root-lifecycle-runbook.md:7-8`, added since base `74b3f62`).
- Current root state re-verified: `PYTHONPATH=src python3 tests/contract/authority/root_state_audit.py` still reports `historical-root-no-active-signer`, solo 1-of-1, `R0-only-preview/R0`, `c0.lock: False`, `external-anchor: False`, `signer-available: False`. The page's target label/current contrast holds.

### Remaining contradictions
- No new page-text contradiction found. Ledger lifecycle `current` is still a processing error (page is target; ledger not edited here).
- C8 recovery/succession still depends on ADR 0033/0028, both Deferred/Experimental (`docs/adr/status.json`); D4 keeps them deferred, and the page's section 6 cites ADR 0033 without a deferred caveat.
- C10 gates remain unmet/verified: `docs/program-status.md:13-15` says #672 closed without the control and ruleset requires only `test`/`test-311`/`ledger-integrity` with an `always` bypass; no ceremony/C0/rotation/revocation drill evidence; G-02/G-12 remain open.
- Target lifecycle objects remain absent: no RootManifest/RootCheckpoint implementation, permit lacks `root_manifest_digest`/`checkpoint_seq`/threshold proof, ledger enum lacks `ROOT_ACTIVATED`/`ROOT_FROZEN`, `root/revocations.json` remains empty/non-blocking.

### Eligibility (`blocked-decision` -> `design-judged`)
- Not eligible: P1 phase/implementation owner acceptance and recovery-ADR treatment are still owner decisions (ADR 0046 acceptance is fixed, not P1 authorization); live root ceremony/C0 sign-off remains owner-gated.

### Owner decisions
- ADR 0046 accepted (design); D4 keeps ADR 0028/0034 deferred. Still needed: decide whether P1 is an approved phase and name/authorize the implementation owner and root ceremony/drills; accept or replace deferred recovery/establishment ADRs if that path is desired.

### Evidence
- `docs/adr/status.json` rows 0046/0033/0028; `docs/adr/0046-root-lifecycle.md:3`; `root_state_audit.py`; `docs/program-status.md:13-15`; `docs/operations/r1/current-todo.md:65-72` lists Phase 0/P1 owner inputs still pending.
