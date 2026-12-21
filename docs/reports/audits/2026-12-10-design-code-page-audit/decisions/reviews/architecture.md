# Architecture review — owner decision groups D1-D8

Status: **independent architecture opinion**, not an owner decision and not an
approval. The Architecture Review Group records quorum and disposition; owner
sign-off remains required for every C0, root, ruleset, ADR-status, custody, or
live-authority change named below.

Reviewer role: design validity, advancedness, dependency readiness,
alternatives, and whether a proposed target is worth its permanent surface area.

Basis:

- `decisions/decision-brief.md`, `decisions/owner-queue.md`, and the page
  reports under `pages/`.
- Audit baseline `dd7ea5e3d7a1f0a8fa4ae17d8db1d29ce3d45c14`. The working tree
  is `64a182f4` (one commit after the audit baseline: a container-smoke workflow
  addition and a `root/gates.lock` workflow-digest refresh; no source or design
  change material to D1-D8).
- Read-only live controls queried 2026-12-11: main ruleset `27826412`, ledger
  ruleset `27869340`, issue #672, and the current workflow/permit/ledger code.

Status vocabulary used in the page-impact lists:

- `review-recommended` — this review's recommendation is recorded; the page can
  carry that recommendation while the group completes quorum.
- `closed` — the audit page can be closed with the stated disposition; no
  owner-only decision is needed for that page (doc-only or already decided).
- `blocked-decision` — the page remains blocked until the named owner sign-off
  is recorded.

## Summary

| Group | Recommendation | Owner sign-off | Page pattern | Core reason |
|---|---|---|---|---|
| D1 | **adopt**, staged | required — ruleset/C0/live authority | blocked-decision | Apply the verdict check first, root-approval when a root exists, remove the `always` bypass last with a tested break-glass path. |
| D2 | **adopt**, staged | required — ADR 0009/root-C0/live admission | blocked-decision | Bind tree/policy now; evidence/grant when their producers exist; make the author overlay an explicit deployment opt-in with a compensating control. |
| D3 | **adopt** v0.1 semantics | required — permit/ledger/C0/live gate | blocked-decision | Restore `check_run_id`; keep head-tree semantics until v0.2 is wired end-to-end; label unsigned events as a real gap. |
| D4 | **defer** | required — C0/root/ADR status/custody | blocked-decision | Keep C0 per-change root-only; the grant engine is not safe to wire and the root lifecycle is unready. |
| D5 | **defer** promotion; adopt quarantine | required — custody/ADR status/live authority | blocked-decision | Quarantine the experimental service; no production publisher/merger, custody, tenancy, or HA claim. |
| D6 | **defer** portfolio | required only for ADR status/C0/root/custody/live authority | review-recommended / blocked-decision | Defer the 29 targets; allow only named-owner first slices. The target set would freeze schemas before the core authority objects settle. |
| D7 | **adopt** status truth | required — default-seat/live-adoption policy; ADR 0007 amendment if any | blocked-decision | LegacyPilot/doc-harness are active in different classes; WorkBuddy is community-only, not a default seat; status pages must be dated snapshots. |
| D8 | **adopt** fail-closed guard; **redesign** `--force` preservation | required — C0 policy paths and `--force`/`--out` semantics | blocked-decision | Guard `--out`; refuse unexpressible fields rather than silently preserving an old file as a hidden second input. |

---

## D1. Live authority and ruleset control

### Recommendation

Recommendation value: **adopt**. **Adopt** the intended control, staged. Treat
the current state as preview-only until the owner applies it. Do not approve the
live change from this review.

### Conditions and prerequisites

1. Add `change-harness/verdict` as a required status check bound to the
   adjudicator App (`integration_id`), after a fresh ruleset export and
   `tools/required_check_audit.py` / `tools/ruleset_diff.py` pass.
2. Add the root-approval required check only when the deployment can actually
   emit a root approval. The reference repository currently has no active root;
   a required check with no producer would block every C0 change.
3. Keep the standing `User` `always` bypass until an owner break-glass path is
   documented and tested (reason, expiry, PR, approver, ledger record). Remove
   the bypass in a **separate** reviewed change with a recorded rollback; do not
   combine check addition and bypass removal.
4. Apply real rules to the `ledger` ruleset in a separate C0 change. Live
   `27869340` still has `rules: []` and two `always` bypass actors.
5. Fix `ruleset_apply.py --check` condition preservation before treating its
   result as evidence; it currently can drop protected branches/excludes
   (`pages/operations__gate__required-check-audit.md` C51).
6. Re-export the ruleset, run the audit and diff tools, record the review
   package, and only then claim gate readiness.

### Owner sign-off

**Required — C0/ruleset/live authority.** The ruleset change, bypass removal,
and ledger protection are owner actions. This review recommends; it does not
approve them.

