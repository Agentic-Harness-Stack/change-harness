# Change Harness control plane (skeleton)

This package ships the provider-neutral control-plane path: pure injectable
outbound clients and a single-tenant FastAPI skeleton. The pure host adapters
live in the core `change_harness.hosts` package; `control_plane.hosts.*` remains
a compatibility shim for the historical service path.

- `change_harness.hosts.github` - verify `X-Hub-Signature-256`, parse
  `pull_request` and `merge_group` webhooks, build the
  `change-harness/verdict` check-run request.
- `change_harness.hosts.gitlab` - verify `X-Gitlab-Token`, parse `merge_request`
  `open`/`update` webhooks, build the `change-harness/verdict` commit-status
  request with `target_url`. The private GitLab template and operations guide
  are [templates/hosts/gitlab](../../templates/hosts/gitlab/README.md) and
  [docs/operations/providers/gitlab-self-hosted.md](../../docs/operations/providers/gitlab-self-hosted.md).
- `change_harness.hosts.gerrit` - parse patchset/lifecycle/`ref-updated`
  observations or a `patchset-created` `HostEvent` and build a fail-closed
  `Verified` review-label request. Authenticity is the caller's responsibility
  (see below). `change_harness.hosts.gerrit_forge` is the read-only Gerrit REST
  adapter/capability probe; `gerrit_remote` parses gitweb/remote/`.gitreview`;
  `gerrit_events` stores durable event keys; `control_plane.gerrit_worker`
  provides the authenticated polling worker that re-reads changes, proves
  capabilities, and calls `ControlPlaneService.handle_event` (Checks
  `CheckInput` when a matching checker UUID is configured, otherwise Verified
  labels) and re-reads the published result before counting it as verified.
  `python -m control_plane.gerrit_worker_main` is the supervised process
  entrypoint: it loads the deployment gate via `--gate-module module:attribute`,
  emits one JSON report per poll, and stops on SIGTERM/SIGINT; `--source stream`
  selects the strict SSH `stream-events` source with reconnect and startup
  reconciliation. The private deployment guide is
  [docs/operations/providers/gerrit-private.md](../../docs/operations/providers/gerrit-private.md).
- `change_harness.hosts.webhook` - constant-time HMAC/token verification.
- `control_plane.settings` - required `Settings`/`ConfigurationError` read from
  the environment.
- `control_plane.webhooks` - pure `dispatch_webhook` verification, parsing,
  and status-payload building with structured fail-closed errors. Webhook
  routing, settings, and outbound clients stay in the service.
- `control_plane.signer_client` - `SignerClient` requests a short-lived GitHub
  installation token from the separate signer service;
  `InstallationTokenProvider` caches it until expiry minus a safety margin. The
  control plane holds no App private key and signs no App JWT.
- `control_plane.service` - `ControlPlaneService`: dispatch, gate, then publish
  exactly one check-run, commit status, or `Verified` label.
- `control_plane.api` - optional FastAPI factory with `GET /healthz`,
  `GET /readyz`, `GET /version`, and `POST /webhooks/{github,gitlab,gerrit}`;
  it can delegate to a service or keep the pure dispatch behavior. The service
  API is documented in [`api/openapi.yaml`](api/openapi.yaml).
- `control_plane.publication_requests` - tenant-scoped publication intake rows
  (identifiers and digests only), an idempotent in-memory store, and the
  injected publisher/merger wire. `PublicationCoordinator` and
  `PublisherWire` bind a row to the separate `change-harness-publisher`;
  `MergeCoordinator` and `MergerWire` bind one to the separate
  `change-harness-merger`. The roles stay separate: publication success is
  never merge authority, and the control-plane API has no merge route. The
  adapters import the role packages lazily, so they are optional at runtime.
- `control_plane.remote_ui`, `control_plane.auth`, `control_plane.tenancy`,
  `control_plane.audit`, `control_plane.webhooks`, and
  `control_plane.persistence` are the package boundaries for the Remote UI,
  sessions, tenant binding, audit chain, webhook dispatch, and SQLite store.
  `control_plane.remote_ui.publication` is the pure read-only publication/
  publisher view model used by `GET /ui/publication` and
  `GET /ui/api/publication`; it renders only injected, allowlisted request,
  outcome, digest, and decision data. The old module paths remain as
  compatibility shims.
- `control_plane.clients` - the `Transport` protocol, an HTTPS-only stdlib
  `UrllibTransport`, and `HostClient` methods that publish a GitHub check-run,
  a GitLab commit status, or a Gerrit `Verified` label. Retries are limited to
  HTTP 429/5xx with bounded exponential backoff; 4xx fails closed.
