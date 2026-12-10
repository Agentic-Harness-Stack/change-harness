# Verifying on a machine that is not yours

Status: written 2026-11-30, from one day of running this repository's checks on a
second host. Every command below was executed; the numbers are measured, not
estimated.

## Why this exists

On 2026-11-29 the repository's GitHub Actions stopped running. Every workflow job
fails in about three seconds with zero steps and this annotation:

> The job was not started because recent account payments have failed or your
> spending limit needs to be increased.

That makes every check on GitHub uninformative: a job that never started reports
`failure`, exactly like a job whose test failed. Two consequences followed, and both
cost real time to discover:

* "all checks green" became unsatisfiable, so a merge gate that requires it refuses
  every change - including correct ones.
* local runs became the only evidence, and a local run on the machine that wrote the
  code is the weakest possible evidence. It is exactly what a fresh user cannot do.

Running the suite on an unrelated host found four defects that the primary
development machine could not see. That is the point of this document.

## What the second host has to be

The Anolis OS 8.8 box used here had:

| property | value | why it matters |
|---|---|---|
| no `python` on PATH | only `/usr/bin/python3` (3.6.8) | caught every generated command that hardcoded `python` |
| older system Python | 3.6.8 | caught a generated command using a 3.10+ keyword |
| Linux | | different line endings, different path shapes |
| 4 cores, 14 GB | suite in ~85 s | fast enough to run before every merge |

The lesson is not "use this host". It is: pick a host whose differences are the ones
your code assumes away. A second Windows machine would have found nothing.

## The three traps, each measured

### 1. Verify a commit, never a branch name

```
git bundle create out --all        # complete history
git -C repo checkout --detach <sha>
```

A bundle carries both `refs/heads/main` and `refs/remotes/origin/main`, and they can
disagree - especially from a worktree whose local `main` was never updated. Cloning
landed on the stale local ref and the run reported `FAIL` for code that was already
fixed. Always check out the exact commit and assert it:

```bash
HEAD_SHA=$(git rev-parse HEAD)
[ "$HEAD_SHA" = "$TARGET" ] || { echo "RESULT: WRONG-COMMIT"; exit 1; }
```

Also: `git bundle create out <one-ref>` records only that ref's reachable objects and
produces a bundle that clones as empty. Use `--all`.

### 2. One run at a time

Two concurrent runs shared the working directory and the log file. One was cloning
and installing while the other measured, and the log contained two different test
suites interleaved - one of them reporting 86 failures that never happened.

```bash
exec 9>"$LOCK"; flock -n 9 || { echo "RESULT: BUSY"; exit 3; }
```

Each run also gets its own log (`/tmp/suite-$$.log`), and only the summary lines from
that process's own suite are printed:

```bash
awk '/^Ran [0-9]+ tests/ { block = $0; next }
     /^(OK|FAILED)/ { if (block != "") { print block; print; block = "" } }' "$SUITE_LOG"
```

The suite starts subprocesses that print their own `Ran N tests` lines. Without the
filter, a nested report can be mistaken for the result.

### 3. A test can be wrong about the code

`test_keeps_existing_verbose_flag` asserted `command.count("-v") == 1`. The output was
correct; the path was `/ralf_private/ch-verify`, and `ch-verify` contains `-v`. The
same code passed under `/tmp/suite`.

Before concluding "the product is broken", run the same test from a path that removes
the suspected contaminant. If it goes green, the test is the defect.

## What the run reports

A full verification answers four questions and nothing else:

1. the exact commit tested (`head: <sha> <subject>`)
2. the pins match this tree (`live pins: OK`)
3. the suite's own summary (`Ran N tests ... OK`)
4. the encoding baseline (`N files scanned, 0 violations`)

Skips must be named, not counted. The four that remain in this repository are the
intended ones - `real root key/cosign materials are absent` - and they are the
end-to-end signing leg nobody can run without the offline root key.

## When GitHub cannot be the gate

`scripts/ops/merge_pr.py --accept-unstarted` reads the actions jobs API and accepts a
failing check only when its step list is empty, printing each one accepted. A check
that executed steps and failed still refuses the merge, and so does a check whose job
detail cannot be fetched - "cannot tell" must never be read as "ran nothing".

Expected output during the outage:

```
ACCEPTED (no steps ran): test        steps=0
ACCEPTED (no steps ran): evidence    steps=0
accepted 2 unstarted check(s); every one ran zero steps
MERGED True <sha>
```

## What this cannot replace

It does not make CI green, and it does not detect a defect that only appears on the
runner image. It answers "does this work on a machine that is not the author's",
which is the claim the product actually makes.
