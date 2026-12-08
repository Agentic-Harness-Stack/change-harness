# Change Harness control plane (foundation)

This package starts the provider-neutral control-plane path. It currently ships
only offline, deterministic modules:

- `control_plane.hosts.github` - verify `X-Hub-Signature-256`, parse
  `pull_request` (and minimally `merge_group`) webhooks, build the
  `change-harness/verdict` check-run request.
- `control_plane.hosts.gitlab` - verify `X-Gitlab-Token`, parse
  `merge_request` webhooks, build the `change-harness/verdict` commit-status
  request.
- `control_plane.hosts.gerrit` - parse `patchset-created` stream-event or hook
  data, build a `Verified` review-label request.
- `control_plane.hosts.webhook` - constant-time HMAC/token verification.
- `change_harness.host_contract` - the shared `HostEvent` and `Decision`
  dataclasses.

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

## Security model

- GitHub signatures are HMAC-SHA-256 over the raw body; GitLab tokens are
  compared in constant time with `hmac.compare_digest`.
- Invalid, missing, or malformed credentials fail closed before parsing.
- Payloads are validated for repository/project, change id, base/head SHAs,
  actor, and labels. Malformed input never becomes a partial `HostEvent`.
- `HostEvent.raw_digest` binds the normalized event to the exact webhook bytes;
  `Decision.evidence_digests` binds the outcome to evidence.
- Status payloads contain only the check name, SHAs, verdict summary, reasons,
  and digests. Adapters never log or embed webhook secrets, tokens, headers, or
  the raw body.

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
