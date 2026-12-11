# Page audit: docs/operations/pilots/pptforge-pilot.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: operational target/activation checklist (not live; mixed current tooling + external prerequisites)
Audit state: design-judged
Doc reader: batch4-target-1 (Design Evaluator)
Code verifier: read-only evidence at base; no tests executed
Target labeling: correct — §Status says "not live ... This page is the activation checklist"; the page does not claim an active check, auto-merge, or R3 merge.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **not live** ... Final target: the first R3 live PPTForge PR runs the final policy; R0/R1/R2 are risk classes and later canaries ... The harness-owned base-ref reusable workflow is activated in this branch; the PPTForge caller is still a template. Nothing here runs in PPTForge until a maintainer merges and audits the harness commit, pins the caller..." (L3-10) | status | current | `.github/workflows/base-ref.yml` exists at base; `templates/hosts/github/pptforge-caller.yml` still has the `000...` placeholder and `REPLACE_WITH_PINNED_COMMIT_SHA`; ADR 0042 records the R3-first target. | verified | Correct not-live status. |
| C02 | "Scope: the GitHub path for PPTForge, with ... `quality (3.11/3.12/3.13)` matrix preserved, the trusted `base-ref` provider wired through the caller, and the `change-harness/verdict` check as the merge authority. `render-preview` stays advisory ... hidden suite stays disabled." (L12-18) | scope | target | `examples/pptforge/profiles/r3.json` has the static/format/build/tests/render phases and R3; `examples/pptforge/change-harness.yaml` exists; the caller template passes `base-ref`, `head-sha`, and literal `python -m pytest`. | verified | Scope matches the shipped examples; PPTForge's quality matrix itself is external. |
| C03 | Preconditions: per-deployment root only; two separate Apps (adjudicator checks:write/no contents:write; merger contents:write/no checks:write); root + three user-owned reviewer seats with distinct keys/tokens/runners; full 40-character commit; base-owned tests/config; reviewed root kit; C0 root approval; auto-merge/queue; root-only break-glass; secrets outside the repo. (L22-57) | authority/security | target | `apps/adjudicator.candidate.json` and `apps/merger.candidate.json` match the permission split; `scripts/ops/pptforge_kit.py` generates the root/seat/grant/verification candidates; ADR 0042/0044 align. | verified (design) | Preconditions are internally consistent; external state is missing. |
| C04 | "The example inputs ... are copyable final-state templates, not live configuration. They show the R3 enforce policy, the base-ref provider, the preserved quality matrix, `render-preview` as advisory, and `hidden_suite: disabled` ... The final policy applies immediately, and the first live PR is R3; R0/R1/R2/R3 are risk classes, not rollout stages. Do not copy ... while lowering `mode` or `autonomy`." (L59-70) | configuration | target | `examples/pptforge/change-harness.yaml` and `profiles/r3.json` exist; `r3.json` has `autonomy_ceiling: R3` and the R3 phase set; `docs/adr/0042` confirms R3-first. | verified | Correct; the examples are templates, not live config. |
| C05 | Root setup: set `root/authority.yaml`/`root/trustees.yaml` to `human:ralf003`; cosign generate key pair and copy `root.pub` to `root/trustees.public.pem`; `ch root keygen` is the pure-Python alternative; use one cosign root identity for the lightweight policy bundle; record key_id/fingerprint; commit public material only. (L78-100) | command/custody | target | `ch root keygen` exists (`cli/main.py:2469`); `scripts/root_sign_registry.py` uses cosign; `root/lightweight-policy.example.json` and `check_lightweight_trust.py` exist. | verified | Procedure is consistent with the tooling; the actual PPTForge root does not exist yet. |
| C06 | Three reviewer seats: `ch reviewer add ... --generate-key` for `primary_reviewer`, `adversarial_reviewer`, `contracts_reviewer` with distinct principals/vendors/model families/frameworks/contexts/keys; `ch reviewer status --write-registry`; partial roster allowed; status fails closed until all three are distinct. (L102-124) | command/authority | target | `ch reviewer add` and `status` exist (`cli/main.py:1862-2158`); `reviewer_onboarding.py` has the binding fields and registry status; `reviewer_testing.py` passes `CH_REVIEW_*`. | verified | Correct; the three seats are external. |
| C07 | Root-sign registry/grant/lightweight policy; `scripts/root_sign_registry.py` cosign path; no-cosign `ch root sign-registry`; `ch root sign` for grant/policy; `ch root sign-bundle` for a full/trust-policy tree; sign commands refuse non-interactive stdin. Register two per-deployment Apps from `apps/{adjudicator,merger}.candidate.json` and record app_id/installation_id in `root/apps.yaml`; the kit cannot create identities. (L125-176) | command/authority | target | `scripts/root_sign_registry.py` exists; `ch root sign-registry`/`sign-bundle`/`sign` parsers exist (`cli/main.py:2499-2518,3255-3260`); the two App candidate manifests and `docs/operations/start/github-app-setup.md` exist. | verified | Correct; root signing and App registration remain manual/offline. |
| C09 | Activation checklist 1-2: copy `templates/hosts/github/base-ref.yml` to the harness `.github/workflows/base-ref.yml` [x]; audit the merged harness commit and record full 40-char SHA [ ]; confirm contents:read only, no secrets, no App check, advisory evidence [x]. Pin the PPTForge caller; replace the 40-zero placeholder with the audited SHA; keep `pull_request_target`; pass `base-ref`, `head-sha`, literal test command; no secrets/App/check write; observe the exact check name. (L180-211) | activation | current + external | Base-ref workflow exists and the workflow pin list includes `.github/workflows/base-ref.yml` (`check_trust_policy.py:428`); the caller template still has the placeholder and `REPLACE_WITH_PINNED_COMMIT_SHA`; the check name must be observed. | partial | Harness side is partly done; the audited SHA, caller pin, and observed check name are external. |
| C10 | Base-owned test metadata: install only base-owned metadata, never the head package; head code via `PYTHONPATH`; base overlay replaces `tests/`, `profiles/`, `change-harness.yaml`, `pytest.ini`, `tox.ini`, `setup.cfg`, `conftest.py`; base copy re-applied; head pytest table neutralized; run local preflight. (L213-224) | behavior/security | target | `.github/workflows/base-ref.yml` contains the overlay loop and dependency installation from base-owned metadata; `tools/base_ref_sandbox.py` exists. | verified | Correct; the PPTForge base branch must satisfy this. |
| C11 | Required checks and auto-merge/C0: `quality (3.11/3.12/3.13)`, the observed base-ref check, `change-harness/verdict` pinned to the adjudicator App; `render-preview` advisory; hidden suite disabled; PR/linear history; root-only bypass; C0 outside auto-merge. Enable auto-merge/queue before the first live PR; the author enables/enqueues, the merger merges; R3 never a manual click; C0 root approval separate; first live PR R3, R0-R2 later. (L226-256) | authority/checks | target | The examples show the quality matrix and advisory render-preview; the caller is not the verdict producer; ADR 0042 says R3-first; the ruleset/auto-merge settings are external. | verified (design) | Correct; no live ruleset or auto-merge change has been made. |
| C13 | First live PR verification 1-6: quality/base-ref/verdict appear; base-ref runs base tests against head and publishes `base-ref-result`; verdict succeeds only when policy/R3 profile/evidence agree; auto-merge queues; merger merges; ledger `CONSUMED` then `MERGED` with head/tree bindings; render-preview advisory; if false, stop and roll back, no advisory fallback. (L258-277) | activation/evidence | target | No live PPTForge PR; ledger/permit/verdict path exists but is not activated for PPTForge. | not-applicable | Target-only; the stop/rollback rule is correct. |
| C14 | Risk classes R0-R3, C1, C0: R0 docs, R1 tests, R2 source, R3 release/deploy/infra; first live PR R3; C1 is not a risk class and must be refused/escalated, never treated as R1; C0 root approval never auto-merges. (L279-302) | policy/authority | target | `policy/roles.py` defines R0-R3; the examples show R3; ADR 0042 confirms R3-first; C1 is not a risk label in the policy. | verified | Correct; "C1 not a risk class" is important. |
| C15 | C0 counterexample, break-glass, evidence table, local sandbox, rollback: C0 PR must fail/action_required with a specific C0 reason, no permit/merge; only root principal bypasses, time-bounded waiver records reason/expiry/PR/approver; missing verdict is blocking; never disable required checks silently; rotate only the affected per-deployment identity; local sandbox is evidence only, no OS isolation/authorization; rollback stops auto-merge, restores checks, reverts caller, lowers autonomy via reviewed policy, rotates if needed, records evidence. (L304-387) | operations/authority | target | `scripts/ops/pptforge_kit.py`/`pptforge_activate.py` implement the candidate/readiness checks; `tools/base_ref_sandbox.py` is local-only; no live break-glass/rollback rehearsal. | verified (design) | Strong operational plan; not rehearsed. |
| C16 | Remaining activation steps: harness base-ref active but merged/audited SHA not recorded; PPTForge caller still placeholder and not in PPTForge; Apps not installed/authorized; PPTForge root/verification/registry/grant/seats absent; no required check/C0 approval/auto-merge/queue/ruleset change; no live PR; break-glass/rollback not rehearsed; pilot not live until complete/evidenced. (L389-407) | status | current | Verified at base: caller placeholder; no PPTForge external state in this repo; base-ref workflow exists. | verified | Correct current state. |
| C17 | Kit/activation tooling: `scripts/ops/pptforge_kit.py` is ch-independent, no network/private key/signing; exactly seven candidate documents (five root + two App manifests); dry-run default; `--write` only candidate paths, refuses existing non-empty unless `--force`, atomic rollback; pinned in `GATE_SCRIPT_FILES`. `scripts/ops/pptforge_activate.py` builds the config pair, validates with existing loaders, no network/key/signing; readiness requires root principal, signed registry with three bindings, both Apps, three reviewer key ids, required checks, mode enforce/R3, merge queue, C0 root-only, root-only break-glass; dry-run default; `--write` only two candidates; fails closed. (L409-690) | tooling | current | `scripts/ops/pptforge_kit.py` and `scripts/ops/pptforge_activate.py` exist; `AUTHORITY_FILE`/`APP_MANIFEST_FILES`/`KIT_FILES` define the seven; `ACTIVATION_FILES` defines two outputs; tests `test_pptforge_kit.py`/`test_pptforge_activate.py` exist; `scripts/check_trust_policy.py:104-105` pins both. | verified | Correct; the tooling is current, not live activation. |

