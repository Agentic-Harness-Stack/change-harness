# UI v2 Productization Audit

Date: 2026-12-25

## Change policy during productization

- **Freeze**: no new cards, panels, forms, or status readouts are added to a
  primary Local/Remote screen while productization is open. A new surface
  requires a design decision in this document, a component/state entry in
  `component-state-spec.md`, and production Playwright + axe coverage.
- **Allowed without new design**: copy corrections, removing duplication,
  progressive disclosure, accessibility fixes, token alignment, and truthful
  validation updates.
- **Review requirement**: any UI PR touching a primary screen must show a
  before/after screen or DOM summary and updated validation evidence.

## Why this audit exists

UI v2 passed many engineering checks (state contracts, axe, overflow, production browser coverage), but those checks did not prove the UI felt like a finished product. This audit restarts from the user's experience and treats the current Local and Remote consoles as an **engineering console with a complete skeleton**, not as an accepted product UI.

Evidence used:

- Captured real Local Console pages at 1440×1024 from the `configured` fixture:
  - Overview
  - Setup: Prepare / Identity / Root / Verify
  - Evidence, Trust, Operations
- Read the rendered DOM, copy, action hierarchy, and page dimensions before/after changes.
- Compared with the product goal: in 10 seconds a user must answer **“是否受保护 / 为什么 / 下一步”**.

## What is wrong today

### 1. Overview answers the question twice (or three times)

- The top context bar, the page title (`仓库保护状态`), the repository header, and the status hero all repeat repository/status information.
- A right-rail “下一步” card repeated the hero action; three identical “处理” buttons repeated the hero CTA.
- The `.context-rail` was mounted outside `.main`, but the inner `.overview-grid` still reserved an empty rail column. At 1440px this left a large blank gap and squeezed the primary content to roughly 520px.

### 2. Setup is functionally complete but product-heavy

- The vertical stepper consumed ~210px of the main column, leaving the actual step content ~650px wide on a 1440px desktop.
- Prepare filled 2829px of vertical scroll at 1440×1024: progress summary, step action, existing-config card, branch input, verification configuration, check list, repair actions, verification rows, advanced details, task checklist, recheck panel, and optional candidate generator all appear in one pass.
- Identity was ~2440px tall: duplicate policy paragraphs, repeated per-App platform warnings, long inline permission lines, and a large C0 card.
- The `R1/R2` admission warning appeared at the top of every Setup step, although it only matters during Verify.
- Root showed an unavailable root-approval inbox card before any Root layout existed.

### 3. Internal terminology is still visible

Examples from the live screens: `C0 审批方式`, `R1 / R2`, `admission 环境`, `reviewer`, `checks:write`, `verdict`, `triple`, `root trustee`, `Reviewer 部署`, `trusted-evidence.pub`, `ruleset`, `canary`, `quorum`. Some are needed for advanced users, but they dominate primary copy.

### 4. Trust and Evidence are still dense reference dumps

- Trust mixes `Reviewer`, `R2`, `C0`, `3-of-3`, `triple`, `root`, and policy details in one reading level.
- Evidence lists 11 rows mostly reading “尚未检查” with repeated limitations; the user's answer is buried under raw categorized metadata.
- Operations repeats the same R3 check list in both “R3 激活状态” and “策略与配置”.

### 5. Design source and verification drifted from the product

- Penpot frames are mostly screenshot-derived boards, not a component state library.
- Local `styles.css` and Remote inline CSS still have two sources of truth.
- Production browser tests protect regressions, not comprehension or beauty.
- New surfaces (C0 approval, root approval inbox, self-hosted reviewer setup, quorum card) were added incrementally with different design attention.

## Productization direction

1. **One screen answers one question.**
   Overview: status → reason → one primary action. Everything else is supporting evidence.
2. **Progressive disclosure by user question.**
   Default visible: status, consequence, next action, top blockers. Collapsed/advanced: checks, digests, raw policies, repair plans, optional generators, diagnostics.
3. **Plain user language first.**
   Use “保护路径 / 所有者批准 / 评审 / 证据 / 验证”; keep `C0`, `R1/R2`, `SHA`, `workflow`, `quorum` in advanced detail and only when they change the user's next step.
4. **Wide, deliberate desktop layout.**
   At 1280–1440, primary content uses the available width; steppers are horizontal; no empty grid columns; no card stacking that exists only for structure.
5. **Design source is a system, not a screenshot archive.**
   Components/states/tokens must be represented and verified against Local and Remote.
