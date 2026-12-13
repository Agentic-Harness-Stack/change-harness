# Page audit: docs/design/ui/testing.md

Base: `74b3f62` (current-main page; ledger `base_sha`)
Lifecycle: mixed (target test plan plus a dated current-gap audit)
Audit state: code-verified
Doc reader: kilo (page-first audit)
Code verifier: kilo (page-first audit)

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| U01 | Status: "测试计划（target）+ 当前差距审计，2026-12-10 … 本文不表示这些测试已存在或已通过；Playwright/axe-core 当前不在仓库/CI" (L3-5) | status | target/current | Status line explicit; the current-state half is stale (see U03-U08) | verified | Lifecycle label is explicit; the dated status is the problem. |
| U03 | "本次 local console 页面规格使用了一次性 Playwright smoke … 没有进入 package.json、CI 或仓库依赖" (L24-28) | evidence | historical | Historical claim; no committed artifact from that smoke. A permanent harness now exists at `tests/ui/` (`package.json`, `package-lock.json`, `playwright.config.ts`, `specs/`, `production/`) | contradicted | The one-off statement is historical but presented as current gap. |
| U04 | "Playwright | 仓库无 package.json/Node 测试依赖；CI workflows 未引用 Playwright" (L34) | dependency/CI | current | `tests/ui/package.json` pins `@playwright/test 1.66.0`; `.github/workflows/ci.yml:228-267` defines `ui-browser` and runs `npm ci`/`playwright install`/`npm test` | contradicted | Playwright is in repo and CI. |
| U05 | "Playwright browsers | 未安装/未缓存" (L35) | dependency | current | CI installs Chromium per run (`ci.yml:260-264`); browsers are not committed/cached, but the gap as stated ("cannot reproduce in CI") is false | contradicted | Reword to "not cached" if desired. |
| U06 | "axe-core / @axe-core/playwright | 无" (L37) | dependency | current | `tests/ui/package.json` has `@axe-core/playwright 4.14.1`; `tests/ui/specs/accessibility.spec.ts` runs strict serious/critical gate; production specs also run axe (`tests/ui/README.md:170-180`) | contradicted | Axe gate exists. |
| U07 | "console error 断言 | 无" (L38) | test coverage | current | `tests/ui/specs/console.spec.ts`; `tests/ui/README.md:85-87` lists "No console errors or page errors"; production specs assert console health | contradicted | Console assertions exist. |
| U08 | "对比度 token 检查 | 无 | Light `--faint` 4.24:1 未被发现" (L39) | test coverage | current | `tests/integration/ui/test_ui_a11y_static.py:27-38` computes contrast and asserts `#6b746e`/`#fafaf8 >= 4.5`; current local styles use `--faint: #6b746e` (`src/change_harness/local_ui/assets/styles.css:11,49`); prototype uses `#667069` | contradicted | Contrast check and token fix exist; 4.24 text is stale. |
| U09 | "视觉回归 baseline | 无" (L36) | test coverage | current | No `tests/ui/visual/` and no snapshot specs; Playwright config uses `screenshot: "only-on-failure"`, not visual assertions (`tests/ui/playwright.production.config.ts:25-27`) | verified | Still a real gap. |
| U10 | "真实 Remote UI 实例 | 未提供 … Remote 视觉与无障碍只能标记 unverified" (L40) | evidence | current | No live HTTPS/OAuth instance; `tests/ui/production/remote-console.spec.ts` uses a loopback fixture; `tests/ui/README.md:137-155` states the live-auth boundary | verified | Still true; do not conflate fixture rendering with live instance. |
| U11 | "可用性测试记录 | 无" (L41) | evidence | current | No usability test record found under `docs/design/ui/` or `tests/ui/`; validation.md only plans a walkthrough | verified | Still a gap. |
| U12 | "低于 4.5 … 目标值 #6b746e = 4.62:1" (L307-308) and gap row "Light faint 对比度 | open | token 改 #6b746e" (L412) | token/evidence | current | Current local token is already `#6b746e` and the static test requires it; prototype token is `#667069` | contradicted | The token change landed; gap row should be closed or retargeted to any remaining token pairs. |
| U13 | "CI 接入计划（未实施）… 当前 .github/workflows/ 没有 Playwright job" (L343-346) | CI | current | `ci.yml:228-267` has `ui-browser`, Node 24.13.1, Chromium, `npm test`; it is deliberately not a required check | contradicted | CI plan is implemented (with a different job/structure). |
| U14 | Target directory/tooling: `tests/ui/` with `specs/local-*.spec.ts`, `visual/`, `a11y/axe.spec.ts`; deps "建议，不在本任务安装" (L70-114) | plan/paths | target | `tests/ui/` exists but the structure differs: `specs/{overview,setup,evidence,mode,seats,console,accessibility}.spec.ts`, `production/{local-console,local-empty,remote-console}.spec.ts`; no `visual/`; deps are installed and pinned | contradicted | Plan was superseded by the shipped harness; update the target section or label it historical. |
| U16 | Exit criteria and gap register: Playwright absent, no axe, no visual baseline, no browser matrix, no Remote instance, no usability, faint contrast (L388-412) | status | current | Playwright/axe/console/contrast entries are stale; visual baseline, browser matrix (only Chromium), live Remote instance, usability remain open | contradicted | Gap register is mixed: three gaps closed, four remain. |
| U17 | Non-claims: "本文不表示 Playwright、视觉回归、axe-core 或可用性测试已经存在或通过" (L414-420) | status | current | Playwright/axe now exist and run in CI; visual regression/usability do not | contradicted | Non-claim is now partially false. |

