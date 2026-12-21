# Known gaps

Status: open, with resolved entries retained and dated. These are gaps between
what the design says and what the deployment does. Each one was observed while
reviewing a real pull request, not inferred from reading the code.

The point of this page is that the next person does not rediscover them. If you
close one, replace it with what changed and which run proved it.

## 1. Two runners for every job

All workflows take their runner from one repository variable:

```yaml
runs-on: ${{ vars.CI_RUNNER_LABELS && fromJSON(vars.CI_RUNNER_LABELS) || 'ubuntu-latest' }}
```

At the time of writing `CI_RUNNER_LABELS = ["self-hosted","linux","x64","ecs"]`,
which resolves to exactly two machines, `ecs-anolis-1` and `ecs-anolis-2`.

`ci.yml` defines 11 jobs; five use the ECS labels and six are hosted.
`policy-shadow.yml` is hosted. `evidence.yml` is hosted and does not consume an
ECS slot. A single pull request queues two ECS jobs (`test` and
`promotion-check`) against two runners; the other ECS jobs are push-only. While one PR was in flight, every check on the next PR sat in `queued`
with no runner assigned.

This is not a capacity tuning problem alone. It also means a job that hangs
blocks the whole queue, because there is no third machine to fall back to.

Observed: `actions/checkout` on `ecs-anolis-2` stayed `in_progress` for over
six minutes on one attempt, and on an earlier attempt failed with an object
storage `401 InvalidAuthenticationInfo`. The same job on the same labelled
runner took 22 seconds two minutes earlier.

## 2. `ecs-runner.md` names a file that `evidence.yml` does not run

`docs/operations/gate/ecs-runner.md` lists what must never run on the ECS runner, and
`scripts/trusted_evidence.py` is on that list:

```
- the verdict, permit, or merge jobs (`verdict.yml`, `scripts/permit_issue.py`,
  `gate/github/merge_pr.mjs`, `scripts/trusted_evidence.py`);
```

`evidence.yml` is hosted, and its own step names say it is keyless — `Prepare the suite's dependencies (no secrets)` and `Generate raw
evidence (no secrets)`. What it actually invokes is `scripts/ci_evidence.py`, not
`scripts/trusted_evidence.py`.

So this is not the runbook being violated. It is the runbook naming a job that
runs somewhere else, under a name close enough to the one that does run on the
hosted evidence job that a reader can conclude the reverse of what is true. That matters
because the whole point of the page is that untrusted compute produces raw
measurement only, and a reader who cannot tell which script runs where cannot
check that claim.

The fix is a sentence in both files saying which script runs on which runner.
It is small, and until it exists the two documents read as contradictory.

**Resolved (2026-12-03):** `docs/operations/gate/ecs-runner.md` now states the
distinction explicitly: `evidence.yml` runs `ci_evidence.py` (raw measurement,
no secrets) on a hosted runner, while `trusted_evidence.py` is the secret-bearing
verifier that never runs on that hosted evidence job. A reader starting from that page can no longer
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

The same shape was seen on the LegacyPilot consumer, where the check-run is published
by `zeren-adjudicator` with the same zero duration and the same pointer to the
repository home page. Two repositories, one undocumented deployment.

Until this is written down, a red verdict that names `cosign` cannot be
distinguished from a red verdict for any other reason by anyone reading the
check alone.

**Partially resolved at HEAD (2026-12-09):** this repository's `verdict.yml`
installs pinned cosign and publishes the check through
`gate/github/check_run.mjs`, so the repo-local publisher now has the binary and
the claim that no workflow produces the check is out of date. What remains open
is the external `zeren-adjudicator` deployment named above: its process, host,
and dependencies are still undocumented. The historical observation is
retained.

## 4. Install floor is 3.12; source floor is 3.11+

`pyproject.toml` declares `requires-python = ">=3.12"`, which governs
installation. It does not govern anything that runs `change_harness` from source
with `PYTHONPATH=src`, and that is how several jobs run it.