6. **Acceptance is user outcome + engineering checks.**
   Time-to-answer, task completion, visual review, screen reader walkthrough, axe/overflow/browser coverage, and truthful validation records.

## First productization slice (implemented)

- **Overview**
  - Removed the redundant prominent page title; kept an accessible `h1` only for landmarks.
  - Removed duplicate next-step rail card and per-blocker “处理” buttons. The hero owns the single primary action.
  - Fixed the external-rail grid so Overview content uses the full main column.
  - Renamed rail “证据新鲜度” to “检查状态”.
  - Changed blocker severity labels from 高/中/低 to user-facing 失败/待完成/提示 and replaced the generic “先看结论” subtitle with “当前结论是否有新鲜证据支持。”.
  - Result at 1440×1024: Overview fits in one viewport (1069px → 1024px full-page height).
- **Setup layout**
  - Replaced the narrow left stepper with a horizontal 4-step bar; step content uses the full main width.
  - Collapsed existing-config reuse details by default.
  - Moved the R1/R2 admission warning from the global progress panel to the Verify step only.
  - Hid the root-approval inbox until Root approvals actually exist (pending/empty).
  - Shortened step goals and the Prepare next-action copy.
- **Identity**
  - Removed duplicated long policy paragraph and repeated per-App unknown-host guidance.
  - Collapsed fixed role permissions into “固定角色权限（只读）” details.
  - Result at 1440×1024: Identity full-page height 2440px → 2082px; Prepare 2829px → 2627px with wider content.
- **Validation**
  - Existing production browser tests updated only where the removed Overview title/helper assumption was obsolete.
  - Local Console, empty state, setup-progress, identity-wizard, and overview action suites pass on the latest main baseline.

## Second slice (implemented)

- **Trust**: renamed “评审席位（Reviewer）” to “评审席位”; replaced the mixed `dual/triple/R2/C0/3-of-3/Reviewer` sentence with a plain status sentence and moved the assurance details into a collapsed “高级：保障模式说明”; renamed actions to “配置评审部署” and “查看评审公钥与席位”.
- **Operations**: removed duplicate rendering of canary/policy checks from the R3 overview panel; each check now appears once in its dedicated panel.

## Third slice (implemented)

- **Remote Overview**: merged “发布摘要” and “证据摘要” into one “发布与证据” panel with “最近发布 / 新鲜证据” subsections; removed the repeated security-boundary rail card from Setup and Trust pages (kept on Overview where it anchors the read-only posture).
- **Remote Help**: replaced mixed terms (`Reviewer`, `canary`, `更新 Root`) with plain Chinese glossary/help copy.
- Verified Remote production browser (16), control-plane web (81), and sanitization (10) suites.

## Fourth slice (implemented)

- **Evidence labels**: replaced technical row/drawer titles with user-facing names:
  - check labels: 信任根状态 / 身份模板 / Root 产物 / 审计账本 / CI 固定版本 / 发布签名
  - trust material titles: 环境密钥 / 信任根策略 / 证据验证公钥 / 许可验证公钥 / Root 托管人公钥 / 信任公钥
  - raw source path and material name remain available inside the evidence drawer for audit traceability.
- Evidence list/filter/drawer/axe browser coverage remains green.

## Fifth slice (implemented)

- **Setup remaining density**: completed checklist tasks now render as compact title + status rows (their explanations/actions are omitted when done); Setup page subtitle shortened to “完成以下 4 步，仓库才会进入受保护状态。”.
- Setup stepper/form/prepare/progress browser coverage passes after the change.

## Sixth slice (implemented)

- **Shared visual language**: aligned Remote light/dark semantic tokens to Local canonical values (`bg`, `surface-*`, `muted`, `accent*`, `ok*/warn*/danger*/info*`, borders, radii) and expanded the token contract to verify 20 shared tokens in both light and dark modes. Remote backend web (81), sanitization (10), and production browser a11y/overflow (3) pass.
- Remaining structural gap: token values are still duplicated in Local CSS and Remote inline CSS; a single runtime source is still required.

## Seventh slice (implemented)

- **Canonical token source**: added `src/change_harness/local_ui/ui_tokens.py` as the canonical Light/Dark token definition.
  - Local `styles.css` and Remote `STYLESHEET` include literal token blocks synchronized byte-for-byte with the canonical renderer; this keeps the base trusted token contract (which reads `:root` blocks directly from both files) green.
  - Remote keeps the legacy `--faint: #636d66` alias for the base contract, while both surfaces use the AA `--faint-ink` token for text.
  - The contract test now verifies canonical-source synchronization, Remote's legacy alias, and expanded light/dark semantic tokens.
  - Note: a true single runtime source (no checked-in copies) is blocked by the base trusted tests expecting literal token blocks in both files; keeping checked-in copies under contract verification is the compatible approach unless the base trusted contract is changed.

