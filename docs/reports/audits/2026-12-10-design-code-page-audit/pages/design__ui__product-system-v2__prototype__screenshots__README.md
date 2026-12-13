# Page audit: docs/design/ui/product-system-v2/prototype/screenshots/README.md

Base: `74b3f62`
Lifecycle: target/design evidence (prototype screenshots)
Audit state: code-verified
Doc reader: Kilo (coverage-2)
Code verifier: Kilo (coverage-2)
Evidence: full page read; PNG headers, link resolution, prototype files, and
cross-page Penpot status at `74b3f62`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Desktop 1440×1024 captures of the clickable prototype." (L3) | artifact/dimension | current | All seven PNGs have IHDR dimensions 1440x1024: `overview.png`, `setup.png`, `evidence.png`, `evidence-drawer.png`, `repositories.png`, `trust.png`, `instance-operations.png`. | verified | Exact size match. |
| C02 | These are design review artifacts, not production UI. (L3-4) | scope/non-claim | current | They are static captures under `docs/design/`; no production claim. | verified | Correct non-claim. |
| C03 | Prototype source is `../index.html` (the clickable prototype). (L3) | path/dependency | current | `docs/design/ui/product-system-v2/prototype/index.html` exists; `tests/ui/README.md:3-8` runs the static prototype suite. | verified | Link resolves. |
| C04 | Seven image links: Overview, Setup, Evidence, Evidence drawer, Repositories, Trust, Instance Operations. (L5-12) | path/count | current | All seven linked `.png` files exist; exactly seven images in the directory. | verified | The list includes the drawer as one of the seven artifacts. |
| C05 | "The screenshots reflect mock data and the target product structure." (L14) | status/scope | target | The prototype is explicitly static/data-mock (`product-system-v2/README.md:61-72`; `prototype/README.md`); no API wiring in `prototype/app.js`. | verified | Correct target/mock label. |
| C06 | "Penpot remains the editable design source once a Cloud workspace is available." (L14-15) | status/dependency | current | `penpot.md:5-8` says the editable Penpot Cloud file already exists (created 2026-12-11); the README was not updated by #890. | contradicted | Stale cross-page sentence; the Cloud workspace is no longer the blocker. |
| C07 | The screenshots are design review artifacts, not production UI; the prototype is the clickable reference. (L3-4) | non-claim | current | No production UI claim; the real local/Remote suites are separate (`tests/ui/README.md:3-8`). | verified | Correct boundary. |
| C08 | Screenshots cover the target product structure, not live state. (L14) | status | target | Product-system-v2 README defines the target design; no live claim. | verified | Correct target label. |

## Findings

- `C01`-`C05`/`C07`/`C08`: every local file claim is verified. The seven PNGs
  are 1440x1024, all links resolve, and the prototype source exists.
- `C06` is the only defect: the sentence assumes Penpot is unavailable, while
  `penpot.md` records that the file exists. `product-system-v2/README.md:82-87`
  and `prototype/README.md:12-13` carry the same stale sentence. Correction
  belongs in all three pages.
- No broken links and no unsupported production claim.

## Dependencies

- `../index.html` and all seven image files exist.
- Penpot status is owned by `penpot.md`; this page should reference it rather
  than repeat a stale availability condition.

## Proposed disposition

- `drift_type`: sync-drift
- `design_disposition`: update-doc
- `repair_target`: doc
- `owner_decision`: no
- Next action: replace the Penpot sentence with "Penpot is the editable source
  (`penpot.md`); this checkout carries the static captures." No other change.