Claim IDs C08, C12, and C18 are intentionally absent: those rows were merged into adjacent rows to stay within the 15-claim cap.

## Dependency findings

- **Harness-side tooling is present, external activation is not.** `.github/workflows/base-ref.yml` is an active copy; the caller template is still a placeholder; the kit/activate tools and tests exist; `GATE_SCRIPT_FILES` pins `scripts/ops/pptforge_kit.py` and `scripts/ops/pptforge_activate.py`. None of that creates the PPTForge Apps, root, seats, ruleset, or required checks.
- **`root/gates.lock` is invalid YAML** (`root/gates.lock:35-41`). The page's checklist says the base-ref workflow change "alters the workflow digest and carries the corresponding root-owned pin update", and the workflow is in `GATE_WORKFLOW_FILES` (`scripts/check_trust_policy.py:428`). The lock cannot be parsed, so the pin update/verification half is currently blocked. This is the main repository-side blocker for activation.
- **The caller and SHA are external prerequisites.** `templates/hosts/github/pptforge-caller.yml` still has `0000000000000000000000000000000000000000` and `REPLACE_WITH_PINNED_COMMIT_SHA`; the page marks the merge/audit and caller pin as unchecked. The observed reusable-workflow check name cannot be guessed and must be recorded from a run.
- **Root custody is external and consistent.** The pilot uses one cosign root identity for the lightweight policy bundle; `ch root keygen` is an alternative for a full/trust-policy tree. ADR 0007 (per-deployment root) and ADR 0044 (App key custody) are the governing decisions. No private key belongs in the PPTForge tree.
- **The R3-first plan is consistent with ADR 0042.** ADR 0042 L60-64 says the first live PPTForge PR runs the final policy at R3 and R0/R1/R2 are later canaries; the page matches. There is no R0-first contradiction.
- **Break-glass/rollback are unrehearsed.** The page says they are required before enforcement; no rehearsal evidence exists. The local sandbox is evidence only, makes no network calls, and does not authorize a merge.
- **No live state can be verified from the repo.** PPTForge's Apps, root, registry, standing grant, reviewer keys, ruleset, auto-merge/queue, and quality matrix are external. The report should not treat the checklist as activation.

