# GitLab base-ref adapter template

Status: **template only**. `gitlab-ci.yml` is not active GitLab CI
configuration. No pipeline reads it until a maintainer copies it into a
consumer repository's `.gitlab-ci.yml` from the protected base branch, or
includes it from a harness-owned project pinned to a full 40-character commit
SHA. No GitHub App is involved in this path.

The template is not the verdict producer. The self-hosted change-harness bot
publishes the required `change-harness/verdict` commit status from a verified
gate decision. This template publishes only a separate
`change-harness/base-ref` status after the trusted base-ref tests finish.

## What it does

1. Runs only for merge request pipelines whose base and head SHAs are full
   40-character commit IDs.
2. Checks out the trusted base commit and the merge request head into separate
   worktrees.
3. Overlays the base-owned `tests/`, `profiles/`, `change-harness.yaml`, and
   test-runner configuration onto the head tree.
4. Runs the trusted base-branch test command with the head tree reached through
   `PYTHONPATH`; the head package is never installed or built.
5. Writes a `base-ref-result.json` artifact, then a separate protected job
   publishes the result as a commit status.

## Required protected configuration

Use a dedicated self-hosted runner locked to the project or group and tagged
`self-hosted` and `change-harness-protected`. Do not run these jobs on shared
runners or on runners that receive fork merge requests. Protect the target branch, mark the
runner as protected, and make these CI/CD variables **protected**; mark the
credential values **masked** as well:

| Variable | Use |
|---|---|
| `CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN` | `X-Gitlab-Token` value for the bot webhook; never used by the test job |
| `CHANGE_HARNESS_GITLAB_API_TOKEN` | API token scoped to environment `change-harness-status` for the status job; never exposed to the test job |
| `CHANGE_HARNESS_TEST_COMMAND` | trusted base-branch test command |
| `CHANGE_HARNESS_STATUS_NAME` | optional status name, default `change-harness/base-ref` |
| `CHANGE_HARNESS_INSTALL_BASE_DEPS` | set to `1` only when base-owned dependency install is allowed |

The test job itself receives no credential values and explicitly fails if
either credential variable is present. The status job uses environment
`change-harness-status`; scope `CHANGE_HARNESS_GITLAB_API_TOKEN` to that
environment (GitLab 15 cannot use protected variables in merge request
pipelines) and pair it with a dedicated locked project runner. The status job
runs after the test job, never executes head code, reads the result artifact,
and sends the token only in the `PRIVATE-TOKEN` request header. No credential
value is written into this template, a repository file, an artifact, or a log
line.

## Trust boundary and limits

- The base SHA comes from `CI_MERGE_REQUEST_TARGET_BRANCH_SHA` when GitLab
  provides it, otherwise `CI_MERGE_REQUEST_DIFF_BASE_SHA`; the head SHA comes
  from `CI_MERGE_REQUEST_SOURCE_BRANCH_SHA` or `CI_COMMIT_SHA`.
- Base tests and configuration are read-only before the test command runs.
- The template does not merge, approve, or queue a merge request. There is no
  GitHub App in this path, no App JWT, and no GitHub check-run.
- GitLab runs merge request pipeline configuration from the source branch by
  default. A copy of this template in the base branch can therefore be edited
  by the merge request it judges. Make the bot's required commit status or a
  GitLab external status check the authority; treat this template's status as
  advisory evidence, not as the verdict.

See [private GitLab operations](../../../docs/operations/providers/gitlab-self-hosted.md)
for the bot, token, webhook, protected runner, protected variables, and
MWPS/merge train setup.
