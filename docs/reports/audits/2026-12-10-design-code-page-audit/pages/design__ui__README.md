# Page audit: docs/design/ui/README.md

Base: `74b3f62`
Lifecycle: mixed (design charter with current-v1 and experimental-Remote claims)
Audit state: code-verified
Doc reader: Kilo (coverage-2)
Code verifier: Kilo (coverage-2)
Evidence: full page read; local UI source/assets and tests; Remote UI router,
assets and tests; live `main protection` ruleset query on 2026-12-13.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | Status: design charter (2026-12-10); not a release/production/Remote-live claim; implementation and tests win over this page. (L3-7) | status | current | Page header and status line are explicit; no release promise. | verified | Correct non-claim. |
| C02 | "Local Console（`ch ui`）是当前的本地只读控制台 ... 当前 v1，单列产品界面，已实现"; Remote UI is optional/experimental. (L35-38, L56-63) | status | current | `ch ui` exists and is implemented (`src/change_harness/local_ui/`), but the shipped local shell is the UI v2 shell: commit `140a9b5` (#851) "ship the v2 local console shell and page hierarchy" added the sidebar/area shell in `src/change_harness/local_ui/assets/index.html:17-87`; tests target the v2 areas. | contradicted | "current v1" predates #851/#870. The page still describes the pre-v2 page set. |
| C03 | Local display states: 未接入 / 接入中 / 待验证 / 已受保护 / 需处理 / 部署实例, with the listed primary buttons. (L89-98) | wording/state | current | `src/change_harness/local_ui/assets/app.js:4-11` defines actual labels: 未配置 / 配置中 / 待验证 / 保护已生效 / 需要处理 / 维护者实例. `src/change_harness/hosts/protection.py:27-32` defines the state keys `unconfigured/in_progress/protected/attention/pending_verification`. | contradicted | The page's conceptual state table is not the shipped copy. `content-local.md` uses yet another target vocabulary. |
| C04 | Local IA: hash routes `#/r/<id>`, `/setup`, `/evidence`, `#/repos`, `#/help`; area nav only 概览/接入/证据; trust/config are legacy hashes. (L126-149) | path/navigation | current | `src/change_harness/local_ui/assets/index.html:77-86` has five area entries: 概览/接入/证据 plus 信任与权限/实例运维. `app.js:21-27` has `AREA_LABELS` for overview/setup/evidence/trust/operations; `app.js:643-648` has no `trust` legacy mapping because trust is a live route. `tests/ui/README.md:103-108` tests Trust and Instance Operations as real pages. | contradicted | The IA table omits two shipped pages and calls trust a legacy hash. |
| C05 | Local console binds `127.0.0.1`; the random bearer token arrives in the URL fragment and is stored in `sessionStorage`, never a cookie/query string; every `/api/v1/*` requires it. (L127-129, L58-60) | security/command | current | `src/change_harness/local_ui/server.py:5-16,792-828`; `src/change_harness/local_ui/api.py:37,60-62`; `app.js:3128-3144`. | verified | Exact boundary matches code. |
| C06 | UI is not an adjudicator: no signing, permit minting, App/secret/root creation, or merge; the only repo write is a previewed local scaffold, and add-repo writes only the workspace registry. (L39-40, L74-77, L108, L138) | authority/security | current | `src/change_harness/local_ui/server.py:5-16` and `api.py:5,37`; the scaffold endpoint requires a preview token (`server.py:463-500`); `app.js` has no merge/sign flow. | verified | Read-only/authority boundary is correctly stated. |
| C07 | Remote UI is experimental, single-tenant/single-node, read-only, GitHub OAuth, with routes login/start/callback/dashboard/config/evidence/publication/audit/logout and fixed error pages. (L58-63, L151-166) | status/path | current | `services/control-plane/src/control_plane/remote_ui/web.py:16-33,1525-2057`; `tests/ui/README.md:113-130`; `services/control-plane/tests/test_control_plane_web.py`. | verified | Experimental label is correct. |
| C08 | "Remote UI：current pages are English"; remote pages must not silently fork Local semantics. (L62; same claim in `content.md:29`) | wording | current | `services/control-plane/src/control_plane/remote_ui/assets.py:8-11` says "formal Chinese product copy"; `assets.py:1032-1036` nav labels are 概览/配置/证据/审计/发布; `assets.py:1103` is `<html lang="zh-CN">`; `tests/ui/production/remote-console.spec.ts:23-28` asserts Chinese titles. | contradicted | The Remote UI was switched to Chinese by #870 after this page was written; the design pages (`content-remote.md`, `remote-ui.md`) also still claim English. Owner must decide which side is authoritative. |
| C09 | Remote badges come from provider strings (approved/granted/verified), are only good/bad/neutral normalized, and are not authorization evidence. (L100-102) | behavior/authority | current | `assets.py:1000-1026` (`_css_tone`, `status_pill`); `web.py` renders provider fields without treating them as a permit. | verified | Correct non-authority reading. |
| C10 | Publication JSON is fixed `authorizes_merge: false`; `/ui/publication` and `/ui/api/publication` are read-only. (L163) | API/authority | current | `web.py:2006-2015,2584`; `publication_requests/coordinator.py:304,353`; `services/control-plane/tests/test_control_plane_web.py:1314`. | verified | Exact non-claim. |
| C11 | `v0.1.0.dev0` is an experimental preview and the release freeze is still in force; a tag is not production support. (L111, L342-345) | release/status | current | Live GitHub release is a prerelease published 2026-12-10T10:05:51Z; `docs/operations/release-channels.md:8-20` still records the freeze and experimental exception. | verified | Accurate. |
| C12 | The live ruleset does not yet enforce `change-harness/verdict`, so Local must not treat "required check exists" as proof of protection. (L115-118) | live-control | current | Live `main protection` ruleset 27826412 (queried 2026-12-13) requires only `test`, `test-311`, `ledger-integrity`, with an `always` user bypass; no verdict/root check. | verified | Matches the required-check gap. |
| C13 | Local has skip link, visible focus, reduced-motion, aria-modal drawer/dialog, Escape close, live regions and labeled theme toggle; Remote does not declare skip link, focus-visible, or reduced-motion. (L317-323) | accessibility | current | Local: `styles.css:206-239,2215`; `app.js:707-742`; drawer/dialog roles. Remote: skip link and focus-visible **do** exist (`assets.py:154-171,1111`); no `prefers-reduced-motion` in Remote CSS. | contradicted | The Remote half is stale; #810 added the skip link/focus ring. Only the reduced-motion clause remains true. |
| C14 | Local was observed at 1440x900 and 390x844 with no horizontal overflow; Remote was not observed on a real instance. (L310-313) | observation | current | The committed browser suite uses 1440x1024 and 1280 widths (`tests/ui/playwright.config.ts:29`; `production/local-console.spec.ts:130-133`); no 390x844 test exists. `tests/ui/README.md:132-140` explains the real-Remote fixture boundary. | verified | The Remote live-instance caveat remains true; the 390x844 observation is not reproducible from the committed tests. |
| C15 | Drawer/dialog focus trap and return are not confirmed in automation; Add repository returns focus, detail drawer does not explicitly. (L327-328, L356) | behavior/a11y | current | `app.js:726-742` stores `state.lastFocus` on `openDrawer` and restores it on `closeDrawer`; `app.js:2998-3011` does the same for the add-repo dialog; `tests/ui/README.md:109` says keyboard tests cover "restored focus". | contradicted | The source now restores focus for the detail drawer; the open question should be closed or narrowed to automated assertions. |

## Findings

- The highest-impact drift is `C02`/`C04`: this "current v1" charter predates
  the shipped v2 local shell (#851) and now omits the real Trust and Instance
  Operations pages while calling `trust` a legacy hash.
- `C03` is a straightforward copy/state-label drift: the page, code, and
  `content-local.md` use three different vocabularies.
- `C08` is a design/implementation conflict, not just a typo: the page (and
  `content.md`) says Remote is English, while the shipped Remote UI is Chinese
  (`lang="zh-CN"`). The design pages `content-remote.md`/`remote-ui.md` also
  still describe English, so the contradiction is page-family-wide.
- `C13`/`C15` are stale implementation observations: the skip link/focus ring
  and drawer focus restoration now exist. `C14`'s 390x844 observation has no
  committed test evidence.
- `C05`-`C12` are verified current claims; the read-only, loopback, token,
  publication, release and live-ruleset boundaries are accurate.
- No broken Markdown links in this page.

## Dependencies

- All links resolve: local-ui, control-plane Remote UI, release channels,
  design audit, page inventory, product-system-v2.
- The page depends on the live ruleset and release state; both were queried,
  not inferred.

## Proposed disposition

- `drift_type`: sync-drift
- `design_disposition`: evaluate-design
- `repair_target`: both
- `owner_decision`: yes
- Next action: owner decides whether Remote UI is English (target docs win) or
  Chinese (current code wins), then update this charter to the shipped v2 page
  set and actual labels; refresh the Remote a11y/focus claims and cite the
  browser tests. Do not keep describing the current v1 IA as current.
