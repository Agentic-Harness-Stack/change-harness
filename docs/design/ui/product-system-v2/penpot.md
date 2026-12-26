# Penpot build and handoff

## Status

The editable Penpot Cloud file exists (created 2026-12-11 in Personal Projects /
Drafts) and is named `Change Harness UI v2 — Product System`. It is private to
the signed-in owner; the file URL is recorded in the team workspace rather than
in this public document.

Current file contents:

- `00 Foundations` — Penpot Board containing the foundation/reference board.
- `01 Components` — 8 native components with variants.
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

The file contains 8 native components with variants and 44 individual
1440×1024 page frames, in addition to the page-level reference boards. The
frames cover the Local and Remote shells, Overview (configured, protected,
unconfigured), Setup progress, setup form/preview/written states, identity
wizard, reviewer onboarding, detected C0 approval mode, Repositories, Detection, Evidence drawer,
Local Help, config repair, CI binding, dual-seat deployment, environment sync,
Remote Setup/Trust/Audit/Publication, collapsed shell, and Remote auth/error
states (401/403/503). Productization reference frames added on 2026-12-25:
`overview-productized-current`, `setup-prepare-productized-current`,
`setup-identity-productized-current`, and `remote-overview-productized-current`.
Root-approval productization frames added on 2026-12-26:
`root-approval-overview-current` and `root-approval-setup-current`.
Tabler real-API pilot frames added on 2026-12-26:
`tabler-overview-pilot-current`, `tabler-setup-pilot-current`,
`tabler-evidence-pilot-current`, and `tabler-trust-pilot-current`.
Three review comments record the multi-role signoff on `02 Shell`,
`06 Handoff`, and the setup-form delta. The imported/reference boards are
retained as visual references; they are not a substitute for the native
components and frames.

Prototype connectors on the flow boards and the remaining native component
split remain open Penpot items. The native component library, 44 primary frames,
and owner signoff are complete.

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
6. `05 Flows` — five prototype flow boards; connectors are still to add.
7. `06 Handoff` — token JSON, measurements, component mapping, open questions.

## Frames

The 44 individual 1440×1024 page frames include the original nine base frames:

| Frame | Size | Fidelity |
|---|---|---|
| `Overview/Local` | 1440×1024 | high |
| `Setup/Local` | 1440×1024 | high |
| `Evidence/Local` | 1440×1024 | high |
| `Repositories/Local` | 1440×1024 | mid |
| `Trust/Local` | 1440×1024 | mid |
| `Operations/Local` | 1440×1024 | mid |
| `Setup/Form` | 1440×1024 | high (optional candidate form) |
| `Setup/Preview` | 1440×1024 | high (preview drawer) |
| `Setup/Written` | 1440×1024 | high (post-write next actions) |

Additional frames now cover `Overview/Local/Protected`, `Overview/Unconfigured`,
`Setup/Remote`, collapsed shell, Remote auth/error, and the onboarding/CI/
deployment/audit states. Use 8px grids
and the token values in [product-design-system.md](product-design-system.md).
Build components on `01 Components`; pages instance them, never detach.

## Components

Eight native components with variants now exist on `01 Components`:

- Button (primary, secondary, ghost, danger, icon, small).
- Status pill (ok, warn, danger, muted, info).
- Panel/card with header slot.
- Stepper step (done, active, locked).
- Task/blocker row.
- Evidence row.
- Drawer.
- Empty/error state.

Still target-only: input/select/search/field error, reviewer seat and add-seat
tile, table row, modal, loading skeleton, command block, sidebar repo row,
context bar, tabs, and right-rail card.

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

1. Split the remaining target frames (shell variants, protected Overview,
   remote Setup, and auth/error) into individual frames.
2. Add annotations and prototype connectors.
3. Run the [validation](validation.md) walkthrough and collect sign-off.
4. Link the private file from the internal design workspace, not this public doc.
