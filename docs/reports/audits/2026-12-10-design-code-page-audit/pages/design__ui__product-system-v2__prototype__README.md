# Page audit: docs/design/ui/product-system-v2/prototype/README.md

Base: `74b3f62` (current-main page; ledger `base_sha`)
Lifecycle: target (static design prototype, not production code)
Audit state: design-judged
Doc reader: kilo (page-first audit)
Code verifier: kilo (page-first audit)

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| T01 | "Open index.html in a browser. This is a static, data-mock reference … not production code." (L3-4) | status | target | `prototype/index.html` exists (25 KB); prototype README is linked from `product-system-v2/README.md:55`; no API wiring in `app.js` | verified | Correctly non-production. |
| T02 | "Desktop-only frames and interactions." (L6) | layout | target | `product-system-v2/README.md:21` desktop-only; prototype CSS/screenshots are desktop 1440×1024 | verified | — |
| T03 | "Local/remote mode toggle." (L7) | interaction | target | `index.html:49-52` mode group with local/remote buttons; `app.js` handles mode | verified | — |
| T04 | "Repositories, Overview, Setup, Evidence, Trust, Instance Operations, Help." (L8) | page inventory | target | `index.html`: repositories `:196`, overview `:67`, setup `:127`, evidence `:167`, trust `:208`, operations `:225`, help `:235` | verified | All seven surfaces present. |
| T05 | "Setup stepper, evidence drawer, add-repo modal." (L9) | interaction | target | `index.html`: stepper/step panels `:127-165`; evidence drawer `:247`; add-repo modal `:253`; `app.js` open/close handlers `:115-152` | verified | — |
| T06 | "Do not use mock values as live product state." (L11) | status | target | Prototype uses static mock data; `product-system-v2/README.md:52-54` repeats "Do not treat mock values as product truth" | verified | — |
| T07 | "Desktop captures are in screenshots/README.md." (L11-12) | evidence | target | `prototype/screenshots/README.md` lists seven 1440×1024 captures; all seven PNGs exist (`overview`, `setup`, `evidence`, `evidence-drawer`, `repositories`, `trust`, `instance-operations`) | verified | — |
| T08 | "Penpot is the editable design source once a Cloud workspace is available; see penpot.md." (L12-13) | dependency/status | target | `product-system-v2/penpot.md:5-7` says the editable Penpot Cloud file **exists** (created 2026-12-11 in Personal Projects/Drafts) and records its current contents; only a complete native component library remains | contradicted | Penpot file exists; the README still says "once a Cloud workspace is available". |
| T09 | Link to `screenshots/README.md` and `../penpot.md` (L11-13) | dependency | target | Both files exist; penpot.md is the authoritative status source | verified | Links resolve; content conflict is T08. |

## Findings

- `T08`: the only material contradiction. The prototype README says Penpot becomes the editable source "once a Cloud workspace is available", but `penpot.md` records that the Cloud file already exists (created 2026-12-11) with foundations/components/shell/high-fidelity/mid-fidelity/flows/handoff pages. The remaining gap is the native component library, not workspace availability.
- `T01`-`T07`/`T09`: all prototype page/toggle/stepper/drawer/modal/capture claims match the files on disk. The screenshots are design-review artifacts, not production UI, as labeled.
- No target-label ambiguity at the page level: the parent product-system README explicitly says target design; this prototype README is descriptive of the static artifact.
- No source or implementation gap is claimed here; the page correctly bounds itself to a mock prototype.

## Proposed disposition

- `drift_type`: `doc-stale`
- `design_disposition`: keep the prototype description; correct the Penpot sentence to say the Cloud file exists and the remaining work is the native component library.
- `repair_target`: doc
- `owner_decision`: no
- Next action: update L12-13 to match `penpot.md`; no other change.