### Affected pages / status

| Page | Status | Disposition |
|---|---|---|
| `docs/design/authority/c0-and-root.md` | blocked-decision | Restore the "target rulesets (not live)" label; C62-C66 remain target and C68 records the live gap until the owner applies controls. |
| `docs/design/verification/trusted-verifier.md` | blocked-decision | Keep the live-gap statement; no gate-readiness claim. |
| `docs/design/permits/ledger.md` | blocked-decision | Live ledger ruleset is empty; labels must say so. |
| `docs/operations/gate/permit-and-ledger.md` | blocked-decision | Live check-run/ledger guarantees remain open; see D3. |
| `docs/operations/gate/required-check-audit.md` | review-recommended | Doc fixes and the C51 condition-preservation decision. |
| `docs/design/architecture/repository-layout.md` | review-recommended | The P0 lock markers are repaired at `dd7ea5e`; the strict-lock parser gap remains. |
| `docs/adr/0022-do-not-gate-the-ruler.md` | blocked-decision | Record the `always` bypass as an owner break-glass exception or a gap; do not claim a red check is an unconditional stop. |
| `docs/operations/gate/promotion-checklist.md` | blocked-decision | Owner decision on whether gate-critical reviews are required. |
| `docs/operations/final-e2e.md` | review-recommended | The ruleset weakening check is vacuous while `current` is copied from `desired`; fix or remove the guarantee. |

### Strongest reason against adoption

A required verdict check whose producer is a workflow-held App key, with no
tested behavior for a missing/stale/fork/negative-result check, can make `main`
unmergeable or create a false gate. Removing the only `always` bypass in the same
change removes the owner's tested recovery path. The safer sequence is
check-first, root-approval-second, bypass-removal-last.

### Architecture assessment

- Design validity: **strong.** The verdict/root-approval required checks are the
  correct live enforcement surface and already have gate-side implementations.
- Advancedness: **high.** App-owned verdict publishing, exact-tree evidence, and
  root approval are well beyond a simple CI gate.
- Dependency readiness: **low.** #672 is closed without the control, the App key
  is held by the workflow, no active root exists, the ledger ruleset is empty,
  and the merge-group check is not required.
- Alternatives: keeping the preview-only posture and not claiming gate readiness
  is valid but leaves the current gates unenforced. Applying only the verdict
  check is the smallest safe first step. The recommended staged path is
  preferred over a single-change switch.
- Permanent surface: no new design surface; this is existing gate/App code.
  The cost is operational, not schema.

---

## D2. Admission binding and author overlay

### Recommendation

Recommendation value: **adopt**. **Adopt** exact binding as the target, staged by
what the live path can actually supply. Make the author overlay an explicit
deployment opt-in, not a base-contract default, and do not remove the only
self-review exclusion without a compensating control.

### Conditions and prerequisites

1. Pass `--tree` and `--policy-digest` to the live
   `scripts/check_admission_inputs.py` call now. The attestation schema already
   carries both; the base-tree policy and head tree are available in the
   workflow. Add negative tests that reject arbitrary values.
2. Do **not** require `--evidence-digest` or `--grant-id` for R1 until the
   canonical evidence object and R3 grant supply exist. For R3/C0, require them
   when the deployment supplies them and fail closed when absent; do not accept
   placeholders.
3. Change the live workflow so `--author` is passed only when the consumer config
   enables the overlay. Keep the base admission contract author-agnostic. If the
   overlay is disabled, record that self-review exclusion is not enforced and
   require a compensating control or an explicit risk acceptance.
4. Repair ADR 0009's self-contradiction: L7-8 says the admission path no longer
   accepts author/fixer inputs, while C25/C26 still describe the old design.
   Remove or qualify "distinct trust domains" in C23; the attestation schema has
   no such fields.
5. Repair the stale `root/authority.yaml` comments and the
   `docs/operations/README.md` repo-scoped-secret wording.
6. Add tests for overlay on/off, wrong tree, wrong policy, wrong evidence, and
   wrong grant.

### Owner sign-off

**Required — ADR 0009 status/root-C0 acceptance, live admission authority, and
the overlay default.** The binding flags change live workflow behavior; the
overlay default changes deployment policy. Both are owner/security decisions.

### Affected pages / status

| Page | Status | Disposition |
|---|---|---|
| `docs/design/admission/role-contract.md` | blocked-decision | Live binding and overlay default must be decided; keep base-contract wording separate from deployment behavior. |
| `docs/design/admission/reviewer-onboarding.md` | blocked-decision | Tree binding, fixture independence/secret scan, REV codes, candidate digest, and revocation remain open. |
| `docs/adr/0009-author-agnostic-admission.md` | blocked-decision | ADR repair plus root/C0 acceptance. |
| `docs/design/admission/author-principal-mapping.md` | closed | Doc-only C15/variable-path and numbering repairs; no owner decision. |
| `docs/design/admission/r1-live-admission.md` | blocked-decision | R1 remains blocked by registry/admission variables and signer supply. |
| `docs/design/admission/c0-standing-grants.md` | blocked-decision | Overlaps D4; grant path is not live. |