## Scorecard

Scale: 1 (poor/absent) to 5 (strong/ready).

| Dimension | Score | Rationale |
|---|---|---|
| Problem validity | 5 | The pilot is a real first-live-R3 activation with concrete authority and evidence requirements. |
| Authority/security fit | 5 | Separate Apps, root-only C0/break-glass, no secrets in the tree, base-owned tests, and no advisory fallback are strong. |
| Advancedness | 4 | The tooling and checklists are sophisticated; the design itself is operational rather than novel. |
| Dependency readiness | 2 | Harness tooling exists, but the caller pin, Apps, root, seats, ruleset, auto-merge/queue, and rehearsals are absent; `gates.lock` is invalid. |
| Operability | 5 | Detailed activation checklist, rollback, evidence table, and local sandbox; excellent operator guidance. |
| Alternatives | 4 | R3-first vs R0-first is decided in ADR 0042; the page rejects advisory/trial rollout and defines rollback. |
| Cost/benefit | 3 | High operational cost and external dependency, but a real pilot and a credible R3 path. |

## Recommendation

**implement-later** (activate only after the prerequisites are evidenced).

Prerequisites:

1. Repair `root/gates.lock` and verify the base-ref workflow digest/pin update.
2. Audit the merged harness commit and record its full 40-character SHA; pin the PPTForge caller and observe the exact base-ref check name.
3. Install/authorize the two per-deployment Apps; create the PPTForge root, seat registry, standing grant, `root/verification.json`, and three user-owned reviewer seats; root-sign them offline.
4. Configure the ruleset (quality matrix, observed base-ref, verdict pinned to the adjudicator, render-preview advisory, hidden suite disabled), auto-merge/queue, root-only break-glass, and C0 outside auto-merge.
5. Rehearse break-glass and rollback; then open the first live R3 PR and record the evidence in §Evidence. Do not claim the pilot is active before all of this is evidenced.

