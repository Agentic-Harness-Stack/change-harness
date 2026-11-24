# Reports and Historical Snapshots

Status: active boundary (2026-11-23). This directory is the intended home for
shadow runs, audits, smoke drills, and history snapshots.

A date-stamped report is evidence of what was observed on that date at the stated
base commit/HEAD. It is **not** an active finding, a current-state claim, or release
approval. Active findings remain only in
[docs/reviews/README.md](../reviews/README.md).

## Lifecycle rules

1. A report records its date, base commit/HEAD, scope, and known limits.
2. Later work does not silently rewrite a past report. Add a new dated report and
   link the older one as history.
3. A report may recommend an action, but only the active registry can track an open
   finding.
4. A green shadow or smoke result is not merge authority; signed evidence, permit
   consumption, and the required verdict still apply.
5. Reports are history. Do not delete one merely because its finding is fixed.

## Current vs target layout

**Current:** reports are split across `docs/shadow/`, date-stamped files in
`docs/reviews/`, and smoke files under `docs/` and `docs/design/`. No report has
been moved.

**Target:** new point-in-time reports land here as `YYYY-MM-DD-<slug>.md`. Existing
paths stay valid until a dedicated move change updates their links. The active
registry stays at [docs/reviews/README.md](../reviews/README.md) and is not a report.

## Shadow reports (existing)

- [2026-11-22 baseline](../shadow/2026-11-22-baseline.md) - policy-only shadow over
  recent history in the two pilot repositories.
- [2026-11-22 live](../shadow/2026-11-22-live.md) - read-only live shadow over open
  PRs; no check-runs or merges.

## Historical smoke documents (existing)

- [R0 smoke](../r0-smoke.md) - early keyless/OIDC auto-merge drill.
- [R0 smoke 2](../r0-smoke-2.md) - second keyless/OIDC drill.
- [Main OIDC smoke](../r0-smoke-oidc-main.md) - main-run verdict OIDC drill.
- [R0 verdict smoke, 2026-11-22](../design/r0-smoke.md) - explicitly historical
  pre-split verdict smoke with run and check IDs.

## Date-stamped audit and incident snapshots (existing, not moved)

These files currently live under `docs/reviews/` beside the active registry. They
are listed here for discovery; their open/closed status is governed only by
[docs/reviews/README.md](../reviews/README.md).

- [2026-11-22 final audit](../reviews/2026-11-22-final-audit.md)
- [2026-11-22 key rotation](../reviews/2026-11-22-key-rotation.md)
- [2026-11-22 trusted verifier P0](../reviews/2026-11-22-trusted-verifier-p0.md)
- [2026-11-23 exact-diff incident](../reviews/2026-11-23-exact-diff-incident.md)
- [2026-11-23 OIDC provenance](../reviews/2026-11-23-oidc-provenance.md)
- [2026-11-23 review response](../reviews/2026-11-23-review-response.md)

## Boundaries

- Runbooks and operational status: [docs/operations/README.md](../operations/README.md)
- Active findings: [docs/reviews/README.md](../reviews/README.md)
- Release notes: [docs/releases/v0.1.md](../releases/v0.1.md)
- `docs/reports/2026-11-24-environment-migration.md`
