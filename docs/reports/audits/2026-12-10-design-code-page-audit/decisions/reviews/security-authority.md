# Security/authority review — D1–D5 and D8

Status: independent opinion for the Architecture Review Group. This is **not an
approval**. Every group below touches C0/root/ruleset/custody/ledger/policy or
live authority; owner sign-off and a recorded rollback are mandatory even where
the recommendation is adopt.

Review pin: audit current main `dd7ea5e3`. The worktree is on the PR branch
`ci/export-control-plane-image` at `64a182f` (one commit above `dd7ea5e3`); live
`main` is `7eb62d8` (PR #817). The worktree's post-pin commit touches only
`.github/workflows/container-smoke.yml` and the `root/gates.lock` workflow digest.
Live controls were re-queried read-only on 2026-12-11.

## Summary

| Group | Recommendation | Owner sign-off | Strongest reason against adoption |
|---|---|---|---|
| D1 live authority/ruleset | **defer** the live change; adopt preview-only status now. Apply the intended verdict/root checks and remove the bypass only as an owner-gated C0 change. | Mandatory | The live ruleset is not an unconditional stop: `main protection` (27826412) still requires only `test`, `test-311`, `ledger-integrity`, with `User 206904126` on `bypass_mode: always`; the ledger ruleset (27869340) has `rules: []` and an App + User always bypass. PR #817 was merged by the owner at 01:08:07Z; its required `test` check started at 01:08:21Z and failed at 01:13:31Z, and no `change-harness/verdict` check or review is present. Current state must not be cited as gate-ready. |
| D2 admission binding/overlay | **adopt** exact tree/policy/evidence/grant binding and make the ADR 0009 author overlay an explicit deployment opt-in. | Mandatory (ADR 0009 acceptance and overlay default) | The live deployment cannot supply the binding today (no root-signed seat registry, no admission variables); enforcing it without supply will fail closed for every R1+ change. That is the correct failure mode, but it must be staged. The weaker status quo is worse: current-main testing accepted an attestation carrying arbitrary `tree_sha`, `policy_digest`, `evidence_bundle_digest`, and `grant_id` when the expectation flags were absent. |
| D3 permit/ledger/merger | **adopt** the staged v0.1 position: restore `check_run_id` matching/recording and `merge_style`; keep head-tree semantics until v0.2 is workflow-wired; **defer** signed-event/checkpoint and candidate-tree authority claims. | Mandatory for ledger ruleset, signing, merger identity | The shared ledger is still an unsigned, empty-ruleset branch writable by any `contents: write` holder (and explicitly by the merger App); `check_run_id` is written but never consumed by the merger; the writer still omits `merge_style` while `ledger-integrity` requires it. None of this supports an authoritative-ledger or candidate-tree claim. |
| D4 C0 grants/root lifecycle | **adopt** C0 per-change root-only for v0.1; **defer** standing grants and keep ADR 0028/0034 Deferred/quarantined. | Mandatory | The grant engine trusts policy-supplied `quorum_ok`/`seats` and does not verify attestation signatures; it does not reject `C0-critical` scopes in the admission path; `tests/` and `.kilo/agent/**` are not in the hard barrier. Wiring it live would delegate C0 without a verified quorum. |
| D5 control plane/Remote UI/custody | **adopt** quarantine: experimental service, not a production verdict publisher or release/gate dependency. | Mandatory | Promotion would put production credentials/traffic on a service with no missing-store fail-closed (the UI builds with `store=None`), mounted-PEM signer custody, no tenancy/HA, no live publisher/merger wiring, and no live verdict/root-approval ruleset control. |
| D8 policy calibration | **adopt** the fail-closed option: redesign `--force`/`--out` write semantics so destructive overwrite is refused and `packages`/tier fields are preserved or the write is refused. | Mandatory (policy material is C0/pinned) | `ch policy calibrate --write --force --out policies/universal.policy.json` is currently accepted with no path guard, and `--force` rebuilds from the plan and can drop `packages`/tier lists. Either can silently damage the floor/self-policy; no test pins the safe behavior. |

## Cross-cutting security findings

- **C0/root/ruleset/live binding.** There is no active root in the reference
  repository (ADR 0037/0040), so C0 changes here are owner-merged. The post-pin
  PR #817 modified a pinned workflow and refreshed `root/gates.lock`, which is
  C0 by composition; it was merged without a root approval or verdict check.
  That is the documented no-root bootstrap exception, not evidence the C0 path
  works. `root/gates.lock` now parses as YAML, but the pin readers still use
  regex/line parsing; a malformed lock with conflict markers can still pass
  `check_trust_policy.py`/`live_pins.py` (strict YAML/format refusal is absent).
  Root-approval nonce replay is still unimplemented; a nonce is schema-required
  but not recorded or checked.
- **Least privilege.** The adjudicator and merger App split is real
  (`checks:write`/`contents:read` vs `contents:write`/`checks:read`), and the
  control plane rejects App private keys. But the verdict workflow still holds
  the App private key and publishes the check, so the target "App-owned check,
  workflow only returns data" boundary is not met. The control plane necessarily
  holds inbound webhook HMAC and GitLab API tokens; ADR 0044's "never hold
  webhook secrets/tokens" wording must be narrowed. The C0 grant hard barrier
  omits `tests/`, `.kilo/agent/**`, and part of the C0-critical surface.
- **Bypass actors.** `main protection` has `User 206904126` always bypass; the
  ledger ruleset has `Integration 5875157` (merger App) and `User 206904126`
  always bypass and zero rules. The target says no App bypass on the ledger and
  a recorded human break-glass only. Both must be fixed before any enforcement
  claim; the live #817 merge shows the bypass is actively used.
- **Ledger/permit integrity.** `check_run_id` is issued in permits but dead at
  the merge (`merge_pr.mjs` never compares it); gate `MERGED` events omit
  `merge_style` while the required `ledger-integrity` check demands it; live
  ledger events are unsigned; the local Ed25519 signing/checkpoint primitive is
  not wired into `ch consume`/`ch verify`, CI, or a live key; `build_receipt`
  has no live producer; v0.2 `candidate_tree_sha` is opt-in and not passed by
  the live workflow.
- **Policy calibration.** The calibrator correctly refuses C0 overrides,
  undeclared lowering, and unknown-path non-C0; it has no key/network/signing
  path and writes atomically. The destructive gap is the output/write contract:
  unguarded `--out`, and `--force` rebuild-from-plan losing fields the plan
  cannot express.

## D1 — Live authority and ruleset control

**Recommendation: defer** the live ruleset change; **adopt preview-only status
now**. Do not keep the current owner-bypass ruleset as a gate-readiness claim,
and do not apply the intended checks until the owner records the rollout and
rollback.

### Security conditions and fail-closed requirements

- The ruleset change is C0: per-change root approval (or the documented owner
  no-root bootstrap), reviewed export of current state, recorded rollback, then
  post-apply re-export and `required_check_audit` against the fresh export. The
  audit tool must fail on any bypass actor, missing verdict/root-approval check,
  wrong App binding, empty/duplicate/pending/neutral checks, or inactive
  enforcement.
- Require `change-harness/verdict`, bound to the adjudicator App id, and (where
  root approvals are enforced) `change-harness/root-approval`. Remove the
  standing `always` bypass; any break-glass actor must be time-bounded and
  incident-recorded, never a permanent ruleset actor.
- Apply real `ledger` rules: no deletion, no force-push, linear history, narrow
  bypass, no App bypass. The current empty rules array is not protection.
- Set `strict_required_status_checks_policy` and merge-queue policy deliberately;
  at minimum, a base advance must not let a stale permit/check land. A missing,
  pending, red, or bypassed required check must fail closed.
- Keep policy/C0/gates loading from protected main, never the PR head. Do not
  claim the App-owned check boundary while the workflow holds the App key.
- Add strict YAML/format refusal for `root/gates.lock` before treating the pin
  readers as a trust control; add nonce replay storage/check before claiming
  root-approval replay resistance.
- Do not claim R1/R2/R3, root approval, or the C0 path is exercised while the
  deployment is R0-only and there is no active root. Preview-only language is
  mandatory until the owner applies the controls.

### Owner sign-off

Mandatory. Ruleset/branch-protection changes are C0 actions; this review cannot
approve them. The owner must also decide whether the no-root owner-merge
exception continues, and must record the rollback and post-change evidence.

### Affected pages and status

| Page | Audit status | D1 condition |
|---|---|---|
| `docs/design/authority/c0-and-root.md` | blocked-decision; sync-drift; both | Live ruleset/root/ledger gaps remain; target ruleset bullets still risk being read as current; C0 path not exercised. |
| `docs/design/verification/trusted-verifier.md` | blocked-decision; sync-drift; both | Live ruleset/root/ledger gaps and unsigned ledger; doc corrections applied but current claims depend on owner controls. |
| `docs/design/permits/ledger.md` | blocked-decision; sync-drift; both | Empty ledger ruleset, unsigned events, head-tree `result_tree_sha`; repair the live rules before claiming write protection. |
| `docs/operations/gate/required-check-audit.md` | blocked-decision; sync-drift; both | Fresh-export audit still fails the live ruleset; preserve the condition-preservation and adapter behavior fixes. |
| `docs/design/architecture/repository-layout.md` | blocked-decision; sync-drift; both | Lock artifact repaired, but strict-parse gap and live ruleset/ledger gaps remain. |
| `docs/operations/final-e2e.md` | blocked-decision; sync-drift; both | The ruleset weakening check is only meaningful against real current state, not a copied desired state. |

### Strongest reason against adoption

The current state is demonstrably bypassable and was bypassed: PR #817 merged
with no successful required `test` check visible, and its `test` check failed
after the merge; there was no verdict check or review. Calling this gate-ready
would be a false authority claim. Conversely,
applying the verdict/root checks before the root ceremony, seat registry, and
owner rollback exist could strand non-C0 merges and invite more bypasses. That
is why the safe disposition is defer plus preview-only, not adopt-now.

## D2 — Admission binding and author overlay

**Recommendation: adopt** exact tree/policy/evidence/grant binding in live
admission for R1+, and make the ADR 0009 author overlay an explicit deployment
opt-in (default off). Do not adopt the current weaker binding.

### Security conditions and fail-closed requirements

- Pass `--tree`, `--policy-digest`, `--evidence-digest`, and `--grant-id` in
  both live admission calls (`change-harness-enforce.yml` and `verdict.yml`), and
  reject when any expected binding is absent for R1+. The attestation tree must
  equal the actual head tree; the policy digest must equal the base policy; the
  evidence digest must equal the bundle; the grant id must match the signed
  grant.
- The base admission contract remains author-agnostic. The overlay must be
  enabled only by deployment policy; when enabled, read aliases from protected
  main config only, never PR head/body/labels/metadata. Exclusions must be
  audited and must never turn an unverified or signature-failing attestation
  into a pass; aliases are not identity evidence or independence.
- R1/R2/R3 without a root-signed seat registry, required-seat count, or signed
  attestations must fail closed. Do not fall back to advisory or legacy empty
  authority; do not count an empty/legacy `authority_set_hash` as authority.
- Add negative tests: arbitrary tree/policy/evidence/grant accepted when flags
  are absent (currently shown), stale tree, wrong policy, missing grant,
  duplicate/self-review, and overlay-on/off behavior. Add reviewer-seat
  revocation to quorum or label it target.

### Owner sign-off

Mandatory. ADR 0009 root/C0 acceptance is still pending, and the author-overlay
default is an owner/security policy decision. Implementation changes to the
admission path are not approved by this opinion.

### Affected pages and status

| Page | Audit status | D2 condition |
|---|---|---|
| `docs/design/admission/role-contract.md` | blocked-decision; sync-drift; both | Live path still passes `--author` unconditionally and omits the binding flags; doc repair applied, implementation gap remains. |
| `docs/design/admission/reviewer-onboarding.md` | blocked-decision; sync-drift; both | Reviewer primitives exist, but live admission does not enforce tree binding; fixture independence/secret-scan claims also need closure. |
| `docs/adr/0009-author-agnostic-admission.md` | blocked-decision; sync-drift; both | ADR remains Proposed; overlay always-on contradicts its "optional" language; acceptance is owner work. |
| `docs/design/admission/author-principal-mapping.md` | design-judged; sync-drift; doc | Doc-only correction for the unimplemented repository-variable/multi-alias path; no owner decision for the correction. |
| `docs/design/admission/r1-live-admission.md` (related) | valid-unimplemented | Target R1 remains blocked by the absent root-signed registry and admission variables. |

### Strongest reason against adoption

Current-main testing accepted an attestation with arbitrary non-`None`
`tree_sha`, `policy_digest`, `evidence_bundle_digest`, and `grant_id` because the
workflow passes no expectations. A reviewer could therefore "approve" a tree,
policy, evidence set, or grant that was never reviewed. The weaker binding is
not safe to adopt; exact binding must be the contract, even though it will fail
closed until the registry supply exists.

## D3 — Permit, ledger, and merger semantics

**Recommendation: adopt the staged v0.1 position.** Restore `check_run_id`
matching/recording and `merge_style`; keep v0.1 `result_tree_sha` = PR head tree
until v0.2 candidate-tree issuance is wired end-to-end; **defer** any claim of
signed ledger events, checkpoints, leases, or candidate/landing authority.

### Security conditions and fail-closed requirements

- `check_run_id`: either restore the permit → verdict check-run →
  `CONSUMED`/`MERGED` equality (and fail closed on mismatch/non-zero) or remove
  the field/claim and stop treating it as a binding. The merger currently
  matches the verdict only by App id and `external_id`; it never reads
  `permit.check_run_id`.
- `result_tree_sha` semantics must be explicit and exclusive: v0.1 = head tree;
  v0.2 = candidate tree only when the workflow supplies `--candidate-tree-sha`
  and `--require-candidate-tree` and the merger enforces the v0.2 fields. Do not
  mix head-tree and candidate-tree claims. A v0.2 permit without the candidate
  tree must be rejected.
- Add `merge_style` to the gate `MERGED` event or align `check_ledger.py`; the
  current writer/checker mismatch means the next gate merge can write an event
  the required `ledger-integrity` check rejects.
- Make the ledger branch actually protected (no deletion, no force-push,
  narrow bypass, no App bypass) before calling the ledger authoritative. Until
  then, label unsigned events as the G-07 gap: the hash chain is
  tamper-evident only, and a `contents: write` holder (including the merger App
  via the live bypass) can rewrite or delete it.
- Do not claim signed ledger events, signed checkpoints, lease/attempt replay
  protection, a live receipt, or `ch why` ledger display. The local Ed25519
  primitives are not wired into the CLI/CI, `build_receipt` has no live
  producer, and `ch why` does not read the ledger.
- Keep merge-group/candidate re-gating and exact-tree queue binding as target;
  the current direct squash merge has residual base-move and post-merge
  mismatch risk with no automatic revert. Signed-report verification is a
  workflow step, not a `merge_pr.mjs` check.

### Owner sign-off

Mandatory for ledger ruleset, event signing/key custody, merger identity, and
any change from v0.1 to v0.2 semantics. This review does not approve a semantic
switch.

### Affected pages and status

| Page | Audit status | D3 condition |
|---|---|---|
| `docs/operations/gate/permit-and-ledger.md` | blocked-decision; sync-drift; both | `check_run_id` non-guarantee and `ch why` gap documented, but code/ledger still lack the binding; doc repair applied. |
| `docs/design/permits/ledger.md` | blocked-decision; sync-drift; both | Empty ruleset, unsigned events, `merge_style` gap, head-tree semantics; do not claim authoritative ledger. |
| `docs/design/permits/permit-signing.md` | design-judged; sync-drift; doc | Root revocation signing and C0 legacy authority-hash wording need correction; detached signing is current. |
| `docs/design/permits/merger-identity.md` | blocked-decision; sync-drift; doc | Target tuple and signed-report wording need repair; no `check_run_id` consumption and no live LandingReceipt. |
| `docs/design/admission/landing-authority.md` | blocked-decision; valid-unimplemented | Implement-later; LandingPort/lease/batch/revert absent; depends on D4/root/evidence. |
| `docs/design/verification/trusted-verifier.md` | blocked-decision; sync-drift; both | Receipt producer, ledger signing, merge-group re-gating, and live root/verdict checks remain gaps. |

### Strongest reason against adoption

The permit/ledger evidence chain does not currently bind the verdict check-run,
the shared ledger can be rewritten (unsigned events, empty rules, App bypass),
and the writer/checker disagree on `merge_style`. Adopting candidate-tree or
signed-ledger language now would assert authority the gate cannot enforce.
Keeping v0.1 head-tree semantics with explicit labels is the only honest option
until the v0.2 workflow path and ledger protection are real.

## D4 — C0 grants and root lifecycle

**Recommendation: adopt C0 per-change root-only** for v0.1 and **defer**
standing grants. Keep ADR 0028/0034 Deferred/quarantined; do not activate the
grant or recovery paths until their contracts and tests are sound.

### Security conditions and fail-closed requirements

- No live standing-grant loader or `c0_delegation` policy until: the grant
  signature, scope, expiry, revocation epoch, policy binding, and evidence
  binding are verified; quorum is recomputed from verified attestation
  signatures (never policy-supplied `quorum_ok`/`seats`); two distinct seats are
  enforced; `C0-critical` is explicitly rejected in the admission path; and the
  hard barrier covers `tests/`, `.kilo/agent/**`, and the full C0-critical
  surface. A no-test-change rule must be structural, not prose.
- Remove `require_distinct_vendor` from the target example or add it to the
  schema and a verifier that can check it. Add `revocation_epoch` and the
  policy/evidence bindings or remove the corresponding lifecycle claims.
- Root recovery/establishment remains quarantined. If revived, fix
  `last_seen_ref` resolution, the incoming-policy seal signer, genesis bundle
  signature verification, the owner gate, the file allowlist, actor
  authentication, and the `to >= from` no-downgrade check. Until then, deletion
  or archival under ADR 0040 is safer than a half-enforced recovery path.
- Keep root approval nonce replay and the live root ceremony/`#672` controls as
  prerequisites; do not claim the C0 approval path is exercised.

### Owner sign-off

Mandatory. This is delegated C0 authority, root lifecycle, and the grant
contract. The owner must also decide quarantine vs deletion for the recovery
code.

### Affected pages and status

| Page | Audit status | D4 condition |
|---|---|---|
| `docs/design/admission/c0-standing-grants.md` | blocked-decision; valid-unimplemented; implement-later | Do not wire live; fix schema/example, verified quorum, C0-critical, epoch/policy/evidence, and test barriers. |
| `docs/operations/root/c0-approval-runbook.md` | blocked-decision; sync-drift; doc | Runbook repaired, but no live root or approval drill; do not claim exercised. |
| `docs/adr/0028-root-recovery.md` | blocked-decision; valid-unimplemented; defer | Keep Deferred; recovery code has credential, schema/ref, allowlist, owner-gate, and genesis-signature conflicts. |
| `docs/adr/0034-the-pin-that-reaches-the-establishment-path.md` | blocked-decision; valid-unimplemented; defer | Keep quarantined; no-downgrade, actor authentication, record schema, and after-the-fact audit are not enforced. |
| `docs/design/authority/root-manifest-lifecycle.md` (related) | valid-unimplemented; defer | Root manifest/checkpoint/threshold proof absent. |

### Strongest reason against adoption

The grant verifier trusts policy-provided quorum and seats, does not verify
attestation signatures, and does not reject C0-critical scopes in admission.
Live grants would therefore delegate C0 based on assertions the gate cannot
verify. The recovery path has similar unfinished authority checks. Root-only is
the only safe v0.1 position.

## D5 — Control plane, Remote UI, and custody

**Recommendation: adopt quarantine.** Keep the experimental service out of
release/gate claims and production traffic. Promote only after HSM/KMS custody,
tenancy, HA, fail-closed store, and live publisher/merger are implemented and
the ADR 0043 gates pass.

### Security conditions and fail-closed requirements

- No production credentials, consumer traffic, Remote UI traffic, production
  verdict publication, or PPTForge/R3 dependence on the service. It is not a
  gate dependency and must not be described as production.
- Remote UI must fail closed when enabled without a valid store. The current
  `create_app` path builds the UI with `store=None` and an in-memory fallback;
  `ch server --check` does not validate OAuth/tenant/store. Either enforce the
  store or narrow the durability claim. Session revocation is single-replica
  only; do not claim cross-replica revocation.
- Custody: the control plane/Remote UI must not hold App private keys, root
  keys, reviewer keys, or long-lived outbound tokens. The current signer uses a
  mounted PEM for self-hosted/private deployments; that is not the Managed
  HSM/KMS path. Require HSM/KMS, rotation/revocation, break-glass, audit, and
  per-installation isolation before any project-held Managed App production
  claim.
- Publisher/merger: only the publisher may publish success, and only from a
  gate-signed permit/evidence bound to the exact repo/base/head/tree; the
  merger verifies a consumed permit; the control plane cannot publish green
  from an injected `Decision`. Live wiring and a publication/merge drill are
  required before calling this behavior current.
- Require tenancy isolation, OAuth/CSRF/RBAC, webhook replay/idempotency,
  retention/backup/HA, and the live verdict/root-approval ruleset control
  (`#672` replacement). Keep the gate import closure.

### Owner sign-off

Mandatory for production service, custody, vendor trust, and the ruleset
precondition. This review does not approve promotion.

### Affected pages and status

| Page | Audit status | D5 condition |
|---|---|---|
| `docs/design/control-plane/final-control-plane-service.md` | blocked-decision; valid-unimplemented; implement-later | Keep target; experimental slices only; missing `/v1`, tenancy, HA, HSM/KMS, publisher/merger wiring. |
| `docs/operations/control-plane-remote-ui.md` | blocked-decision; sync-drift; both | Correct the store/no-store and disabled-surface claims; decide fail-closed store behavior before any durable-service claim. |
| `docs/security/README.md` | blocked-decision; ledger valid-unimplemented; page report says current-page drift none | HSM/KMS custody is target; keep the mixed label and the current no-key invariant. |
| `docs/adr/0041-final-state-managed-control-plane.md` | blocked-decision; valid-unimplemented | Implement-later; `#672`, HSM/KMS, tenancy/HA, live wiring remain blockers. |
| `docs/adr/0043-hosted-service-contract-and-security.md` | blocked-decision; valid-unimplemented | Replace the dead `#672` precondition with a live control; service security review/HSM gates remain. |
| `docs/adr/0044-managed-app-key-custody-and-merge-authority.md` | blocked-decision; valid-unimplemented | HSM/KMS target; C08 webhook/token wording conflict; stale installation context; `#672` blocker. |

### Strongest reason against adoption

The service does not fail closed on a missing store, its signer is a mounted-PEM
self-hosted path, tenancy/HA are absent, publisher/merger are not live-wired, and
the live ruleset still lacks the verdict/root control. Promotion would expose
production credentials and a merge-adjacent surface that cannot enforce its own
documented security boundary.

## D8 — Policy calibration safety

**Recommendation: adopt the fail-closed option** and redesign the
`--force`/`--out` write contract: refuse destructive overwrite and preserve
unmanaged fields or refuse the write.

### Security conditions and fail-closed requirements

- Refuse `--write --out` (or `--force`) when the resolved output is
  `policies/universal.policy.json`, `policies/change-harness.policy.json`, any
  base/floor policy, or any path outside an explicitly allowed consumer-overlay
  location. Use a resolved path check, not string comparison. The current code
  has no guard.
- `--force` must preserve fields the plan cannot express (`packages`, tier
  lists) or refuse to overwrite. A rebuild-from-plan that silently drops them
  changes effective policy while reporting success. Add a destructive-field
  test and a before/after merged-policy comparison.
- Keep the verified safety properties: C0 floor, unknown paths stay C0,
  undeclared lowering refused, inert-demotion warning, atomic temp-plus-rename,
  existing-file refusal without `--force`, no key/signing/network/prompt path.
  Correct the "plan is the only input" wording: the bundled universal policy is
  an input.
- Any policy write is a C0/pinned change: owner sign-off, recorded rollback,
  and no PPTForge activation through an unsafe calibrator until the guard and
  field-preservation test exist.

### Owner sign-off

Mandatory. Whether `--force` may replace a base/floor policy, and whether
unmanaged fields must be preserved or the write refused, are policy-authority
decisions.

### Affected pages and status

| Page | Audit status | D8 condition |
|---|---|---|
| `docs/operations/policy-calibration.md` | blocked-decision; sync-drift; both | Doc repair applied; `--out` guard and `--force` field preservation remain implementation gaps. |
| `docs/operations/pilots/pptforge-pilot.md` | blocked-decision; valid-unimplemented; evaluate-design | Activation is implement-later; depends on policy safety, required-check completeness (`change-harness/root-approval` omission), and external evidence. |
| AR-18 packet | owner/security decision | Do not adopt the current `--force`/`--out` behavior; adopt the fail-closed restrictions only with tests and owner sign-off. |

### Strongest reason against adoption

The calibrator can currently overwrite the universal or self-policy with
`--out`, and `--force` can silently remove `packages`/tier fields. That is a
policy-authority change disguised as a calibration success; it can weaken or
corrupt the floor the gate depends on. Without a resolved-path guard and a
field-preservation/refusal test, the write path is not safe enough for consumer
R2/R3 policy ownership.

## Conditions common to every adopt recommendation

- Owner sign-off is required; this review is not an approval.
- Record the rollback before changing C0/root/ruleset/custody/ledger/policy.
- Re-export/re-audit live controls after any change; do not rely on a snapshot.
- Keep unsafe target objects (candidate tree, signed ledger, grants, Managed
  App, HSM/KMS) labeled target until their live consumers and negative tests
  exist.
- A fail-closed refusal is preferable to a false pass. No advisory fallback,
  empty-authority fallback, or standing bypass may be used to keep a red or
  missing control from blocking a merge.

This opinion edits only this review file. No source, design, workflow, root,
policy, or ledger file was changed by this review.