### Strongest reason against adoption

Requiring evidence/grant binding before the evidence object and grant supply
exist forces either a fail-closed dead end or placeholder values that look like
binding but prove nothing. Separately, making the author overlay opt-in removes
the only live self-review exclusion; without a compensating control or recorded
risk acceptance, this trades one weak control for none. Stage the binding and
pair the overlay change with an explicit replacement control.

### Architecture assessment

- Design validity: **strong** for exact-tree/policy binding; **adequate** for the
  overlay, which is policy, not identity evidence.
- Advancedness: **high.** Reviewer attestations, registry binding, quorum, and
  evidence binding are advanced, but the live path does not exercise them.
- Dependency readiness: **mixed.** Tree/policy are available; evidence/grant
  binding and reviewer revocation are not.
- Alternatives: keep the weaker live binding and narrow the docs (valid but
  weaker); require all four flags now (rejected: unsupported); stage
  tree/policy first (recommended). Keep the overlay on for R0 if the owner does
  not want a replacement control.
- Permanent surface: small — the attestation schema already carries the fields.
  This is wiring and tests, not a new authority object.

---

## D3. Permit, ledger, and merger semantics

### Recommendation

Recommendation value: **adopt**. **Adopt** the v0.1 semantics: restore
`check_run_id` matching and recording, keep `result_tree_sha` as the PR head
tree, add `merge_style`, and label unsigned shared-ledger events as a real gap.
Do not mix head-tree and candidate-tree semantics across permit, ledger, and
merge.

### Conditions and prerequisites

1. Restore `permit.check_run_id` equality in `gate/github/merge_pr.mjs` and write
   `check_run_id` on `CONSUMED` and `MERGED`; add a regression test with a
   mismatched check id. If the owner instead retires the guarantee, remove the
   "must match at merge" claim and mark the field reserved.
2. Keep v0.1 `result_tree_sha = PR head tree` until the v0.2 candidate-tree path
   is wired end-to-end. If v0.2 is chosen, pass `--candidate-tree-sha` /
   `--require-candidate-tree` in the live permit call and update permit, ledger,
   merger, and tests together. No partial adoption.
3. Add `merge_style` to the gate `MERGED` event or align `check_ledger.py`;
   test both merge and squash paths.
4. Keep shared `merge_pr.mjs` events unsigned and state that plainly; do not
   claim ledger signature verification until a root-pinned ledger key and
   verification path exist. `LocalLedger` signing is not the shared gate ledger.
5. Decide whether `ch why` gets a ledger view; if not, remove the claim rather
   than leave a nonexistent display contract.

### Owner sign-off

**Required — permit/ledger schema and live gate/C0.** Restoring `check_run_id`
is a gate behavior change; result-tree semantics, `merge_style`, and ledger
signing are authority/schema decisions. Mark them owner-signoff-required rather
than treating this review as approval.

### Affected pages / status

| Page | Status | Disposition |
|---|---|---|
| `docs/operations/gate/permit-and-ledger.md` | blocked-decision | Restore or retire `check_run_id`; keep the v0.1 head-tree statement; label unsigned events. |
| `docs/design/permits/ledger.md` | blocked-decision | Current result tree is the PR head; target candidate tree is not live. |
| `docs/design/permits/permit-signing.md` | blocked-decision | Revocation/digest wording and the unsigned-event gap. |
| `docs/design/permits/merger-identity.md` | blocked-decision | Align the landing tuple; report-signature verification is workflow-only today. |
| `docs/design/verification/trusted-verifier.md` | blocked-decision | No live receipt producer; merge-group re-gating is target. |
| `docs/design/admission/landing-authority.md` | blocked-decision | Target landing object remains unready; see D6. |

### Strongest reason against adoption

`check_run_id` binds a permit to a check run produced by the same workflow/App
that issues the permit; it is not an independent authority anchor. If the check
can be re-run, spoofed, or raced, restoring the field gives false assurance
rather than security. The larger risk is semantic: mixing head-tree v0.1 with
candidate-tree v0.2 across permit, ledger, and merger is worse than choosing
either one consistently.

### Architecture assessment

- Design validity: **strong** for one authoritative result-tree meaning and for
  the check-run regression, but the field is only as good as the check run it
  names.
- Advancedness: **high.** The v0.2 candidate-tree work is advanced but opt-in
  and not live; it should not be advertised as v0.1 behavior.
