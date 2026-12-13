# Page audit: docs/design/ui/design-system.md

Base: `74b3f6244283726798a613248e4259de9bccce66`
Lifecycle: target (design spec based on a 2026-12-10 audit)
Audit state: code-verified
Doc reader: kilo (coverage-3)
Code verifier: kilo (same pass, read-only repo inspection)

Labeling: the header says "设计规范（target spec），基于 2026-12-10 的代码与
文档审计" and disclaims Remote/target-service production use (L3-6). The target
label is correct. The problem is that the page's "current" columns and its
canonical token/type decisions were overtaken by the UI v2 redesign and by
`docs/design/ui/product-system-v2/product-design-system.md` (2026-12-11). There
are now two target design systems that disagree.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "状态：设计规范（target spec），基于 2026-12-10 的代码与文档审计 ... 本文不宣称 Remote UI、target service 或任何 hosted 形态已生产可用。" (L3-6) | status | target | Page L3-6, L418-424; Remote UI still experimental (`docs/design/ui/remote-ui.md:3`) | verified | Correct non-production label. |
| C2 | Sources: local console `local-ui.md` + `index.html`/`styles.css`/`app.js`; Remote UI `final-control-plane-service.md §9` + `remote_ui/assets.py`/`web.py`; release channels; audit page (L10-18). | source/path | current | All named files exist; `final-control-plane-service.md` has a §9 (`grep` for the section heading succeeds) | verified | Sources exist, but their contents moved after the page was written. |
| C3 | Seven principles: evidence-first order; configured != verified != protected; one primary action; handoff beats hidden execution; local/remote one language; Chinese-first/i18n keys; accessibility by default (L27-40). | design principles | target | Page L27-40; v2 product system keeps evidence-first, one primary action, handoff, read-only, and accessibility (`product-system-v2/README.md:3-40`; `product-design-system.md:1-12`) | verified | Principles remain compatible with UI v2; the token/type implementation below does not. |
| C4 | All shared tokens use `--ch-*`, layered base -> semantic -> component; components may not use hex/magic spacing; current local uses `--bg`/`--surface` short names and Remote uses another short-name set; target maps both to `--ch-*` (L46-62). | token architecture | target | Page L46-62; `grep -c -- '--ch-'` returns 0 in both `src/change_harness/local_ui/assets/styles.css` and `services/control-plane/src/control_plane/remote_ui/assets.py`; UI v2's target design system uses `--bg`/`--surface`/`--accent` (`product-design-system.md:5-28`) | contradicted | The `--ch-*` target conflicts with the newer v2 target, which keeps short semantic names. |
| C5 | Canonical color table: Dark target `#0b0e0d` bg, `#111513` surface, `#3ecf8e` accent; Light target `#fafaf8`/`#ffffff`/`#0b7a52`; current local "same" and current Remote `#12171e`/`#f6f7f9`, blue `#7db4ff`/`#0b62d6` (L64-86). | token/values | target + current | Current local is light-first: `--bg: #f7f8f5`, `--surface: #ffffff`, `--accent: #0b7a52` (`styles.css:3-13,41-51`); current dark is `#101612`/`#161d18` (`styles.css:69-79`); current Remote uses `--bg: #f5f7f4`, `--accent: #0b7a52` (`remote_ui/assets.py:17-33`); v2 target uses `#f5f7f4`/`#ffffff`/`#0b7a52` (`product-design-system.md:5-28`) | contradicted | Both the "current" columns and the "canonical target" are stale against the UI v2 code/target. |
| C6 | Light `--faint` is currently `#717a74` at ~4.24:1 and must change to `#6b746e` at 4.62:1; target values are canonical (L88-91, L109-125). | contrast/token | current + target | Current Light `--faint` is `#6b746e` (`styles.css:11,49`); the static a11y test asserts `#6b746e` on `#fafaf8` >= 4.5 (`tests/integration/ui/test_ui_a11y_static.py:35-38`); v2's target `--faint` is `#7b877f`, not `#6b746e` (`product-design-system.md:18`) | contradicted | The old target fix is already current in the local console, and the newer v2 target uses a different value. |
| C7 | Typography: 15px default body, display 26-34px, h1 24, h2 22, h3 18, body-sm 14, sm 13, xs 12, micro 11; current local uses 15px base (L130-152); Remote has no base size and uses browser default 16px (L150-152). | typography | target + current | Current local root is `font-size: 14px` (`styles.css:33,144`); v2 target body is 14 and display 30-40 (`product-design-system.md:30-38`) | contradicted | 15px target and "current 15px" are both wrong at base; v2 chose 14px. |
| C8 | Spacing/radius/size: 4px base with 2/6/10 half-steps; radius 6/8/12/999; content 880px, header 1180px, drawer 430px, dialog 520px, control 24px, touch 44px; icon buttons 34x34 (L158-196). | tokens/dimensions | target + current | Current local uses `--radius-sm: 10px`, `--radius: 14px`, sidebar 240px, rail 292px (`styles.css:26-30`); v2 target uses 10/14/999 (`product-design-system.md:42-48`); current icon buttons are not defined by the old 34px rule | contradicted | Radius/geometry target conflicts with v2; current values are different. |
| C9 | Elevation/z/motion tokens and current motion: `#view` 160ms, toast 150ms, reduced-motion zeroes all animation/transition (`styles.css:1076,1000,1150`); target motion values 120/160/240/1800ms (L198-227). | motion/tokens | target + current | Current reduced-motion block exists (`styles.css:2215`); current toast is `styles.css:2131-2150`; the page's line refs (1076/1000/1150) are stale | verified | Behavior exists; target tokens are not implemented, and line refs need refresh. |
| C10 | Local component inventory uses `.topbar`, `.brand`, `#repo-switcher`, `.area-nav`, `.phase-head`, `.task`, `.table-wrap`, `.plan-grid`, `.reviewer-grid`, `#drawer`, `#add-repo-dialog`, `#theme` and lists their states (L233-264). | component/behavior | current | Current local shell uses `.sidebar`, `.contextbar`, `.area-nav`, `.table-wrap`, `.reviewer-grid`, `#drawer`, `#add-repo-dialog`, `#theme` (`index.html:18-110`; `styles.css:243-540`); `.topbar` is absent; accordion/aria/current/focus-trap behavior was added after the page was written | contradicted | Component inventory and "current" state are pre-v2. |
| C11 | "当前已具备的正确实现" list: skip link, `main tabindex`, global focus-visible, icon aria-label, drawer/dialog aria-modal, Esc + focus close, form error alert, toast live region (L266-270). | behavior/a11y | current | All exist (`index.html:13,90,118,127,146,151`; `styles.css` focus-visible/skip; `app.js:701-741,3100-3113`); the page omits that the drawers/dialog now also trap focus and set `inert` | verified | List is incomplete but not false; line refs are stale. |
| C12 | Remote component table: `header.site`, `nav.links` with underline-only focus, `facts`/`badges`/`table.config`, `lang="en"`, error page without focus, no skip link/focus-visible/aria-current (L274-292). | component/behavior | current | Current Remote UI is Chinese-first (`<html lang="zh-CN">`, `assets.py:1103`), has skip link/focus-visible/aria-current (`:154-171,407,1024,1111`), and uses `page_shell`/`tabs`/`status-pill` rather than the old `nav.links` description (`:1030-1040,1111`); error focus remains absent | contradicted | Most of the Remote "current gaps" were fixed by #810/#870. |
| C13 | Product state model: unconfigured / in_progress / pending_verification / protected / attention / self-hosted, with tones and primary actions; new states must enter the table before code/tests (L294-311). | state model | current + target | Current protection states match the five core names (`src/change_harness/hosts/protection.py:28-32`) and self-hosted is mapped in the local UI (`local_ui/api.py:1069-1080`); v2 target adds "暂不可用" and uses "配置中" (`product-design-system.md:78-88`) | verified | Core states match; the v2 target has one more state and different labels, so the table is not the sole canonical model. |
| C14 | Breakpoints: compact <600, tablet 600-879, laptop 880-1179, desktop >=1180; current implementations at 880/860/560px; target merges 860/880 (L359-385). | responsive | target + current | Current local media queries are `max-width: 1320px` and `max-width: 1040px` (`styles.css:2174,2190`); v2 IA says rail drops at ≤1320 and sidebar collapses at ≤1120 (`information-architecture.md:28-29`) | contradicted | Breakpoint table and current implementation are stale. |
| C15 | Interaction rules: one primary, hover has focus equivalent, 15s timeout, preview-token writes, terminal handoff, error redaction, theme persistence, no UI-only business state; acceptance checklist requires `--ch-*`, token contrast, all states, Local/Remote parity, four breakpoints, and Playwright/axe evidence (L387-424). | behavior/acceptance | target + current | Current code has 15s timeout (`app.js:483,498`), preview token (`local_ui/server.py:423-478`), theme `localStorage("ch_ui_theme")` (`app.js:3052,3069`), and reduced motion; `--ch-*` is absent; Playwright/axe now exists (`tests/ui/`), contrary to the acceptance note that tools are missing | verified | Behaviors largely exist; the token/breakpoint/acceptance premises conflict with UI v2 and the new test harness. |

