# Private GitLab self-hosted operation

Status: **target, not exercised against a live GitLab.** The adapter surface,
the base-ref CI template, and the unit tests exist at this HEAD. No live
webhook, runner, MWPS, or merge-train path has been run. The template in
[`adapters/gitlab/gitlab-ci.yml`](../../adapters/gitlab/gitlab-ci.yml) is not
active GitLab CI configuration.

Private GitLab uses a self-hosted change-harness bot and a user-owned token.
There is no GitHub App in this path: no App JWT, no GitHub installation token,
no check run, and no Managed App. The gate core is the same one used for GitHub: a
webhook is verified and normalized to `HostEvent`, the gate produces a
`Decision`, and the service publishes the status. The bot never merges.

```text
private network
  GitLab instance ── MR webhook ──> self-hosted control plane / bot
        │                                  │
        │                                  ├─ verify X-Gitlab-Token
        │                                  ├─ parse merge_request open/update
        │                                  └─ POST commit status (PRIVATE-TOKEN)
        │
  protected runner ── base-ref tests ──> artifact / advisory status

merge authority remains GitLab: required status + MWPS or merge train
```

## 1. Bot and token

Create a dedicated bot identity that owns no human session:

1. Prefer a group or project bot/service account with the smallest scope that
   can write commit statuses (`api` on the target project; avoid `owner` and
   repository write scopes).
2. Store the token in the deployment's secret manager and inject it into the
   self-hosted control plane only. Never put it in a repository file, a merge
   request, the Remote UI, browser storage, or a CI variable visible to a fork.
3. Set the webhook token and the API token as different values. The webhook
   token verifies inbound events; the API token authorizes outbound commit
   status writes.
4. Rotate both tokens on a schedule and after any suspected exposure. Rotation
   is an operator action; this repository has no automatic rotation.
5. The bot publishes only the configured check name (`change-harness/verdict`
   by default). It does not approve, merge, queue, or change repository
   settings.

The current control plane reads the API token from the provider outbound
configuration (`CHANGE_HARNESS_GITLAB_API_TOKEN` or its documented aliases).
The webhook token is `CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN` or an alias.

## 2. Merge request webhook

In the GitLab project (or group), open **Settings > Webhooks** and add:

| Field | Value |
|---|---|
| URL | `https://<control-plane-host>/webhooks/gitlab` |
| Secret token | the protected `X-Gitlab-Token` value |
| Trigger | **Merge request events** only |
| SSL verification | enabled unless the private CA is installed on both sides |

The adapter verifies `X-Gitlab-Token` in constant time before parsing. It
accepts only `Merge Request Hook` events whose `object_kind` is
`merge_request` and whose `object_attributes.action` is `open` or `update`. It
rejects push and other hooks, other actions (for example `merge`, `close`,
`approved`, `reopen`), malformed merge request IDs, malformed SHAs, and a
project path that does not match the configured expected project. A missing or
wrong token fails before any payload is parsed.

The project binding is required. There is no wildcard project.

## 3. Protected runner

Use a dedicated self-hosted runner, not a shared runner:

- Lock it to the project or group and give it a unique tag such as
  `change-harness-protected`.
- Mark it as a protected runner so only protected branches and tags can use it.
- Make it ephemeral or clean the workspace between jobs.
- Deny fork merge requests access to the runner and to protected variables.
- Keep the runner authentication token in the runner's protected config; never
  in the repository or a job variable.
- The base-ref test job needs no secret values. Only the separate status job
  receives `CHANGE_HARNESS_GITLAB_API_TOKEN`.

## 4. Protected and masked variables

Mark every credential **protected** and **masked**; scope it to the protected
branch or tag that runs the trusted configuration. A variable that is merely
masked is still visible to a source-branch pipeline.

| Variable | Protected | Masked | Used by |
|---|---|---|---|
| `CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN` | yes | yes | bot webhook verification |
| `CHANGE_HARNESS_GITLAB_API_TOKEN` | yes | yes | bot and base-ref status job |
| `CHANGE_HARNESS_TEST_COMMAND` | yes | no | base-ref test job |
| `CHANGE_HARNESS_STATUS_NAME` | yes | no | base-ref status job |
| `CHANGE_HARNESS_INSTALL_BASE_DEPS` | yes | no | optional base dependency install |

Do not mark a variable both protected and available to unprotected merge
requests. Do not use `CI_JOB_TOKEN` as a substitute for the bot API token.

## 5. Base-ref tests

