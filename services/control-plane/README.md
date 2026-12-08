# Change Harness control plane (foundation)

This package starts the provider-neutral control-plane path. It currently ships
only offline, deterministic modules:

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
- `change_harness.host_contract` - the shared `HostEvent` and `Decision`
  dataclasses, with a closed provider set.

Nothing here opens a network connection. Parsing and payload building are pure
functions over bytes and validated data, so tests need no forge SDK, server, or
credentials.

## Install and test

From the repository root:

```sh
PYTHONPATH=src .venv/bin/python -m unittest \
  tests.test_host_contract tests.test_control_plane_hosts -q
```

The package installs as `change-harness-control-plane` and depends on
`change-harness`. Server and SDK packages are optional extras:

```sh
pip install -e "services/control-plane[server]"
```

`fastapi`, `uvicorn`, `httpx`, `githubkit`, and `python-gitlab` are declared
only in the `server` extra. The adapters do not import them.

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
- The expected GitHub repository or GitLab/Gerrit project is a required
  constructor argument. A webhook from any other repository/project is
  rejected; there is no wildcard binding.
- Payloads are validated for repository/project, change id, base/head SHAs,
  actor, and labels. Malformed input never becomes a partial `HostEvent`.
- `HostEvent.raw_digest` binds the normalized event to the exact webhook bytes;
  `Decision.evidence_digests` binds the outcome to evidence.
- Status payloads contain only the check name, SHAs, verdict summary, reasons,
  and digests. Adapters never log or embed webhook secrets, tokens, headers, or
  the raw body.
- GitHub conclusions are fail-closed: `pass` is `success`, `fail` is `failure`,
  and `unknown` is `action_required` (never `neutral` or `skipped`).
- GitHub `merge_group.head_ref` must be a real
  `gh-readonly-queue/<base>/pr-<n>[-<40hex>]` ref, including nested base refs
  such as `release/1.0`. Malformed refs are rejected rather than treated as an
  opaque change id.

### Gerrit authenticity boundary

Gerrit does not provide a webhook HMAC or shared-token header for this adapter.
`GerritHostAdapter` validates event shape, not origin. The control plane must
feed it only data received through an authenticated, access-controlled channel
(a Gerrit SSH `stream-events` session or a trusted hook runner), and must not
expose the Gerrit parser directly to untrusted HTTP input.

## Not implemented yet

The foundation deliberately stops before any outbound control:

- No check-run, commit-status, or review-label creation. The payload builders
  return request bodies; the control plane does not POST them.
- No merge, approval, or queue mutation.
- No HTTP server, remote UI, authentication, tenant isolation, delivery
  deduplication, durable state, or retry/backoff.
- No GitHub merge-queue state machine beyond minimal `merge_group` parsing.

These controls require authenticated host credentials and belong to a later
control-plane milestone; they are not implied by these adapters.