## Findings

- The page is now a second, older design system. The newer
  `docs/design/ui/product-system-v2/product-design-system.md` (2026-12-11)
  defines `--bg`-style semantic tokens, light-first `#f5f7f4`, 14px body,
  10/14/999 radii, and a seven-state model. The audited page defines `--ch-*`,
  dark-first `#0b0e0d`, 15px body, 6/8/12 radii, and a six-state model. Both are
  target documents, so this is a target-vs-target conflict, not merely stale
  current state.
- The "current" columns are broadly wrong after #809/#851:
  - local is light-first, not dark-first; `--faint` is already `#6b746e`, not
    `#717a74`; base font is 14px, not 15px; the shell is sidebar/contextbar,
    not topbar; breakpoints are 1320/1040, not 880/860/560;
  - Remote uses the same green accent and Chinese-first shell as local, not a
    blue/system-ui/English shell; it now has skip link, focus-visible, and
    `aria-current` (`remote_ui/assets.py:154-171,407,1024,1103-1111`).
- `C4`/`C7`/`C8`/`C14`: the target token architecture, base font, radii, and
  breakpoints cannot be implemented as written without undoing the UI v2
  design. A reader cannot tell which document is canonical.
- `C15`: the acceptance checklist says Playwright/axe evidence is missing; at
  base `tests/ui/` provides it, so that premise is stale. The checklist also
  assumes `--ch-*` and four historical breakpoints.