- Dependency readiness: **mixed.** The v0.1 head-tree path is implemented and
  tested; the candidate-tree path is code-only; signed shared-ledger events need
  a root-pinned key.
- Alternatives: retire `check_run_id` and remove the claim (valid but loses a
  regression fix); restore matching (recommended); move fully to candidate trees
  (premature until the workflow is wired).
- Permanent surface: `check_run_id` is already in the schema; restoring the
  consumer adds no new surface. A v0.2 candidate-tree field is a real permanent
  schema change and should wait for the end-to-end decision.

---

## D4. C0 grants and root lifecycle

### Recommendation

Recommendation value: **defer**. **Defer.** Keep C0 per-change root-only for
v0.1; keep ADR 0028/0034 Deferred and do not present recovery, establishment, or
standing grants as live authority. Retain the target pages, but do not wire the
grant path.

### Conditions and prerequisites

1. Do not add a live `c0_delegation` policy key, `root/standing-grants.json`, or
   grant verifier to `trusted_evidence.py` until the grant contract is repaired.
2. Repair the grant contract before any revival: reject `C0-critical` scopes in
   the admission path, add `tests/` and `.kilo/agent/**` to the hard barriers,
   add `revocation_epoch`/policy/evidence bindings, verify attestation
   signatures, and recompute quorum from verified attestations instead of
   trusting policy-supplied `quorum_ok`/`seats`.
3. Complete the root ceremony, #672, ADR 0046, and a rotation/revocation drill
   before a live grant can exist. No root means no signed grant can be issued
   in the reference deployment.
4. Keep ADR 0028/0034 Deferred. The owner decides quarantine or deletion of the
   shipped recovery/establishment code; do not activate it as v0.1 authority.
5. Repair the page/schema defects: the `require_distinct_vendor` example is not
   schema-valid; the grant schema lacks the epoch/policy/evidence fields the
   design claims; the protected-path table is incomplete.
6. Doc-only corrections to the C0 runbook and grant page may proceed.

### Owner sign-off

**Required — C0/root, ADR status, and custody.** Delegating C0-scoped authority,
changing the grant contract, keeping or reviving ADR 0028/0034, and the root
ceremony are owner decisions. This review does not approve any delegation.

### Affected pages / status

| Page | Status | Disposition |
|---|---|---|
| `docs/design/admission/c0-standing-grants.md` | blocked-decision | Keep target; implementation deferred until the contract repairs and root/#672 exist. |
| `docs/operations/root/c0-approval-runbook.md` | review-recommended | Doc corrections (epochs, sidecar names, PR binding, owner wording); no authority change. |
| `docs/adr/0028-root-recovery.md` | blocked-decision | Keep Deferred; owner decides quarantine/delete. Do not treat shipped code as v0.1 authority. |
| `docs/adr/0034-the-pin-that-reaches-the-establishment-path.md` | blocked-decision | Keep Deferred; reconcile schema/actor/ancestry gaps only if reactivated. |
| `docs/design/authority/root-manifest-lifecycle.md` | blocked-decision | Defer; ADR 0046 is Proposed and the root lifecycle is not implemented. |
| `docs/design/authority/c0-and-root.md` | blocked-decision | Overlaps D1; live ruleset and ledger protections remain gaps. |

### Strongest reason against adoption

A standing grant would delegate C0 with weaker checks than the per-change root
approval it replaces: the live path does not reject a `C0-critical` scope, the
quorum is policy-supplied rather than recomputed from verified attestations, and
`tests/` is not in the hard-protected barrier. Wiring grants now would lower C0
assurance while presenting a more automated path.

### Architecture assessment

- Design validity: **adequate.** Scoped grants, expiry, and distinct-seat quorum
  are the right shape, but the current schema and verifier do not carry the
  claimed authority.
- Advancedness: **high.** Delegated C0 is a sophisticated mechanism; that is
  exactly why it needs the missing barriers and epoch binding before use.
- Dependency readiness: **very weak.** No live loader, no `c0_delegation`, no
  active root, no ADR 0046, and ADR 0028/0034 are Deferred.
- Alternatives: per-change root-only (recommended for v0.1); repair then
  implement grants (later); archive the grant engine and target if the owner
  does not want delegated C0. The root-only fallback is simpler and currently
  stronger.
- Permanent surface: grant schema, loader, quorum recomputation, root-manifest
  and checkpoint fields are a large permanent authority surface. Deferring
  avoids freezing unresolved fields.

---

## D5. Control plane, Remote UI, and custody

### Recommendation

Recommendation value: **defer** (promotion). **Defer** promotion and adopt the
quarantine boundary. The experimental single-tenant service may remain a preview,
but it is not the production verdict authority, publisher, merger, or custody
boundary.

