# Page audit: docs/design/ui/local-console.md

Base: `74b3f62` (current-main coverage; page `base_sha`)
Lifecycle: mixed/current v1 UI specification (ledger says target)
Audit state: code-verified
Doc reader: Kilo (current-main coverage)
Code verifier: Kilo (current-main coverage)
Evidence: full page read; current `local_ui` shell/assets/API; local UI tests;
production Playwright specs; v2 IA/page specs at `74b3f62`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "状态：设计基线（spec），对应实现 `src/change_harness/local_ui/`，2026-12-10 核对 ... 单用户、单机、loopback-only 的 v1 本机控制台。" (L3-L5) | status/scope | current | The source tree exists and is loopback-only, but the implementation is now the v2 shell; the page predates #851/#875. | verified (source) / stale (state) | Reclassify as mixed/current or historical v1 spec. |
| C02 | The page covers six surfaces (Overview, Setup, Evidence, Protection, Workspace, Empty) and reports Playwright checks at 1440x900 and 390x844 with zero console errors. (L10-L28) | coverage/evidence | current | Current UI has five routed areas: `概览/接入/证据/信任与权限/实例运维` (`app.js:21-27,614-620`); production Playwright checks 1440 and 1280, not 390 (`tests/ui/production/local-console.spec.ts:104-110`), with a 1440x1024 default (`tests/ui/playwright.config.ts:26-33`). | contradicted | Two more surfaces shipped; the stated visual evidence is no longer the current suite. |
| C03 | Shell: brand, topbar repo switcher, top actions, area nav, single main max-width 880, drawer, dialog, toast. (L46-L57) | layout | current | Current `index.html:19-80` is a sidebar (240px) + contextbar + workbench + context rail (292px) shell; `.main`/workbench max-width is 960 (`styles.css:711-724`). There is no topbar shell. | contradicted | The v2 shell replaced the v1 topbar layout. |
| C04 | Navigation: `#/r/{repo_id}` Overview, `/setup`, `/evidence`; legacy hashes (`home`, `status`, `admissions`, `readiness`, `trust`, `config`) redirect; unknown repo falls back to Workspace. (L59-L66) | routing | current | Current parser maps `home/status/admissions/readiness/config` (`app.js:637-652`); `trust` is now a real area, not a legacy redirect. Unknown repo still falls back (`app.js:2940-2946`). | contradicted | `trust` moved from legacy to a real page; the rest is close. |
| C05 | Global state labels: `unconfigured`=未接入, `in_progress`=接入中, `protected`=已受保护, `attention`=需处理, `pending_verification`=待验证, `self-hosted`=部署实例. (L68-L78) | state labels | current | Current labels are 未配置/配置中/保护已生效/需要处理/待验证/维护者实例 (`app.js:4-10`). | contradicted | All six labels drifted. |
| C06 | One primary action per page; sensitive writes are previewed/confirmed; Esc closes dialogs/drawers and restores focus; skip link and keyboard order are defined. (L86-L92, L103-L119) | interaction/a11y | current | Current code has one primary per state, preview tokens for scaffold, skip link, focus trap, and restored focus (`app.js:90-128,700-748`; `test_ui_a11y_static.py:33-63`). The exact keyboard order in the page is stale because the shell changed. | verified (partial) | Behavior is present; the specified sequence no longer matches. |
| C07 | Overview: page head, repo head, hero, `接下来` three ordered steps, `保护依据` three fixed rows (canary/required check/root). (L137-L154) | layout/copy | current | Current Overview is hero + up to three blockers + three evidence summary cards + context rail (`app.js:855-1040`); `接下来` and `保护依据` were removed. | contradicted | Structure changed with the v2 shell. |
| C08 | Primary action table: unconfigured=开始接入, in_progress=继续接入, pending=运行保护检查, protected=查看保护详情, attention=修复问题, self-hosted=查看帮助. (L156-L169) | behavior/mapping | current | `api._overview_action` returns exactly those labels/targets (`src/change_harness/local_ui/api.py:1005-1018`); the current UI overrides self-hosted to 查看实例运维 (`app.js:862-866`). | verified | API matches; self-hosted UI target differs. |
| C09 | Overview data contract: `change-harness/overview/v0.1` with `repo`, `state`, `display_state`, `state_line`, `primary_action`, `steps[3]`, `basis[3]`, `last_checked`, `protection`, `status`, `read_only`, `generated_at`. (L204-L223) | API/schema | current | `build_overview` returns those fields, including `steps` and `basis` (`api.py:1063-1140`). The current UI does not render `steps` or `basis`. | verified | Contract exists; UI field use is stale. |
| C10 | Setup: four phases with `准备/身份与访问/Root 与密钥/验证`, reviewer three-seat card, R3 card, adoption card; one primary current-task action. (L273-L304, L306-L317) | layout/copy | current | API phases are still `准备/身份与访问/Root 与密钥/验证` (`api.py:1427-1431`), but the UI overrides stepper titles to `准备/身份与凭据/Root 与评审/验证` (`app.js:28-35,1411`) and uses a stepper with one visible panel (`tests/ui/production/local-console.spec.ts:39-52`). The reviewer heading is `评审席位（Reviewer）`. | contradicted | Phase copy and accordion/stepper structure changed. |
| C11 | Setup data contract: `setup/v0.1` phases, classification, reconcile, would_write, reviewers, protection, refresh_command, safe_actions; scaffold preview/write endpoints and token TTL. (L342-L378) | API/schema | current | `build_setup` returns those fields (`api.py:1433-1493`); server registers `actions/scaffold` and workspace writes (`server.py:69-74,291-301`); preview tests exist (`tests/integration/ui/test_ui_preview.py:166-280`). | verified | API contract still matches. |
| C12 | Evidence: three summaries in fixed order, drawers for admissions/readiness/trust, one row should be primary in the target. (L407-L516) | layout/behavior | current | Current Evidence has three summary cards, filters, a table, and the three drawers (`app.js:1880-2085`); all summary `查看` controls are still links/ghosts, not one primary (`:1910-1926`). | contradicted (partial) | Drawers/order remain; the page's layout and primary-action gap are stale. |
| C13 | Protection: no independent route; details render through Overview/Evidence drawers via `GET /api/v1/repos/{id}/protection`; seven required checks; snapshot is local observation, not authorization. (L520-L637) | surface/schema | current | Server exposes the protection section (`server.py:234-235`); `protection/v0.1` builds seven checks (`api.py:960-1000`); no `#/protection` route exists. | verified | Still accurate. |
| C14 | Workspace: repo switcher and workspace table; add/prune/forget endpoints; registry outside checkout, atomic/0600; `workspace-view/v0.1` with `network:false`. (L641-L777) | API/behavior | current | Server registers workspace add/active/prune/forget (`server.py:291-301`); `workspace-view/v0.1` returns `repository_read_only`, `workspace_registry_writable`, `network:false` (`api.py:610-620`); workspace unit tests cover quarantine/registry. | verified | Contract remains accurate. |
| C15 | Test map: server/UI integration tests, preview tests, R3 tests, workspace unit tests; Playwright was run at desktop/mobile in this round. (L893-L933) | evidence/tests | current | Most named tests exist (`test_ui_server.py:539-789`, `test_ui_preview.py`, `test_ui_r3.py`, `test_workspace_*`). A production Playwright suite now exists and asserts 1440/1280 only (`tests/ui/production/local-console.spec.ts:104-110`); no mobile test. | contradicted | The test inventory is incomplete and the mobile evidence is obsolete. |