- `change_harness.host_contract` - the shared `HostEvent` and `Decision`
  dataclasses, with a closed provider set.

Parsing, dispatch, and payload building are pure functions over bytes and
validated data. Outbound code opens a socket only through an injected transport:
`control_plane.clients` for status writes and `control_plane.signer_client` for
GitHub installation-token acquisition. The tests use fake transports and make
no network calls. `create_app` keeps pure dispatch unless a service is installed.

## Install and test

From the repository root:

```sh
python -m pip install -e . -e "services/control-plane[server]"
python -m unittest discover -s services/control-plane/tests \
  -t services/control-plane/tests -q
```

The service tests live in `services/control-plane/tests` and have their own
discovery/count manifest, so they are not silently dropped from CI. Packaging
and the core import-boundary test stay in the root `tests/` tree; the core
host-adapter tests (`tests.test_host_contract`,
`tests.test_control_plane_hosts`) also stay there.

The service is the separate `change-harness-control-plane` distribution and
depends on `change-harness`; the core wheel does not contain `control_plane`.
Install both packages from the repository root, or both from an index:

```sh
python -m pip install -e . -e "services/control-plane[server]"
# released packages:
python -m pip install change-harness "change-harness-control-plane[server]"
```

GitHub publication additionally requires the separate `change-harness-signer`
distribution (`services/signer`); the publisher and merger are also separate
distributions. Installing the control plane never installs an App-key signer.

`fastapi`, `uvicorn`, `httpx`, `githubkit`, and `python-gitlab` are declared
only in the `server` extra. The adapters, the pure dispatch function, and the
token-cache modules do not import them at module load; importing
`control_plane.api.app` still works without FastAPI and `create_app` then
raises `FastAPIUnavailableError`. App JWTs are signed by the separate
`change-harness-signer` distribution, not by this package.

## Run the skeleton

The single-tenant server reads its required bindings from the environment. A
missing credential for an enabled provider fails at startup; there is no
wildcard target.

The enabled providers come from `CHANGE_HARNESS_PROVIDERS` (a comma-separated
subset of `github,gitlab,gerrit`). When it is unset, GitHub is enabled by its
webhook secret and GitLab by its webhook token. Gerrit has no inbound secret,
so it must be named explicitly. The server registers only the enabled
providers' webhook routes; an unenabled route is a plain `404`.

| Variable | Required | Meaning |
|---|---|---|
| `CHANGE_HARNESS_PROVIDERS` | no | providers to serve, e.g. `github` or `github,gitlab`; default infers GitHub/GitLab from inbound credentials |
| `CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET` | GitHub | Raw-body HMAC secret |
| `CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN` | GitLab | `X-Gitlab-Token` value |
| `CHANGE_HARNESS_EXPECTED_REPO` | GitHub | `owner/repo` binding |
| `CHANGE_HARNESS_EXPECTED_PROJECT` | GitLab/Gerrit | project binding |
| `CHANGE_HARNESS_CHECK_NAME` | no | check name (default `change-harness/verdict`) |
| `CHANGE_HARNESS_PUBLISH_ENABLED` | no | enable outbound publication validation |
| `CHANGE_HARNESS_APP_ID` | GitHub publish | GitHub App id |
| `CHANGE_HARNESS_SIGNER_URL` | GitHub publish | signer service URL (`https://` outside loopback) |
| `CHANGE_HARNESS_SIGNER_TOKEN` | GitHub publish | bearer token presented to the signer |
| `CHANGE_HARNESS_INSTALLATION_ID` | GitHub publish | App installation id |
| `CHANGE_HARNESS_GITLAB_API_TOKEN` | GitLab publish | API token for commit statuses |
| `CHANGE_HARNESS_GERRIT_USERNAME` | Gerrit publish | HTTP username |
| `CHANGE_HARNESS_GERRIT_HTTP_PASSWORD` | Gerrit publish | HTTP password |
| `CHANGE_HARNESS_GERRIT_BASE_URL` | Gerrit publish | Gerrit HTTP API base (origin; `/a` is added for review) |
| `CHANGE_HARNESS_GERRIT_WEBHOOK_TOKEN` | no | trusted gateway token for `/webhooks/gerrit`; not a native Gerrit header |
| `CHANGE_HARNESS_GERRIT_CA_BUNDLE` | no | private CA bundle for Gerrit REST polling/preflight |
| `CHANGE_HARNESS_GERRIT_STATE` | polling worker | durable SQLite path for Gerrit event deduplication/state |
| `CHANGE_HARNESS_GERRIT_CHECKER_UUID` | optional Gerrit Checks publish | configured Checks checker UUID (`SCHEME:ID`); switches publication from `Verified` label to Checks `CheckInput` |
| `CHANGE_HARNESS_GERRIT_SSH_HOST` / `..._SSH_USER` / `..._SSH_KNOWN_HOSTS` | `--source stream` | strict SSH stream-events target; known_hosts must be an absolute existing path |
| `CHANGE_HARNESS_GERRIT_SSH_PORT` / `..._SSH_IDENTITY` | `--source stream` | optional SSH port (default 29418) and absolute identity file |

