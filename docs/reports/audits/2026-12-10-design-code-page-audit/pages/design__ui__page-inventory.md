# Page audit: docs/design/ui/page-inventory.md

Base: `74b3f62` (current-main page; ledger `base_sha`)
Lifecycle: mixed (Local Console `current`, Remote UI `experimental`)
Audit state: code-verified
Doc reader: kilo (page-first audit)
Code verifier: kilo (page-first audit)

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| I01 | "覆盖 Local Console（current v1）与 Remote UI（experimental）… 不是支持声明；代码和测试优先" (L3-5) | status | current/experimental | Status line explicit; L14 restricts `Status` to `current/experimental/target/unverified` | verified | Labels are explicit. |
| I02 | Observation boundary: one-off Playwright smoke at 1440×900/390×844; Remote UI never screenshotted (L7-9) | evidence | current | Historical smoke described in `docs/design/ui/local-console.md:20-31`; a committed suite now exists at `tests/ui/production/local-console.spec.ts` (1440/1280, Chromium) and `tests/ui/specs` (1440) | contradicted | The one-off observation statement is stale; no committed 390×844 run. |
| I03 | L1 Overview route `#/r/<repo_id>`, API `GET /api/v1/repos/{id}/overview`, states/data/acceptance (L23,L40-92) | route/API | current | `src/change_harness/local_ui/assets/app.js:636-650,2984-2986`; `tests/integration/ui/test_ui_server.py:730-743`; `tests/unit/admission/test_protection.py` state tests | verified | — |
| I04 | L2 Setup route `#/r/<repo_id>/setup`, setup/r3/adoption APIs, four phases/scaffold (L24,L94-150) | route/API | current | `app.js:2955-2963,2966-2973`; `tests/integration/ui/test_ui_server.py:539-560`; `test_ui_preview.py`, `test_ui_r3.py` exist | verified | — |
| I05 | L3 Evidence route `#/r/<repo_id>/evidence`, evidence API, three summaries (L25,L152-200) | route/API | current | `app.js:2964-2967`; `test_ui_server.py:743-749`; `tests/integration/ui/test_ui_a11y_static.py` | verified | — |
| I06 | L4 All repositories `#/repos`, workspace API, add/prune/forget (L26,L202-235) | route/API | current | `app.js:2930-2951,2892-2907,3095`; `server.py:198,291-300`; `test_ui_server.py:406-496` | verified | — |
| I08 | L6 Add repository dialog, `POST /api/v1/workspace/repos`, local path only (L28,L268-299) | route/API | current | `app.js:3018-3036`; `server.py:291`; `test_ui_server.py:445-496,574-600` | verified | — |
| I10 | L8 fatal shell `#fatal`; L9 empty workspace (L30-31,L337-387) | UI behavior | current | `app.js:2929,2950,3095`; fatal handling in `test_ui_server.py:264-277,361-405`; empty state code path | verified | — |
| I11 | Local Console page inventory is L1-L9 only (L19-31) | inventory | current | Current code has two more first-class area routes: `#/r/<id>/trust` and `#/r/<id>/operations` (`app.js:25-26,617-619,2968-2975`), covered by `tests/ui/production/local-console.spec.ts:77-106` | contradicted | Inventory is incomplete: Trust & Permissions and Instance Operations are missing from the Local table and specs. |
| I12 | Remote UI routes R1-R10: login/start/callback/dashboard/config/evidence/publication/audit/errors/logout (L389-407) | routes | experimental | `services/control-plane/src/control_plane/remote_ui/web.py:1518-2085`; `tests/ui/production/remote-console.spec.ts:22-29` | verified | Route set matches. |
| I13 | Remote UI routes register only when `CHANGE_HARNESS_REMOTE_UI` is true and config complete; tenant mismatch 403, missing/expired/revoked session 401 (L404-407) | behavior | current/experimental | `services/control-plane/src/control_plane/api/app.py:7,267`; `services/control-plane/src/control_plane/settings.py:130-139`; `test_control_plane_web.py:2082-2353` (enabled/disabled/invalid values) | verified | — |
| I14 | R4 Dashboard copy: title `Dashboard`; facts `Tenant/Repository/Operator`; status `Reviewer/Grant/Verification`; empty evidence English (L501-540) | copy | experimental | Current Remote UI uses Chinese titles/copy: `仓库保护概览` (`web.py:1754`), `租户/仓库/操作员` (`assets.py:1066-1070`), `评审/授权/验证` (`web.py:2372-2378`), `暂无证据记录。` (`test_control_plane_web.py:918-928`) | contradicted | Remote copy column is stale; target zh-CN shipped. |
| I15 | R5-R8 copy and page titles are English (`Configuration`, `Evidence`, `Publication`, `Audit`; read-only note) (L542-672) | copy | experimental | Current titles `仓库配置`/`证据与验证`/`发布与证据`/`租户审计` (`web.py:1810,1866,1977,1921`); read-only Chinese (`assets.py:1383-1384,1071-1072`) | contradicted | Same stale-copy drift across R5-R8. |
| I16 | R7 data contract: UIPublicationRequest/PublisherOutcome/Decision; JSON fixed `read_only: true`, `authorizes_merge: false`, `merge: not_performed` (L602-642) | schema | experimental | `services/control-plane/src/control_plane/remote_ui/publication.py:100-197`; `web.py:2583-2585`; `test_control_plane_web.py:1294-1315` | verified | — |
| I18 | Maintenance rule: new pages must first be added here with ID/route/status/primary action/data contract (L800-809) | process | current | Not followed for Trust/Operations: code and production tests exist, page inventory lacks them | contradicted | Process drift caused I11. |

