# Page audit: docs/design/ui/content-local.md

Base: `74b3f62` (current-main coverage; page `base_sha`)
Lifecycle: mixed/current copy baseline (ledger says target)
Audit state: code-verified
Doc reader: Kilo (current-main coverage)
Code verifier: Kilo (current-main coverage)
Evidence: full page read; current local UI `app.js`, `index.html`, `styles.css`;
local UI tests and production Playwright specs; v2 IA/design system at `74b3f62`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "本文是 `ch ui` v1 的文案矩阵与术语表 ... 事实来源：`app.js`、`index.html`、`api.py`、`workspace.py` 以及 `tests/integration/ui/*`。2026-12-10 核对。" (L3-L6) | status/source | current | All named files exist, but the page predates the v2 shell and copy changes (#851, #875); it is not a target page and the ledger lifecycle is wrong. | verified (source) / stale (state) | Reclassify as mixed/current, not target. |
| C02 | Primary language is Simplified Chinese; technical terms (Change Harness, root, App, admission, environment, required check, canary, ledger, permit, verdict, R0/R1/R3/C0, `ch`) stay English. (L10-L13) | language | current | `index.html:1` is `lang="zh-CN"`; `app.js` labels retain these identifiers. | verified | Still true. |
| C03 | Tone is factual, restrained, actionable; no "safe", "guaranteed", "100%", "production ready"; do not call a local snapshot "signed authorization". (L14-L21) | content rule | current | Current copy follows the rule; the protection drawer says the snapshot is a local observation, not a signature (`app.js:751-775`). | verified | Rule is reflected in code. |
| C04 | Terminology table: local console, repo, workspace, repo switcher, Overview, Setup, Evidence, Protection, protection snapshot, unconfigured/in-progress/pending/protected/attention/self-hosted, verdict, permit, ledger, trust, credential, observed_at, read-only. (L25-L52) | terminology | current | Core terms exist, but the state words do not: current `STATE_LABELS` are `未配置/配置中/保护已生效/需要处理/待验证/维护者实例` (`app.js:4-10`). | contradicted | The glossary's state column is v1 copy. |
| C05 | `STATE_LABELS`: `unconfigured`=未接入, `in_progress`=接入中, `protected`=已受保护, `attention`=需处理, `pending_verification`=待验证, `self-hosted`=部署实例. (L56-L65) | state labels | current | Current labels are 未配置/配置中/保护已生效/需要处理/待验证/维护者实例 (`app.js:4-10`). | contradicted | Six of six labels drifted. |
| C06 | `CHECK_LABELS`: config=基础配置, apps=两个 App, environment=environment 与密钥, root=Root 与签名, rules=required check, canary_positive=正 canary, canary_negative=反 canary. (L67-L77) | check labels | current | Matches `app.js:40-48`. | verified | — |
| C07 | Task/phase labels: `done`=已完成, `doing`=进行中, `todo`=待开始, `needs_operator`=待操作员, `blocked`=受阻, `pending_verification`=待验证; phase status aggregates the same way. (L80-L91) | task labels | current | `phaseBadge`/`phaseStatusText` use 待开始 for `todo` (`app.js:332-341`), but `taskBadge` uses `needs_operator`=需操作 and `todo`=待完成 (`:343-356`). | contradicted | Two task labels differ; the aggregate rule itself is unchanged. |
| C08 | Reviewer state labels: ready=已就绪, identity_pending=待公钥, test_pending=待测试, test_failed=测试失败, registry_pending=待 root 签名, canary_pending=待 live canary, canary_failed=canary 失败, blocked=受阻, other=未配置. (L93-L105) | reviewer labels | current | Matches `app.js:1174-1186`. | verified | — |
| C09 | Event labels: MERGED=已合并, CONSUMED=已消费, FAILED=失败, REFUSED=已拒绝, ALLOW=允许, BLOCK=阻止. (L107-L116) | event labels | current | Matches `app.js:2761-2764`. | verified | — |
| C10 | R3 labels: `required_check`=required check, `canary`=canary; other keys listed. (L118-L135) | R3 labels | current | Current `R3_CHECK_LABELS` uses `required_check`=必需检查 and `canary`=Canary 验证 (`app.js:49-64`). | contradicted | Two labels drifted; the rest mostly match. |
| C11 | Global controls: skip link `跳到主要内容`; switcher aria `切换仓库`; add `添加仓库`; all repos `全部仓库`; help `帮助`; theme `切换明暗主题`; area nav `概览/接入/证据`; drawer close `关闭详情`; copy `复制/已复制`; theme key `ch_ui_theme`; token key `ch_ui_token`. (L146-L168) | UI copy | current | Current shell has skip link, switcher, add, all-repos, token/theme keys, but help is `帮助与术语`, theme is `切换主题`, and the area nav has five entries including `信任与权限` and `实例运维` (`index.html:13,33,47-73`; `app.js:21-27`). | contradicted | Controls changed with the v2 shell; keys remain accurate. |
| C12 | Overview matrix: title `仓库状态`; state copy for unconfigured/in-progress/attention/protected/pending/self-hosted; `接下来` three steps; `保护依据` three fixed rows. (L170-L195) | page copy/layout | current | Current page title is `仓库保护状态` (`app.js:1070-1072`); the page renders a status hero, up to three blockers, and a three-card evidence summary (`app.js:855-1040`) — there is no `接下来` or `保护依据` section. | contradicted | Structure and copy both drifted. |
| C13 | Setup matrix: title `接入这个仓库`; phases `准备/身份与访问/Root 与密钥/验证`; `Reviewer 三席`; R3 readiness card; adoption plan card; safety notice. (L197-L248) | page copy/layout | current | Current page title is `仓库接入` and the stepper titles are `准备/身份与凭据/Root 与评审/验证` (`app.js:28-35,1411`); the reviewer card heading is `评审席位（Reviewer）` (`:1207,2353`). R3/adoption/safety cards still exist. | contradicted | Phase and reviewer labels changed; structure is a stepper, not four accordions. |
| C14 | Evidence matrix: title `能不能信`; three summaries `裁决/就绪/信任`; drawers `裁决与账本/就绪检查/信任与凭据`. (L250-L269) | page copy | current | Current title is `证据与验证` (`app.js:1968`); summary cards and the three drawers remain (`:1910-1926,1988-2100`). | contradicted | Title and surrounding layout changed; drawer labels still match. |
| C15 | Known defects (2026-12-10): reviewer card `[object Object]` at `app.js:674-678`; isolated `null`; Overview basis drawer falls back to English ids; three generic `查看` buttons; mobile buttons ~34px. (L403-L417) | defect list | current | `[object Object]` and isolated-null paths are fixed: `el`/`append` skip null and use `text` (`app.js:90-128`), the reviewer card uses `text` (`:1195-1246`), and `test_ui_a11y_static.py:63` asserts no appended null children. `showCheckDetail` is now unused (`app.js:751`), so the basis-title defect is unreachable. Three `查看` buttons remain on the Evidence summary cards (`:1910-1926`). Buttons are still 34px (`styles.css:1740-1746`), but the v2 target is desktop-only (1280 minimum), so the mobile defect is out of target scope. | contradicted | The defect list is partly fixed and partly obsolete; regenerate it from the current UI. |

## Findings

- The main finding is lifecycle, not one label: the page is a current/mixed copy
  baseline, but the ledger classifies it as target. The shipped UI is now the v2
  shell (`index.html:19-80`, `app.js:4-35`), while this page still describes the
  v1 topbar shell and v1 words. This is sync-drift, not an unimplemented target.
- `C05`/`C11`/`C12`/`C13`/`C14` show a coherent v1 copy set that no longer exists:
  state words, page titles, phase names, reviewer heading, and the Overview/
  Setup/Evidence structures all changed. The page's own maintenance rule says
  copy changes must update this matrix; that did not happen in #851/#875.
- `C15` is stale. The two rendering defects were fixed, the drawer-title defect
  is unreachable, the three generic `查看` buttons survive on Evidence, and the
  34px mobile issue conflicts with the v2 desktop-only direction. Do not cite
  the old list as current defects.
- `C06`/`C08`/`C09` are still accurate; the check, reviewer, and event
  vocabularies are stable.
- Cross-page: `local-console.md` still describes the same v1 shell and labels,
  while `product-system-v2/information-architecture.md:89-98` now uses the
  current state words. The v2 target is the better source for current labels,
  but it is itself labelled target.
- No secret/path/token leakage in the current local UI copy inspected.

## Dependencies

- Copy source of truth in code: `src/change_harness/local_ui/assets/app.js`,
  `index.html`, `styles.css`; API text localization is in `app.js:2776-2890`.
- Current UI tests: `tests/integration/ui/test_ui_server.py`,
  `tests/integration/ui/test_ui_a11y_static.py`,
  `tests/ui/production/local-console.spec.ts` (1440/1280, real API).
- The v2 target labels are in
  `docs/design/ui/product-system-v2/information-architecture.md` and
  `product-design-system.md`.

## Proposed disposition

- `drift_type`: sync-drift (current copy baseline vs shipped v2 UI).
- `design_disposition`: update the copy matrix from the current `app.js`/v2
  target, or explicitly freeze this page as a v1 historical copy baseline.
- `repair_target`: doc.
- `owner_decision`: yes.
- Owner decisions: Product/UX decides whether the v1 copy baseline is retained
  as history or updated to v2; if updated, the state/page/phase tables and the
  known-defect list are regenerated. No source edit is proposed by this audit.
- Next action: correct the ledger lifecycle label, then update or freeze the
  page. Do not use the old mobile defect list against the desktop-only v2 target.
