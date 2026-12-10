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
4. A green shadow or smoke result is not merge authority; signed evidence and
   permit consumption still apply. The verdict/root-approval check is **not** a
   live required check: the live ruleset requires only `test`, `test-311`, and
   `ledger-integrity`; adding it remains target/pending (#672).
5. Reports are history. Do not delete one merely because its finding is fixed.

## Layout contract

Point-in-time reports land under [`audits/`](audits/README.md) as
`YYYY-MM-DD-<slug>.md`; short canary and smoke-drill notes live under
[`smoke/`](smoke/README.md); read-only shadow observations live under
[`shadow/`](shadow/README.md). None is an active findings registry. The active
registry stays at [docs/reviews/README.md](../reviews/README.md) and is not a
report.

## Report indexes

- [Date-stamped audits](audits/README.md)
- [Smoke drills](smoke/README.md)
- [Shadow observations](shadow/README.md)

## Shadow reports (existing)

- [2026-11-22 baseline](shadow/2026-11-22-baseline.md) - policy-only shadow over
  recent history in the two pilot repositories.
- [2026-11-22 live](shadow/2026-11-22-live.md) - read-only live shadow over open
  PRs; no check-runs or merges.

## Historical smoke documents

The [smoke drill index](smoke/README.md) catalogues the seven short notes moved
out of the `docs/` root. The originally indexed smoke notes are:

- [R0 smoke](smoke/r0-keyless-smoke.md) - early keyless/OIDC auto-merge drill.
- [R0 smoke 2](smoke/r0-smoke-2.md) - second keyless/OIDC drill.
- [Main OIDC smoke](smoke/r0-smoke-oidc-main.md) - main-run verdict OIDC drill.
- [R0 verdict smoke, 2026-11-22](../design/history/r0-smoke.md) - explicitly historical
  pre-split verdict smoke with run and check IDs.

## Date-stamped audit and incident snapshots (names retained; files removed from HEAD)

These snapshots previously lived under `docs/reviews/` beside the active
registry. They are no longer present at HEAD, so they are listed as plain names
rather than broken links. Open/closed status is governed only by
[docs/reviews/README.md](../reviews/README.md).

- `2026-11-22-final-audit.md`
- `2026-11-22-key-rotation.md`
- `2026-11-22-trusted-verifier-p0.md`
- `2026-11-23-exact-diff-incident.md`
- `2026-11-23-oidc-provenance.md`
- `2026-11-23-review-response.md`

## Date-stamped reports at HEAD

These are point-in-time records, not current-state claims. At HEAD there are five
date-stamped reports, seven smoke notes, and six retired review snapshots listed
by name above.

- [2026-11-24 environment secret migration](audits/2026-11-24-environment-migration.md)
- [2026-11-28 fresh-user run](audits/2026-11-28-fresh-user-run.md)
- [2026-11-30 consumer pipeline run](audits/2026-11-30-consumer-pipeline-run.md)
- [2026-12-08 overnight readiness](audits/2026-12-08-overnight-readiness.md)
- [2026-12-09 offline bundle drill](audits/2026-12-09-offline-bundle-drill.md)

## Boundaries

- Runbooks and operational status: [docs/operations/README.md](../operations/README.md)
- Active findings: [docs/reviews/README.md](../reviews/README.md)
- Release notes: [docs/releases/v0.1.md](../releases/v0.1.md)
- [2026-12-10 deployment release dry run](audits/2026-12-10-deployment-release-dry-run.md)