### Conditions and prerequisites

1. Keep the service non-production: no production credentials, consumer traffic,
   Remote UI traffic, or PPTForge R3 merge may depend on it until the G1-G11
   gates pass.
2. Fail closed when the UI is enabled without a store, or explicitly narrow the
   runbook and label the in-memory fallback. `ch server --check` must validate
   OAuth/tenant/store, or the page must stop claiming it does.
3. Retire the control plane's direct publish/injected `Decision` path or wire it
   to `services/publisher`; do not leave a second publication authority beside
   the gate.
4. HSM/KMS custody, tenant isolation/audit/retention, HA/SLO, the service
   security review, and live publisher/merger qualification are prerequisites
   to any promotion. Local file-mounted PEM custody is not a production
   boundary.
5. Keep the target ADRs and correction blocks; remove the duplicated correction
   and stale service README claims. G12 must keep both the real R3 change and the
   Phase B canary/rollback conditions.

### Owner sign-off

**Required — custody, ADR status, and live authority.** HSM/KMS, Managed App
trust, host promotion, and the production publication path are owner/security
decisions. This review recommends quarantine; it does not approve the service.

### Affected pages / status

| Page | Status | Disposition |
|---|---|---|
| `docs/design/control-plane/final-control-plane-service.md` | blocked-decision | Keep target; experimental preview only; remove duplicate corrections and stale README claims. |
| `docs/operations/control-plane-remote-ui.md` | blocked-decision | Owner decision on mandatory store; doc fixes for env table, disabled routes, and troubleshooting. |
| `docs/operations/control-plane-upgrade.md` | review-recommended | Align the runbook after the store decision. |
| `docs/security/README.md` | blocked-decision | HSM/KMS custody remains target; current local custody is not production. |
| `docs/adr/0041-final-state-managed-control-plane.md` | blocked-decision | Staged target; no production claim until #672, HSM/KMS, publisher/merger, and security review. |
| `docs/adr/0043-hosted-service-contract-and-security.md` | blocked-decision | Keep target; replace the dead #672 gate and commission the security review. |
| `docs/adr/0044-managed-app-key-custody-and-merge-authority.md` | blocked-decision | HSM/KMS, rotation/revocation/break-glass, vendor trust, and #672 are prerequisites. |
| `docs/service/README.md` | review-recommended | Defer to the ADR 0041/0043 target; do not duplicate the production contract. |
| `docs/operations/release-channels.md` | review-recommended | Keep the experimental/quarantine labels and release freeze. |

### Strongest reason against adoption (promotion)

Promotion would make a single-tenant SQLite service with local PEM custody, no
HA, an optional store that does not fail closed, and no live publisher/merger the
production verdict authority. That is a second authority and publication path,
not an implementation detail, and its permanent surface (tenancy, HSM/KMS, HA,
OAuth, UI, APIs) is larger than the gate it would surround.

### Architecture assessment

- Design validity: **strong target contract** (gate-only decisions, publisher
  verifies, merger verifies, keys out of the service), but the experimental
  implementation contradicts the fail-closed durability claim.
- Advancedness: **high target**, but mostly unbuilt; the existing slice is a
  useful preview, not a production service.
- Dependency readiness: **very weak.** Only the experimental single-tenant slice
  exists; tenancy/HA/HSM/GitLab/security review are absent; #672 is closed
  without the control.
- Alternatives: quarantine (recommended); promote only after the full gate set
  (valid but not ready); delete the service and dependent templates (owner
  choice in ADR 0040); keep the service as a read-only non-authoritative console
  and retire its publish path (a narrower option worth considering).
- Permanent surface: very large. Do not add production APIs/tenancy until the
  owner commits to the product and custody model.

---

## D6. Valid-unimplemented design roadmap

### Recommendation

Recommendation value: **defer**. **Defer** the portfolio. Accept target labeling
where the page is honest, but do not authorize implementation of the 29 targets
as a block. Allow only two named-owner first slices: (a) the landing-object
permit plus reconciliation with the existing `MergeQueuePort`; (b) the R1 supply
ports/spec, with the live R1 canary still deferred. Redesign the four conflicted
pages; do not archive valid targets merely because code is absent.

### Conditions and prerequisites

1. Every packet needs a named owner, dependency, test, and rollback before it
   moves from `implement-later` to implementation. "Implement-later" without an
   owner is a wish, not a plan.
2. Dependency order: repair the lock/root path and #672 first; then the
   authoritative ledger and landing object; then evidence collection, verifier
   provenance, and the root manifest; then grants, onboarding, and provider
   expansion. Do not invert this order.
3. Landing authority: reconcile the proposed `LandingPort` with the existing
   `MergeQueuePort`/`SerialMergeQueue` before adding a second queue abstraction.
   Defer batch/revert/landing-observed until a provider needs them.
