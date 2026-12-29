# Private GitLab self-hosted operation

Status: **target, not exercised against a live GitLab.** The adapter surface,
the base-ref CI template, and the unit tests exist at this HEAD. No live
webhook, runner, MWPS, or merge-train path has been run. The template in
[`templates/hosts/gitlab/gitlab-ci.yml`](../../../templates/hosts/gitlab/gitlab-ci.yml) is not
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
accepts `Merge Request Hook` events whose `object_kind` is `merge_request` and
whose `object_attributes.action` is `open`, `update`, or `reopen`. Verified
lifecycle actions (`merge`, `close`, `approved`, `unapproved`) are acknowledged
as no-ops without a status write. It rejects push and other hooks, unknown
actions, malformed merge request IDs, malformed SHAs, and a project path that
does not match the configured expected project. A missing or wrong token fails
before any payload is parsed.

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

Copy [`templates/hosts/gitlab/gitlab-ci.yml`](../../../templates/hosts/gitlab/gitlab-ci.yml)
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
and `target_url`. `pass` maps to `success`; `fail` and `unknown` both map to
`failed`; `unknown` never becomes `success`.

Retries are limited to HTTP 429 and 5xx responses with bounded exponential
backoff. 4xx responses fail immediately. A timeout is not retried. Errors and
`repr()` never include the token, the request body, or the response body. The
client does not merge, approve, or queue.

GitLab's commit status API accepts `pending`, `running`, `success`, `failed`,
`canceled`, and `skipped`. The adapter emits only `success` or `failed`, both
documented states. The local sandbox additionally forces a C0 decision to
`failed` even when its command passed, because a local pass cannot replace the
required root approval.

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

Live lab evidence (2026-12-23/24, private Docker GitLab CE 15.11.13 on an
internal lab host):

- `control_plane.gitlab_webhook_server` received real merge-request webhooks,
  enriched missing `diff_refs` from the GitLab API, persisted delivery
  deduplication in SQLite, and published real commit statuses. PASS made an MR
  mergeable; unknown produced `failed`, MR `ci_must_pass`, and merge API `405`.
- `change_harness.hosts.gitlab_preflight` / `ch gitlab preflight` is read-only;
  lab bot (Developer, access 30) could publish statuses but not merge, while
  the independent merger token (Maintainer, access 40) could merge;
  `only_allow_merge_if_pipeline_succeeds` plus protected `main` were observed.
- `GitLabSubmitHost` + `Merger` completed an R1 local-stub closed loop: signed
  root-signed registry/DSSE attestation/quorum, DecisionReceipt, cosign permit,
  strict in-container gate verification, `change-harness/verdict success`,
  independent merger auto merge, landed branch/tree verification, LandingReceipt
  and `LocalLedger RECEIPTED`.
- GitLab Runner 19.7 shell executor ran the protected base-ref CI template;
  head test tampering was overwritten by base-owned tests and pipeline/status
  succeeded. Two real template bugs were fixed: Python 3.6 annotation syntax
  and stale read-only worktree cleanup on rerun.
- GitLab 15.11 `ref_protected` runners did not pick MR pipelines
  (`refs/merge-requests/*/head`), and protected CI variables were not injected
  into that MR pipeline; the lab used a dedicated project-only locked runner
  with non-protected/masked variables. Production must design a protected
  pipeline/runner/variable boundary separately.

Still not production-proven at this HEAD:

- External status checks (Ultimate), MWPS/merge trains, and GitLab.com SaaS
  parity are not exercised; CE uses required bot commit status + required
  pipeline instead.
- Real AI-model reviewer quality, production root custody, SSO/TLS, HA,
  backup/restore, concurrency, and long-running daemon supervision remain
  operator/production work.
- Token/runner rotation, secret-manager integration, fork isolation, and audit
  retention remain operator procedures; lab keys/loopback HTTP are not a
  production security baseline.

## 10. Local GitLab sandbox and evidence matrix

`tools/gitlab_sandbox.py` is a local, no-network simulation. It is evidence
about the adapter and the base-ref trust shape, not a live GitLab record and
not merge authority. It imports the existing
`src/change_harness/hosts/gitlab.py` adapter for webhook and
commit-status semantics, and imports `tools/base_ref_sandbox.py` for the
protected base-ref CI overlay instead of duplicating that logic.

Run the matrix without a live GitLab:

```bash
PYTHONPATH=src .venv/bin/python -m unittest tests.integration.gate.test_gitlab_sandbox -q
PYTHONPATH=src .venv/bin/python tools/gitlab_sandbox.py \
  --matrix --json --require-pass
```

The matrix covers:

| Case | Expected evidence |
|---|---|
| Positive webhook | `open` and `update` merge requests parse to `HostEvent`; token and event headers are checked |
| Positive protected CI | Base-owned `tests/` and configuration overlay the head; the trusted command passes |
| C0 | A pass verdict with risk C0 still produces a blocking `failed` status |
| Failing head | A head source change violates the base test and produces `failed` |
| Test deletion | Removing the head `tests/` directory does not remove the base test; the test and output digests stay at the baseline |
| Test tamper | Rewriting the head test does not replace the base test; the test and output digests stay at the baseline |
| Timeout | A hanging command is killed, has no exit code, and maps to unknown/blocking |
| Replay/duplicate | A prior report for the same inputs and output is refused as duplicate evidence |
| Token failure | Missing, wrong, and empty tokens are rejected before payload parsing |
| Malformed project/SHA | Project mismatch, invalid project paths, short or non-hex SHAs, null SHAs, and a mismatched `last_commit.id` are rejected |
| Symlink/absolute overlay | A symlink in the head tree and an absolute overlay path are refused before the command runs |
| Protected variables | The model requires protected scope for every variable and protected plus masked for credentials; values are never read |

The report is deterministic JSON with no absolute temporary paths, no
timestamps, no durations, and no secret values. It carries per-case digests
plus a `matrix` digest, `protected_variables` digest, and `result_digest`.
`--require-pass` exits `1` unless every required case matched and `0` when the
matrix is complete; exit `2` means the input could not be inspected safely.
Temporary directories are removed before the tool returns, and the harness
itself makes no network calls.

Limits and live blockers:

- The webhook token and 40-character SHAs are local fixtures, not credentials
  or real commits; no live GitLab webhook is delivered.
- The local overlay reproduces the base-ref trust shape but does not prove the
  live protected runner, protected variable scoping, or that GitLab ran the
  template from the protected base branch.
- No live commit status is published. `unknown` and C0 are blocking locally,
  but a real required status or external status check still has to be
  configured and verified on the target GitLab tier.
- C0 root approval, MWPS, merge trains, and break-glass handling remain live
  operator procedures.

See [host adapters](../../design/hosts/host-adapters.md),
[GitLab base-ref template](../../../templates/hosts/gitlab/README.md), and
[control plane status](../../../services/control-plane/README.md).
