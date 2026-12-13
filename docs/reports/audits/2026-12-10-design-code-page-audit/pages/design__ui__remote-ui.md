# Page audit: docs/design/ui/remote-ui.md

Base: `74b3f62` (current-main coverage; page `base_sha`)
Lifecycle: mixed/current UX spec plus target proposals (ledger says target)
Audit state: code-verified
Doc reader: Kilo (current-main coverage)
Code verifier: Kilo (current-main coverage)
Evidence: full page read; current Remote UI `web.py`/`assets.py`; production
Remote UI tests; v2 IA/README; content-remote audit; `74b3f62`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| R01 | Status: experimental; Remote UI is single-tenant, GitHub-only, single-instance, read-only; it cannot sign, mint a permit, or merge. (L3-L5) | status/authority | current | `web.py` registers GET pages plus logout POSTs only (`services/control-plane/src/control_plane/remote_ui/web.py:1518-2085`); no sign/permit/merge route; tests assert read-only (`test_control_plane_web.py:1294-1315`). | verified | Boundary still holds. |
| R02 | One `TenantBinding` (tenant + GitHub provider + repo); no tenant switcher, cross-tenant admin, or per-forge login. (L20-L24) | tenancy/auth | current | Tenant binding and GitHub-only OAuth are in `tenancy/__init__.py` and `auth/__init__.py`; the UI has no switcher. | verified | Current Remote is single-tenant/single-repo; this conflicts with the v2 IA multi-repo target (see findings). |
| R03 | Route inventory: login, login/start, callback, dashboard, config, evidence, publication, publication JSON, audit, logout, logout/all, assets; publication marked "本次新增". (L41-L54) | route/path | current | All paths exist at current lines: assets `web.py:1518`, login `:1525`, login/start `:1544`, callback `:1571`, dashboard `:1710`, config `:1766`, evidence `:1822`, audit `:1878`, publication `:1933`, API `:2006`, logout `:2011`, logout/all `:2057`. | verified | Route set matches. |
| R04 | Cited line evidence: login `web.py:1348`, login/start `:1367`, callback `:1394`, dashboard `:1533`, config `:1605`, evidence `:1667`, audit `:1739`, logout `:1798`, logout/all `:1844`, assets `:1341`. (L43-L54) | line evidence | current | Every cited line number is stale after #870; the routes moved to `1518-2057` as listed in R03. | contradicted | Refresh all line references; the paths still exist. |
| R05 | UI routes register only when `CHANGE_HARNESS_REMOTE_UI` is true or a `RemoteUI` is injected; otherwise the process has only `/healthz` and webhook routes; disabled UI is a 404, not a custom page. (L56-L58) | config/behavior | current | `api/app.py:332-352` builds the UI when enabled and fails closed on missing OAuth/tenant; the operations audit also found `create_app(store=...)` can build it without the flag. Disabled `/ui` is 404. | verified (with caveat) | `create_app(store=...)` is an additional enablement path; the page's "only" wording is too narrow. |
| R06 | Global shell is `header.site` with brand + nav links; no footer, status strip, right drawer, persistent three-column layout, or global search; Audit is not a top nav item; nav is Dashboard/Configuration/Evidence/Publication/Sign out. (L60-L75) | layout/navigation | current | Current shell is sidebar + contextbar + tabs + content grid + rail (`assets.py:1141-1194,438-455`); nav is 概览/配置/证据/审计/发布 (`:1032-1036`); Audit and Publication are top nav items. | contradicted | The v2 shell and nav shipped in #870; the page describes the pre-v2 shell. |
| R07 | Current shell uses `system-ui`; there is no JavaScript. (L75) | typography/runtime | current | Current font stack is Inter/PingFang/Noto (`assets.py:54-55`), not `system-ui`; there is still no script tag in `_document` (`:1103-1117`). | contradicted (font) / verified (no JS) | No-JS remains true; the font claim is stale. |
| R08 | Cookies `__Host-ch_session`/`__Host-ch_oauth_state` with Secure/HttpOnly/SameSite=Lax/Path=/; no-store, CSP, X-Frame-Options, HSTS, COOP/CORP, Permissions-Policy; escaping/redaction rules. (L92-L116) | security | current | Implemented in `web.py` cookie/session/state helpers and `_security_headers`; tests cover CSP/HSTS/no-store (`test_control_plane_web.py:1765-1802`) and no secret/path rendering (`:2006-2030`). | verified | Security baseline still accurate. |
| R09 | Responsive: desktop single column max 60rem; tablet still single column; mobile <640 should stack config; current CSS has no media queries, only `overflow-wrap`; mobile is visual unverified. (L118-L127) | responsive | current | Current CSS has `max-width: 1180px` with a 292px rail (`assets.py:413,438-455`) and media queries at 1320/1120/900 (`:889-930`). Mobile visual remains unverified, but the "no breakpoints" claim is false. | contradicted | Shell now has responsive rules; the visual unverified caveat still holds. |
| R10 | Current `<html lang="en">`; no skip link; focus only underline; target zh-CN and skip link/focus indicator. (L129-L144) | accessibility | current | Current page is `<html lang="zh-CN">` (`assets.py:1103`) with a skip link (`:1111`) and a `:focus-visible` rule (`:154-171`). Chinese is implemented. | contradicted | The target a11y items shipped; remaining gaps need a fresh axe/live check. |
| R11 | Login current copy is English (`Sign in`, `Continue with GitHub`, `Single-tenant control plane`); target zh-CN is a proposal. (L146-L249) | copy | current | Current login is Chinese: `登录`, `单租户远程控制面`, `使用 GitHub 登录` (`web.py:1525-1541`; `assets.py:1409-1414`); tests assert the Chinese CTA (`test_control_plane_web.py:530-539`). | contradicted | The whole "current en" evidence column is stale. |
| R12 | Dashboard current order is facts -> audit link -> Status -> Evidence; no status explanation or primary action; target "查看证据" and audit link. (L488-L547) | layout/action | current | Current dashboard is a status hero + status panel + publication panel + evidence panel + rail; hero has 查看证据/查看配置 buttons (`web.py:2400-2451`); the production test asserts the hero (`tests/ui/production/remote-console.spec.ts:65-81`). | contradicted | The v2 dashboard exists; the target primary action has shipped. |
| R13 | "Current data contract has no protection snapshot freshness, so this spec forbids showing 已受保护" from reviewer/grant/verification badges alone. (L30-L34, L79-L83, L1070-L1071) | state/authority | target/current | `UISnapshot` still has only reviewer/grant/verification status and evidence (`web.py:251-266`), but `_protection_state()` returns `保护已生效` when all three tones are good (`:2332-2362`), and the dashboard renders it (`:2400-2406`). The production test asserts `保护已生效` from approved/granted/verified (`tests/ui/production/remote-console.spec.ts:75-80`). | contradicted | Highest-severity conflict: the implementation renders the state the spec forbids. |
| R14 | Publication page is read-only, shows requests/outcome/digests/decisions, exposes JSON with `authorizes_merge:false` and `merge:not_performed`, and has named tests. (L804-L942) | page/API | current | `web.py:1933-2010` registers HTML/JSON; `_publication_body` renders the sections (`:2552-2572`); `_publication_payload` sets the non-authority fields (`:2575-2599`); `PublicationViewTests` covers it (`test_control_plane_web.py:1257-1560`). | verified | Publication feature is implemented. |
| R15 | Open questions: live instance, freshness/protected contract, Chinese/i18n, primary action, session-expiry distinction, audit nav/chain status, mobile config, login boundary. (L1115-L1132) | status/questions | current | Chinese, primary action, and audit nav are now implemented; freshness/protected is still unresolved and violated; session expiry is still indistinguishable; mobile config is still not stacked; no live HTTPS instance/screenshot exists. | contradicted (partly resolved) | Refresh the question list; the protected/freshness question is the blocking one. |