## Findings

- `U04`-`U08`/`U12`/`U13`/`U16`/`U17`: the current-gap half of the page is substantially stale. A committed Playwright + axe harness exists at `tests/ui/` (pinned `@playwright/test 1.66.0`, `@axe-core/playwright 4.14.1`), CI runs it in the `ui-browser` job, console-error assertions exist, and a static contrast test enforces the fixed `#6b746e` token. The page still says Playwright/axe are absent and that CI has no Playwright job.
- `U09`/`U10`/`U11`: the remaining real gaps are visual regression baselines, a live HTTPS/OAuth Remote UI instance, usability testing, and the broader WebKit/Firefox/viewport matrix. These are correctly not implemented.
- `U03`/`U14`: the one-off smoke and proposed directory structure are historical. The shipped harness has a different layout (`specs/` + `production/`, no `visual/`) and installed dependencies; the page should label the old plan superseded rather than present it as the target.
- Cross-page: `docs/design/ui/local-console.md:20-31` also records the old one-off smoke and `[object Object]`/`null` implementation defects; those may now be fixed by #851, but that page is outside this audit unit.

## Proposed disposition

- `drift_type`: `doc-stale` (current-gap section) + `valid-unimplemented` (visual/usability/live Remote/matrix)
- `design_disposition`: rewrite §1.2/§11/§14/§15 to the shipped `tests/ui` + `ui-browser` state; keep only the four real open gaps; label the old plan as superseded.
- `repair_target`: doc (test plan and gap register)
- `owner_decision`: no for the stale-state correction; yes if visual regression/usability becomes a required release gate.
- Next action: update the current-state tables and gap register; keep `unverified` for live Remote and do not claim visual/usability coverage.

## Repair applied 2026-12-13T03:15Z

Doc-only repair applied: U03-U08/U12/U13/U14/U16/U17 now describe the shipped
`tests/ui/` Playwright + axe harness, the `ui-browser` CI job (deliberately not
required), the fixed `#6b746e` contrast token, and the actual directory layout;
the old one-off smoke and proposed layout are labeled historical/superseded.
U09/U10/U11 remain open (visual baseline, live Remote instance, usability, and
the broader browser/viewport matrix). No source, design, or ledger change.
