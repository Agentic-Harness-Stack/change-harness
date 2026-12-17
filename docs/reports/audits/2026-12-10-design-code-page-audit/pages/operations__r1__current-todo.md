# Page audit: docs/operations/r1/current-todo.md

Base: `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98` (live `origin/main` on 2026-12-17)
Lifecycle: current (working snapshot, dated 2026-12-17)
Audit state: code-verified
Doc reader: Kilo (wave3-3)
Code verifier: Kilo (wave3-3, read-only repo + live `gh api` checks)

Basis: the page was introduced in #1035 (`30c94cbc`) and synced in #1044
(`f7fa531e`) after #1037/#1039; #1045 (`ebcbe01a`, durable `FileNonceStore`)
is an ancestor of the #1044 sync but is not named on the page. Code/docs were
read at `5d98d0fd`; live read-only `gh api` checks were run on 2026-12-17 for
variables, runners, workflows, ruleset, and run `49956444437`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | Status: "working snapshot, 2026-12-17 (synced after #1037/#1039) ... coordination checklist, not an authorization, root ceremony, or live-enforcement claim." (L3-4) | status | current | Label is honest: `root/authority.yaml:20-22` `current_mode: R0-only-preview`, ceiling R0; live ruleset lacks verdict/root approval. Sync note omits #1045/#1051 and later same-day commits. | verified | Update sync tag/date or drop commit list; #1045 (`ebcbe01a`) is an ancestor of the #1044 sync. |
| C2 | Public v1 draft: `spec/public/profile.md` + EvidenceCollection/Policy/Summary/DecisionReceipt/LandingReceipt/VerificationBundle/DSSE-envelope schemas (L16-17) | path/status | current | `spec/public/profile.md:3-10`; `spec/public/README.md:3-19`; all seven `spec/public/schemas/*.schema.json` exist with versioned `$id`s; ACA planned. | verified | — |
| C3 | R2 positive/negative fixtures and dependency-free schema validation (L18) | test/status | current | `docs/design/verification/fixtures/public-profile/r2-*.json` (5), `.../public-profile-negative/` (8), `.../public-profile-bundles/` (4); `tests/contract/schemas/test_schemas.py:168` implements a local validator with no `jsonschema` import; 22 targeted tests OK on 2026-12-17. | verified | Local design draft schema in `docs/design/verification/schemas/` is stale vs published (see schemas README report), but published schema validation passes. |
| C4 | Bounded formal landing/permit/ledger/root model; external review packet + benchmark/conformance protocol; path B chosen (single R1 partner, Standard 2-of-3 root, C0 drill, observe→shadow→enforce) (L19-22) | status/design | current | `tests/formal/landing_model.py:1-18` + `tests/formal/test_landing_model.py` 10 tests OK; `docs/design/research/external-review-packet.md` exists; `docs/operations/root/r1-design-partner-plan.md:3-8,20` selected path B, Standard 2-of-3. | verified | Packet has stale publication status (separate report), not a contradiction for this summary. |
| C5 | `ci.yml` Linux PR jobs target ECS self-hosted runners; no hosted fallback; `CI_RUNNER_LABELS=["self-hosted","Linux","X64","ecs"]` (L26-27) | config/CI | current | `.github/workflows/ci.yml` uses `runs-on: ${{ fromJSON(vars.CI_RUNNER_LABELS) }}` in every job and contains no `ubuntu-latest`; live `gh api .../actions/variables` 2026-12-17: only `CI_RUNNER_LABELS` = `["self-hosted","Linux","X64","ecs"]`; runners have matching labels. | verified | `setup-python` has `if: vars.CI_RUNNER_LABELS == ''` (condition only, not a hosted runner fallback). |
| C6 | `evidence.yml` / `verdict.yml` moved to ECS but remain disabled (L28) | CI/status | current | #1016 (`0e4fc454`) changed both to `fromJSON(vars.CI_RUNNER_LABELS)`; live `gh api .../actions/workflows` 2026-12-17 shows `evidence` and `verdict` both `disabled_manually`. | verified | Stale comments inside `evidence.yml:19-25` still say "Pinned to a hosted runner ... two self-hosted ECS machines"; comments contradict actual runs-on and 3 runners. |
| C7 | `ui-browser` / `ui-cross-browser` use a venv and are push/manual (L29) | CI/trigger | current | Venv steps exist (`ci.yml:261,305`); both jobs are `if: github.event_name == 'push'` (`:232,278`) with `continue-on-error: true`. `ci.yml` triggers are only `pull_request`, `push: main`, `merge_group` (`ci.yml:3-7`); no `workflow_dispatch` exists in `ci.yml`. | contradicted | Jobs are push-only (main), not manual; no `workflow_dispatch` trigger. Also non-required via `continue-on-error`. |
| C8 | Verdict provenance/signed permits, required-check App binding, host-neutral identity provisioner, UI/identity flows merged (L30-31) | implementation/status | current | Commits #1015 (`31acf303`), #1013 (`a479998e`), #1014 (`c866f507`) plus UI/identity PRs merged; ADR status: 0050 `shipped`, 0051 `partial`, 0052 `partial` (`docs/adr/status.json`). | verified | "merged" is accurate; ADR 0051/0052 remain partial, not complete. |
| C9 | C0 per-change target branch wired #1001, two-reviewer + root routing #1039, binding/nonce/replay hardening #1037; no shipped policy enables `c0_approval` (L32-34) | implementation/authority | current | `verify.py:1875` `_c0_per_change_errors` bound to repo/base/head/candidate/policy/epoch/paths/evidence + mandatory nonce store; `roles.py:153-166` C0 = 2 reviewers + root; #1037 tests; `tests/contract/authority/test_c0_standing_grant_guard.py:15-27` asserts no shipped policy has `c0_approval`/`c0_delegation`. | verified | #1045 added durable `FileNonceStore` (`root/c0_approval.py:51-70`) but is not named on the page; no live binding constructs `c0_approval` yet. |
| C10 | Policy allowlist includes `runner_capability.py` (L35) | policy | current | `policies/change-harness.policy.json:131,177` lists `src/change_harness/runner_capability.py`; also `hosts/environment_sync.py` and `hosts/github_admin.py`. | verified | — |
| C11 | ECS CI has 3 online runners; run `49956444437` passed test/test-311/ledger-integrity/quality/node-gate/service-authority/promotion-check (L36-38) | live/CI | current | `gh api .../actions/runners` 2026-12-17: `ecs-anolis-1/2/3` all `online`, labels `self-hosted/Linux/X64/ecs`; run `49956444437` (`ci`, `pull_request`, `success`, head `68221c12`) job list: all seven named jobs `success` on `ecs-anolis-1/2` (other jobs skipped). | verified | Run was a PR `ci` run, not a main-push run; wording "required-checks run passed on ECS" is accurate. |
| C12 | ECS CI operational on `ecs-anolis-1/2/3`; earlier checkout timeouts resolved/monitor-only; rapid main pushes cancel older `ci` runs via concurrency (L44-48) | ops/status | current | Live runners/run above; `ci.yml:14-16` concurrency group `ci-${{ github.ref }}`, `cancel-in-progress: true` (same main ref cancels prior run). Timeout history is not repo-verifiable; current run completed. | verified | "resolved/monitor-only" is a live-ops observation with no repo artifact; keep it as an ops note. |
| C13 | Phase 0 gates: C0Approval v2 partial (#1001/#1039/#1037; no shipped policy); remove `c0_delegation` pending; nonce replay store note; persistent lease/fencing + takeover/reconcile pending (L54-57) | implementation/status | current | C0 branch/routing/binding verified (C9); guard has no `c0_approval` policy; `_c0_delegation_errors` still exists (`verify.py:1999`) and is called (`:1630`); guard test asserts it stays (`test_c0_standing_grant_guard.py:44-49`); no `LEASE_ACQUIRED`/`lease_deadline`/fence runtime in `src/` (only pure `reconcile_landing` helper `merge_queue.py:1094`). | verified (stale nonce detail) | Nonce row says "target binding/nonce tests landed in #1037; production policy activation pending"; #1045 added durable `FileNonceStore` + tests before the #1044 sync. Update row. |
| C14 | Phase 0 gates: isolated test channel partial/D-15; root-pinned ledger key + default event signing pending; Decision/LandingReceipt DSSE wiring pending; R1 routing + candidate-tree permit pending; root-signed seat registry pending; independent security review gate pending/defer (L58-63) | implementation/status | current | D-15 residual confirmed (`docs/operations/r1/r1-readiness.md:41`, `docs/operations/gate/launch-gates.md:66`); ledger signing is optional CLI/script only, merge workflow `admission_cli consume` passes no ledger key; only v0.1 `receipt/v0.1` in `src/change_harness/verification/receipt.py:22-45`, no Decision/LandingReceipt symbols in `src/`; candidate tree supported in `permit.py:328-337` and optional `scripts/permit_issue.py:204` but `verdict.yml:884` issues permits without `--require-candidate-tree` (design-contract `:1077` says v0.1 still head-tree); only `root/seat-registry.example.json`, no signed registry and live repo variables contain only `CI_RUNNER_LABELS`; no review artifact/defer record in tree. | verified | Lease/fencing row understates existing pure `reconcile_landing` helper/tests; candidate-tree permit support exists behind an opt-in flag, not default enforcement. |
| C15 | Ordered TODO/ruleset/snapshot: ruleset requires verdict/root-approval + remove `always` bypass pending; stale pages `program-status.md` (2026-12-10) and `r1-readiness.md` (2026-12-08); completion snapshot (v1 draft no external adopter; R1 plan only; live 0%) (L87-110) | status/plan | current | Live ruleset `27826412` requires only `test`, `test-311`, `ledger-integrity` (strict false), `required_approving_review_count: 0`, bypass `User` `always`; `docs/program-status.md:22` "Last updated 2026-12-10"; `docs/operations/r1/r1-readiness.md:3` "2026-12-08 update"; `spec/public/README.md:29-30` no conformance/external adopter (D8 recommended); R1 checklist all inputs pending (`r1-execution-checklist.md:15-30`) and no root manifest/checkpoint/seat registry files; `root/authority.yaml:20-22` R0-only-preview; no verdict/root-approval required check. | verified | Live disabled workflows also match P1 item 2 (all non-ci workflows `disabled_manually`). |

## Findings

- The page is a candid working snapshot: its current-state claims match
  `5d98d0fd` and live repo settings, and it correctly avoids claiming live R1
  or live enforcement. No target/live overclaim.
- `C7` is a real page error: `ui-browser` / `ui-cross-browser` are push-only
  jobs in `ci.yml` (`if: github.event_name == 'push'`, `continue-on-error:
  true`); there is no `workflow_dispatch` trigger in `ci.yml`, so "push/manual"
  is inaccurate. The venv half is correct.
- `C13` nonce row is stale: #1045 added durable `FileNonceStore` with atomic
  `O_EXCL` consumption and tests (`src/change_harness/root/c0_approval.py:51-70`,
  `tests/unit/root/test_c0_approval.py:362+`) before #1044 synced the page.
  Production policy activation remains pending (no shipped policy declares
  `c0_approval`; `verify.py` requires an injected live binding with a nonce
  store and no production caller constructs it).
- `C14` wording is directionally right but understates partial code:
  `reconcile_landing` exists as a pure helper with tests
  (`merge_queue.py:1094`, `tests/unit/admission/test_landing.py:507-545`), and
  candidate-tree permits exist as an opt-in (`permit.py:328-337`,
  `permit_issue.py:204`) but are not enforced by default in `verdict.yml:884`.
- Incidental workflow-comment drift: `evidence.yml:19-25` still describes a
  hosted runner and "two self-hosted ECS machines" while runs-on is ECS label
  and three runners are online. This does not contradict the page; it should be
  cleaned up with the next CI change.
- `C4`/`C8`/`C11`/`C15` evidence is strong: 22 targeted tests pass, ADR 0050 is
  `shipped`, run `49956444437` jobs are all green on ECS, ruleset still lacks
  verdict/root-approval and retains the always `User` bypass.

## Proposed disposition

- `drift_type`: `sync-drift` for the push/manual wording and the stale nonce
  row; otherwise current-accurate.
- `design_disposition`: `keep-current` with small doc edits (fix L29 wording,
  update nonce row to cite #1045 durable store + still-pending production
  activation, update sync note; optionally note partial candidate-tree/reconcile
  helpers).
- `repair_target`: doc.
- `owner_decision`: yes for the page's own owner inputs (implementation owner,
  three root trustees, two C0 seats, one R1 reviewer, independent reviewer or
  explicit root defer) and D6/D8; no audit-level decision needed for the
  snapshot itself.
- Close verdict: **close as `keep-current` after two doc corrections**
  (`ui-browser` push-only wording; nonce row/#1045 sync). No source change is
  required by this report.
- Next action: doc owner fixes L3, L29, and L56; keep the rest as the current
  coordination snapshot. No source, existing-doc, or ledger edits from this
  task.