Copy [`adapters/gitlab/gitlab-ci.yml`](../../adapters/gitlab/gitlab-ci.yml)
from the protected base branch into the consumer's `.gitlab-ci.yml`, or include
it from a harness-owned project pinned to a full 40-character commit SHA. The
template is a template, not an active pipeline, and it is not the verdict
producer.

The template:

- checks out the trusted base commit and the merge request head;
- overlays base-owned tests, profile, consumer configuration, and pytest
  configuration onto the head tree;
- installs from base-owned metadata only, and never installs or builds the head
  package;
- raises the head code through `PYTHONPATH` after the overlay;
- runs the trusted base-branch test command with no credential values; and
- writes an artifact and a separate advisory `change-harness/base-ref` status.

GitLab runs merge request pipeline configuration from the source branch by
default, so a merge request can edit the template it is judged by. The bot's
required `change-harness/verdict` status (or a GitLab external status check) is
the authority; do not treat the copied template alone as a tamper-proof gate.

## 6. Commit status write

The outbound client posts to:

```text
POST {gitlab_api_base}/projects/{url-encoded project path or id}/statuses/{head_sha}
```

with header `PRIVATE-TOKEN: <token>` (never in the URL or body), a JSON body,
and a bounded timeout. The body carries `name`, `state`, `sha`, `description`,
and `target_url`. `pass` maps to `success`, `fail` to `failed`, and `unknown`
to `action_required`; `unknown` never becomes `success`.

Retries are limited to HTTP 429 and 5xx responses with bounded exponential
backoff. 4xx responses fail immediately. A timeout is not retried. Errors and
`repr()` never include the token, the request body, or the response body. The
client does not merge, approve, or queue.

GitLab's commit status API accepts `pending`, `running`, `success`, `failed`,
`canceled`, and `skipped`; it does not document `action_required`. See the live
gaps below before enabling an unknown verdict against a production instance.

## 7. MWPS and merge train

Keep merge authority in GitLab:

1. Make `change-harness/verdict` a required status check for the protected
   target branch.
2. Let the author agent enable **Merge When Pipeline Succeeds (MWPS)** or add
   the merge request to the project's **merge train**; the bot does not merge.
3. Let GitLab rebuild the candidate tree for each train entry, then re-run the
   required pipeline and status for that candidate. A changed base or reordered
   train invalidates the previous verdict.
4. Require a root approval for C0 and keep a break-glass/rollback procedure
   outside the bot.
5. Treat a missing, timed-out, or failed status as blocking. There is no
   timeout-means-success path.

## 8. Verification checklist

- Wrong `X-Gitlab-Token` is rejected before parsing.
- A push hook and a non-merge-request `object_kind` are rejected.
- `open` and `update` merge requests produce the expected `HostEvent`.
- Actions other than `open` and `update`, malformed IDs, malformed SHAs, and a
  different project path are rejected.
- `pass`/`fail`/`unknown` map to the documented states and unknown never
  becomes success.
- The commit status request uses the exact project path (URL-encoded), head
  SHA, JSON body, and `PRIVATE-TOKEN` header.
- 2xx succeeds; 4xx fails without retry; 429/5xx retries are bounded; a timeout
  is not retried.
- No token appears in a URL, body, log, artifact, exception, or `repr()`.
- A fork merge request cannot read protected variables or use the protected
  runner.
- MWPS/merge train re-runs the required status on the candidate tree.

## 9. Live gaps

These are not implemented or not proven at this HEAD:

- No live private GitLab project, runner, webhook delivery, MWPS, or merge
  train has been exercised. All tests use fake transports and fixtures.
- `action_required` is the adapter's unknown-verdict state but is not a
  documented GitLab commit status state. A live GitLab may reject that write;
  a production publisher must map it to `pending`/`failed` or use an external
  status check until GitLab supports it.
- GitLab merge request pipelines read configuration from the source branch.
  Base-owned CI configuration cannot be enforced by the template alone; use a
  required bot status or a GitLab external status check (tier-dependent).
- External status checks are a GitLab Ultimate feature. On lower tiers, use a
  required bot commit status or a required pipeline job, and fail closed if the
  gate cannot be expressed.
- Webhook delivery deduplication, replay-window enforcement, and durable
  delivery state are not implemented in this skeleton.
- The default `target_url` is a merge-request-relative path because a private
  instance's public base URL is not known to the adapter; a deployment should
  pass an absolute URL or set its own target URL.
- Token and runner rotation, secret-manager integration, runner isolation, and
  audit retention remain operator procedures.

See [host adapters](../design/host-adapters.md),
[GitLab base-ref template](../../adapters/gitlab/README.md), and
[control plane status](../../services/control-plane/README.md).
