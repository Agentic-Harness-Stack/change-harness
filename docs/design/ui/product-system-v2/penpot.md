# Penpot build and handoff

## Status

The editable Penpot Cloud file exists (created 2026-12-11 in Personal Projects /
Drafts) and is named `Change Harness UI v2 — Product System`. It is private to
the signed-in owner; the file URL is recorded in the team workspace rather than
in this public document.

Current file contents:

- `00 Foundations` — Penpot Board containing the foundation/reference board.
- `01 Components` — a native main component with a Penpot variant.
- `02 Shell` — a Penpot Board for the local/remote shell.
- `03 High fidelity` — a Penpot Board with the high-fidelity reference sheet.
- `04 Mid fidelity` — a Penpot Board with Repositories/Trust/Operations.
- `05 Flows` — a Penpot Board with first-run, blocked/fix, and remote flows.
- `06 Handoff` — a Penpot Board with token/implementation/acceptance notes.

Native tokens are active in the `light` theme / `core` set:

- 10 color tokens (`bg`, `surface`, `text`, `muted`, `faint`, `accent`,
  `accent-soft`, `success`, `warning`, `danger`).
- 4 font-size tokens (`display`, `heading`, `body`, `small`).
- 3 border-radius tokens (`card`, `control`, `pill`).
- 3 spacing tokens (`page`, `section`, `gap`).

Review comments are present on `02 Shell` and `06 Handoff`. The file still
needs a dedicated per-component library (button/status/card/stepper/evidence),
full native 1440×1024 frames for each page, prototype connectors, and product
owner signoff. The imported/reference boards are retained as visual references;
they are not a substitute for those native components.

The clickable HTML prototype remains the higher-fidelity interaction reference.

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

## Planned frames

The table is the target frame inventory. The current file contains page-level reference boards; these individual frames are still to be split out.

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

## Planned components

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
- Engineering maps components to `src/change_harness/local_ui/assets` and the
  Remote UI in `services/control-plane`; production implementation and browser
  gates are now merged.

## Remaining build

1. Replace imported boards with native components, variants, and instances.
2. Build all frames in the table above at 1440×1024 and the auth/error frames.
3. Add annotations and prototype connectors.
4. Run the [validation](validation.md) walkthrough and collect sign-off.
5. Link the private file from the internal design workspace, not this public doc.
