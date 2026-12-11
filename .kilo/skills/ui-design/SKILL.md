---
name: ui-design
description: Design and review the Change Harness local console and remote UI, including page inventory, layout zones, content hierarchy, state/empty/error matrices, handoff flows, responsive behavior, accessibility, and design-system specs. Use when writing or auditing UI design docs or page specifications.
---

# UI design for Change Harness

Use this skill when the task is about **UI design documentation**, page layout,
content priority, user journeys, states, copy, accessibility, or design-system
specs. It is not for implementing UI code unless the user explicitly asks.

## Read before designing

- `docs/design/adoption/local-ui.md` — current local console baseline.
- `docs/design/control-plane/final-control-plane-service.md` §9 — Remote UI
  implementation status (not a UX spec).
- `docs/operations/control-plane-remote-ui.md` — deployment/auth boundary.
- `docs/design/audit-2026-12-10.md` — design-code audit status.
- `docs/operations/release-channels.md` — claims/non-claims and release freeze.
- Current code/assets under `src/change_harness/local_ui/` and
  `services/control-plane/src/control_plane/remote_ui/`.

## Required tools and evidence

1. **Playwright** — capture the running local console at desktop and mobile
   widths. Capture the Remote UI only if a real instance is running; never
   fabricate remote screenshots. Record route, viewport, state, and console
   errors.
2. **Eraser** — create a page map and user-flow diagram when IA is ambiguous.
   Diagrams support the text spec; they do not replace it.
3. **Repository docs** — link every claim to a route, API, test, or design
   decision. If something is target/experimental, label it exactly that.
4. If a tool is unavailable, state what was not observed and why. Do not infer
   visual quality from code alone.

## Page inventory

Local console:

- Overview
- Setup / onboarding
- Evidence
- Protection detail
- Workspace / repo switcher
- Empty / no-repo state

Remote UI (experimental):

- Login / callback / auth error
- Dashboard
- Configuration
- Evidence
- Audit
- Error / forbidden / expired session

## Page specification template

Every page spec must contain:

1. **Purpose** — the user question this page answers.
2. **Entry/exit** — routes, prior/next pages, direct links.
3. **Layout zones** — top bar, status strip, primary panel, secondary panel,
   drawer, footer. State the max width and responsive reflow.
4. **Content priority** — the 3–5 blocks visible above the fold, in order.
   Do not put metrics, full tables, or credentials above the fold.
5. **Primary action** — exactly one. Secondary actions must be visually weaker.
6. **States** — loading, empty, configured-not-verified, verified, protected,
   blocked, expired, permission denied, network error, target/unsupported.
7. **Copy matrix** — title, status label, explanation, primary CTA, three next
   steps, error recovery. Use plain language; keep technical identifiers.
8. **Data contract** — route/API and the fields consumed. Never expose secrets,
   tokens, absolute paths, private keys, or passphrases.
9. **Handoff** — which actions are local safe writes, which open terminal/docs,
   and how “I did it, re-check” works.
10. **Responsive** — desktop, tablet, mobile breakpoints; what collapses into a
    drawer or stacks.
11. **Accessibility** — WCAG 2.2 AA target: keyboard order, visible focus,
    contrast, labels, live-region announcements, reduced motion.
12. **Acceptance** — screenshots, Playwright checks, state fixtures, no console
    errors, and the tests that prove the route/content.

## Layout and content rules

- Evidence-first: status → why → one next action → evidence summary → detail.
- Never show green without a fresh protection snapshot and evidence.
- “Configured” is not “verified”; “verified” is not “protected”.
- Local console: single column, max 880px, drawer for details.
- Remote UI: same visual language as local console; tenant/repository context is
  always visible; login and error pages stay minimal.
- Handoff beats hidden execution for App creation, secrets, root, rulesets, and
  merge.
- No dashboard-first metrics wall; no permanent three-column layout.
- Chinese-first for the local console, but keep the structure ready for i18n.
  Remote UI strings must not silently diverge.

## Deliverables

Write under `docs/design/ui/`:

- `README.md` — UI charter, principles, support boundaries.
- `local-console.md` — page inventory, layouts, states, content, links to
  `adoption/local-ui.md`.
- `remote-ui.md` — experimental Remote UI UX spec.
- `design-system.md` — tokens, typography, spacing, components, interaction.
- `content.md` — copy/state/error/handoff matrix.
- `accessibility.md` — WCAG 2.2 AA and keyboard/focus rules.
- `testing.md` — Playwright, visual regression, a11y, usability checks.

Keep `docs/design/adoption/local-ui.md` as the implementation baseline and link
to the new specs instead of duplicating it.

## Hard boundaries

- Do not edit implementation code, release workflows, tags, or claims.
- Do not add UI-only state or business logic.
- Do not expose secrets, keys, tokens, absolute paths, or private data.
- Do not claim Remote UI or target-service production support.
- Do not delete ADR/RFC/history pages.
- If the page cannot be observed or the data contract is missing, mark it
  `unverified` and list the exact question needed to resolve it.
