# Change Harness UI v2 — product system design

Status: **implemented UI v2; productization in progress** (design 2026-12-11;
implementation merged 2026-12-13/14; UX/visual productization audit started
2026-12-25). It does not change v0.1 authority or make a true-release claim.
The setup surface can write secret-free candidate files after preview + confirm;
sensitive root/App/credential actions remain terminal handoffs.

## Product thesis

Change Harness is a repository protection gate. The UI must answer four user
questions, in this order:

1. Is this repository protected now?
2. What proves that state?
3. If not protected, what is the one next action?
4. Who can change trust/root, and where must that happen?

The UI is not a dashboard of internal gate stages. R3, canary, reviewer seats,
and policy internals are secondary unless they directly explain a user outcome.

## Locked product decisions

- **Dual-mode unified workbench**: Local single-repository console and Remote
  multi-repository operator console share one shell, page semantics, and design
  system. Only context, permissions, and login differ.
- **Desktop only**: 1440×1024 primary; 1280px minimum. No mobile frames.
- **Enterprise calm**: light-first, neutral surfaces, controlled green accent,
  formal typography; dark tokens exist but are not the primary exploration.
- **Six product pages + Help**: Repositories, Overview, Setup, Evidence, Trust,
  Instance Operations, Help.
- **High fidelity**: Overview, Setup, Evidence. **Mid fidelity**: Repositories,
  Trust, Instance Operations, Remote login/error.
- **Readiness split**: repository blockers live in Overview/Setup; R3/canary/
  instance readiness lives in Instance Operations.
- **Setup is a four-step wizard**: Prepare → Identity & credentials → Root &
  reviewers → Verify. Local can preview and write secret-free candidate files;
  Remote is read-only.
- **Reviewer seats are extensible**: at least three seats are required; a
  repository with resources may add more. Adding a seat requires owner/key/
  handoff/test and an updated review policy/quorum.
- **Capability-based permissions**: Trust is repository-level; Instance
  Operations is instance-level and operator-only. A small self-hosted deployment
  may combine capabilities in one person; the UI must not assume either.

## Documents

- [Product brief](product-brief.md) — personas, jobs, top tasks, non-goals,
  glossary.
- [Information architecture](information-architecture.md) — shell, navigation,
  capability matrix, page inventory.
- [Page specifications](page-specs.md) — layout zones, content priority, states,
  copy rules for every page.
- [Design system](product-design-system.md) — tokens, typography, components, state
  semantics.
- [Prototype flows](flows.md) — local first-run, blocked/fix, audit, remote
  operator, remote errors.
- [Validation](validation.md) — heuristic/task walkthrough and acceptance.
- [Productization audit](productization-audit.md) — 2026-12-25 UX/visual audit,
  productization direction, implemented slices and remaining backlog.
- [Component and state specification](component-state-spec.md) — verifiable
  shipped contract for shell, hero, pills, stepper, evidence, drawers, notices,
  remote panels, and their automation coverage.
- [Penpot build and handoff](penpot.md) — Penpot Cloud file structure, frames,
  components, export, and implementation mapping.
- [Clickable desktop prototype](prototype/README.md) — open `index.html` for the
  static reference; not production code.

## Prototype

Open `prototype/index.html` in a browser. It is a static, data-mock desktop
prototype with:

- local/remote mode toggle;
- repository switcher;
- Overview, Setup, Evidence, Repositories, Trust, Instance Operations, Help;
- setup stepper, evidence drawer, add-repo modal, theme/mode context.

It is intentionally not wired to any API. Do not treat mock values as product
truth.

## Implementation status

- Local Console and Remote read-only console are implemented and merged.
- Setup form is implemented with server-side secret rejection, atomic/partial
  reporting, and consumer-only gating.
- Production browser gates cover Chromium plus Firefox/WebKit over a TLS
  fixture; see [validation.md](validation.md).
- Token parity is guarded by `tests/contract/ui/test_design_tokens.py`.
- Penpot has native tokens, 8 components with variants, 34 primary frames, and
  multi-role signoff.
- v0.3.2 is a published preview, not a true release; PyPI publish is skipped.
- Still external: real GitHub OAuth/HTTPS/TLS deployment, real-user research,
  manual screen-reader audit, and a true-release gate.

## What the 2026-12-11 design round did not do

- No production UI implementation or CSS changes in that round.
- No mobile design.
- No backend/API, auth, tenant, HA, or Managed HSM changes.
- No production claims for Remote UI or target service.

The v2 local shell (#851) and the Remote UI alignment (#870) landed after this
design round; this section describes the round, not the current tree.

## Penpot status

The approved primary tool is Penpot Cloud. The editable Penpot Cloud file
exists (created 2026-12-11, `Change Harness UI v2 — Product System`). It is
private to the signed-in owner; the file URL is recorded in the team workspace,
not in this public document. The file now contains 10 color, 4 font-size, 3
radius, and 3 spacing native tokens, 8 native components with variants, 34
individual 1440×1024 page frames, and 3 review comments. This checkout contains
the Penpot-ready specification and a clickable reference prototype. See
[penpot.md](penpot.md) for the exact file structure, current contents, and the
remaining connector work.
