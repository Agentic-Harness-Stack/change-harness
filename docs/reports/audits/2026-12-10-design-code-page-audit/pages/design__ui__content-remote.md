# Page audit: docs/design/ui/content-remote.md

Base: `74b3f62` (current-main page; ledger `base_sha`)
Lifecycle: target (experimental Remote UI copy/state specification)
Audit state: design-judged
Doc reader: kilo (page-first audit)
Code verifier: kilo (page-first audit)

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| R01 | "状态：experimental … Remote UI 只读，不能 approve/sign/merge" (L3-4) | status/authority | target | Route table `services/control-plane/src/control_plane/remote_ui/web.py:1518-2085` has GET pages plus logout POSTs only; no approve/sign/merge routes; `services/control-plane/tests/test_control_plane_web.py:1294-1315` asserts read-only API | verified | Read-only posture holds. |
| R02 | "visual unverified … 没有运行中的 Remote UI 实例，因此没有截图" (L6-8,L328-329) | evidence | current | No committed Remote UI screenshots; `tests/ui/production/remote-console.spec.ts` starts a loopback fixture, not a live HTTPS/OAuth instance; `tests/ui/README.md:137-155` states the live-auth boundary | verified | Visual/a11y on a real instance remains unverified. |
| R03 | "当前实现是英文硬编码（`lang="en"`）" (L7-8) | implementation | current | `services/control-plane/src/control_plane/remote_ui/assets.py:1103` renders `<html lang="zh-CN">`; Chinese copy at `:1032-1050,1071-1072,1409-1427`; tests assert `登录`/`使用 GitHub 登录` (`test_control_plane_web.py:530-539`) | contradicted | The implementation switched to zh-CN after this page was written (#870, 2026-12-11). |
| R04 | Global copy table "当前 en（evidence）" values: `Dashboard`, `Configuration`, `Evidence`, `Publication`, `Sign out`, `View audit log`, `Return to sign in`, `No evidence is recorded yet.` (L31-46,L126-207) | copy | current | Current strings are Chinese: nav `概览/配置/证据/审计/发布` (`assets.py:1032-1036`), logout `退出登录` (`:1050`), login/error copy `:1409-1427`; page titles in `web.py:1539-1979` | contradicted | Whole evidence column is stale. |
| R05 | `configured ≠ verified ≠ protected`; protected requires fresh snapshot + required checks + evidence; "当前 `UISnapshot` 没有 protection snapshot/freshness 字段" (L20,L79-83,L256-273) | state rule | target | `UISnapshot` still has only `reviewer_status/grant_status/verification_status` (`web.py:258-268`); no protection/freshness fields | verified | Data contract still cannot prove protection. |
| R06 | "不得把 `reviewer=approved` + `grant=granted` + `verification=verified` 三个 badge 自动拼成‘受保护’" (L81-82) | prohibition | target | Current Dashboard does exactly that: `_protection_state()` returns `"保护已生效"` when all three tones are good (`web.py:2332-2362`); `_dashboard_body()` renders it (`:2400-2406`); `tests/ui/production/remote-console.spec.ts:60-73` asserts the hero | contradicted | Major design/implementation conflict: the Remote UI now renders the forbidden protected state from three badges, without checking evidence freshness or required checks. |
| R07 | Status matrix: "protected | 需要新鲜 protection snapshot + required checks + evidence | 当前不可表达 | 当前不得显示" (L258,L271-272) | state | target/current | Same `_protection_state()` implementation; no protection snapshot/required-check/freshness input | contradicted | The implementation claims the state the matrix says is inexpressible. |
| R09 | Error pages are fixed, no JS retry, `Reference: code` is support text (L209-232) | behavior | current | `assets.py:1417-1428`; tests assert `Reference: ...` for state/tenant/exchange/store/origin/CSRF (`test_control_plane_web.py:642-1088`) | verified | — |
| R10 | Callback `tenant_denied` says identity not authorized; page-level says session not authorized (L236-238) | copy | current | `web.py:1673-1681` callback: "此身份无权访问该部署。"; `:1720-1734` pages: "此会话无权访问该部署。" | verified | Distinction preserved in Chinese. |
| R11 | Session expiry is currently indistinguishable from unauthenticated; would need `SessionExpiredError` (L239-241) | behavior | current | `test_control_plane_web.py:849-875` treats missing/invalid/expired sessions as 401 `unauthenticated`; no SessionExpiredError branch in UI | verified | Still open. |
| R12 | `store_unavailable` must not render SQLite path/filename/URI/exception (L244) | security | current | `test_control_plane_web.py:2006-2030` asserts `Reference: store_unavailable` and no path; `assets.py` error body only renders fixed message | verified | — |
| R13 | No config write/approval/signature/permit/merge buttons; Configuration is read-only (L23-24,L46,L149) | authority | current | `web.py` has no config write route; `test_control_plane_web.py:931-947` asserts no form/textarea/text input; sidebar read-only note `assets.py:1071-1072` | verified | — |
| R14 | Acceptance: current tests assert English `Sign in`, `Continue with GitHub`, `Read-only view`, `No evidence…`, `No audit…` (L314-321) | test/evidence | current | Same test names exist, but assertions are Chinese: `登录`/`使用 GitHub 登录` (`test_control_plane_web.py:530-539`), `暂无证据记录。` (`:918-928`), `只读视图` (`:931-947`) | contradicted | Stale assertion inventory. |
| R15 | Target zh-CN copy is a proposal, not implemented; acceptance requires switching assertions and adding `lang="zh-CN"` (L31,L322-323) | status | target | zh-CN and `lang="zh-CN"` are implemented, but the strings differ from the target table (e.g. CTA `使用 GitHub 登录` vs `使用 GitHub 继续`; nav `发布` vs `发布状态`; title `仓库保护概览` vs `概览`) | contradicted | Target copy partially shipped with wording drift; no i18n keys exist. |
| R16 | References: remote-ui.md page spec, control-plane ops, final service §9, release channels (L345-352) | dependency | current | All referenced files exist; `docs/design/ui/remote-ui.md` is experimental and repeats the protected prohibition (L30-34,1070-1071) | verified | Dependency resolves; sibling spec shares the same protected conflict. |

## Findings

- `R06`/`R07`: the highest-severity finding. The page (and `remote-ui.md`) explicitly forbids deriving "protected/已受保护" from the three badges without a fresh protection snapshot, required checks, and evidence. Current `web.py:_protection_state()` returns `"保护已生效"` when `reviewer_status`, `grant_status`, and `verification_status` all have good tone, and the production Remote UI test asserts that hero. It does not receive evidence freshness or required-check data. This is a live implementation that contradicts the target rule, not merely a stale doc.
- `R03`/`R04`/`R14`: the entire "current en" evidence column and status sentence are stale. The implementation is now zh-CN with `lang="zh-CN"`, and the cited tests assert Chinese strings. The target copy table also no longer matches exactly: several target strings shipped with different wording, and target "current missing" entries (audit nav, dashboard evidence CTA, config CTA) now exist.
- `R02`: visual/a11y acceptance is still correctly `unverified` for a real HTTPS/OAuth instance. The new loopback Playwright suite exercises real server rendering but does not commit screenshots and is not a live deployment.
- `R05`/`R11`/`R12`: the data-contract limits and security redaction claims are still accurate.
- `R15`: no i18n key layer exists, so the target "stable key" requirement is unimplemented; the Chinese copy is hardcoded.
- Cross-page: `docs/design/ui/remote-ui.md:30-34,83,1070-1071` states the same protected prohibition; any repair must reconcile both pages and the implementation.

## Proposed disposition

- `drift_type`: `sync-drift`
- `design_disposition`: keep the target rule (configured ≠ verified ≠ protected); either remove the derived "保护已生效" state from Remote UI or add the protection-snapshot/required-check/freshness data contract before rendering it. Update the evidence column to the current zh-CN strings and record target wording drift.
- `repair_target`: both — doc refresh for R03/R04/R14/R15, implementation fix for R06/R07 (or an explicit owner-approved target change).
- `owner_decision`: yes — the protected-state data contract is an owner/architecture decision.
- Next action: escalate R06/R07 to the owner queue, then update the copy evidence table and test inventory; keep visual acceptance `unverified` until a real HTTPS instance exists.