## Architecture Review packet (proposed)

- Packet: **AR-B4T1-07** (proposed; not filed in `decisions/architecture-review.md`)
- Pages/claims: `docs/operations/pilots/pptforge-pilot.md` C01, C03, C09, C14-C16.
- Decision requested: Authorize the PPTForge R3-first pilot once the listed prerequisites are evidenced, or defer activation; confirm that `gates.lock` repair is a precondition.
- Audit recommendation: implement-later (activation), not live; no R3 claim until the first live PR and evidence exist.
- Prerequisites: valid `gates.lock`; audited harness SHA; pinned caller; two Apps; per-deployment root/registry/grant/verification/three seats; ruleset/auto-merge/queue; break-glass/rollback rehearsal; first R3 evidence.
- Owner decision: yes (root/App identities, R3-first risk acceptance, break-glass).
- Evidence: `docs/operations/pilots/pptforge-pilot.md:3-10,22-57,59-70,78-168,180-256,258-407,409-690`; `.github/workflows/base-ref.yml`; `templates/hosts/github/pptforge-caller.yml`; `examples/pptforge/change-harness.yaml`; `examples/pptforge/profiles/r3.json`; `scripts/ops/pptforge_kit.py`; `scripts/ops/pptforge_activate.py`; `tools/base_ref_sandbox.py`; `tests/test_pptforge_kit.py`; `tests/test_pptforge_activate.py`; `scripts/check_trust_policy.py:104-105,428`; `root/gates.lock:35-41`; `docs/adr/0042-final-state-authority-and-rollout.md:60-64`.