4. Evidence collection, verifier provenance, and root-manifest lifecycle remain
   Proposed/Deferred. Do not add their schemas to permit/ledger/receipts before
   ADR 0045/0046/0047/0048 are accepted; each changes every authority object.
5. Keep the research pages as research: rewrite `competitor-design-adoption` and
   `upstream-adoption` into a current snapshot plus a target, and do not treat
   prior art as an implementation mandate.
6. `gh-aw`, GitLab, and the PPTForge pilot are adoption surfaces, not core
   authority. Defer until a pin/acceptance/security review or a named consumer
   exists.

### Owner sign-off

**Required for any ADR status change, C0/root change, landing authority,
custody, or live authority.** Not required for target-label/deferral doc work.
The owner must ratify which target ADRs are accepted and which remain Proposed.

### Affected pages / status

All 29 target pages in `plans/valid-unimplemented-roadmap.md`. Table note:
the second column records the audit's proposed route; this review's disposition
is **defer** for every row until the named-owner/dependency/test/rollback
condition in D6 is met. The two allowed first slices are marked below and remain
design/implementation slices, not live authority.

| Page | Recommendation | Status |
|---|---|---|
| `docs/adr/0001-layout.md` | implement-later, narrow Phase 1 only; defer moves | review-recommended |
| `docs/adr/0002-agent-native-authority.md` | implement-later only after root/#672/quorum; otherwise defer | review-recommended |
| `docs/adr/0005-human-minimal-operating-policy.md` | redesign: reconcile the R1-first body with ADR 0042's rollout | blocked-decision |
| `docs/adr/0008-gh-aw-agent-execution-adoption.md` | defer; advisory Phase 0 only, no quorum/permit/merge authority | review-recommended |
| `docs/adr/0014-consumer-risk-policy-ownership.md` | implement-later, narrow to the overlay path | review-recommended |
| `docs/adr/0033-establishment-only-from-an-external-establishment-record.md` | defer | review-recommended |
| `docs/adr/0041-final-state-managed-control-plane.md` | implement-later, staged behind quarantine | blocked-decision |
| `docs/adr/0042-final-state-authority-and-rollout.md` | implement-later, staged; keep current blockers | blocked-decision |
| `docs/adr/0043-hosted-service-contract-and-security.md` | implement-later, staged behind security review/HSM | blocked-decision |
| `docs/adr/0044-managed-app-key-custody-and-merge-authority.md` | implement-later, staged behind HSM/KMS | blocked-decision |
| `docs/adr/0045-local-first-evidence-observation.md` | observe-first; defer enforce/ACA | blocked-decision |
| `docs/adr/0046-root-lifecycle.md` | defer | blocked-decision |
| `docs/adr/0047-verifier-provenance.md` | defer, not implement-later; depends on 0045/0046/0048 | blocked-decision |
| `docs/adr/0048-evidence-collection.md` | defer | blocked-decision |
| `docs/design/admission/c0-standing-grants.md` | defer; see D4 | blocked-decision |
| `docs/design/admission/landing-authority.md` | implement-later, first slice only | blocked-decision |
| `docs/design/admission/r1-live-admission.md` | implement-later ports/spec; live canary deferred | blocked-decision |
| `docs/design/adoption/provisioning-and-onboarding.md` | implement-later Tier 2/3 R0 slice only | blocked-decision |
| `docs/design/authority/root-manifest-lifecycle.md` | defer | blocked-decision |
| `docs/design/verification/evidence-collection.md` | defer | blocked-decision |
| `docs/design/verification/verifier-provenance.md` | defer | blocked-decision |
| `docs/design/hosts/gh-aw-integration.md` | defer; advisory only | review-recommended |
| `docs/design/research/competitor-design-adoption.md` | redesign | review-recommended |
| `docs/design/research/upstream-adoption.md` | redesign | review-recommended |
| `docs/operations/pilots/pptforge-pilot.md` | implement-later activation only after D1/D8 and the pilot gates | review-recommended |
| `docs/operations/providers/gitlab-self-hosted.md` | defer until a named consumer/live validation | review-recommended |
| `docs/product/README.md` | defer | review-recommended |
| `docs/service/README.md` | defer; covered by ADR 0041/0043 | review-recommended |
| `docs/roadmap.md` | redesign; see D7 | blocked-decision |

### Strongest reason against adoption

The target set would freeze permanent schemas and authority objects before the
core ones settle: landing authority changes permit/ledger/receipt/root/grant;
evidence collection expands the policy schema and makes OPA an authority;
verifier provenance and root lifecycle change every consumer object. With no
named owner and no dependency-ordered tests, "implement-later" would produce
cross-object churn and permanent surface area that the project cannot retire.