Those jobs still cannot run below 3.11, because the code uses a standard-library
name that only exists from 3.11:

```
$ git grep -c "from datetime import UTC" origin/main -- "*.py" | wc -l
50
```

`datetime.UTC` is new in 3.11. On 3.10 the import fails before any code in the
module runs:

```
$ UV_PYTHON_PREFERENCE=only-managed uv python install 3.10
$ PYTHONPATH=src uv run --python 3.10 python -c 'import change_harness.ledger'
ImportError: cannot import name 'UTC' from 'datetime'
```

Measured on 2026-12-03 at `origin/main` = `34a405d`, with every module under
`src/change_harness` imported separately:

| interpreter | OK | FAIL | total |
|---|---|---|---|
| 3.10.22 | 24 | **17** | 41 |
| 3.12.10 | 41 | 0 | 41 |

The seventeen that fail on 3.10:

```
admission            attestation          audit                cli
grants               keyless              ledger               merge_queue
permit               policy               registry             report
reviewers            root_approval        root_approval_upload
verification_report  verify
```

All seventeen fail with the same error, `ImportError: cannot import name 'UTC'
from 'datetime'`. The twenty-four that pass are the ones whose import chain never
reaches a `datetime.UTC` reference.

This is not a handful of modules with a stray import. `cli` is on the list, so on
3.10 the `ch` command does not start at all; `admission`, `policy` and `verify`
are on it too, so nothing that decides anything runs. The package needs 3.11 or
newer as a whole.

### Why it has not failed yet

Both places that run it happen to satisfy the floor:

- the self-hosted runners ship a `python3` newer than 3.11;
- `ubuntu-latest` points at 24.04, whose system Python is 3.12.

Nothing enforced either. `evidence.yml` and `policy-shadow.yml` had no
`setup-python` step at all until #542 added one to each. `ci.yml`'s
`ledger-integrity` still has none and relies on whatever the runner provides.

So `ledger-integrity` passes today because its machine happens to be new enough,
not because anything asked it to be. The same holds for every job that runs the
package from source: a pass is an observation about that host, not a guarantee
the configuration makes.

The difference between "works because the interpreter is new enough" and "works
because we asked for a new enough interpreter" is the whole gap.

### What would close it

Either raise the floor explicitly everywhere the package runs — a `setup-python`
step, or a check that fails the job when the interpreter is below 3.11 — or
record 3.11 as a supported minimum somewhere a reader of the workflows will see
it. Today it is recorded nowhere.

**Partially resolved (2026-12-08), PR #651:** `ci.yml`'s `ledger-integrity` was
the last job running the package from source with no provisioned interpreter.
It now gets the hosted-only `setup-python` step its siblings already carry, plus
an explicit assertion that the interpreter is 3.11 or newer, so a pass below the
floor fails with the version named instead of inside an import. The assertion
was proved able to go red (threshold forced to 3.99 -> exit 1 with a readable
message). The reading half was already done: `README.md` says `Requires Python
3.12+` and carries a 3.12 badge, so "recorded nowhere" above was out of date.
What remains open is 3.10 support, which is the 50 imports, not this page.

Note that adding `setup-python` to every job would not make the package run on
3.10. It would only make the failure arrive at a point where someone can read
it. If 3.10 support is ever wanted, the 50 imports are the work.

### Reproducing

```bash
UV_PYTHON_PREFERENCE=only-managed uv python install 3.10
for m in src/change_harness/*.py; do
  mod="change_harness.$(basename "$m" .py)"
  PYTHONPATH=src uv run --python 3.10 python -c "import $mod" 2>/dev/null \
    || echo "FAIL $mod"
done
```

The `UV_PYTHON_PREFERENCE=only-managed` matters: a stale registry entry for a
removed interpreter makes `uv python find 3.10` fail before it considers
downloading one.

## Not listed here

Defects that were found and fixed are in the pull requests that fixed them,
with the run that proved the fix. This page keeps resolved entries only where
the history explains an otherwise confusing observation; the gaps without a
resolved note are still open.