## Current-main revalidation 2026-12-10T16:00Z

**Basis.** `HEAD` and `origin/main` are `dd7ea5e3d7a1f0a8fa4ae17d8db1d29ce3d45c14`. The page changed after the audit base in #807 and #812 (two-track R2/R3 wording). Tests: `tests.integration.pptforge.test_pptforge_activate`, `test_pptforge_kit`, `test_pptforge_pilot`, and `tests.contract.docs.test_pptforge_policy_reconciliation` 96/96 OK; `examples/pptforge/phase-b/validate_phase_b.py` PASS; pin tests 62/62 OK. No source or existing doc outside this addendum was changed.

| Claim | Status at dd7ea5e | Evidence | Remaining gap |
|---|---|---|---|
| C01 | verified | page L3-22 still says "not live" and now splits R3 final-state from Phase B R2; ADR 0042 records the 2026-12-10 clarification; `docs/operations/release-channels.md:7-18` keeps the release freeze and dev0 exception | External activation remains absent. |
| C02 | verified | `examples/pptforge/change-harness.r2.yaml` loads as `mode: enforce`, `autonomy: R2`; `profiles/r2.json` has `autonomy_ceiling: R2` and no `R3` risk; the R3 config/profile load and plan; reconciliation tests pass | R2 profile is a template, not live. |
| C03 | verified (design) | `apps/adjudicator.candidate.json` and `apps/merger.candidate.json` keep the split; Phase B policy sets `risk_ceiling: R2`; kit/activate tests pass | The page's required-check lists omit `change-harness/root-approval` (see C11/N3). |
| C04 | verified with new N1 drift | R3 and R2 example inputs exist and load; `examples/pptforge/phase-b/consumer.policy.json` has R2 ceiling, C0 defaults, and demotions; `validate_phase_b.py` PASS | The claim that the calibrator does not write the R2 ceiling/C0 list is now false (N1). |
| C05 | verified | `ch root keygen` (`main.py:2560-2565`), `scripts/root_sign_registry.py`, `ch root sign`/`sign-bundle` (`main.py:2538-2612`), and the non-interactive refusal (`root_sign.py:478-490`) all exist | Root material for PPTForge is still external. |
| C06 | verified | `SEATS` is still exactly three; `build_reviewer_plan` now accepts `target_risk` `R2` or `R3` (`reviewer_onboarding.py:699-701`); status still fails closed until all seats are valid; reviewer tests pass | Seat keys/runners remain external. |
| C07 | verified | `scripts/root_sign_registry.py` exists; `ch root sign`, `sign-registry`, and `sign-bundle` parsers/dispatch exist; App candidates cannot create identities | Root signing and App registration remain manual/offline. |
| C09 | partial, improved | `.github/workflows/base-ref.yml` exists and is in `GATE_WORKFLOW_FILES` (`check_trust_policy.py:432-433`); `root/gates.lock` is now valid YAML and pin tests pass; the R3 caller template still has the forty-zero placeholder (`templates/hosts/github/pptforge-caller.yml:38`) | The audited harness SHA and observed base-ref check name are still external. |
| C10 | verified | `.github/workflows/base-ref.yml` still performs the base-owned metadata/overlay flow; `tools/base_ref_sandbox.py` exists | PPTForge's base branch must satisfy the overlay preconditions. |
| C11 | target, page incomplete | The page L273-290 requires quality matrix, observed base-ref, and `change-harness/verdict`, but current activation and R2 templates also require `change-harness/root-approval` (`pptforge_activate.py:104-111,751,824-825`; `change-harness.r2.yaml:34-40`) | Add `change-harness/root-approval` to the R3 checklist and R3 example, or explain why R3 omits it. |
| C13 | target / not-applicable | No live PPTForge PR; ledger/permit/verdict path exists but is not activated for PPTForge | External evidence only. |
| C14 | verified (design) | `policy/roles.py` still defines R0-R3; `C1` is not a risk label; Phase B policy has no effective R3 path and `validate_phase_b.py` enforces it | No live canary. |
| C15 | target (design) | C0 counterexample, break-glass, rollback, and local-sandbox guidance remain target operating procedure; `tools/base_ref_sandbox.py` is evidence-only | Not rehearsed. |
| C16 | verified current | Remaining-steps list now includes the Phase B track; no PPTForge live Apps/root/seats/ruleset/auto-merge/PR are present in this repository; `root/gates.lock` is valid | N4: the "caller still carries the placeholder" line is ambiguous across tracks. |
| C17 | kit verified; activate claim stale | `pptforge_kit.py` still has seven candidates and the documented write/refusal rules; `pptforge_activate.py` now supports explicit `R2` or `R3` targets (`:1-35,76-81,471-515`), writes `profiles/r2.candidate.json` for R2, and tests cover it (`test_r2_plan_activates_r2_paths_only`) | The page still says the tool is R3-only and that an R2 flow is an implementation gap (N2), and its output/required-check lists are stale (N2/N3). |

