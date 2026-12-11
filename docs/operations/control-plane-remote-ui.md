# Control-plane Remote UI

> **Implementation status (2026-12-11):** D5 merged in #844. The service fails closed without a store and `ch server --check` validates Remote UI OAuth/tenant/store readiness. The control plane remains quarantined and is not production publisher/merger authority.


Status: deployable for a single tenant, but experimental. The Remote UI is a
read-only publisher/UX surface, never the decision engine. It cannot sign,
mint permits, or merge.

## What it provides

`GET /ui` serves dashboard, configuration, evidence, publication, and audit
pages. Configuration/evidence/audit read from the SQLite store when one is
attached; the publication page reads only from an explicitly injected,
read-only publication/publisher provider (or publication keys returned by the
existing data provider). Login uses GitHub OAuth; a single tenant binding
limits which repository the session may read. Webhook routes remain HMAC/token
verified and independent of the UI.

`GET /ui/publication` renders publication request state, the publisher/check
outcome, evidence/permit digests, and recent decision summaries.
`GET /ui/api/publication` returns the same allowlisted data as JSON for a local
dashboard or test harness. Neither route writes to a host, signs, mints a
permit, authorizes a merge, or exposes a token, key, raw webhook body, OAuth/
session secret, database path, or object URI. The JSON response fixes
`authorizes_merge: false` and `merge: "not_performed"`.

The UI is registered only when `CHANGE_HARNESS_REMOTE_UI` is true. Without it
the process exposes only `/healthz` and the enabled webhook routes.

## Prerequisites

- A Linux container host (or a Python 3.12 environment with
  `change-harness-control-plane[server]`).
- HTTPS at the public hostname. Session and OAuth-state cookies use the
  `__Host-` prefix with `Secure`, `HttpOnly`, `SameSite=Lax`, and `Path=/`;
  plain HTTP login will not work.
- A GitHub OAuth App whose callback is
  `https://<host>/ui/callback`.
- A writable directory for the SQLite store and, optionally, the UI audit log.
- An enabled webhook provider and its binding (see the service README).

## Environment

| Variable | Required | Meaning |
|---|---|---|
| `CHANGE_HARNESS_PROVIDERS` | yes | `github` (or the intended subset) |
| `CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET` | GitHub | Raw-body HMAC secret |
| `CHANGE_HARNESS_EXPECTED_REPO` | GitHub | `owner/repo` binding |
| `CHANGE_HARNESS_TENANT_ID` | yes | Single-tenant identifier |
| `CHANGE_HARNESS_TENANT_PROVIDER` | yes | `github` for the default UI |
| `CHANGE_HARNESS_OPERATOR_ID` | no | Expected GitHub login |
| `CHANGE_HARNESS_REMOTE_UI` | yes | `1`/`true` enables `/ui` |
| `CHANGE_HARNESS_STORE` | yes | SQLite file, e.g. `/var/lib/change-harness/control-plane.sqlite3` |
| `CHANGE_HARNESS_REMOTE_UI_AUDIT_LOG` | no | JSONL audit path, e.g. `/var/log/change-harness/remote-ui-audit.jsonl` |
| `CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID` | yes | GitHub OAuth App client id |
| `CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_SECRET` | yes | GitHub OAuth App client secret |
| `CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI` | yes | Must equal the App callback, `https://<host>/ui/callback` |
| `CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET` | yes | Signs single-use OAuth state |
| `CHANGE_HARNESS_SESSION_SECRET` | recommended | Signs session cookies; falls back to the state secret when absent |
| `CHANGE_HARNESS_GITHUB_OAUTH_EXPECTED_ORG` | no | Restrict login to an org |
| `CHANGE_HARNESS_GITHUB_OAUTH_EXPECTED_OPERATOR` | no | Restrict login to one login |

The store path's parent directory must exist and be writable by the container
user (UID 10001 in the shipped image). The store creates its schema on first
start; back it up before upgrading.

## Run with compose

```bash
cd deploy/control-plane
install -d -m 0700 -o 10001 -g 10001 data audit   # adjust for rootless Docker
cp control-plane.env.example .env.control-plane
# edit .env.control-plane; never commit it
docker compose up -d --build
curl -fsS http://127.0.0.1:8765/healthz
```