- `C11`: the accessibility "current" list is still true but incomplete; the
  current shell also has focus trap/inert and state ARIA, which the page does
  not credit because it was written before #809.
- Design/implementation conflict: C4-C8, C10, C12, C14. C9/C13/C15 are mixed:
  behavior exists, but token/state/acceptance details are stale.
- Target claims correctly not implemented: the `--ch-*` token layer and the
  old target values are not implemented; that is not a defect if the page is
  marked historical. It is a defect while it is presented as canonical.

## Proposed disposition

- `drift_type`: `design-conflict` + `sync-drift` (two target design systems;
  current columns stale against UI v2).
- `design_disposition`: supersede or merge. Mark this page historical/superseded
  by `product-system-v2/product-design-system.md` plus the current UI v2 code,
  or rewrite it as the single canonical design system and remove the v2
  duplicate. Do not leave both pages as "canonical target".
- `repair_target`: doc. No implementation should follow the `--ch-*`/dark-first
  15px target until the owner picks the canonical system.
- `owner_decision`: yes. This is a product/design ownership decision: which
  token set, base size, radius scale, and state model are canonical.
- Next action: owner/design chooses one design system; then either mark this
  page superseded (with a link) or update it against `styles.css`/`assets.py`
  and delete the conflicting values from the other document. Until then, do not
  cite this page's target values as implementation requirements.
