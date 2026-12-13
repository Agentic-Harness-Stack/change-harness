# Page audit: docs/design/ui/accessibility.md

Base: `74b3f6244283726798a613248e4259de9bccce66`
Lifecycle: mixed (WCAG 2.2 AA target + current gap audit of two UI surfaces)
Audit state: code-verified
Doc reader: kilo (coverage-3)
Code verifier: kilo (same pass, read-only repo inspection)

Labeling: the header says WCAG 2.2 AA target + gap list, 2026-12-10, and does
not claim conformance or Remote UI production support (L3-6). That label is
correct. The problem is the "current" half: the local console and Remote UI were
redesigned after 2026-12-10 (#809, #810, #851, #870), and many gaps the page
lists are now fixed. The page's line references point at the pre-redesign files.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "状态：WCAG 2.2 AA 目标规范与差距清单（target + audit），2026-12-10 ... 本文不宣称已通过 WCAG 2.2 AA，也不宣称 Remote UI 已生产可用。" (L3-6) | status | target/audit | Page L3-6, L313-319; remote UI is still experimental (`docs/design/ui/remote-ui.md:3`) | verified | Correct non-claim. |
| C2 | Coverage: local console `src/change_harness/local_ui/assets/` and experimental Remote UI `services/control-plane/src/control_plane/remote_ui/` (L4-5). | path/scope | current | Both directories exist; local assets are `index.html`/`styles.css`/`app.js`; remote UI is `assets.py`/`web.py` | verified | Paths resolve. |
| C3 | Existing foundations: `lang="zh-CN"`, skip link, global `:focus-visible`, `main tabindex="-1"`, icon-button `aria-label`, drawer/dialog `aria-modal` + Esc, form error `role="alert"`, toast live region, reduced-motion zeroing, table `th scope` (L10-14). | behavior/a11y | current | `src/change_harness/local_ui/assets/index.html:2` (`lang`), `:13` (skip), `:90` (`main tabindex`), `:118,127` (`aria-modal`), `:146` (`role=alert`), `:151` (toast); `styles.css:223` (skip), `styles.css:2215` (reduced motion); `app.js:3100-3113` (Esc/trap); `app.js:380-389` (table `th scope`) | verified | Features exist; line numbers in the page are stale. |
| C4 | Gap 1: drawer and add-repo dialog have no focus trap; background is not `inert`; focus restore exists only for add-repo (L18-19). | behavior/a11y | current | Current `openDrawer` saves/restores focus and sets shell inert (`app.js:726-741`); `openAddRepo` does the same (`:2997-3011`); both have `trapFocus` handlers (`:3100-3101`); static test `tests/integration/ui/test_ui_a11y_static.py:52-60` asserts trap/inert/restore | contradicted | Fixed by the UI redesign. |
| C5 | Gap 2: the four-phase accordion uses `<button>` but has no `aria-expanded`/`aria-controls` (L20-21). | behavior/a11y | current | `app.js:1445-1449` sets `aria-expanded` and `aria-controls`; `tests/integration/ui/test_ui_a11y_static.py:37-42` asserts both | contradicted | Fixed. |
| C6 | Gap 3: area navigation uses only `.active`, no `aria-current` (L22). | behavior/a11y | current | `app.js:624-632` sets/removes `aria-current="page"`; `tests/integration/ui/test_ui_a11y_static.py:44-47` asserts it | contradicted | Fixed. |
| C7 | Gap 4: route changes and async loads have no live region or title-focus management (L23-24). | behavior/a11y | current | `route()` has no focus/live-region call (`app.js:2927-3000`); `hashchange` closes the drawer and routes (`:3121-3123`); no `aria-live` outside `#toast` (`index.html:151`) | verified | Still open. |
| C8 | Gap 5: Light `--faint: #717a74` on `#fafaf8` is ~4.24:1, below 4.5:1, and is used at 12px (L25-26). | contrast/a11y | current | Current Light `--faint` is `#6b746e` (`src/change_harness/local_ui/assets/styles.css:11,49`); the static test asserts `#6b746e` on `#fafaf8` >= 4.5 and expects two occurrences (`tests/integration/ui/test_ui_a11y_static.py:35-38`); current base background is `#f7f8f5`, not `#fafaf8` | contradicted | Fixed; the page's target color is already current. |
| C9 | Gap 6: theme toggle has no `aria-pressed`, label does not change with state (L27). | behavior/a11y | current | `app.js:3057-3064` sets `aria-pressed` and a state-dependent title; `tests/integration/ui/test_ui_a11y_static.py:49-51` asserts it | contradicted | Fixed. |
| C10 | Gap 7: `.table-wrap` horizontal scroll container is not keyboard-focusable and has no accessible name (L28). | behavior/a11y | current | `app.js:389` creates `<div class="table-wrap">` with no `tabindex`, `role`, or `aria-label`; no other code adds them | verified | Still open. |
| C11 | Gap 8: fatal error container is `role="alert"` but focus does not move to the error (L29). | behavior/a11y | current | `setFatal` sets `hidden=false` and replaces children but never focuses (`app.js:419-421`); `#fatal` is inside `main` (`index.html:91`) | verified | Still open. |
| C12 | Gap 9: Remote UI has no skip link, no explicit `:focus-visible`, no `aria-current`; error page does not move focus (L30-31). | behavior/a11y | current | Remote now has skip link and `:focus-visible` (`remote_ui/assets.py:154-171`), `aria-current` (`:1024`, `:407`), and `lang="zh-CN"` + skip link in the page shell (`:1103-1111`); no error-focus handling found | contradicted | Three of four items are fixed (#810/#870); error focus remains target. |
| C13 | Gap 10: repository/CI has no Playwright or axe-core, so the gaps have no browser-level regression gate (L32-33; section 9.1 "当前缺失" L263-271; section 2 "Playwright/axe 未安装" L43-45). | test/tooling | current | `tests/ui/` contains Playwright + axe-core (`tests/ui/README.md:1-12`, `package.json`, `playwright.config.ts`, `specs/accessibility.spec.ts`, production specs); CI runs the `ui-browser` job (`.github/workflows/ci.yml:244-265`); static a11y tests exist (`tests/integration/ui/test_ui_a11y_static.py`) | contradicted | The repository now has a browser harness; the page's gap 10 and "not installed" statements are stale. |
| C14 | Target: change Light `--faint` to `#6b746e` (4.62:1); if `#717a74` remains, use only for large text, not `.task-detail` 12px (L89-90). Theme persists in `localStorage("ch_ui_theme")` (`app.js:1479`); `color-scheme` is declared in `index.html:6` and Remote `assets.py:22` (L96-100). | contrast/theme | target | `#6b746e` is already current (`styles.css:11,49`) and the test passes; theme key is now at `app.js:3052,3069`; local `color-scheme` is `index.html:6`; Remote uses `color-scheme` in its stylesheet (`assets.py:18-19`), not `:22` | verified | Target color is implemented; code line references need refresh. |
| C15 | Observation limits/acceptance: no running Remote UI instance, no real screen-reader session; "现状" is DOM/CSS static audit; browser behavior is unverified (L43-45, L313-317); the acceptance checklist is unchecked (L303-311). | status/acceptance | current | Remote UI remains experimental/no live instance (`docs/design/ui/remote-ui.md:3,247-249`); no manual screen-reader record found; the page's checklist is unchecked | verified | The no-live-instance and manual-session limits hold; only the Playwright/axe absence is wrong (C13). |

## Findings

- `C4`, `C5`, `C6`, `C8`, `C9`: the local-console gaps the page treats as
  current were fixed by #809/#851 and are now regression-tested by
  `tests/integration/ui/test_ui_a11y_static.py`. The page's "current" section is
  therefore a historical audit, not a description of base `74b3f62`.
- `C12`: the Remote UI gaps were fixed by #810 and #870: skip link, focus
  visible, `aria-current`, and `lang="zh-CN"` now exist
  (`remote_ui/assets.py:154-171,407,1024,1103-1111`). The only surviving item
  from the list is moving focus on an error page.
- `C13`: the "no Playwright/axe" claim is false at base. `tests/ui/` is a
  self-contained Playwright + axe harness for the prototype, the real local
  console, and the real Remote UI; CI runs it as a non-required `ui-browser`
  job. That changes the status of gap 10 from "missing gate" to "gate exists but
  is not required".
- Remaining local gaps confirmed at base: no route/live-region announcement
  (`C7`), no accessible name/focus target on `.table-wrap` (`C10`), no
  fatal-error focus (`C11`), drawer title is still `<strong>` not a heading
  (`index.html:120`), and the add-repo error is not linked to its input with
  `aria-describedby`/`aria-invalid` (`index.html:127-146`).
- `C8`/`C14`: the target contrast fix is already in the code. The page should
  move `#6b746e` from "target/action" to "current" and remove the `#717a74`
  gap unless a cached/older asset still serves it.
- `C15`: the no-live-Remote-instance and no-manual-screen-reader limits still
  hold; those statements should not be deleted when the stale gap list is
  corrected.
- Design/implementation conflict: the page's current section conflicts with
  implementation for C4-C6, C8-C9, C12-C13. There is no conflict in the target
  WCAG 2.2 AA requirements or the non-conformance disclaimer.

## Proposed disposition

- `drift_type`: `sync-drift` (current gap audit vs the redesigned UI and the
  new browser harness). The target spec is still useful and is not superseded.
- `design_disposition`: update the page, do not retire it. Refresh section 1's
  gap list and line references against UI v2; mark fixed items as fixed; keep
  the remaining gaps (route/live region, table-wrap focus/name, fatal focus,
  drawer heading, form error association, Remote error focus). Replace "no
  Playwright/axe" with "tests/ui exists; `ui-browser` is not a required check".
- `repair_target`: doc (primary). Implementation repairs for the remaining
  local/Remote gaps can follow, but the page must stop calling fixed items
  current.
- `owner_decision`: no. The remaining fixes are local UI/accessibility work;
  the required-check status of `ui-browser` is a CI/owner policy question but
  does not change the page claim.
- Next action: re-audit against the current UI v2 markup and tests, update the
  WCAG table statuses, move `#6b746e` to current, and open implementation
  follow-ups for the five remaining local gaps plus Remote error focus.