### Architecture assessment

- Design validity: **strong individually**, but the cluster is over-specified
  relative to the current trust base.
- Advancedness: **very high.** These are sophisticated designs; the risk is
  over-engineering v0.1, not lack of ideas.
- Dependency readiness: **very weak.** Four related ADRs are Proposed/none, the
  root is inactive, the ledger is not authoritative, and no landing/provenance/
  collection object exists.
- Alternatives: defer the portfolio (recommended); staged first slices with
  named owners (allowed only for landing/R1); archive research that is not a
  target (not chosen; these pages have reference value).
- Permanent surface: the largest in this review. Each object needs a schema,
  consumer, tests, and migration; none should land without a named owner.

---

## D7. Adoption and status truth

### Recommendation

Recommendation value: **adopt**. **Adopt** the status-truth correction: LegacyPilot
and doc-harness are active adopters in different classes, not historical
references; WorkBuddy is a community example, not a default review seat; status
pages must be dated snapshots that cite live rulesets. Owner sign-off is
required for the adoption classification and default-seat policy.

### Conditions and prerequisites

1. Define "active adopter" precisely: a live ruleset requires
   `change-harness/verdict`, a successful post-update merge exists, and the
   deployment has an owner-supported configuration. Distinguish enforce from
   shadow: LegacyPilot is active enforce/R0; doc-harness is active shadow/R1, not an
   enforce cutover.
2. Remove WorkBuddy as a default seat from `root/authority.yaml` and the
   roadmap/status text; fix the `check_trust_policy.py` pin comment and links.
   Keep it in `examples/community/` as an unsupported example. If removal breaks
   fixtures, update the fixtures rather than restoring a default seat the trust
   policy cannot support.
3. Refresh `program-status`, `roadmap`, and `status` with a reproducible method
   and a snapshot date; remove the 58%/92% metrics if no method exists. Cite the
   live reference ruleset and the consumer rulesets separately.
4. Freeze `status.md` as H1 history: remove "How to update", date the body, and
   redirect current guidance to `program-status.md`/`roadmap.md`.
5. Refresh ADR 0007's Context (App installations, seat names, marker behavior)
   and decide whether `doctor` rejects a self-hosted marker in a consumer tree or
   delegates that check to the scaffolder/preflight.

### Owner sign-off

**Required — default-seat policy and live adoption claims.** The adoption
classification, WorkBuddy seat removal, and any ADR 0007 amendment are owner
decisions. Doc-only freshness/date fixes may proceed without owner sign-off.

### Affected pages / status

| Page | Status | Disposition |
|---|---|---|
| `docs/program-status.md` | blocked-decision | Adoption classification and refreshed metrics; cite live rulesets. |
| `docs/roadmap.md` | blocked-decision | Redesign around the current v0.1 and final-state tracks; remove the stale LegacyPilot/doc-harness cutover. |
| `docs/status.md` | review-recommended | Keep historical; freeze/date and remove update instructions. |
| `docs/adr/0007-root-is-per-deployment.md` | blocked-decision | Refresh context/seat names; owner decides marker/doctor behavior. |
| `docs/design/hosts/host-adapters.md` | review-recommended | Correct current/target labels; no new authority claim. |
| `examples/community/workbuddy/README.md` | review-recommended | Keep the community/unsupported label; no default-seat claim. |

### Strongest reason against adoption

"Adoption" is live external state with no stable definition. LegacyPilot's ruleset
changed during the audit and no post-update merge was observed; declaring an
active adopter without a strict criterion and dated evidence overclaims. Status
pages that are hand-maintained will go stale immediately. The fix is a
definition plus generated/snapshot evidence, not a stronger adjective.

### Architecture assessment

- Design validity: **adequate** as status truth; the underlying claim is
  external and time-sensitive.
- Advancedness: not applicable; this is governance/status, not a new design.
- Dependency readiness: **mixed.** Live consumer state exists, but the
  definition and reproducible metrics do not.
- Alternatives: keep both repos as historical references (contradicted by live
  enforce/shadow state); call them active adopters with no class distinction
  (overbroad); active-in-classes (recommended); WorkBuddy default seat vs
  community-only (community-only recommended).
- Permanent surface: none; the risk is credibility and stale claims, not schema.

---

## D8. Policy calibration safety

### Recommendation

Recommendation value: **adopt** (with a redesign of the proposed `--force`
preservation). **Adopt** the fail-closed output guard; refuse destructive
overwrite and preserve fields only through an explicit plan mechanism. Do not
infer a merge from the old output file.

### Conditions and prerequisites

1. Refuse `--out` equal to any loaded input after canonical path resolution:
   `policies/universal.policy.json`, `policies/change-harness.policy.json`, and
   any extended base. Resolve symlinks/relative paths/case; test the guard.
