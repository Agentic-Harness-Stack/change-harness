# Page audit: docs/operations/control-plane-remote-ui.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (deployable single-tenant experimental surface)
Audit state: claims-extracted
Doc reader: batch3-doc-2 (Doc Reader)
Code verifier: pending

## Scope notes

- The page states "deployable for a single tenant, but experimental" (L3-L4) and describes current configuration, deployment, and limits.
- Environment rows are grouped by related variables; exact required/optional statuses and example paths are quoted.
- No code-agreement judgment is made in this file; Status and Evidence are left for the Code Verifier.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: deployable for a single tenant, but experimental. The Remote UI is a read-only publisher/UX surface, never the decision engine. It cannot sign, mint permits, or merge." (L3-L5) | status/authority | current | candidate: remote UI server; signing/permit/merge paths | pending | Read-only and non-authority boundary. |
| C02 | "`GET /ui` serves dashboard, configuration, evidence, and audit pages from the SQLite store. Login uses GitHub OAuth; a single tenant binding limits which repository the session may read. Webhook routes remain HMAC/token verified and independent of the UI." (L9-L12) | route/auth/scope | current | candidate: `GET /ui`; SQLite store; GitHub OAuth; tenant binding; webhook verification | pending | Four page groups; one tenant/repository; webhooks independent. |
| C03 | "The UI is registered only when `CHANGE_HARNESS_REMOTE_UI` is true. Without it the process exposes only `/healthz` and the enabled webhook routes." (L14-L15) | config/behavior | current | candidate: UI registration gate; health route; webhook routes | pending | Exact env gate and route set when disabled. |
| C04 | "A Linux container host (or a Python 3.12 environment with `change-harness-control-plane[server]`)." (L19-L20) | prerequisite | current | candidate: package extras; container host | pending | Python version and extra name. |
| C05 | "HTTPS at the public hostname. Session and OAuth-state cookies use the `__Host-` prefix with `Secure`, `HttpOnly`, `SameSite=Lax`, and `Path=/`; plain HTTP login will not work." (L21-L23) | security/permissions | current | candidate: cookie flags; HTTPS enforcement; login path | pending | Four cookie attributes plus `__Host-` prefix. |
| C06 | "A GitHub OAuth App whose callback is `https://<host>/ui/callback`." (L24-L25) | path/config | current | candidate: OAuth callback route; redirect URI configuration | pending | Exact callback path. |
| C07 | "\| `CHANGE_HARNESS_PROVIDERS` \| yes \| `github` (or the intended subset) \|" / "\| `CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET` \| GitHub \| Raw-body HMAC secret \|" / "\| `CHANGE_HARNESS_EXPECTED_REPO` \| GitHub \| `owner/repo` binding \|" / "\| `CHANGE_HARNESS_TENANT_ID` \| yes \| Single-tenant identifier \|" / "\| `CHANGE_HARNESS_TENANT_PROVIDER` \| yes \| `github` for the default UI \|" / "\| `CHANGE_HARNESS_OPERATOR_ID` \| no \| Expected GitHub login \|" (L33-L38) | config/fields | current | candidate: environment parsing; provider/tenant validation | pending | Required/optional status for six variables. |
| C08 | "\| `CHANGE_HARNESS_REMOTE_UI` \| yes \| `1`/`true` enables `/ui` \|" / "\| `CHANGE_HARNESS_STORE` \| yes \| SQLite file, e.g. `/var/lib/change-harness/control-plane.sqlite3` \|" / "\| `CHANGE_HARNESS_REMOTE_UI_AUDIT_LOG` \| no \| JSONL audit path, e.g. `/var/log/change-harness/remote-ui-audit.jsonl` \|" / "\| `CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID` \| yes \| ... \|" / "\| `CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_SECRET` \| yes \| ... \|" / "\| `CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI` \| yes \| Must equal the App callback, `https://<host>/ui/callback` \|" / "\| `CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET` \| yes \| Signs single-use OAuth state \|" / "\| `CHANGE_HARNESS_SESSION_SECRET` \| recommended \| Signs session cookies; falls back to the state secret when absent \|" / "\| `CHANGE_HARNESS_GITHUB_OAUTH_EXPECTED_ORG` \| no \| Restrict login to an org \|" / "\| `CHANGE_HARNESS_GITHUB_OAUTH_EXPECTED_OPERATOR` \| no \| Restrict login to one login \|" (L39-L48) | config/fields | current | candidate: environment parsing; OAuth/session config; audit log | pending | Ten rows, including two optional login restrictions and the session fallback. |
| C09 | "The store path's parent directory must exist and be writable by the container user (UID 10001 in the shipped image). The store creates its schema on first start; back it up before upgrading." (L50-L52) | path/permissions/timing | current | candidate: store initialization; container user; schema versioning | pending | UID 10001, parent writability, first-start schema creation. |
| C10 | "cd deploy/control-plane" / "install -d -m 0700 -o 10001 -g 10001 data audit   # adjust for rootless Docker" / "cp control-plane.env.example .env.control-plane" / "docker compose up -d --build" / "curl -fsS http://127.0.0.1:8765/healthz" (L57-L62) | command/path | current | candidate: `deploy/control-plane`; compose file/env example; health endpoint | pending | Exact directory, mode/ownership, env copy, compose, health check. |
| C11 | "Compose binds only `127.0.0.1:8765`; terminate TLS at a reverse proxy on the host and forward to that port. The container runs read-only, drops all capabilities, and mounts only the store and audit directories." (L65-L67) | security/network | current | candidate: compose published ports; container read-only/cap-drop/mounts | pending | Bind address/port, proxy expectation, three container constraints. |
| C12 | "python -m pip install change-harness \"change-harness-control-plane[server]\"" / "ch server --host 0.0.0.0 --port 8765" (L72-L73) | command | current | candidate: package extras; `ch server` CLI | pending | Install and non-compose start commands. |
| C13 | "`ch server --check` validates the provider/binding configuration, but not the OAuth or store paths. A missing OAuth/tenant/store setting fails closed at startup with a fixed message and does not echo values or paths." (L76-L78) | command/validation | current | candidate: `ch server --check`; startup config validation | pending | Scope limit of `--check`; fail-closed error behavior. |
| C14 | "The Remote UI login and tenant binding are GitHub-only today. GitLab and Gerrit deployments still use the CLI, webhook routes, and status publication, but have no UI login. One deployment is one tenant binding; there is no multi-tenant authorization, cross-tenant admin view, or per-forge login adapter." (L82-L87) | live status/scope | current | candidate: login adapter selection; tenant binding; forge support | pending | GitHub-only UI; three absent capabilities. |
| C15 | "The SQLite store is a single-writer read model. OAuth state and sessions are durable in the same file, but there is no shared DB, Redis, or HA story. Run one instance per tenant. A second replica will race the store and is not supported; logout revocation does not propagate across replicas." (L91-L94) | architecture/limits | current | candidate: SQLite store usage; session persistence; replica support | pending | Single-writer; one instance per tenant; no HA/shared state; revocation scope. |
| C16 | "`curl -fsS http://127.0.0.1:8765/healthz` returns `{\"status\":\"ok\"}`." / "`curl -fsS http://127.0.0.1:8765/readyz` returns `{\"status\":\"ready\"}`; it returns 503 when the store is closed or fails its read probe." / "`curl -fsS http://127.0.0.1:8765/metrics` exposes the per-process request, 5xx, and readiness gauges." (L98-L102) | endpoint/output | current | candidate: healthz/readyz/metrics routes; store readiness probe | pending | Exact JSON bodies, 503 condition, per-process metrics. |
| C17 | "`GET /ui/login` renders the login page over HTTPS." / "Login redirects to GitHub, returns to `/ui/callback`, and sets `__Host-ch_session`." / "`/ui` shows only the bound tenant/repository." / "`POST /ui/logout` with the session CSRF token clears the session." / "Restart the process; the old session is still valid until logout/expiry, and a logged-out session stays revoked." / "The audit file, when configured, receives login/logout events without secret values or filesystem paths." (L103-L111) | route/session/audit | current | candidate: login/callback/logout routes; session cookie; audit logger | pending | Six verification behaviors; exact cookie name `__Host-ch_session`. |
| C18 | "**Startup exits with a fixed configuration error**: one of the OAuth, tenant, provider, or store variables is missing or malformed. Run `ch server --check` first, then compare against the table above." / "**Login redirects back to `/ui/login`**: the callback URL, HTTPS origin, or `__Host-` cookie is wrong. The redirect URI must match exactly." / "**`/ui` is 404**: `CHANGE_HARNESS_REMOTE_UI` is not true, or the UI failed to build and the process failed closed." (L115-L121) | troubleshooting/behavior | current | candidate: startup validation; OAuth callback matching; UI build failure path | pending | Three symptom-to-cause mappings. |
| C19 | "**Store errors**: check the parent directory, ownership, disk space, and schema version. A store newer than the running service must be restored from a backup or served by the newer image." (L122-L124) | behavior/order | current | candidate: store open/read probe; schema version check | pending | Four checks; newer-store recovery options. |
| C20 | "Backup, upgrade, and rollback are in [control-plane-upgrade.md] (control-plane-upgrade.md)." (L126-L127) | path/reference | current | candidate: `docs/operations/control-plane-upgrade.md` | pending | Linked runbook must exist. |

## Findings

- C05 gives exact cookie attributes; C07-C08 give the full environment contract; C16 gives exact endpoint bodies and status behavior.
- C15 is a hard single-instance limitation, not a temporary recommendation.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: none identified; the page describes the current experimental surface.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to compare C01-C20 against `services/control-plane/`, `deploy/control-plane/`, and the server/UI routes.
