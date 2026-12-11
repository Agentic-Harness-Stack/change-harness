# ADR 0022: CI on main is required; infrastructure must not masquerade as a verdict

> **Current-state note (2026-12-11):** the live main ruleset has an `always` User bypass and requires only `test`, `test-311`, `ledger-integrity`; a red required check is not an unconditional merge stop.

Status: accepted (2026-11-30); settings not applied (#672 was closed without
applying the control) per ADR 0040 (2026-12-09). The settings change proposed
here was **not applied** - see "Status of the change" below.

## Context

Two separate problems were reported as one, and the first draft of this ADR conflated
them.

**The real requirement:** `main` must stay continuously correct, which needs CI to run
on every change and needs a red check to be visible and attributable.

**The actual problem:** on 2026-11-30 a required check could not be distinguished from a
red change. In one day: a check failed on account billing; another failed at
`actions/checkout` on a slow network; a rule added in one PR rejected all 22 ledger
events written before it, and the step checking the ledger ran *main's* checker, so the
repair deadlocked; four PRs sat red for reasons unrelated to their content. One
self-hosted runner serialised ten queued jobs.

None of that is CI doing its job. All of it looks identical to CI doing its job.

## Decision

Required checks stay on. A red check on main remains a stop.

What changes is the *source of noise*, not the gate:

1. **A checkout failure is transport, not a verdict.** The job re-runs; the change is
   not modified. Recorded in `docs/operations/gate/ecs-runner.md`.
2. **A check that judges a different tree than the one under review must not block
   the change.** `ledger-integrity` now runs the PR's checker as authoritative and
   main's as comparison (#472), and both exit codes are printed.
3. **`strict_required_status_checks_policy` is a throughput decision, not a safety
   one.** The tree is verified by the ledger anchor, which binds the merge commit to
   the result tree; requiring every branch to be rebased adds serialisation without
   adding that guarantee. If the ruleset is changed, this is the one worth relaxing.
4. **`test-311` stays or goes on cost grounds, not on trust grounds.**

## What must not be relaxed

Deletion, non-fast-forward, and required linear history prevent irreversible damage.
No billing failure or queue makes them wrong.

## Status of the change

The ruleset on `main` requires `test`, `test-311`, `ledger-integrity`, and a
pull request. A 2026-12-09 audit measured
`strict_required_status_checks_policy=false`, so strict up-to-date branches are
a target, not a live requirement. Timestamps: **the settings were never changed.**
Five PATCH attempts returned 404 because the credential in use lacks `admin:org`, and
GitHub reports a missing write scope as "Not Found" rather than "Forbidden".

So the required checks described as "dropped" in the first draft of this document
are in force. The strict-up-to-date claim was not: the audit above corrects it. A
document that describes a state the repository is not in is the exact failure this
project exists to catch.

An owner with ruleset write access may apply the settings; nothing in this ADR binds a
future operator.