2. Change `--force` to fail closed when the existing output carries fields the
   plan cannot express (`packages`, tier lists). If the owner wants preservation,
   add an explicit `preserve`/`extensions` plan key and include it in the output
   digest. Do not silently carry old fields across a force rewrite.
3. Keep the atomic temp-plus-rename write and add tests for default output,
   stdin, write-failure cleanup, multi-demotion ordering, JSON error shape,
   output-path protection, and symlink traversal.
4. Update the page: C17/C18 precision, C16 formatting/discovery/exit codes,
   `--json` result schema, and the "only user-supplied input" wording (the
   bundled universal floor and `extends` chain are also read).
5. Keep PPTForge activation gated on this fix; ADR 0014's overlay ownership is
   unchanged.

### Owner sign-off

**Required — C0 policy paths and `--force`/`--out` semantics.** The base policy
files are pin-coupled C0 inputs. The owner must decide whether `--force` may
replace a base/floor path and whether preservation is an explicit plan feature.
No root or ruleset change is requested.

### Affected pages / status

| Page | Status | Disposition |
|---|---|---|
| `docs/operations/policy-calibration.md` | blocked-decision | Owner call on `--force`/`--out`; doc fixes review-recommended. |
| `docs/operations/pilots/pptforge-pilot.md` | review-recommended | Activation gate; do not activate before D8. |
| `docs/adr/0014-consumer-risk-policy-ownership.md` | review-recommended | Overlay ownership unchanged; no ADR status change. |
| `docs/operations/start/consumer-root.md` | review-recommended | Align the calibrator/output guidance after D8. |

### Strongest reason against adoption

Silent field preservation makes `--force` depend on the old file, not just the
plan and the universal floor. Output is no longer a deterministic function of
declared inputs, and stale or malicious `packages`/tier entries can survive a
force rewrite. A plan-only calibrator should refuse unexpressible fields or make
preservation an explicit, reviewed plan input.

### Architecture assessment

- Design validity: **strong** for the C0 floor and fail-closed validation;
  **weak** for implicit preservation.
- Advancedness: **adequate.** The calibrator is a useful bounded tool; adding a
  hidden merge layer would make it more complex, not more capable.
- Dependency readiness: **strong.** The code and focused tests exist; only the
  guards and semantics are missing.
- Alternatives: preserve unmanaged fields automatically (rejected: hidden
  input); refuse unexpressible fields (recommended); explicit plan passthrough
  (allowed if owner-funded); leave `--out` unguarded (rejected).
- Permanent surface: small code surface, but a large policy-safety consequence.
  The guard belongs in the tool, not in a documentation warning.

---

## Portfolio judgement

- **Worth its surface now:** D1/D2/D3 are wiring fixes and small schema/behavior
  changes on existing objects. They improve enforcement without adding a new
  authority object.
- **Advanced but dependency-blocked:** landing authority and the R1 supply ports
  are high-value, but only a first slice with a named owner is justified. The
  landing object is the right answer to queue/rebase/batch landing; it should
  not be expanded to batch/revert until a provider needs it.
- **Not worth the surface yet:** standing grants, evidence collection, verifier
  provenance, root-manifest lifecycle, and the hosted control plane. They add
  permanent schemas and authority objects before the root, ledger, and landing
  contracts settle. Defer or redesign, do not "implement-later" without an owner.
- **Documentation truth is not a design surface:** D7 and the doc portions of
  D1-D6/D8 should proceed independently of implementation decisions, but they
  must not claim enforcement that the live ruleset does not have.

## Evidence and open issues

- Live main ruleset `27826412` is active with required checks `test`,
  `test-311`, `ledger-integrity` and a `User` `always` bypass; no verdict or
  root-approval check. Ledger ruleset `27869340` has `rules: []` and two
  `always` bypass actors. Issue #672 remains closed without the control.
- `root/gates.lock` conflict markers were repaired at `dd7ea5e`; the line-based
  pin readers still do not reject malformed YAML. The P0 artifact is fixed; the
  strict-parser gap remains a repair item.
- Live admission calls omit `--tree`, `--policy-digest`, `--evidence-digest`,
  and `--grant-id`; the live workflow always enables the author overlay.
- `check_run_id` is issued but not consumed at merge; shared `merge_pr.mjs`
  events are unsigned; v0.2 candidate-tree permits are code-only.
- The Remote UI does not fail closed when the store is missing, and
  `ch server --check` does not validate OAuth/tenant/store.
- `ch policy calibrate --out` is unguarded and `--force` rebuilds from the plan,
  dropping fields the plan cannot express.

No source, design, root, workflow, ledger, or other page was modified by this
review. This is one architecture opinion; the group still needs quorum and the
owner sign-off named above.