The unprefixed names (`GITHUB_WEBHOOK_SECRET`, `GITLAB_WEBHOOK_TOKEN`,
`EXPECTED_REPO`, `EXPECTED_PROJECT`, `CHECK_NAME`), `CONTROL_PLANE_*` aliases,
and the common `GITHUB_APP_ID`/`GITHUB_INSTALLATION_ID`/`GITLAB_API_TOKEN`/
`GERRIT_*` names are also accepted. If only one repository/project binding is
set, it is used as the fallback for the other providers.

Outbound credentials are optional until `CHANGE_HARNESS_PUBLISH_ENABLED` is
true. Validation then applies only to the provider groups that are configured,
so a GitHub-only deployment does not need GitLab or Gerrit outbound secrets.
GitHub App private-key variables are refused at startup; the signer service
owns the key and returns only short-lived installation tokens.

```sh
PYTHONPATH=src:services/control-plane/src .venv/bin/python -m uvicorn \
  control_plane.api.app:create_app --factory --port 8000
```

`dispatch_webhook(provider, headers, body, settings, decision=None)` is the
pure path: it verifies the credential, parses a `HostEvent`, and builds the
provider status payload for the supplied `Decision`, defaulting to the
fail-closed `unknown` verdict at risk `C0`. Invalid input returns a
JSON-serializable `{"ok": false, "error": {...}}` result without echoing
secrets, headers, or the raw body.

## Gate and publish

`ControlPlaneService(settings, *, gate, host_client, github_credentials=None,
installation_id=None)` adds the outbound step without adding merge authority:

1. `dispatch_webhook` verifies and parses the webhook.
2. `gate(event, default_decision)` returns the decision to publish. A gate
   exception or timeout becomes `unknown` at risk `C0`, which GitHub and GitLab
   map to `action_required`; it never becomes success.
3. Exactly one write is attempted:
   - GitHub: request an installation token from the signer through
     `InstallationTokenProvider`, then `HostClient.publish_check_run` (create,
     or update when a check-run id is known).
   - GitLab: use the configured API token with `create_commit_status`.
   - Gerrit: use the configured HTTP username/password with
     `set_verified_label`.

A missing credential, token failure, or publish failure returns
`{"ok": false, "published": false, "decision": {... "unknown" ...}}` and makes
no success claim. The service has no merge, approval, queue, or repository
settings method. `create_app(settings, service=service)` installs it; without
`service` the routes keep the pure dispatch behavior.

## Publication/merge wire

The target publisher contract does not publish from an injected control-plane
`Decision`; it verifies gate-signed artifacts. The separate role packages can
be reached through `control_plane.publication_requests` without giving the
control plane merge authority:

```python
from control_plane.publication_requests import (
    MergeCoordinator, MergerWire, PublicationArtifacts,
    PublicationCoordinator, PublisherWire,
)
from merger import Merger
from publisher import Publisher

publisher_role = Publisher(host_publisher, audit=audit, verify=gate_verifier)
publication = PublicationCoordinator(
    intake_store, PublisherWire(publisher_role)
)
run = publication.publish(
    tenant_id,
    delivery_id,
    PublicationArtifacts(bundle, permit, evidence, now=now),
)

merger_role = Merger(host_merger, permit_verifier)
merge = MergeCoordinator(intake_store, MergerWire(merger_role))
merge_run = merge.merge(tenant_id, delivery_id, consumed_permit, now=now)
```

`PublicationCoordinator` marks a row `published` only for a verified `success`
whose result still matches the row and evidence bundle. It never merges.
`MergeCoordinator` requires the permit digest to match the row, then delegates
to the merger's consumed-permit verifier; the row state and any earlier
publication success are not merge authority. The two roles should run in
separate worker processes, and the control-plane API process should not hold
merger credentials. The in-memory intake store is for tests and the skeleton;
`SQLitePublicationRequestStore` is an independent, tenant-scoped, idempotent
durable queue for publisher/merger workers. It does not change the read-model
schema and stores only identities, SHAs, and digests. This slice still has no
HTTP trigger; see
[control-plane publication wire](../../docs/operations/control-plane-publication-wire.md).

