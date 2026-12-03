# Known gaps

Status: open. These are gaps between what the design says and what the
deployment does. Each one was observed while reviewing a real pull request, not
inferred from reading the code.

The point of this page is that the next person does not rediscover them. If you
close one, replace it with what changed and which run proved it.

## 1. Two runners for every job

All workflows take their runner from one repository variable:

```yaml
runs-on: ${{ vars.CI_RUNNER_LABELS && fromJSON(vars.CI_RUNNER_LABELS) || 'ubuntu-latest' }}
```

At the time of writing `CI_RUNNER_LABELS = ["self-hosted","linux","x64","ecs"]`,
which resolves to exactly two machines, `ecs-anolis-1` and `ecs-anolis-2`.

`ci.yml` alone defines six jobs, and `evidence.yml` and `policy-shadow.yml` add
one each. A single pull request therefore queues eight jobs against two
runners. While one PR was in flight, every check on the next PR sat in `queued`
with no runner assigned.

This is not a capacity tuning problem alone. It also means a job that hangs
blocks the whole queue, because there is no third machine to fall back to.

Observed: `actions/checkout` on `ecs-anolis-2` stayed `in_progress` for over
six minutes on one attempt, and on an earlier attempt failed with an object
storage `401 InvalidAuthenticationInfo`. The same job on the same labelled
runner took 22 seconds two minutes earlier.

## 2. `ecs-runner.md` names a file that `evidence.yml` does not run

`docs/operations/ecs-runner.md` lists what must never run on the ECS runner, and
`scripts/trusted_evidence.py` is on that list:

```
- the verdict, permit, or merge jobs (`verdict.yml`, `scripts/permit_issue.py`,
  `gate/github/merge_pr.mjs`, `scripts/trusted_evidence.py`);
```

`evidence.yml` is scheduled onto the same ECS labels, and its own step names say
it is keyless — `Prepare the suite's dependencies (no secrets)` and `Generate raw
evidence (no secrets)`. What it actually invokes is `scripts/ci_evidence.py`, not
`scripts/trusted_evidence.py`.

So this is not the runbook being violated. It is the runbook naming a job that
runs somewhere else, under a name close enough to the one that does run on the
ECS box that a reader can conclude the reverse of what is true. That matters
because the whole point of the page is that untrusted compute produces raw
measurement only, and a reader who cannot tell which script runs where cannot
check that claim.

The fix is a sentence in both files saying which script runs on which runner.
It is small, and until it exists the two documents read as contradictory.

**Resolved (2026-12-03):** `docs/operations/ecs-runner.md` now states the
distinction explicitly: `evidence.yml` runs `ci_evidence.py` (raw measurement,
no secrets) on this runner, while `trusted_evidence.py` is the secret-bearing
verifier that never runs on ECS. A reader starting from that page can no longer
conclude the reverse. The matching note inside `evidence.yml` itself is left
for whoever can push a workflow-scoped change (the runbook page is the
authoritative one; this note is authoritative wherever it is readable).

## 3. Whatever publishes the verdict has no cosign

`change-harness/verdict` appears as a check-run with `app = change-harness-bot`,
a non-zero `external_id`, `started_at == completed_at`, and a `details_url`
pointing at the repository home page.

It is not produced by any workflow in this repository. On the same head, the
only runs were `ci`, `evidence`, and `policy-shadow`.

On one pull request it reported:

```
verification report signature verification failed: cosign is not available
```

So the process that is trusted to publish the verdict does not have the binary
its own verification path calls. Where that process runs, how it is deployed,
and what it depends on are not documented anywhere in this repository.

The same shape was seen on the Zeren consumer, where the check-run is published
by `zeren-adjudicator` with the same zero duration and the same pointer to the
repository home page. Two repositories, one undocumented deployment.

Until this is written down, a red verdict that names `cosign` cannot be
distinguished from a red verdict for any other reason by anyone reading the
check alone.

## Not listed here

Defects that were found and fixed are in the pull requests that fixed them,
with the run that proved the fix. This page is for gaps that are still open.
