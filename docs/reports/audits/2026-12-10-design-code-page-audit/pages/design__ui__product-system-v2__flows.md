# Page audit: docs/design/ui/product-system-v2/flows.md

Base: `74b3f6244283726798a613248e4259de9bccce66`
Lifecycle: target (UI v2 prototype flows; parent README says target/not live)
Audit state: design-judged
Doc reader: kilo (coverage-3)
Code verifier: kilo (same pass, read-only repo inspection)

Labeling: this page has no status line of its own. Its parent
`docs/design/ui/product-system-v2/README.md:3-5` says "Status: **target design**
(2026-12-11). Not live." and the prototype README says it is a static
data-mock. The page is therefore a target/prototype flow, not a current live-UI
claim. The strongest defect is the universal "minimum three seats" requirement,
which conflicts with the admission design's risk-profile seat counts.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | Local first run: empty repositories -> add repository modal -> unconfigured overview -> four setup steps (verify checkout/config/profile and scaffold preview; App/browser handoff and secrets via terminal; root/reviewer handoff; required check/canary/verify and protection snapshot) -> protected overview with evidence summary (L3-13). | workflow/order | target/prototype | Page L3-13; local UI phases are `prepare`, `identity`, `root`, `verify` (`src/change_harness/local_ui/api.py:1428-1434`); prototype has the setup stepper and step panels (`docs/design/ui/product-system-v2/prototype/index.html:148-180`); parent status is target (`product-system-v2/README.md:3-5`) | verified | Flow matches the v2 prototype/local setup shape. The page does not say "target" itself; it relies on the parent README. |
| C2 | Failure branches: step verification failure -> inline error/exact fix/retry; secret/root required -> handoff card, never a browser field; snapshot expired -> "需要处理" and re-verify (L15-19). | behavior/error | target/prototype | Page L15-19; local UI uses handoff/terminal task kinds and error notices; protection snapshot freshness/attention logic is in `src/change_harness/hosts/protection.py:104-160`; no secret input in the local shell (`index.html:127-146`) | verified | Current local UI supports the branch semantics; the page is still a prototype/target flow. |
| C3 | Blocked/fix flow: overview "需要处理" -> blocker drawer (evidence/impact/fix) -> terminal/browser handoff -> "I ran it, re-check" -> "待验证" or "保护已生效" (L21-27). | workflow | target/prototype | Page L21-27; local UI drawer/handoff and refresh paths exist (`app.js:726-741`; setup tasks); prototype drawer/flow exists (`prototype/index.html`) | verified | Prototype/flow is coherent; no live claim. |
| C4 | "Trust page shows the minimum three seats"; "添加席位" opens extension; new seat requires name, owner, public-key handoff, test; update policy/quorum; do not remove a quorum-required seat without a policy update (L29-35). | design/authority | target/prototype | Page L29-35; prototype Trust panel says "最低 3 席" and has an add-seat tile (`prototype/index.html:212-217`); `build_seat_registry_candidate` also requires >=3 bindings (`src/change_harness/review/r3_seats.py:31,384-404`); **but** the admission design is risk-profile-based: R1 1 seat, R2 2, R3 owner + independent/security, C0 2 scoped + root (`docs/design/design-contract.md:329-332`), and D40 says "R1 one seat; R3 uses role-based ... not a universal three-seat rule" (`docs/design/research/design-decision-register.md:56`); reviewer onboarding says "three seats is one R3 pilot shape, not a universal requirement" (`docs/design/admission/reviewer-onboarding.md:175`) | contradicted | The UI target imposes a universal minimum that contradicts the admission target and D40. This is a target-vs-target conflict, not an implementation gap. |
| C5 | Local evidence audit: Evidence page has three summaries; filter by type/time/status; open row drawer; inspect proof/source/freshness/limitation; move to Trust if reviewer/root-related (L37-43). | workflow | target/prototype | Page L37-43; local UI evidence summary/drawer paths exist; prototype Evidence panel and drawer exist (`prototype/index.html`; `tests/ui/specs/evidence.spec.ts`) | verified | Prototype/local shape matches. |
| C6 | Remote operator: GitHub login; tenant/repository/operator context bar; tenant-scoped read-only repositories; read-only overview/evidence/trust; Instance Operations for R3/canary/policy/health (L45-53). | workflow/remote | target/prototype | Page L45-53; prototype has local/remote toggle and Instance Operations page; live Remote UI currently exposes overview/config/evidence/audit/publication and no Trust or Instance Operations route (`services/control-plane/src/control_plane/remote_ui/web.py:1710-1983`); `docs/design/ui/remote-ui.md:3` keeps Remote experimental | not-applicable | Target prototype only. The live Remote UI does not have the Trust/Instance Operations pages described here. |
| C7 | Remote errors: tenant denied/403 -> reason + contact, no navigation; expired session -> re-login, preserve return target; store/service unavailable -> retry + diagnostic code, never fake empty state; unknown repository -> no data + safe back link (L55-60). | error/behavior | target/current | Page L55-60; Remote UI has fixed error pages for 401/403/503/500/expired and store-unavailable paths (`services/control-plane/src/control_plane/remote_ui/web.py:1547-1832`; `docs/design/ui/remote-ui.md:471`); no fake empty state observed | verified | Error semantics match the Remote UI implementation direction. |
| C8 | "Open `prototype/index.html`"; toggle 本地/远程; tabs Overview/Setup/Evidence/Trust/Instance Operations; stepper; drawers; add-repo modal; "The prototype is data-mock and does not call a backend." (L62-72) | prototype/path | current | `docs/design/ui/product-system-v2/prototype/index.html` exists; prototype `app.js` has no `fetch`/XHR/WebSocket calls; README says static data-mock (`prototype/README.md:1-12`) | verified | Accurate. |
| C9 | Setup handoff: App/browser installation and environment/secrets through a terminal handoff, re-check; root and reviewer handoff, re-check (L9-11). | behavior/security | target/prototype | Page L9-11; local UI setup task descriptions include `kind: terminal`/handoff and no secret inputs; prototype step 2/3 panels show handoff copy | verified | No browser secret field; flow matches the local UI boundary. |
| C10 | Snapshot expired -> Overview "需要处理"; re-verify (L19; also C2). | behavior/timing | target/prototype | `src/change_harness/hosts/protection.py:104-160` freshness maps stale snapshot to attention; local UI renders attention/fix action | verified | Current state machine supports the flow. |
| C11 | "Do not remove a seat that is required by the current quorum without a policy update" (L35). | authority/policy | target | Page L35; no UI/API seat-removal flow enforces this; reviewer onboarding/registry editing is root-managed; the statement is a product rule, not a code behavior | not-applicable | Target rule; no implementation to verify. |
| C12 | Remote mode shows Trust/Instance Operations as pages; local mode first-run starts in overview/unconfigured; mode toggle changes context bar (L45-53, L66-68). | UI/navigation | target/prototype | Prototype `app.js` toggles `remote-mode`, hides/shows pages, and changes context text (`prototype/app.js:43-100`); the live Remote UI lacks the Trust/Instance Operations routes (C6) | verified | Prototype behavior verified; live parity is target. |
| C13 | "New seat requires name, owner, public key handoff, and test" and "adding a seat updates review policy/quorum" (L33-34). | workflow/authority | target/prototype | Page L33-34; reviewer onboarding target describes owner/key/handoff/test and plan/quorum update (`docs/design/admission/reviewer-onboarding.md:160-180`); live registry builder requires >=3 bindings and signs offline; no live add-seat UI/API beyond the prototype | not-applicable | Target flow; the prototype add-seat tile is mock-only. |