## Eighth slice (implemented)

- **Keyboard walkthrough tests**
  - Local: first Tab focuses the “跳到主要内容” skip link; skip link reaches the Overview hero; exactly one h1; Tab/Enter on the stepper opens Identity; keyboard Enter on an Evidence row action opens the drawer and Escape closes it.
  - Remote: first Tab focuses the skip link; single h1; Enter opens the evidence view via keyboard.
- Full validation after productization changes on latest main baseline `078f26e2`: Local UI **358 passed**, Production Chromium **103 passed**.
- This is an automated keyboard/landmark walkthrough, not a replacement for a human screen-reader audit.

## Design source sync

- Penpot updated with four productized reference frames (`overview-productized-current`, `setup-prepare-productized-current`, `setup-identity-productized-current`, `remote-overview-productized-current`), two root-approval frames (`root-approval-overview-current`, `root-approval-setup-current`), and four Tabler real-API pilot frames (`tabler-overview-pilot-current`, `tabler-setup-pilot-current`, `tabler-evidence-pilot-current`, `tabler-trust-pilot-current`), bringing the file to 44 primary frames.
- Native component split for the productized surfaces and flow connectors remain open.

## Ninth slice (implemented)

- **Setup Prepare density**: collapsed the configuration-check list, optional items, CI suggestions and repair block behind one “查看 N 项检查与修复命令” disclosure; the action buttons stay visible, and the disclosure auto-opens when a repair error/success notice needs to be shown. Config-repair/Prepare browser tests pass.

## Tenth slice (implemented)

- **Setup Verify plain-language pass**: replaced `R1/R2` admission labels with “自动合库演练已通过 / 尚未完成”, replaced `required check / check-run / canary` copy with “必需检查 / 检查结果 / 正反验证”, and shortened adoption/blocked-step descriptions. API task titles remain unchanged and the step copy still explains that verification is tool-driven with a recheck action.

## Frontend foundation evaluation (2026-12-25)

The current Local client is a ~12k-line vanilla SPA (`assets/app.js`) with a
hand-written CSS system; Remote is Python server-rendered HTML/CSS. Continuing
to hand-build widgets (drawers, tabs, forms, tables, notifications) caps visual
and interaction quality. A mature foundation should be adopted, but the choice
must fit **both** renderers, the offline/local-only asset rule, and wheel
packaging.

| Candidate | Version / license (observed 2026-12-25) | Fit | Trade-offs |
|---|---|---|---|
| **Tabler** | `@tabler/core` 1.8.6, MIT | Static HTML/CSS/JS; usable by Local SPA and Remote server-rendered HTML; mature admin/dashboard components, dark mode, tables/forms/nav | Visual language is still generic admin; Bootstrap CSS/JS must be vendored and styled with our semantic tokens; JS lifecycle/accessibility needs browser tests |
| **IBM Carbon** | `@carbon/styles` 1.122.0, Apache-2.0 | Enterprise design language + web components/vanilla HTML; strongest accessibility and data-density guidance; works in both renderers | Opinionated IBM look, larger integration/learning cost, component bundle budget must be checked |
| **Shoelace** | `@shoelace-style/shoelace` 2.20.1, MIT | Accessible web components for both SPA and server-rendered pages | Provides widgets, not a full visual/layout design system; still requires our layout/design decisions |
| **Mantine (React)** | `@mantine/core` 9.9.2, MIT | Most modern component API/theming/a11y; excellent Drawer/AppShell/Form/Table set | Requires migrating Local to React/Vite and Remote to a React/SSR/SPA surface (or splitting the design system); highest rewrite/build cost |
| **Ant Design** | `antd` 6.7.5, MIT | Mature enterprise components with strong Chinese ecosystem | Generic visual identity; accessibility needs extra audit; still React-only for both surfaces |

### Spike measurements (2026-12-25, local install, no CDN)

Installed candidates in a temporary directory (no repository dependency added)
and built static 1440×1024 Overview spikes for Tabler and Carbon using the same
product copy and local assets only:

- **Tabler**: `@tabler/core` 1.8.6 (MIT); dependency `@popperjs/core`; optional
  peer `vanilla-calendar-pro`. `dist/css/tabler.min.css`: 774,580 B raw /
  95,617 B gzip; `dist/js/tabler.min.js`: 215,230 B raw / 62,748 B gzip.
  The static spike rendered cleanly at 1440×1024 with no horizontal overflow;
  nav/cards/buttons/badges carry the existing calm-green token overrides.
- **Carbon**: `@carbon/styles` 1.122.0 (Apache-2.0); brings IBM Plex families
  and telemetry as dependencies. `css/styles.min.css`: 1,144,162 B raw /
  109,730 B gzip; no component JS required for static markup. The spike renders
  clean enterprise hierarchy and accessible button/field primitives; default
  blue must be re-themed to our green/neutral semantics.
- **Shoelace**: `@shoelace-style/shoelace` 2.20.1 (MIT); `dist/shoelace.js`
  12 KB loader, light theme 20 KB CSS, ESM components with Lit/Floating UI
  dependencies; good a11y widgets but no complete dashboard layout/visual system.

**Decision proposal:** prefer **Tabler** for the vertical migration spike if the
team accepts MIT/Bootstrap-derived styling with our token layer, because one
static CSS/JS foundation works for both the Local SPA and Remote server-rendered
HTML with the lowest integration cost. Use **Carbon** as the fallback if visual
review requires a stricter enterprise design language and accepts IBM Plex/
Apache-2.0 overhead. Mantine remains the choice only with a full React rewrite.

**Recommendation:** do not continue hand-rolling visual primitives. Run a
time-boxed spike comparing **Tabler** and **Carbon** on one vertical slice
(Overview + Setup Identity) implemented against the real Local API and a Remote
server-rendered page. Keep Mantine as the choice only if the team accepts a
full Local+Remote React migration. The spike must verify:

- vendored local assets only (no CDN/network), license/NOTICE and wheel size;
- 1440/1280 light/dark screenshots for visual review;
- axe zero serious/critical, keyboard/skip-link walkthrough, no overflow;
- DOM/selector and test migration cost against the production suite;
- ability to express our semantic tokens, protection-state hierarchy and
  progressive disclosure without new cards.

Until the spike decides, freeze further manual visual primitives; keep API/state
models, copy rules, component-state spec and current validation suite as the
migration contract.

### Implemented real-API Tabler pilot (PR #1322)

The Tabler path is no longer only a static mock. `ui/tabler-overview-pilot`
vendors Tabler 1.8.6 assets + MIT license locally and serves four additive
preview routes backed by real Local APIs:

- `/preview/tabler`: Overview (workspace/overview/evidence)
- `/preview/tabler/setup`: Setup progress, current tasks, Adjudicator/Merger
  identity summary, compact C0 approval card
- `/preview/tabler/evidence`: summary cards, readiness checks, user-facing
  trust-material table
- `/preview/tabler/trust`: real reviewer seats with plain-language labels,
  folded assurance details, trust-material table

Existing Local routes remain untouched. Production Chromium coverage is 9
tests (real rendering, 1440/1280, light/dark, keyboard skip-link, no overflow,
zero serious/critical axe). Two CI findings were fixed during implementation:
theme-toggle contrast transition timing and the base trusted runner contract
regression tracked in PR #1326. The pilot is the concrete reference for the
next migration decision; switching production routes still requires review and
a full production-suite migration.

## Next slices (in order)

1. **Frontend foundation spike**: prototype Overview + Identity with Tabler and Carbon against real APIs/fixtures, score against the criteria above and choose one.
2. **Setup Verify**: apply the same compact/advanced disclosure pattern if needed after a visual pass.
3. **Design source**: split productized screens into native Penpot components/states and add root-approval-inbox frame + flow connectors.
4. **Real validation**: 3-person internal task walkthrough, manual screen-reader audit, remote OAuth/HTTPS/TLS check, slow-network pass.

## Acceptance checklist for productization

- [ ] A first-time user can state protection status, reason, and next action after one screen without scrolling.
- [ ] No primary screen exposes raw internal stage/config terms without a plain-language explanation.
- [ ] Every primary screen has one primary action.
- [ ] Setup step 1 and Identity have no duplicated next-action or policy blocks; essential content fits without excessive scroll.
- [ ] `C0/R1/R2/quorum/verdict` appear only in advanced detail or when they directly explain the next step.
- [ ] Local and Remote share one visual language and token source.
- [ ] Production Playwright + axe pass at 1440/1280 light/dark; cross-browser remains green.
- [ ] Design docs, Penpot, and validation record match the shipped UI.
