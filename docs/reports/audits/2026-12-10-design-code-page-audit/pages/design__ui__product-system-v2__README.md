# Page audit: docs/design/ui/product-system-v2/README.md

Base: `74b3f62`
Lifecycle: target (UI v2 product system design)
Audit state: design-judged
Doc reader: Kilo (coverage-2)
Code verifier: Kilo (coverage-2)
Evidence: full page read; prototype files and tests; UI source/assets;
cross-page Penpot status check at `74b3f62`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **target design** (2026-12-11). Not live. It does not change v0.1 authority, release claims, or the current implementation." (L3-4) | status | target | Header is explicit. | verified | Correct target label. |
| C02 | Product thesis: four questions in order; the UI is not a dashboard of internal gate stages; R3/canary/seats/policy internals are secondary. (L6-17) | product/design | target | Design text; no implementation claim. | not-applicable | Target product principle. |
| C03 | Locked decisions: dual-mode unified workbench; desktop only 1440x1024 primary / 1280 minimum, no mobile frames; enterprise calm; six product pages + Help; readiness split; four-step Setup wizard; extensible reviewer seats (at least three); capability-based permissions. (L19-41) | design/scope | target | `page-specs.md:3` confirms 1440x1024/1280; `product-design-system.md:63` confirms no horizontal scroll at 1280; the prototype and screenshots implement the seven-page shell. The reviewer-seat extensibility is not in code: `review/reviewer_onboarding.py:706-707` requires exactly three seats and `review/r3_seats.py:41` sets `MINIMUM_SEATS = 3`. | not-found | Most locked decisions are target design; "seats are extensible" is not implemented. |
| C04 | Documents list: product brief, IA, page specs, design system, flows, validation, Penpot, prototype. (L43-59) | dependency/path | current | All eight linked files exist; links resolve. | verified | Complete design document set. |
| C05 | The clickable prototype at `prototype/index.html` is a static, data-mock desktop prototype with local/remote toggle, repo switcher, seven pages, stepper, evidence drawer, add-repo modal, theme/mode context; intentionally not wired to any API. (L61-72) | behavior/path | current | `prototype/index.html`, `app.js`, `styles.css` exist; `index.html:49-51` has the mode toggle; `app.js` has no `fetch`/`XMLHttpRequest`/`/api/` call; `tests/ui/README.md:3-8` names the prototype suite. | verified | Prototype is static as claimed. |
| C06 | "What this round does not do: No production UI implementation or CSS changes. No mobile design. No release/tag/PyPI; release freeze stays. No backend/API/auth/tenant/HA/Managed HSM changes. No production claims for Remote UI or target service." (L74-80) | scope/status | current (round) | Release freeze is still current (`release-channels.md:8-20`), but production UI implementation did land after this design round: commit `140a9b5` (#851) shipped the v2 local shell and `f76d09d` (#870) aligned the Remote UI. The sentence is only true as a statement about that design round, not the current tree. | contradicted | Change "this round" to an explicit dated scope or remove the no-production-implementation line; the v2 shell and Remote UI are now in source. |
| C07 | "The approved primary tool is Penpot Cloud. A Penpot file cannot be created without a signed-in workspace, so this checkout contains the Penpot-ready specification and a clickable reference prototype." (L82-87) | status/dependency | current | `penpot.md:5-8` says the editable Penpot Cloud file **exists** (created 2026-12-11, `Change Harness UI v2 — Product System`). The README was not updated by #890. | contradicted | Cross-page contradiction with `penpot.md`; screenshots and prototype README carry the same stale sentence. |
| C08 | Penpot file is private to the signed-in owner; its URL is recorded in the team workspace, not the public doc. (L82-87; `penpot.md:5-8`) | external status | target | No repository evidence of the file or URL; the commit message for #890 is the only trace. | not-found | External claim cannot be independently verified from the checkout. |
| C09 | High fidelity: Overview, Setup, Evidence. Mid fidelity: Repositories, Trust, Instance Operations, Remote login/error. (L29-30) | design/fidelity | target | Target allocation; `penpot.md:33-54` lists matching frames. | not-applicable | Design plan, no live implementation claim. |
| C10 | "Reviewer seats are extensible: at least three seats are required; a repository with resources may add more." (L36-38) | product/count | target | Reviewer onboarding requires exactly three seats (`reviewer_onboarding.py:706-707`); the R3 builder sets a minimum of three (`r3_seats.py:41`); no add-more-seat path exists in the shipped CLI. | not-found | Target product decision is not implemented; do not cite it as current UI capability. |
| C11 | The prototype is intentionally not wired to any API; mock values are not product truth. (L71-72) | non-claim | current | No API calls in `prototype/app.js`; browser suite serves it statically. | verified | Correct non-claim. |
| C12 | Links to Penpot and prototype: `penpot.md`, `prototype/README.md`; both exist. (L56-59) | dependency/path | current | Files exist; links resolve. | verified | No broken links. |
| C13 | "No release/tag/PyPI changes; release freeze stays." (L77-78) | release/status | current | `docs/operations/release-channels.md:8-20` keeps the freeze; no v0.2 tag or PyPI release exists (PyPI names 404, live query 2026-12-13). | verified | Release claim is accurate. |

## Findings

- `C07`/`C08`: the Penpot status paragraph is stale. `penpot.md` records that
  the file exists, but this README still says it cannot be created. The same
  stale sentence appears in `prototype/README.md` and
  `prototype/screenshots/README.md`. The file/URL itself is external and cannot
  be verified from the repository.
- `C06`: "No production UI implementation" is only true for the design round.
  The current tree contains the v2 local shell (#851) and the v2 Remote UI
  (#870). The sentence should be scoped to the date of the design round rather
  than read as a current non-claim.
- `C03`/`C10`: reviewer-seat extensibility is a target product decision, not
  shipped behavior. The current reviewer CLI requires exactly three seats
  (`reviewer_onboarding.py:706-707`), and the R3 candidate builder sets a
  minimum of three (`r3_seats.py:41`).
- `C05`: the prototype claims are verified: static, mock, local/remote toggle,
  seven pages, no API wiring.
- Target claims correctly not live: the dual-mode unified workbench, the
  desktop frame system, and the six-page product structure. The page says so.
- No broken Markdown links.

## Dependencies

- All design and prototype links resolve.
- `penpot.md` is the only source for the external Penpot claim; it is private
  and intentionally not linked in the public doc.

## Proposed disposition

- `drift_type`: sync-drift
- `design_disposition`: update-doc
- `repair_target`: doc
- `owner_decision`: no
- Next action: update the Penpot paragraph to match `penpot.md` (file exists,
  private URL elsewhere) or add a dated "at design time" qualifier; scope the
  "no production UI implementation" sentence to the design round. Keep the
  target labels and the prototype description.