## Findings

- The page is a v1 specification, but the shipped local console is the v2 shell
  (#851) with the v2 labels/titles (#875/#920). `C02`/`C03`/`C05`/`C07`/`C10`/
  `C12` are the concrete contradictions. The API contracts (`C09`, `C11`,
  `C13`, `C14`) and most tests still hold, so this is not a wholesale rewrite.
- `C02`/`C15`: the page claims a 1440x900 + 390x844 Playwright pass. The current
  production suite covers 1440x1024 and 1280 only, matching the v2 desktop-only
  decision (`product-system-v2/README.md:20-21`). Mobile behavior is no longer a
  supported target.
- `C04`: `trust` is now a real area, not a legacy hash. The page's route table
  also omits the shipped `#/help` route and the `#/r/{id}/operations` area.
- `C06`: the interaction/a11y baseline is mostly present, but the page's exact
  keyboard order is tied to the old topbar shell; use the v2 shell and tests.
- `C10` contains a design conflict that predates this page: it requires three
  reviewer seats, while D40 says R1 has one seat and rejects a universal
  three-seat rule (`design-decision-register.md:56`). The current UI and CLI
  happen to require three, so the page matches current code but not the decided
  target. Do not resolve this by editing only this page.
- The page's own "non-goal" (no persistent three-column layout, no Trust/
  Operations) is contradicted by the shipped sidebar + context rail and the
  Trust/Operations pages.
- Target claim that is still correct: the local console does not read GitHub
  tokens, does not merge, and the protection snapshot is a local observation,
  not a signature or authorization.

## Dependencies

- Current UI: `src/change_harness/local_ui/assets/index.html`, `app.js`,
  `styles.css`; API: `src/change_harness/local_ui/api.py`, `server.py`,
  `workspace.py`.
- Tests: `tests/integration/ui/*`, `tests/unit/test_local_ui_workspace*.py`,
  `tests/ui/production/local-console.spec.ts`.
- Successor target: `docs/design/ui/product-system-v2/information-architecture.md`
  and `page-specs.md`; these describe the v2 shell and page set.

## Proposed disposition

- `drift_type`: sync-drift (v1 spec vs shipped v2 shell), with a design conflict
  on reviewer seat count that is owned elsewhere.
- `design_disposition`: mark this page as the v1 historical/baseline spec and
  point to the v2 IA/page specs, or update it to the v2 shell and labels. Keep
  the API contracts that still match.
- `repair_target`: doc.
- `owner_decision`: yes.
- Owner decisions: Product/UX chooses whether v1 is historical or is updated;
  Admission owns the three-seat vs D40 conflict. No source edit is proposed by
  this audit.
- Next action: add a dated supersession/status note; update the shell, labels,
  route table, and test inventory if the page remains current.
