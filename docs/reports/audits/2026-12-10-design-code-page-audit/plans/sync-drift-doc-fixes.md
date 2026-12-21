# Sync-drift doc fixes — batch 1

Status: repair backlog, not applied. Base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`.
Each item comes from a page report in `pages/`; do not apply a fix without
re-checking the cited evidence at the repair base.

| Page | Claim(s) | Repair |
|---|---|---|
| `design/authority/c0-and-root.md` | C62-C66 | Restore an explicit "Target rulesets (not live)" label; do not present root/workflow/ledger protections as current. |
| `design/admission/author-principal-mapping.md` | C15, C25 | Remove/qualify the unimplemented repository-variable and multi-alias path; fix the stray "4." numbering. |
| `design/admission/reviewer-onboarding.md` | C14, C39, C54, C69, C70, C72, C77, C154 | Stop claiming live tree binding, full fixture independence/secret scanning, all REV codes, candidate-digest output, or an unconditional author-agnostic path. |
| `design/admission/role-contract.md` | C28, C36, C49 | State that the live deployment always enables the author overlay and omits tree/policy/evidence/grant binding; keep base-library wording separate. |
| `design/permits/ledger.md` | L7, L10, L16 | Describe `result_tree_sha` as the current PR head tree; state the live ledger ruleset has no effective rules; distinguish candidate tree as target. |
| `design/permits/merger-identity.md` | C15, C22 | Make clear that report-signature verification is a workflow precondition; align the landing tuple with `landing-authority.md` (single epoch, threshold proof). |
| `design/permits/permit-signing.md` | C5, C21 | Revocation is an unsigned record bound by digest, not a root-signed artifact; `authority_set_hash` is legacy for R0/C0, real for R1-R3. |
| `design/verification/verification-profile.md` | C8, C9, C23, C25, C26, C34 | Update CI line/count and profile-supply claims; mark merge-queue wiring absent. |
| `design/architecture/factory-product-consumer.md` | C12, C18, C19, C22, C23, C24 | Correct current claims for release immutability/rollback, App Manifest, Gerrit auth, consumer config surface, and waiver. |
| `design/architecture/repository-layout.md` | C14, C22, C24, C25, C37, C39, C40, C42, C48, C51, C57, C67 | Fix test entrypoints, pin/risk cells, flat-mix wording, example runtime, workflow triggers, and Node count (53). |
| `design/architecture/runtime-contract.md` | R3, R14, R15, R16, R18 | Move ADR 0045 trace/receipt/coverage text to target; use `ch observe`/`ch bootstrap --mode shadow`; say `timed_out`; narrow the "not implemented" heading. |
| `operations/gate/permit-and-ledger.md` | C09, C14, C18, C19, C23 | Remove `check_run_id` matching/ledger guarantee until restored; update `check_ledger.py --repo` and exit-code behavior; mark `ch why` ledger display absent. |
| `operations/gate/required-check-audit.md` | C3, C28, C40, C47, C60 | Correct audit-item coverage and current test module paths; do not claim `--keep-bypass-actors`/`--check` preserve all protections. |
| `glossary.md` | C20-C22, C30, C45, C50 | Align verdict/per-check vocabulary, attestation nonce, root-approval format, and standing-grant epoch with current schema; keep target terms labeled. |

## Batch 2 — ADR corrections

- `adr/0003`: label OPA as shadow-only and the Python classifier as policy authority; keep unwired TUF/SPIFFE target.
- `adr/0004`: correct R0-only/live-gate wording; state `services/`, `deploy/`, `templates/` still fall to default C0.
- `adr/0006`: gate "constitutional" language per ADR 0045/0046; narrow the no-local-secret claim to current enforcement.
- `adr/0007`: correct consumer adoption, self-hosted marker behavior, live seat names, and target HSM/App claims.
- `adr/0009`: separate base author-agnostic admission from the always-on live overlay and missing binding flags.
- `adr/0011`: align pin registry, conformance/helper/example homes with the accepted integration layout.
- `adr/0013`: correct signature byte scope, nonce, C0-path digest, schema reader, epoch source, sidecar name and mutation counts.
- `adr/0020`: state no production receipt producer/automated receipt checks; correct the permit-schema/verifier sentence.
- `adr/0022`: state the live always-bypass means a red required check is not an unconditional stop.
- `adr/0023`: update stale count examples; keep verified placeholder behavior.
- `adr/0024` and `0024-rev-1`: correct policy tiers/coverage; mark D8.3/D8.4 and 0026 renumber open.
- `adr/0027`: correct pin counts and state the workflow copies non-pinned head `src/`.
- `adr/0028`: keep Deferred; align five-file list, `last_seen_ref`, policy/signature fields and owner gate with code.
- `adr/0030`: mark the path-like `extends` floor gap and invalid scenario ref; state no audited-floor closure.
- `adr/0034`: keep Deferred; record applied_at/slug/ancestry/actor/write-back gaps.
- `adr/0036`: correct explicit-tiering and import-closure follow-up claims.
- `adr/0038`: correct service count/package/Dockerfile/persistence/Remote UI/adapters facts.
- `adr/0040`: record landed layout moves, control-plane scope, tiering, 0024 alias and quarantine drift.

## Batch 3 — operations/adoption corrections

- `adoption/adoption-experience`, `local-ui`, `new-project-bootstrap`: correct current command/route/ruleset/mechanics claims; keep tiers target.
- `control-plane/final-control-plane-service`: remove duplicated correction block; align service README and 8h target vs 1h current timeout.
- `hosts/host-adapters`: separate current GitHub/Kubernetes? status from target GitLab/Gerrit merge behavior.
- `control-plane-remote-ui`, `control-plane-upgrade`: correct provider/store requirement labels, missing-store behavior, and `ch server --check` scope.
- `final-e2e`: state that the ruleset weakening check is vacuous while current is copied from desired.
- `ecs-runner`, `merge-group`, `promotion-checklist`, `workflow-boundaries`, `known-gaps`: update runner labels, merge-tree method, review-control, upstream-pin and hosted-runner facts.
- `pilots/final-sandbox`: update relocated test path.
- `pilots/gh-aw-adoption`: correct actions-lock risk tier and static-check CI status; ADR 0008 remains Proposed.
- `r1/r1-canary`, `r1/r1-root-agent`, `r1/reviewer-runner`: update closed issue, Python/author/signing facts and test paths.
- `root/c0-approval-runbook`, `root-handoff`, `root-policy`: update public-key step, epoch source, sidecar/group names, OPA count, test mapping and error format.
- `start/consumer-root`, `doc-harness-quickstart`, `github-app-setup`, `install`, `pilot`: correct key output, verify-doc input, root-scaffold restore, command count, R0 cadence, install and pilot evidence claims.
- Leave `bootstrap`, `doctor`, `root-ceremony`, `root-limitations`, `reviewer-runner`, `base-ref-sandbox` as current unless later verification changes them.

## Batch 5 — structural labels and dependencies

- `adr/0035`, `root-lifecycle`, `release-channels`, `program-status`, `status`: update stale status/consumer/release/verdict facts; keep historical banners.
- `source-layout`, `console-ia`, `retirement-without-key`, `setup-experience`, `design-references`: fix target/current labels and stale local-UI paths.
- `r1-ceremony`, `root-adoption`, `reviews/README`, `coverage-matrix`, `root-establishment`, `root-registry`, `launch-gates`, `competitor-teardown`: fix trigger/status/test-path/dependency labels; `root/gates.lock` is invalid YAML.
- Broken path repairs: `tests/unit/admission/test_protection.py`, `tests/integration/r1/test_r1_ceremony_end_to_end.py`, `tests/integration/gh_aw/test_gh_aw_ecs_doc.py`, `src/change_harness/local_ui/server.py`, `src/change_harness/root/root_establishment.py`, and `docs/operations/consumer-root.md` at historical refs.
- `external-design-register`: reconcile undefined modes and SPIFFE/SPIRE rejection with ADR 0003.

## Current-main revalidation — 2026-12-10T15:10Z

- ADR 0005/0006/0041/0042: status/amendment/R3-vs-R2 fixes landed; remaining grant/current-blocker/roadmap and one-way amendment issues.
- local-ui: test path fixed; current API/Playwright claims remain.
- final-control-plane: G12/R2 wording fixed; precision gap remains.
- coverage-matrix: target labels fixed; "reviewed target" vocabulary remains.
- verification-profile: schema/supply paths fixed; stale `tests.test_schemas` prose/ids remain.
- final-e2e: lock/current contract fixed; vacuous ruleset check remains.
- final-sandbox: test path still stale.
- consumer-root: lock and calibration paragraph fixed; key/checker/onboard claims remain.
- release-channels: release exception fixed.
- New policy-calibration page: C18 contradicted; C17 corrected for `risk_ceiling`/`default_risk`/`c0`, with residual package/tier and `--out` gaps.

## Current-main final revalidation — 16:00Z

- program-status/roadmap/status: stale adopter, commit/metric, cutover, verdict/
  auto-merge and update instructions; owner decision on LegacyPilot/doc-harness.
- factory/runtime/merger/pptforge/reviewer-runner: correct target-only wording,
  caller SHA/check name, calibrator field behavior, reviewer schema/live canary.
- WorkBuddy community links and default-seat/pin claims need owner/policy review.

## Applied repairs — 16:30Z

The following doc-only fixes are applied in the working tree: verification-profile
module/supply prose, ECS labels/evidence placement, merge-tree/read-tree wording,
local UI Playwright target label, Phase B G12 canary/rollback, and permit/ledger
check_run_id/`ch why`/CLI/candidate-tree caveats. No source or C0 change.

## Applied repairs — 17:00Z

required-check/install/repository-layout test paths moved to tiered modules;
ledger v0.1 result-tree semantics and empty ledger ruleset corrected. Doc-only.

Also repaired: trusted-verifier C13/C48/C54, role-contract live binding caveat,
runtime collector vs hidden oracle, consumer-root key_id/required checks.

## Applied repairs — 17:30Z

promotion-checklist pin source and workflow-boundaries live-review target wording.