### Fixed

- `root/gates.lock` is now valid YAML (the merge-conflict markers are gone); the base-ref workflow pin is current and the 62 pin tests pass.
- The R2/R3 target/current split is now recorded consistently in ADR 0041/0042, `release-channels.md`, the pilots index, and the Phase B kit; `validate_phase_b.py` passes and the effective policy has no R3 path.
- R2 reviewer plans are accepted on current main (#794), supporting the Phase B track.
- The base-ref workflow is present and pinned; the remaining R3 gaps are external audit/pin/observation steps.
- Evidence-only: the kit/activate tests moved to `tests/integration/pptforge/` (the base report's flat `tests/test_pptforge_kit.py` and `tests/test_pptforge_activate.py` paths are stale).

### Remaining

- No PPTForge Apps, root, seat registry, standing grant, `root/verification.json`, three reviewer keys, ruleset, auto-merge/queue, C0 approval, or live PR.
- The R3 caller still has the forty-zero placeholder; the audited SHA and observed base-ref check name are not recorded for the R3 track.
- Phase B B1-B4 are not applied in PPTForge and no B5 R2 canary has run; break-glass and rollback are unrehearsed.
- The R3 example and page checklists omit `change-harness/root-approval`.

### New

- **N1:** page L44-47 says the checked-in R2 overlay carries a ceiling/C0 list "that the calibrator does not write". Current `ch policy calibrate` writes optional `risk_ceiling`, `default_risk: C0`, and additive `c0` (`docs/operations/policy-calibration.md:145-146`; `src/change_harness/policy/calibration.py:215-241`). The sentence is stale.
- **N2:** page L569-604, L648-653, and L749-752 describe `pptforge_activate.py` as R3-only and call an R2 activation flow an implementation gap. Current code and tests support explicit R2/R3 targets and write `profiles/r2.candidate.json`; `examples/pptforge/phase-b/README.md:273-276` says so. The page section needs an R2/R3 update.
- **N3:** page C11 and the R3 example (`examples/pptforge/change-harness.yaml:41-46`) omit `change-harness/root-approval` from required checks, while current activation (`pptforge_activate.py:104-111,751,824-825`) and the R2 example (`change-harness.r2.yaml:34-40`) require it. Following the page would configure an incomplete required-check set.
- **N4:** page L445-447 says the PPTForge caller still carries the placeholder SHA. That is true for the R3 template, but the Phase B R2 caller is already pinned to `eddc44e128dff17d5c0395ea603ee2ae1fea2a2d` (`examples/pptforge/phase-b/base-ref-caller.yml:1-12`). The remaining-steps text should name the track.

## Repair applied 2026-12-10T17:00Z

doc-only repair applied: calibrator now writes risk_ceiling/default_risk/c0; packages/tier lists remain direct fields.

## Repair applied 2026-12-10T18:00Z

doc-only repair applied: R3 caller placeholder vs pinned R2 caller; R2/R3 activation wording.
