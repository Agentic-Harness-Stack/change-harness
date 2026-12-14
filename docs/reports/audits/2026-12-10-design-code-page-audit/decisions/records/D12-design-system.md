# D12 canonical design system — professional review approved

Status: **reviewer-approved (2026-12-13); UI doc handoff pending**.

Three independent reviews (architecture/implementation, accessibility, product/UI)
agree:

- `product-system-v2/product-design-system.md` is the canonical direction:
  light-first v2 shell, shipped local and Remote UI.
- Keep the shipped `--bg` / `--surface` semantic token names. Do **not** rename
  them to `--ch-*` in docs; `--ch-*` is a future alias option, not current.
- Merge only the durable v1 content: component/state/accessibility contracts,
  contrast method, motion/reduced-motion, and updated responsive rules.
- Mark `ui/design-system.md` superseded/historical and point it to the v2 doc.
- Use `#636d66`/`#626d67`-safe light metadata values; never use `#717a74` or
  `#7b877f` for small light text. Add a real dark token table.
- Keep the three-seat wording in Setup/Trust page specs/policy, not as a hard
  minimum in the design-system component text; D40 gate quorum is unchanged.

The Penpot/UI agent owns final token/component/screenshot evidence and the UI
page edits. This record authorizes the direction, not a claim that the UI docs
or Penpot pack are already fully reconciled.
