# Page audit: docs/design/ui/product-system-v2/information-architecture.md

Base: `74b3f62` (current-main coverage; page `base_sha`)
Lifecycle: target (UI v2 product system; page relies on parent README)
Audit state: design-judged
Doc reader: Kilo (current-main coverage)
Code verifier: Kilo (current-main coverage)
Evidence: full page read; current local/Remote UI shells; v2 prototype and page
specs; seat/quorum decisions; `74b3f62`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | Shell is a 1440x1024 desktop workbench with a 240px sidebar, 64px context bar, 292px right rail, and a 1280 minimum. (L5-L16) | layout | target | Current local CSS uses a 240px sidebar and 292px rail (`src/change_harness/local_ui/assets/styles.css:29-30`); Remote CSS uses 244/292 (`services/control-plane/src/control_plane/remote_ui/assets.py:52`); both use a 64px contextbar (`styles.css:594-600`; `assets.py:316-325`). The 1440/1280 target matches the production Playwright viewports. | verified | Target dimensions are reflected in both current shells. |
| C02 | Local mode collapses the sidebar to 72px icons, has no tenant switcher, and shows a local-only badge. (L18-L19) | layout | target | Local CSS collapse is 72px (`styles.css:524-527`); the shell has a `本地` brand pill and no tenant control (`index.html:19-40`). | verified | Implemented. |
| C03 | Remote mode keeps the sidebar expanded; the context bar shows tenant, repository, operator; every page is read-only. (L20-L21) | layout/authority | target | Remote shell has a sidebar, contextbar, tenant/repository/operator context, and a `只读` badge (`assets.py:1055-1090,1156-1194`); all pages are read-only. | verified | Read-only posture holds; the single-tenant scope conflicts with `C10`/`C14`. |
| C04 | Trust and Instance Operations are not top-level tabs: Trust opens from repository context/settings; Instance Operations is a secondary operator entry. (L22-L25) | navigation | target | Current local area nav has `概览/接入/证据` plus secondary `信任与权限` and `实例运维` (`index.html:67-73`; `app.js:21-27,614-620`). | verified | Implemented for local. |
| C05 | At <=1320px the right rail drops below main; at <=1120px the sidebar collapses. (L25) | responsive | target | Local CSS drops the rail at 1320 but only has a 1040 breakpoint for grids (`styles.css:2174-2211`); the sidebar is toggled by checkbox, not a 1120 breakpoint. Remote CSS has 1320/1120/900 rules (`assets.py:889-930`). | contradicted (local) | The local shell does not implement the stated 1120 collapse; the two shells diverge. |
| C06 | Primary navigation: Repositories, Overview, Setup, Evidence. (L29-L34) | navigation | target | The v2 prototype and current local shell provide the workspace/repo list plus `概览/接入/证据`; the exact English labels are product names, not current UI strings. | verified (target) | Target naming; current UI uses Chinese labels. |
| C07 | Capabilities are `can_view_repo_status`, `can_view_trust`, `can_manage_trust`, `can_view_evidence`, `can_view_instance_operations`, `can_manage_instance_operations`, `can_view_audit`; the UI renders by capability, never by a hard-coded admin/user pair. (L44-L55) | permissions | target | No `can_view_*`/`can_manage_*` implementation exists in the local UI; the local meta document exposes only action capabilities (`api.py:180-200`), and the area nav always renders Trust/Operations. | not-found | Capability-gated navigation is target-only. |
| C08 | Page inventory and grouping: Repositories, Overview, Setup, Evidence, Trust, Instance Operations, Help; daily/config/operator/utility groups. (L57-L75) | IA | target | The v2 prototype has all seven pages (`docs/design/ui/product-system-v2/prototype/index.html`); current local has Overview/Setup/Evidence/Trust/Operations/Help plus a workspace page, but no separate `Repositories` page name. | verified (target) | Target structure is in the prototype; current local is partially aligned. |
| C09 | State model: `未配置`, `配置中`, `待验证`, `保护已生效`, `需要处理`, `维护者实例`; "Configured is not verified; verified is not protected." (L89-L98) | state labels | target | Current local `STATE_LABELS` match exactly (`app.js:4-10`); the protection derivation still uses a fresh snapshot. | verified | Target labels are already the current local labels. |
| C10 | Remote UI shares the same shell/pages; Setup shows configuration state; login/callback/403/expired/store errors use a minimal shell; no multi-tenant administration. (L100-L109) | remote scope | target | Current Remote UI has a different page set: 概览/配置/证据/审计/发布, with login/error shells; it has no Setup, Trust, Instance Operations, or Help pages (`assets.py:1032-1036`; route list `web.py:1525-2057`). It is single-tenant and single-repo, with no tenant/repo switcher (`docs/design/ui/remote-ui.md:20-35`; `docs/operations/control-plane-remote-ui.md:82-94`). | contradicted | The v2 "same pages" target conflicts with the current Remote UI scope and with `remote-ui.md`. |
| C11 | Trust page requires reviewer seats at minimum 3, extensible; page inventory repeats "min 3, extensible". (L38, L65) | seat/count | target | D40 decides R1 one seat, R2 two distinct, R3 role-based, and rejects a universal three-seat rule (`design-decision-register.md:56`); role contract R1 is one seat (`role-contract.md:28`). Current CLI requires exactly three plan seats (`reviewer_onboarding.py:705-706`) and the current Trust UI says "最低需要 3 席" (`app.js:2370-2371`). | contradicted | Cross-target contradiction: v2 IA vs D40/role contract; current code matches three, not R1 one. |
| C12 | "Same shell/pages" for Remote; Setup shows current configuration state, not actions. (L102-L108) | remote pages | target | Current Remote UI has no Setup route; `web.py` registers login/callback, dashboard, config, evidence, audit, publication, logout. | not-found | Remote Setup is target-only. |
| C13 | The page has no lifecycle/status label of its own; the parent README supplies "target design, not live." (Page header L1-L3; parent `README.md:3-5`) | status | target | The page begins directly with `# Information architecture` and has no status line. | not-found | Label is only transitive; a standalone reader cannot tell current vs target. |
| C14 | Dependencies: product brief, page specs, design system, flows, validation, Penpot, prototype. (Parent README L40-L59; this page links none directly) | dependency/path | current | All parent-linked files exist; the prototype and screenshots are present. | verified | Dependencies resolve; this page itself has no links. |