## Build the image

The one-product image is built from `deploy/control-plane/Dockerfile` at the
repository root; it installs the core wheel and this distribution together. A
service-only build context is not supported. See
[deploy/control-plane/README.md](../../deploy/control-plane/README.md).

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
  FastAPI's default 404/405 handling. Neither the app, `dispatch_webhook`, nor
  `ControlPlaneService` logs secrets, headers, or raw bodies. Outbound writes
  happen only when a service is installed.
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
- The signer service (not this package) signs App JWTs using
  `iat = now - 60` and a 10-minute total lifetime (`exp = iat + 600`), matching
  the existing GitHub gate scripts. This package receives only a short-lived
  installation token and caches it until `expires_at` minus a safety margin; a
  refresh failure is a `CredentialError`, not a stale token.
- `InstallationTokenProvider` keeps the installation token out of `repr()` and
  every error. `SignerClient` keeps its service bearer token out of `repr()`
  and every error.
- GitHub conclusions are fail-closed: `pass` is `success`, `fail` is `failure`,
  and `unknown` is `action_required` (never `neutral` or `skipped`). GitLab
  commit statuses use `success`, `failed`, and `action_required`; unknown never
  becomes success. GitLab does not document `action_required` as a commit
  status state, so a live deployment must map it or use an external status
  check.
- GitHub `merge_group.head_ref` must be a real
  `gh-readonly-queue/<base>/pr-<n>[-<40hex>]` ref, including nested base refs
  such as `release/1.0`. Malformed refs are rejected rather than treated as an
  opaque change id.

### Gerrit authenticity boundary

Gerrit does not provide a webhook HMAC or shared-token header for this adapter.
`GerritHostAdapter` validates event shape, not origin. The preferred private
deployment uses authenticated outbound REST polling/reconciliation (or SSH
`stream-events` with pinned host keys) and reads the current change, patchset,
and branch HEAD before voting. If `/webhooks/gerrit` is unavoidable, place it
behind a trusted gateway that injects `X-Change-Harness-Gateway-Token` and
configure `CHANGE_HARNESS_GERRIT_WEBHOOK_TOKEN`; the token is verified in
constant time before parsing. Without that token the skeleton route remains
shape-only and must not be exposed to untrusted networks. Read-only preflight
(`tools/gerrit_preflight.py`) must prove a Checks or label submit requirement
before a deployment claims enforcement; `Verified` does not bind target-branch
HEAD. See [ADR 0055](../../docs/adr/0055-private-gerrit-event-authenticity-and-provenance.md).

## Not implemented yet

The package still stops before a live control plane:

- The webhook routes are unauthenticated at the HTTP layer and rely on provider
  signatures (Gerrit is shape-only). The optional Remote UI adds GitHub OAuth
  login, signed session cookies, CSRF checks, and single-tenant read-only
  pages, but it is not a production service: there is no multi-tenant
  authorization, delivery deduplication, or retry/backoff orchestration, and
  the default app factory installs no live OAuth exchange. The SQLite `Store`
  exists but is not wired as durable service persistence.
- No secret manager or encrypted credential storage. Settings read an env
  value for the signer URL/token and the other outbound credentials; rotating
  keys and tokens is an operator action outside this package. App key custody
  is in `services/signer`.
- No live GitHub/GitLab/Gerrit round-trip tests. The signer token request,
  check creation/update, commit status, and Gerrit review paths are exercised
  with injected transports and host clients only. Private Gerrit Phase A has
  offline capability/forge/parser/sandbox coverage, but no wired authenticated
  poll/stream worker, no end-to-end gate publication E2E, and no Phase B
  merger/submit path; see ADR 0055.
- No live private GitLab deployment. The `templates/hosts/gitlab` CI template is not
  active configuration, MWPS/merge train is not exercised, base-owned MR CI
  configuration is not enforceably pinned by the template alone, and GitLab
  does not document the `action_required` commit-status state used for an
  unknown verdict.
- No merge, approval, queue, or repository-settings mutation.
- No GitHub merge-queue state machine beyond minimal `merge_group` parsing.

These controls require live host credentials, server wiring, and an operator
boundary; they are not implied by these modules.
