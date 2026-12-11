# Penpot build and handoff

## Status

The editable Penpot Cloud file exists (created 2026-12-11 in Personal Projects /
Drafts) and is named `Change Harness UI v2 — Product System`. It is private to
the signed-in owner; the file URL is recorded in the team workspace rather than
in this public document.

Current file contents:

- `00 Foundations` — imported token/type/spacing/status board.
- `01 Components` — imported actions/status/field/card/stepper/evidence board.
- `02 Shell` — imported local/remote shell layout board.
- `03 High fidelity` — imported high-fidelity reference board for the seven
  prototype screens.
- `04 Mid fidelity` — imported Repositories/Trust/Instance Operations board.
- `05 Flows` — imported first-run, blocked/fix, and remote read-only flow board.
- `06 Handoff` — imported token/implementation/acceptance board.

The clickable HTML prototype remains the higher-fidelity interaction reference.
The Penpot file currently uses imported SVG/PNG boards rather than a complete
native component library with variants; that is the remaining Penpot build.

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
- Engineering maps components to `src/change_harness/local_ui/assets` and the
  Remote UI in `services/control-plane`; production implementation and browser
  gates are now merged.

## Remaining build

1. Replace imported boards with native components, variants, and instances.
2. Build all frames in the table above at 1440×1024 and the auth/error frames.
3. Add annotations and prototype connectors.
4. Run the [validation](validation.md) walkthrough and collect sign-off.
5. Link the private file from the internal design workspace, not this public doc.
