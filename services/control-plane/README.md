# Change Harness control plane (skeleton)

This package ships the provider-neutral control-plane path: offline host
adapters, pure injectable outbound clients, and a single-tenant FastAPI
skeleton.

- `control_plane.hosts.github` - verify `X-Hub-Signature-256`, parse
  `pull_request` and `merge_group` webhooks, build the
  `change-harness/verdict` check-run request.
- `control_plane.hosts.gitlab` - verify `X-Gitlab-Token`, parse
  `merge_request` webhooks, build the `change-harness/verdict` commit-status
  request.
- `control_plane.hosts.gerrit` - parse `patchset-created` stream-event or hook
  data, build a `Verified` review-label request. Authenticity is the caller's
  responsibility (see below).
- `control_plane.hosts.webhook` - constant-time HMAC/token verification.
- `control_plane.settings` - required `Settings`/`ConfigurationError` read from
  the environment.
- `control_plane.webhooks` - pure `dispatch_webhook` verification, parsing,
  and status-payload building with structured fail-closed errors.
- `control_plane.app` - optional FastAPI factory with `GET /healthz` and
  `POST /webhooks/{github,gitlab,gerrit}`.
- `control_plane.clients` - the `Transport` protocol, an HTTPS-only stdlib
  `UrllibTransport`, and `HostClient` methods that publish a GitHub check-run,
  a GitLab commit status, or a Gerrit `Verified` label. Retries are limited to
  HTTP 429/5xx with bounded exponential backoff; 4xx fails closed.
- `change_harness.host_contract` - the shared `HostEvent` and `Decision`
  dataclasses, with a closed provider set.

Parsing, dispatch, and payload building are pure functions over bytes and
validated data. The only outbound code is `control_plane.clients`, which opens
a socket only through an injected transport; the tests use a fake transport and
make no network calls. The HTTP skeleton builds payloads but does not call the
clients.

## Install and test

From the repository root:

```sh
PYTHONPATH=src .venv/bin/python -m unittest \
  tests.test_host_contract tests.test_control_plane_hosts \
  tests.test_control_plane_clients tests.test_control_plane_app -q
```

The package installs as `change-harness-control-plane` and depends on
`change-harness`. Server and SDK packages are optional extras:

```sh
pip install -e "services/control-plane[server]"
```

`fastapi`, `uvicorn`, `httpx`, `githubkit`, and `python-gitlab` are declared
only in the `server` extra. The adapters and the pure dispatch function do not
import them; importing `control_plane.app` still works without FastAPI and
`create_app` then raises `FastAPIUnavailableError`.

## Run the skeleton

The single-tenant server reads its required bindings from the environment. A
missing secret, token, or expected repository/project fails at startup; there
is no wildcard target.

| Variable | Required | Meaning |
|---|---|---|
| `CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET` | GitHub | Raw-body HMAC secret |
| `CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN` | GitLab | `X-Gitlab-Token` value |
| `CHANGE_HARNESS_EXPECTED_REPO` | GitHub | `owner/repo` binding |
| `CHANGE_HARNESS_EXPECTED_PROJECT` | GitLab/Gerrit | project binding |
| `CHANGE_HARNESS_CHECK_NAME` | no | check name (default `change-harness/verdict`) |

The unprefixed names (`GITHUB_WEBHOOK_SECRET`, `GITLAB_WEBHOOK_TOKEN`,
`EXPECTED_REPO`, `EXPECTED_PROJECT`, `CHECK_NAME`) and `CONTROL_PLANE_*`
aliases are also accepted. If only one repository/project binding is set, it is
used as the fallback for the other providers.

```sh
PYTHONPATH=src:services/control-plane .venv/bin/python -m uvicorn \
  control_plane.app:create_app --factory --port 8000
```

`dispatch_webhook(provider, headers, body, settings, decision=None)` is the
pure path used by the routes: it verifies the credential, parses a
`HostEvent`, and builds the provider status payload for the supplied
`Decision`, defaulting to the fail-closed `unknown` verdict at risk `C0`.
Invalid input returns a JSON-serializable `{"ok": false, "error": {...}}`
result without echoing secrets, headers, or the raw body.

## Build the foundation image

The Dockerfile expects a repository-root build context so it can include the
local `change_harness` contract without fetching an unpublished package:

```sh
docker build -f services/control-plane/Dockerfile \
  -t change-harness-control-plane .
```

A service-only build context is not supported.

## Security model

- GitHub signatures are HMAC-SHA-256 over the raw body; GitLab tokens are
  compared in constant time with `hmac.compare_digest`.
- Invalid, missing, or malformed credentials fail closed before parsing.
- `Settings` requires the expected GitHub repository or GitLab/Gerrit project.
  A webhook from any other repository/project is rejected; there is no wildcard
  binding, and incomplete configuration raises `ConfigurationError` at startup
  or dispatch.
- The HTTP routes read the raw request body for signature verification, answer
  invalid or unsupported events with HTTP 400 and a structured error, and use
  FastAPI's default 404/405 handling. Neither the app nor `dispatch_webhook`
  logs secrets, headers, or raw bodies, and no outbound request is made.
- Payloads are validated for repository/project, change id, base/head SHAs,
  actor, and labels. Malformed input never becomes a partial `HostEvent`.
- `HostEvent.raw_digest` binds the normalized event to the exact webhook bytes;
  `Decision.evidence_digests` binds the outcome to evidence.
- Status payloads contain only the check name, SHAs, verdict summary, reasons,
  and digests. Adapters never log or embed webhook secrets, tokens, headers, or
  the raw body.
- Outbound clients take credentials per call. Tokens and HTTP passwords are
  never embedded in URLs, request bodies, logs, or exception text. A rejected
  or failed write raises a safe error, and no client can merge or approve a
  change.
- GitHub conclusions are fail-closed: `pass` is `success`, `fail` is `failure`,
  and `unknown` is `action_required` (never `neutral` or `skipped`).
- GitHub `merge_group.head_ref` must be a real
  `gh-readonly-queue/<base>/pr-<n>[-<40hex>]` ref, including nested base refs
  such as `release/1.0`. Malformed refs are rejected rather than treated as an
  opaque change id.

### Gerrit authenticity boundary

Gerrit does not provide a webhook HMAC or shared-token header for this adapter.
`GerritHostAdapter` validates event shape, not origin. The `/webhooks/gerrit`
skeleton route is therefore shape-only: deploy it only behind an authenticated,
access-controlled ingress (or do not expose it publicly), and never treat a
Gerrit webhook as authenticated by this server. The other providers fail closed
on their signature/token before parsing.

## Not implemented yet

The package still stops before a live control plane:

- No authentication, authorization, tenant isolation, remote UI, delivery
  deduplication, durable state, or retry/backoff orchestration at the HTTP
  layer. The app factory is unauthenticated and single-tenant.
- The HTTP skeleton does not call `control_plane.clients`; it only builds
  check/status/label payloads. Wiring publications, credential storage, and
  outbound policy is future work.
- No GitHub App JWT exchange, installation-token refresh, credential storage,
  or secret manager. Callers supply a ready installation token, GitLab token,
  or Gerrit HTTP username/password.
- No merge, approval, queue, or repository-settings mutation.
- No GitHub merge-queue state machine beyond minimal `merge_group` parsing.

These controls require live host credentials, server wiring, and an operator
boundary; they are not implied by these modules.