## Findings

- `C11` is the highest-severity design contradiction. The v2 IA and design-system
  pages require at least three reviewer seats, but D40 and the role contract
  decide R1 one seat and reject a universal three-seat rule. Current code is
  split: the reviewer plan requires exactly three seats, the current UI warns
  below three, and the role contract says R1 one. Owner must decide whether the
  v2 UI is an R3 pilot shape only or whether R1 must be represented with one
  seat.
- `C10`/`C12`: the v2 IA promises the same pages for Remote, including Setup and
  a multi-repository workbench, while the current Remote UI is a single-tenant,
  single-repo read-only console with no Setup/Trust/Operations/Help and no
  tenant/repo switcher. `product-system-v2/README.md:19-21` calls Remote a
  "multi-repository operator console"; `remote-ui.md:20-35` and the operations
  page describe one TenantBinding. This is a product-scope conflict, not a
  missing label.
- `C01`/`C02`/`C03`/`C04`/`C09` are target structure that the current local
  shell largely implements. The local shell's sidebar/contextbar/rail and state
  labels match the v2 target; the Remote shell matches the shell but not the
  page set.
- `C05`: the local breakpoint (1040) and the stated 1120 collapse do not match;
  the Remote CSS does have 1120/900. Treat this as an implementation gap if the
  local target is retained.
- `C07`: capability-based navigation is target-only; the current local nav is
  not capability-gated.
- `C13`: add a local status line; do not rely on the parent README.
- No broken links; all v2 sibling documents exist.

## Dependencies

- Target siblings: `product-brief.md`, `page-specs.md`,
  `product-design-system.md`, `flows.md`, `validation.md`, `penpot.md`,
  `prototype/`.
- Authority dependencies: `docs/design/research/design-decision-register.md`
  D35/D40, `docs/design/admission/role-contract.md`, `docs/design/ui/remote-ui.md`,
  `docs/operations/control-plane-remote-ui.md`.
- Current code: `src/change_harness/local_ui/assets/index.html`, `app.js`,
  `styles.css`; `services/control-plane/src/control_plane/remote_ui/assets.py`,
  `web.py`.

## Proposed disposition

- `drift_type`: design-gap (remote page/scope mismatch; reviewer-count
  contradiction) plus target-only capability/status items.
- `design_disposition`: keep the local v2 IA; reconcile the Remote scope and the
  seat baseline before implementation, and add a page-level status line.
- `repair_target`: doc.
- `owner_decision`: yes.
- Owner decisions: Product decides the Remote multi-repo/seven-page scope;
  Admission decides D40 vs the three-seat UI; Control-plane confirms the Remote
  page set and read-only data contract.
- Next action: add the status label, qualify Remote pages by current scope, and
  route the seat-count conflict to the Architecture Review Group.
