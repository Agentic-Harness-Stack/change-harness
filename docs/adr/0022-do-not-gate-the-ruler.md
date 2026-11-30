# ADR 0022: change-harness does not gate itself

Status: accepted (2026-11-30).

## Context

This repository is the ruler, not the thing being measured. Its output - risk
classification, evidence, permits, receipts, ledger anchors - exists to be applied to
*other* repositories: zeren, doc-harness, and whatever comes after. The gates were
built for those consumers.

They were then applied to this repository, and the effect was the opposite of readiness:

- every change waited for a single self-hosted runner shared by ten queued jobs;
- a rule added in one PR rejected every ledger event written before it, and the step
  that checked the ledger ran *main's* checker, so the repair could not land - it
  deadlocked until the check was made advisory (see #472);
- a required check failed on account billing, which says nothing about any change;
- four PRs sat red for reasons that were not about their content.

None of that made the tool more trustworthy. It made it slower to improve, and the
ruler stayed unfinished.

## Decision

`main` no longer requires a pull request or a passing status check. Merges may be
performed directly, including by an administrator bypassing a red check.

What is kept:

| rule | why |
|---|---|
| deletion | a deleted branch cannot be re-run into existence |
| non-fast-forward | history rewritten is history lost |
| required linear history | keeps the ledger anchor check meaningful |

Those three prevent irreversible damage. They are not review ceremony, and no billing
failure or queue can make them wrong.

What is dropped:

| rule | why |
|---|---|
| required_status_checks | it blocked on infrastructure, not on content |
| pull_request | it made every improvement wait for a queue |

## What this does not change

The product's guarantees are unaffected. A *consumer* repository that adopts
change-harness still gets required checks, permits, receipts and anchors - that is the
entire point of the tool. This ADR is about the repository that builds the tool, and it
changes nothing about what the tool enforces on the repositories it measures.

## Consequences

- Changes to `main` may land without CI having run. Local verification becomes the
  normal check rather than the last resort: `pytest tests`, `scripts/check_plan.py`,
  `tools/live_pins.py`, `scripts/check_trust_policy.py`, in about six minutes, with no
  queue.
- A broken `main` will be discovered later than before. That is the accepted cost of
  building the ruler quickly, and it is a cost this repository can pay because nobody
  depends on its `main` yet.
- When change-harness is mature and being used to measure others, gating itself becomes
  worth doing again - at that point its own CI is a rehearsal of what its consumers
  will experience, which is a reason to have it that does not exist today.

## Reversal

Re-adding the rules is a settings change, not a code change. The rulesets are visible at
`/repos/{owner}/{repo}/rulesets`; nothing in this decision binds a future operator.
