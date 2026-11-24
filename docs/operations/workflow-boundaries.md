# Workflow boundary guard

Status: read-only static guard. It is not wired into CI yet; wiring is expected after the GitHub environment exists.

`scripts/check_workflow_boundaries.py` inspects `.github/workflows/*.yml` for privileged workflow wiring that would bypass the admission environment. It never executes a workflow, never uses the network, and never reads secret values.

## Rules

1. **No `pull_request_target`.** Any workflow whose `on:` trigger includes `pull_request_target` fails.
2. **Privileged jobs need the admission environment.** A job that references `secrets.CHANGE_HARNESS_*` must have a job-level `environment:` equal to `admission` (configurable with `--environment`). A missing, unnamed, dynamic, or different environment fails.
3. **Environment jobs must not check out PR code.** A job with a job-level environment fails if an `actions/checkout` step uses `github.event.pull_request.head`, `head.sha`, or `refs/pull`.
4. **Files must parse safely.** Malformed YAML, duplicate keys, unsupported YAML constructs, and unexpected indentation fail closed.

A file with no findings prints `PASS`. Each finding prints `FAIL <path>:<line>: <reason>`. The process exits `0` when every workflow passes, `1` when any finding exists, and `2` for invalid CLI usage.

## Usage

```bash
python3 scripts/check_workflow_boundaries.py
python3 scripts/check_workflow_boundaries.py --environment admission
python3 scripts/check_workflow_boundaries.py --root .
```

`--root` defaults to the repository containing the script. There is no network access, no GitHub API call, and no secret resolution.

## Parser and fail-closed behavior

The checker uses a small line-aware YAML subset parser. It does not require or import PyYAML to parse workflows. It supports the mapping, block-sequence, scalar, quoted-scalar, flow-list, flow-map, and block-scalar forms used by the current workflows, and preserves line numbers for findings.

Any construct outside that subset is rejected rather than guessed. On a parse error the report says `cannot parse workflow safely`, includes the line, and explains that PyYAML is unavailable or available for an independent manual cross-check. When PyYAML is unavailable, the guard still fails closed with that guidance; installing PyYAML is optional and only useful for a manual comparison. The checker does not execute the workflow or any command from it.

## This is a guard, not proof of live GitHub semantics

A passing report means the checked files match the static rules above. It does **not** prove that:

- the `admission` environment exists;
- required reviewers, wait timers, deployment branch policies, or environment secrets are configured correctly;
- repository or organization secrets resolve to the expected values;
- a reusable workflow or composite action does not introduce privileged wiring;
- a step obtains PR code through a raw `git checkout`, a downloaded archive, or another action instead of `actions/checkout`;
- GitHub's live evaluation of `on:`, `environment:`, or expression contexts matches this static model.

GitHub environment configuration and the GitHub Actions evaluator remain authoritative. Re-run this guard after changing workflows, and verify environment settings in GitHub before relying on the boundary.

## Current main is expected to fail

Until environment wiring lands, the current workflows are expected to report:

```text
PASS .github/workflows/ci.yml
PASS .github/workflows/evidence.yml
PASS .github/workflows/policy-shadow.yml
FAIL .github/workflows/verdict.yml:97: job 'verify' references secrets.CHANGE_HARNESS_* but has no job-level environment (expected 'admission')
FAIL .github/workflows/verdict.yml:260: job 'merge' references secrets.CHANGE_HARNESS_* but has no job-level environment (expected 'admission')
FAIL: 2 violation(s) in 4 workflow file(s)
```

This is intentional. The guard is being added before the environment exists. Do not weaken the rule to make main green; wire the jobs to the admission environment instead.

## Wiring later

After the environment exists, add the guard to the normal CI path, for example:

```bash
python3 scripts/check_workflow_boundaries.py --environment admission
```

Treat a non-zero exit as blocking. Keep the check read-only and run it on the workflow files from the trusted base revision, not on files supplied only by an untrusted PR.

## Tests

```bash
python3 -m unittest tests.test_check_workflow_boundaries -v
```

The tests cover a valid privileged workflow, a missing environment, `pull_request_target`, PR-head checkout of all three patterns, malformed YAML, independent checking of multiple jobs, a configurable environment name, per-file reporting, and a missing workflow directory.