## Findings

- `I11`/`I18`: the Local Console inventory is materially incomplete. Current code has dedicated `trust` and `operations` areas (`app.js:25-26,617-619,2968-2975`), and the production browser suite exercises them (`tests/ui/production/local-console.spec.ts:77-106`). The page still lists only L1-L9 and says the area nav is Overview/Setup/Evidence. This is both a doc gap and a breach of the page's own maintenance rule.
- `I02`: the observation/test evidence is stale. The page describes a one-off smoke at 390×844; there is now a committed Playwright suite, but its production viewports are 1440/1280 (desktop) and the prototype suite is 1440. There is still no committed 390×844 run or Remote screenshot.
- `I14`/`I15`: the Remote UI copy inventory is stale. The implementation is now zh-CN with different titles and labels (`仓库保护概览`, `仓库配置`, `证据与验证`, `发布与证据`, `租户审计`), and the old English strings are no longer the evidence. The route/data-contract claims remain accurate.
- `I12`/`I13`/`I16`: the Remote route gating, tenant/session behavior, publication contract, and read-only JSON flags are all backed by code/tests.
- `I03`-`I06`, `I08`, `I10`: the remaining L1-L9 route/API/data claims are still accurate for the pages they cover.
- Cross-page: `docs/design/ui/product-system-v2/page-specs.md` already specifies Trust and Instance Operations as product pages; the current Local Console inventory has not caught up.

## Proposed disposition

- `drift_type`: `sync-drift`
- `design_disposition`: add L10 Trust & Permissions and L11 Instance Operations to the Local inventory with current route/API/test evidence; update the observation/test section to the committed Playwright suite; refresh Remote copy columns to zh-CN or mark them target.
- `repair_target`: doc (page inventory); no source change required for the inventory gap itself.
- `owner_decision`: no for the inventory update; yes only if the new pages' product IA is still unapproved.
- Next action: update the Local page table/specs and Remote copy evidence; retain `experimental`/`unverified` labels and the existing route/API claims.

## Repair applied 2026-12-13T03:15Z

Doc-only repair applied: I11/I18 add L10 Trust & Permissions and L11 Instance
Operations with current routes, APIs, copy, handoff, and production-spec
evidence; I02 updates the observation/test sections to the committed Playwright
suite (1440/1280 production, 1440 prototype; no committed 390x844 run); I14/I15
refresh the R4-R8 Remote copy matrix to the shipped zh-CN titles and notes.
No source, design, or ledger change.