Compose binds only `127.0.0.1:8765`; terminate TLS at a reverse proxy on the
host and forward to that port. The container runs read-only, drops all
capabilities, and mounts only the store and audit directories.

## Run without compose

```bash
python -m pip install change-harness "change-harness-control-plane[server]"
ch server --host 0.0.0.0 --port 8765
```

`ch server --check` validates the provider/binding configuration and, when the
Remote UI is enabled, the OAuth/tenant configuration and the store path. It
does not open or create the store and does not contact GitHub. A missing or
malformed OAuth/tenant/store setting fails closed at startup with a fixed
message and does not echo values or paths.

## Forge and tenancy scope

The Remote UI login and tenant binding are GitHub-only today. GitLab and Gerrit
deployments still use the CLI, webhook routes, and status publication, but have
no UI login. One deployment is one tenant binding; there is no multi-tenant
authorization, cross-tenant admin view, or per-forge login adapter. Adding a
second forge means adding its OAuth/login adapter and tenant tests before
claiming UI support.

## Publication provider boundary

The SQLite store does not persist publication requests or publisher outcomes
yet. Operators that want the publication page populated inject a read-only
provider through `RemoteUI(publication_provider=...)`,
`build_remote_ui(..., publication_provider=...)`, or
`create_app(..., publication_provider=...)`. A provider may be a plain callable
returning a combined view, or an object with `publication()`,
`publisher_outcome()`, and/or `decisions()` methods. Individual
`publication_reader`, `publisher_reader`, and `decision_reader` callables are
also accepted. All readers receive the verified session and may be sync or
async.

The provider is a read model only. It must not perform a host write, call a
publisher/merger, sign, mint a permit, or return secrets. The UI copies only an
allowlist of request identities, SHA/digest values, status text, and bounded
reason strings; digest-shaped fields are format-checked, and path-like or
token-like text is redacted. A provider value that claims another tenant or
repository fails closed with the fixed `internal_error` page. There is no
default live provider and no environment variable that silently creates one.

## Single-instance boundary

The SQLite store is a single-writer read model. OAuth state and sessions are
durable in the same file, but there is no shared DB, Redis, or HA story. Run
one instance per tenant. A second replica will race the store and is not
supported; logout revocation does not propagate across replicas.

## Verify

1. `curl -fsS http://127.0.0.1:8765/healthz` returns `{"status":"ok"}`.
2. `curl -fsS http://127.0.0.1:8765/readyz` returns `{"status":"ready"}`; it
   returns 503 when the store is closed or fails its read probe.
3. `curl -fsS http://127.0.0.1:8765/metrics` exposes the per-process request,
   5xx, and readiness gauges. Metrics are not aggregated across replicas.
4. `GET /ui/login` renders the login page over HTTPS.
5. Login redirects to GitHub, returns to `/ui/callback`, and sets
   `__Host-ch_session`.
6. `/ui` shows only the bound tenant/repository.
7. `/ui/publication` shows empty states when no provider is injected, or the
   request/outcome/decision data from the injected provider. `/ui/api/publication`
   returns the same data as JSON with `authorizes_merge: false`.
8. `POST /ui/logout` with the session CSRF token clears the session.
9. Restart the process; the old session is still valid until logout/expiry,
   and a logged-out session stays revoked.
10. The audit file, when configured, receives login/logout events without
    secret values or filesystem paths.

## Troubleshooting

- **Startup exits with a fixed configuration error**: one of the OAuth,
  tenant, provider, or store variables is missing or malformed. Run
  `ch server --check` first, then compare against the table above.
- **Login redirects back to `/ui/login`**: the callback URL, HTTPS origin, or
  `__Host-` cookie is wrong. The redirect URI must match exactly.
- **`/ui` is 404**: `CHANGE_HARNESS_REMOTE_UI` is not true, or the UI failed to
  build and the process failed closed.
- **Store errors**: check the parent directory, ownership, disk space, and
  schema version. A store newer than the running service must be restored from
  a backup or served by the newer image.

Backup, upgrade, and rollback are in
[control-plane-upgrade.md](control-plane-upgrade.md).
