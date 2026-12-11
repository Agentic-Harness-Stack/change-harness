# Workflow boundary guard

Status: read-only static guard. `.github/workflows/ci.yml` runs it on every pull
request and on pushes to `main`, over the workflow files from the checked-out
revision. It is defense-in-depth, not the authoritative control.

`scripts/check_workflow_boundaries.py` inspects `.github/workflows/*.yml` for
privileged workflow wiring that would bypass the admission environment. It never
executes a workflow, never uses the network, and never reads secret values.

Because the guard runs on the PR checkout, a PR can edit workflow files or the
guard itself. Required reviews for gate-critical files and the trusted base
revision are **target**, not current: the live main ruleset has 0 required
approvals and no code-owner review. GitHub environment configuration and the
trusted base remain authoritative where configured. A passing report is not
proof that the live boundary is configured correctly.

## Rules

1. **No `pull_request_target`.** Any workflow whose `on:` trigger includes
   `pull_request_target` fails.
2. **Privileged jobs need the admission environment.** A job that references a
   privileged secret must have a job-level `environment:` equal to `admission`
   (configurable with `--environment`). Privileged references are:
   - `secrets.CHANGE_HARNESS_*` and any `secrets.*CHANGE_HARNESS*` name pattern;
   - dynamic `secrets[...]` subscript access, including
     `secrets[format('CHANGE_HARNESS_{0}', ...)]` and
     `secrets[env.SECRET_NAME]`.
   A missing, unnamed, dynamic, or different environment fails. Non-privileged
   secrets such as `secrets.SOME_OTHER_TOKEN` are not treated as privileged.
3. **Environment jobs must not reference PR head.** A job with a job-level
   environment fails if any job or step value (including `with`, `run`, `env`,
   and job-level fields) contains:
   - `github.event.pull_request.head`
   - `workflow_run.head_sha`
   - `head.sha` (including `...pull_requests[0].head.sha`)
   - `refs/pull`
   - `pull/<n>/head` or `pull/<n>/merge`
   This is broader than a checkout-only check: PR head can be materialized in a
   shell command or environment variable without `actions/checkout`.
4. **Files must parse safely.** Malformed YAML, duplicate keys, unsupported YAML
   constructs, and unexpected indentation fail closed.

A file with no findings prints `PASS`. Each finding prints
`FAIL <path>:<line>: <reason>`. The process exits `0` when every workflow
passes, `1` when any finding exists, and `2` for invalid CLI usage.

## Usage

```bash
python3 scripts/check_workflow_boundaries.py
python3 scripts/check_workflow_boundaries.py --environment admission
python3 scripts/check_workflow_boundaries.py --root .
```

`--root` defaults to the repository containing the script. There is no network
access, no GitHub API call, and no secret resolution.

## Parser and fail-closed behavior

The checker uses a small line-aware YAML subset parser. It does not require or
import PyYAML to parse workflows. It supports the mapping, block-sequence,
scalar, quoted-scalar, flow-list, flow-map, and block-scalar forms used by the
current workflows, and preserves line numbers for findings.

Any construct outside that subset is rejected rather than guessed. On a parse
error the report says `cannot parse workflow safely`, includes the line, and
explains that PyYAML is unavailable or available for an independent manual
cross-check. When PyYAML is unavailable, the guard still fails closed with that
guidance; installing PyYAML is optional and only useful for a manual comparison.
The checker does not execute the workflow or any command from it.

## This is a guard, not proof of live GitHub semantics

A passing report means the checked files match the static rules above. It does
**not** prove that:

- the `admission` environment exists;
- required reviewers, wait timers, deployment branch policies, or environment
  secrets are configured correctly;
- repository or organization secrets resolve to the expected values;
- a reusable workflow or composite action does not introduce privileged wiring;
- PR code is not obtained through a raw `git fetch`/`git checkout`, a downloaded
  archive, or another action (the guard detects the listed static markers, not
  arbitrary indirection);
- GitHub's live evaluation of `on:`, `environment:`, or expression contexts
  matches this static model.

GitHub environment configuration and the GitHub Actions evaluator remain
authoritative. Re-run this guard after changing workflows, and verify
environment settings in GitHub before relying on the boundary.

## PR-head handling

Rule 3 applies to `workflow_run` contexts as well. An environment job that needs
PR-head values should obtain them from a keyless job or a reviewed artifact, not
by fetching or checking out PR code with the admission environment. Do not
weaken the rule for one workflow; change the workflow.

## Tests

```bash
python3 -m unittest tests.contract.pins.test_check_workflow_boundaries -v
```

The tests cover a valid privileged workflow, a missing environment,
`pull_request_target`, PR-head references in checkout `ref`, `with`, `run`, and
`env` for all supported patterns, a keyless job that may reference PR head,
dynamic and `CHANGE_HARNESS`-named secret references, non-privileged secrets,
malformed YAML, independent checking of multiple jobs, a configurable
environment name, per-file reporting, and a missing workflow directory.
