# Page audit: docs/design/ui/product-system-v2/page-specs.md

Base: `74b3f62` (current-main page; ledger `base_sha`)
Lifecycle: target (UI v2 product system)
Audit state: design-judged
Doc reader: kilo (page-first audit)
Code verifier: kilo (page-first audit)

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| P01 | "All frames are desktop 1440×1024. Minimum supported desktop width is 1280." (L3) | layout | target | `docs/design/ui/product-system-v2/README.md:20-21` (1440×1024 primary, 1280 minimum); screenshots README says desktop 1440×1024; `tests/ui/playwright.config.ts` uses 1440×1024 | verified | Consistent target constraint. |
| P02 | Repositories page: search/filters/Add repository, table columns, local one row vs remote tenant-scoped rows (L7-30) | page spec | target | `prototype/index.html:196-207` has the repositories page, search/filter/add; README lists Repositories; prototype mode toggle changes local/remote context | verified | Prototype matches the spec. |
| P03 | Overview: status hero, max-3 blockers, three evidence cards; states unconfigured/in-progress/pending/protected/needs-attention/maintenance/error (L32-70) | page spec | target | `prototype/index.html:67-125`; `page-specs.md:60-70`; current local UI also implements equivalent states (`src/change_harness/local_ui/api.py:1063-1135`; `assets/app.js` overview render) | verified | Target structure exists in prototype; local product is partially aligned. |
| P04 | Setup: four steps (prepare, identity/credentials, root/reviewers, verify), stepper + step panel, read-only remote (L72-104) | page spec | target | `prototype/index.html:127-165` (stepper, step panels); current local setup has four phases (`tests/integration/ui/test_ui_server.py:539-560`) | verified | — |
| P05 | Evidence: three summary cards, filters, table/timeline, detail drawer, row fields (L106-131) | page spec | target | `prototype/index.html:167-192` (summary, filters, evidence table, drawer); `tests/ui/production/local-console.spec.ts:47-68` exercises evidence rows/drawer | verified | — |
| P06 | Trust & permissions: reviewer seats at least three, add-seat tile, root/trust anchors, review policy/quorum, credentials/rotation; repository-level, read-only remote (L133-150) | page spec | target | `prototype/index.html:208-222` (seat grid, add-seat button, root/policy, credentials); current local UI has a Trust area tested at `tests/ui/production/local-console.spec.ts:77-92` | verified | — |
| P07 | Instance Operations: R3 activation, canary, policy bundle, service/store/audit health, release/rollback; operator/security only, explicitly not consumer deployment (L152-169) | page spec | target | `prototype/index.html:225-234`; current local UI has an Operations area tested at `tests/ui/production/local-console.spec.ts:94-106` | verified | — |
| P08 | Help + remote login/error: version/glossary/security/docs; login with GitHub; callback; tenant denied; expired session; store unavailable (L171-186) | page spec | target | `prototype/index.html:235-243` (Help); Remote routes exist (`services/control-plane/src/control_plane/remote_ui/web.py:1518-2085`) | verified | — |
| P09 | Common states: `Protected | 保护已生效 | 查看证据`; `Maintenance root | 维护者实例 | 查看说明` (L188-198) | copy/state | target | Local supports `保护已生效` only with a fresh snapshot (`docs/design/ui/local-console.md:77,177-181`); current local UI terms the self-hosted state `部署实例` (`docs/design/ui/content-local.md:39-41,65`). Remote UI target explicitly forbids protected without a protection snapshot (`docs/design/ui/content-remote.md:20,256-273`; `remote-ui.md:30-34,83`) | contradicted | Cross-target contradiction: `page-specs` treats protected/maintenance as common product states without mode qualifiers, while the Remote target forbids protected and the current local copy uses `部署实例`. |
| P10 | "Six product pages + Help": Repositories, Overview, Setup, Evidence, Trust, Instance Operations, Help (L152-186; parent README L26-38) | IA/count | target | Six named product pages plus Help; prototype has all; no seventh product page in the prototype | verified | Count is consistent if Help is excluded. |
| P11 | Page has no lifecycle/status label of its own; parent README says "Status: target design (2026-12-11). Not live." | status | target | `docs/design/ui/product-system-v2/README.md:3-5`; this page begins directly with layout text (L1-5) | not-found | The page relies on the parent for its target label; the task's "explicit target labels" rule is met only transitively. |
| P12 | Dependency links: product brief/IA/design system/flows/validation/penpot/prototype (parent README L40-56); screenshots (prototype README L11-13) | dependency | target | All linked files exist; `prototype/index.html`, `prototype/screenshots/*.png`, `penpot.md` exist | verified | Links resolve. |
| P13 | "Remote mode is read-only: no local writes, no secret entry, no command execution" (L100-101,L150) | authority | target | Remote UI implementation has no config write/secret entry route; local console does not accept secrets; current remote test asserts no text/password inputs (`services/control-plane/tests/test_control_plane_web.py:931-947,984-1000`) | verified | Read-only target is reflected in current Remote routes. |

## Findings

- `P09`: the main design conflict. `page-specs` presents `保护已生效` (protected) as a common product state, while the Remote UI target pages explicitly prohibit rendering protected without a fresh protection snapshot, required checks, and evidence (`content-remote.md:256-273`, `remote-ui.md:30-34,83,1070-1071`). `page-specs` does not qualify the state by mode or add a Remote protection data contract. It also uses `维护者实例`, while the current local copy uses `部署实例`; the parent glossary defines `维护者实例`, so this may be an intentional rename, but no mapping is stated.
- `P11`: the page itself has no status/lifecycle line. Its target status is explicit in the parent README, so the dependency is discoverable, but a standalone reader cannot tell current vs target from the page. This is a minor label gap under the audit rule.
- `P03`/`P04`/`P06`/`P07`: the target page structure is fully represented in the clickable prototype, and the local console has already implemented Trust/Operations areas. The page is not "unimplemented" as a local target; the Remote variant remains target.
- `P10`: the "six product pages + Help" count is internally consistent (six + Help).
- `P12`: all dependency links and prototype/screenshot assets exist.
- Cross-page: the protected-state conflict is shared with `remote-ui.md` and the current Remote UI implementation (`web.py:2332-2362`), which actually renders `保护已生效` from three badges — so the contradiction is not merely between two design pages.

## Proposed disposition

- `drift_type`: `design-gap`
- `design_disposition`: keep the UI v2 target structure; add an explicit status/lifecycle line; qualify protected/maintenance states by mode (local vs remote) and either add the Remote protection data contract or state that Remote cannot show them; reconcile `维护者实例` vs `部署实例`.
- `repair_target`: doc (page-specs and, if the protected rule changes, content-remote/remote-ui); implementation only if the Remote protected state is approved.
- `owner_decision`: yes — protected-state data contract and terminology are product/architecture decisions.
- Next action: add the status line and mode qualifiers; route the protected-state conflict to the owner queue with content-remote/remote-ui and the Dashboard implementation.
