# Page audit: docs/design/ui/product-system-v2/penpot.md

Base: `74b3f62`
Lifecycle: target (design handoff; contains external-artifact status)
Audit state: design-judged
Doc reader: Kilo (coverage-2)
Code verifier: Kilo (coverage-2)
Evidence: full page read; Penpot-related commit history; prototype and UI
implementation checks; no access to the private Penpot workspace.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "The editable Penpot Cloud file exists (created 2026-12-11 in Personal Projects / Drafts) and is named `Change Harness UI v2 — Product System`." (L5-8) | external status/artifact | current | Commit `e00818f` (#890) records this statement, but the file is private and there is no link, file export, or reproducible evidence in the checkout. | not-found | Cannot be independently verified from the repository; owner evidence is required. |
| C02 | The file is private to the signed-in owner; its URL is recorded in the team workspace rather than this public document. (L7-8) | external status | current | No URL or workspace reference in the checkout. The choice to keep it private is consistent with the page, but the pointer itself is unverifiable. | not-found | This is an intentional privacy boundary, not a false public claim. |
| C03 | Current content boards: `00 Foundations`, `01 Components`, `02 Shell`, `03 High fidelity`, `04 Mid fidelity`, `05 Flows`, `06 Handoff`. (L10-19) | artifact content | current | No Penpot export or file in the repo. | not-found | External only. |
| C04 | The clickable HTML prototype remains the higher-fidelity interaction reference; Penpot currently uses imported SVG/PNG boards rather than a complete native component library. (L21-23) | status/quality | current | `prototype/index.html` and assets exist; no Penpot artifact to inspect. | not-found | External quality claim; cannot be verified. |
| C05 | File structure pages 1-7: Foundations, Components, Shell, High fidelity (Overview/Setup/Evidence), Mid fidelity (Repositories/Trust/Operations/Remote login/error), Flows, Handoff. (L27-38) | design/plan | target | Build spec only; no file evidence. | not-applicable | Target handoff structure. |
| C06 | Frame table: shell/overview/setup/evidence at 1440x1024; repositories/trust/operations mid; login/403/expired at 720x640. (L40-54) | design/plan | target | Target frame list; no file evidence. | not-applicable | Design plan. |
| C07 | Component list and 8px grid/token rule; pages instance components and never detach. (L56-68) | design/plan | target | Target component inventory; `product-design-system.md` is the token source. | not-applicable | Design plan. |
| C08 | Build order: Foundations → Components → Shell → high-fidelity → mid-fidelity → flows → export. (L70-78) | process | target | Target plan; no execution evidence. | not-applicable | Design plan. |
| C09 | Annotation checklist: purpose, zones, above-fold priority, one primary action, states/copy, data fields, handoff/security note, acceptance link. (L80-91) | process | target | Target process; no per-frame annotation artifact in the repo. | not-applicable | Design plan. |
| C10 | Export/handoff: PDF/PNG preview, SVG frames, token JSON/CSS, keep Penpot editable, link from design page; engineering maps components to `src/change_harness/local_ui/assets` and the Remote UI; "production implementation and browser gates are now merged." (L93-101) | implementation/status | current | Local UI source and assets exist (`src/change_harness/local_ui/assets/`); Remote UI source exists; `tests/ui/` has prototype/local/remote Playwright suites and `.github/workflows/ci.yml:228-265` has the `ui-browser` job. | verified | Implementation/browser-gate half is true; the Penpot export/link half is external. |
| C11 | Remaining build: replace imported boards with native components/variants/instances; build all frames; add annotations/connectors; run validation/sign-off; link the private file internally. (L103-109) | status/plan | target | Target plan; no evidence of completion. | not-applicable | Design work remains, by the page's own admission. |
| C12 | "seven prototype screens" and "five prototype flows". (L15, L37) | count | target | `prototype/README.md` lists seven pages; `tests/ui/README.md` covers prototype pages; no Penpot board to count. | not-applicable | Counts refer to the prototype/plan, not a live artifact. |
| C13 | 8px grids and token values come from `product-design-system.md`. (L56) | dependency/path | current | `docs/design/ui/product-system-v2/product-design-system.md` exists. | verified | Link resolves. |

## Findings

- `C01`-`C04`: the central "the editable Penpot file exists" claim cannot be
  verified from this repository. The only trace is the page and commit
  `e00818f` (#890); the file is private and the URL is deliberately not public.
  This is a documentation-evidence blocker, not a proven falsehood.
- Cross-page contradiction: `product-system-v2/README.md:82-87`,
  `prototype/README.md:12-13`, and `screenshots/README.md:14-15` still say the
  Penpot file cannot be created until a Cloud workspace is available. This page
  says it already exists. Those dependent pages need the correction, not this
  page.
- `C10`: the implementation/browser-gate claim is verified. Local UI assets and
  Remote UI source exist, and `tests/ui/` + the CI `ui-browser` job provide the
  browser gates. "Merged" is true; "required check" is not claimed here.
- `C05`-`C09`/`C11`/`C12`: these are build/handoff plans, correctly presented as
  remaining work, not as an implemented component library.
- Target claim correctly not implemented: the native Penpot component
  library/variants, complete frames, annotations/connectors, and sign-off.
- No broken Markdown links.

## Dependencies

- `product-design-system.md`, `validation.md`, `prototype/index.html`, and the
  local/Remote UI source all exist.
- The Penpot Cloud file is an external private artifact and is not auditable
  from this checkout.

## Proposed disposition

- `drift_type`: none
- `design_disposition`: keep-current
- `repair_target`: none
- `owner_decision`: yes
- Next action: owner provides an internal evidence pointer (or confirms the
  file/URL is recorded in the team workspace) so `C01`-`C04` can be verified;
  update the three dependent pages that still say Penpot is unavailable. Keep
  the remaining-build list as target work. No page edit is required if the
  owner accepts the external-evidence boundary.