## Findings

- `C4` is the material contradiction. The UI v2 product system and this page
  say a repository has a universal minimum of three reviewer seats. The
  admission design says the count is risk-profile-driven (R1 1, R2 2, R3
  owner + independent/security) and D40 explicitly rejects a universal
  three-seat rule. The same "minimum 3" wording appears in
  `product-system-v2/README.md:36`, `information-architecture.md:39,66`,
  `page-specs.md:88,139`, and `product-design-system.md:61`, so fixing this
  page alone would leave the sibling pages contradictory.
- `C6`/`C12`: the flow describes Remote Trust and Instance Operations pages that
  the live Remote UI does not expose. The prototype does expose them, and the
  page is a prototype-flow document, so this is target-only rather than a false
  current claim. The page should say so in its own header rather than relying on
  the parent README.
- `C1`/`C9`/`C10`: the local flow matches the current setup/state model and the
  no-secret-field boundary. The prototype is explicitly data-mock and has no
  backend calls (`C8`), so no live behavior is implied.
- `C7`: Remote error semantics are implemented in the current server-rendered
  UI; this is the one part of the remote flow that is more than prototype.
- No implementation of seat extension beyond the prototype was found: the
  add-seat action is prototype-only, and the live registry is built/signed
  offline. That is consistent with the target label.
- Design/implementation conflict: C4 (seat minimum) is target-vs-target, not
  target-vs-code. C6/C12 are target-only and should be labeled.

## Proposed disposition

- `drift_type`: `design-conflict` for C4; `valid-unimplemented` for the Remote
  Trust/Instance Operations flow and seat extension; no current-state drift in
  the prototype mechanics.
- `design_disposition`: align the UI v2 target with the admission design. Replace
  "minimum three seats" with the risk-profile rule (R1 1, R2 2, R3 owner +
  independent/security; C0 two scoped + root), or explicitly scope the
  three-seat rule to an R3 pilot as an owner decision. Add a status line to this
  page: target/prototype, not live.
- `repair_target`: doc (this page and the sibling v2 pages that repeat the
  minimum-three rule). No implementation repair is required for the prototype
  flow itself.
- `owner_decision`: yes if the product wants a universal three-seat display
  rule despite D40; otherwise no, because D40 already decides the admission
  model.
- Next action: fix the seat-count wording across the v2 product system, add the
  target/prototype label to `flows.md`, and mark Remote Trust/Instance
  Operations as target pages not yet in the live Remote UI.
