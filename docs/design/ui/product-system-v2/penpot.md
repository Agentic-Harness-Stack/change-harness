# Penpot build and handoff

## Status

Approved tool: **Penpot Cloud free workspace**. No Penpot MCP or signed-in
workspace exists in this environment, so the Penpot file cannot be created
here. The clickable HTML prototype is the reviewable reference; the steps below
are the exact Penpot build plan.

## File

Name: `Change Harness UI v2 — Product System`

Pages:

1. `00 Foundations` — color/type/spacing/radius/shadow/status semantics.
2. `01 Components` — component library with variants.
3. `02 Shell` — local collapsed/expanded, remote expanded, context bars.
4. `03 High fidelity` — Overview, Setup, Evidence at 1440×1024.
5. `04 Mid fidelity` — Repositories, Trust, Instance Operations, Remote
   login/error.
6. `05 Flows` — five prototype flows with connectors.
7. `06 Handoff` — token JSON, measurements, component mapping, open questions.

## Frames

| Frame | Size | Fidelity |
|---|---|---|
| `Shell/Local/Expanded` | 1440×1024 | high |
| `Shell/Remote/Expanded` | 1440×1024 | mid |
| `Overview/Local/Needs attention` | 1440×1024 | high |
| `Overview/Local/Protected` | 1440×1024 | high |
| `Setup/Local/Step 2` | 1440×1024 | high |
| `Setup/Remote/Read-only` | 1440×1024 | mid |
| `Evidence/Local` | 1440×1024 | high |
| `Repositories/Local` | 1440×1024 | mid |
| `Trust/Local` | 1440×1024 | mid |
| `Operations/Operator` | 1440×1024 | mid |
| `Login` / `403` / `Expired` | 720×640 | mid |

Use 8px grids and the token values in [product-design-system.md](product-design-system.md).
Build components on `01 Components`; pages instance them, never detach.

## Components

- Button variants: primary, secondary, ghost, danger, icon, small.
- Status pill variants: ok, warn, danger, muted, info.
- Input/select/search/field-error.
- Panel/card with header slot.
- Stepper step: done, active, locked.
- Task/blocker row, reviewer seat, add-seat tile, evidence row, table row.
- Drawer, modal, empty state, loading skeleton, error banner, command block.
- Sidebar repo row, context bar, tabs, right-rail card.

## Build order

1. Foundations: tokens and type.
2. Components and variants.
3. Shell local/remote.
4. High-fidelity Overview → Setup → Evidence.
5. Mid-fidelity Repositories → Trust → Operations → auth/error.
6. Flow connectors and annotations.
7. Export and handoff.

## Annotation checklist

Every frame gets:

- purpose and user question;
- layout zones and measurements;
- above-the-fold content priority;
- one primary action;
- all states and copy;
- data fields/API source;
- handoff/security note;
- acceptance link.

## Export / handoff

- Export a PDF/PNG preview for review.
- Export SVG frames for engineering reference.
- Export tokens as JSON/CSS custom properties.
- Keep the Penpot file as the editable source; link it from the design page.
- Engineering maps components to `src/change_harness/local_ui/assets` in a later
  implementation phase; no production CSS change in this design phase.

## Blocker

Owner must provide/sign in to a Penpot Cloud workspace. Once available:

1. create the file with the page/frame structure;
2. import or rebuild the prototype frames;
3. run the [validation](validation.md) walkthrough;
4. sign off before UI implementation.
