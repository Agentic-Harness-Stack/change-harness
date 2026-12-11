# Control-plane Remote UI

> **Current-state gap (2026-12-11):** missing-store behavior is not yet guaranteed fail-closed and provider/OAuth/store validation is incomplete. Treat this page as quarantine/target, not production readiness.


Status: deployable for a single tenant, but experimental. The Remote UI is a
read-only publisher/UX surface, never the decision engine. It cannot sign,
mint permits, or merge.

## What it provides

`GET /ui` serves dashboard, configuration, evidence, and audit pages from the
SQLite store. Login uses GitHub OAuth; a single tenant binding limits which
repository the session may read. Webhook routes remain HMAC/token verified and
independent of the UI.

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

`ch server --check` validates the provider/binding configuration, but not the
OAuth or store paths. A missing OAuth/tenant/store setting fails closed at
startup with a fixed message and does not echo values or paths.

## Forge and tenancy scope

The Remote UI login and tenant binding are GitHub-only today. GitLab and Gerrit
deployments still use the CLI, webhook routes, and status publication, but have
no UI login. One deployment is one tenant binding; there is no multi-tenant
authorization, cross-tenant admin view, or per-forge login adapter. Adding a
second forge means adding its OAuth/login adapter and tenant tests before
claiming UI support.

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
7. `POST /ui/logout` with the session CSRF token clears the session.
8. Restart the process; the old session is still valid until logout/expiry,
   and a logged-out session stays revoked.
9. The audit file, when configured, receives login/logout events without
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