## Findings

- The page is a pre-#870 snapshot. #870 aligned the Remote UI with the v2
  shell; the current code is Chinese, has a sidebar/contextbar/tabs/rail, a skip
  link, responsive breakpoints, and a top nav that includes 审计/发布. The
  entire "current en" column, the `lang="en"` claim, the "no breakpoints" claim,
  and the route line numbers are stale. The page should be updated or marked as
  a pre-#870 UX snapshot.
- `R13` is the highest-severity conflict and is shared with
  `content-remote.md`: the page explicitly forbids deriving "protected" from
  the three status badges, but `web.py:_protection_state()` does exactly that
  and the production browser test asserts `保护已生效` for
  approved/granted/verified. Either add a protection-snapshot/freshness/
  required-check data contract and render protected only from it, or remove the
  derived protected state. This is an architecture/owner decision, not a copy
  edit.
- `R06`/`R09`/`R10`/`R11`/`R12`: the shell, responsive rules, Chinese copy,
  skip link, and dashboard primary action are now implemented. The page's
  target proposals largely shipped, with wording drift (e.g. login CTA is
  `使用 GitHub 登录`, not `使用 GitHub 继续`; nav is `发布`, not `发布状态`).
- `R02` conflicts with the v2 IA/README: the v2 target calls Remote a
  multi-repository operator console with Setup/Trust/Instance Operations/Help,
  while this page and the operations page define a single-tenant, single-repo
  read-only surface with no tenant/repo switcher and no such pages. Product must
  decide whether the v2 Remote scope supersedes this page.
- `R01`/`R03`/`R08`/`R14`: the read-only boundary, route paths, security
  baseline, and publication page are verified. Visual acceptance remains
  `unverified`: there is no live HTTPS/OAuth instance or committed screenshot;
  the loopback Playwright suite is not a live-deployment visual check.
- `R15`: three questions are resolved in code (Chinese, primary action, audit
  nav), but the freshness/protected contract, session-expiry distinction,
  mobile config, login boundary, and live visual check remain open.
- No broken links.

## Dependencies

- Current code: `services/control-plane/src/control_plane/remote_ui/web.py`,
  `assets.py`; tests: `services/control-plane/tests/test_control_plane_web.py`,
  `tests/ui/production/remote-console.spec.ts`.
- Boundary docs: `docs/operations/control-plane-remote-ui.md`,
  `docs/design/control-plane/final-control-plane-service.md` 9,
  `docs/operations/release-channels.md`.
- Sibling copy/spec: `docs/design/ui/content-remote.md`; v2 target:
  `docs/design/ui/product-system-v2/README.md`,
  `information-architecture.md`.

## Proposed disposition

- `drift_type`: sync-drift (page evidence is pre-#870) plus an
  implementation/design conflict on the protected state.
- `design_disposition`: refresh the page to the current v2 shell and copy, or
  mark it as a pre-#870 historical snapshot; keep the read-only/single-tenant
  boundary only if the v2 multi-repo Remote scope is not approved.
- `repair_target`: both (doc refresh; implementation fix or explicit owner
  approval for the protected-state derivation).
- `owner_decision`: yes.
- Owner decisions: Control-plane/Architecture decides the protection data
  contract (freshness/required checks) or removes the derived protected state;
  Product decides the Remote multi-repo/seven-page scope vs the single-tenant
  page.
- Next action: escalate `R13` first, then refresh the evidence/copy tables and
  line references. Keep visual acceptance `unverified` until a real HTTPS
  instance exists.
