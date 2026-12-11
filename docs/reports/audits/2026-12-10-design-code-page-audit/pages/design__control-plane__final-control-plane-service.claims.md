# Page audit: docs/design/control-plane/final-control-plane-service.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (target specification + current-state implementation corrections)
Audit state: claims-extracted
Doc reader: batch3-doc-4 (Doc Reader)
Code verifier: unassigned

## Scope notes

- The page is a target specification with embedded current-state slices and dated corrections (2026-12-09/2026-12-10); each claim keeps the page's own presented-as.
- The 2026-12-10 "Current-state correction" block is duplicated verbatim at L884-L894.
- Target `MUST`/`MUST NOT` statements are requirements on the future service package/runtime target; the page states that the current `services/control-plane` is experimental and not evidence that the contract is implemented.
- No code agreement is assessed; Evidence lists candidate implementation surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C01 | "Status: **Target specification** (2026-12-09; single-tenant SQLite persistence, read-only Remote UI app wiring, and the live GitHub OAuth exchange/session revocation layer implemented)." (L3-L5) | status/live-status | mixed (target + implemented slices) | `services/control-plane`, `services/signer`, `services/publisher`, `services/merger` | — | pending | Header mixes target with implemented clauses; each "implemented" item needs separate checking. |
| C02 | "Current-state correction (2026-12-10): the experimental service now has a durable SQLite store/session backend, a default GitHub OAuth exchange adapter, `GET /version`, `GET /readyz`, `GET /metrics`, and `GET /ui/audit`; it is no longer only `/healthz` plus three webhook routes." (L884-L888) | path/endpoint/status | current | `services/control-plane` app, store, OAuth adapter | — | pending | Correction is duplicated verbatim at L890-L894. |
| C03 | "The versioned production API, multi-tenant service, production-grade HA, Managed App HSM/KMS custody, live production OAuth traffic, and the §6.3 acceptance gates remain unimplemented." (L35-L37) | status | current (negative) | service API, tenancy, HA, HSM/KMS, OAuth, §6.3 gates | — | pending | Six named gaps; verify each remains absent/partial. |
| C04 | "it is **not live**, and no production credentials, consumer traffic, Remote UI traffic, or PPTForge R3 merge may depend on it until the acceptance gates in §6.3 pass." (L41-L43) | authority/status | current constraint | production deployment/readiness path | — | pending | Four dependency prohibitions tied to §6.3. |
| C05 | "FastAPI factory exposes `GET /healthz`, `GET /readyz`, `GET /version`, and enabled webhook routes; optional FastAPI extra; one settings object" (L65) | path/endpoint | current | `services/control-plane/src/control_plane/api/app.py` | — | pending | The later correction at L884-L888 adds `/metrics` and `/ui/audit` beyond this table row. |
| C06 | "`ControlPlaneService` verifies, calls an injected `gate`, and publishes exactly one status; it never merges or approves" (L66) | behavior/permission | current | `services/control-plane/src/control_plane/service.py` | — | pending | Target contract removes the injected `Decision` path (L124-L128). |
| C07 | "`HostClient` publishes check-runs, commit statuses, or labels through an injected transport; no merge method" (L73) | command/permission | current | `services/control-plane/src/control_plane/clients.py:174` | — | pending | No merge/approval/queue/repository-settings method is the invariant. |
| C08 | "Records adjudicator App 5871655 (`checks:write`, `contents:read`) and merger App 5875157 (`contents:write`, `checks:read`, no check creation)" (L75) | count/permission/path | current | `root/apps.yaml` | — | pending | Two App ids and their permission split. |
| C09 | "The gate import closure (`verify`, admission, permit, receipt, root) MUST NOT import this service, FastAPI, a forge SDK, or any server dependency" (L77-L79) | dependency/authority | target | gate import closure; `services/control-plane` | — | pending | Normative boundary; testable via import-closure checks. |
| C10 | "Current-state correction (2026-12-10): `credentials.py` is a refusal shim and `settings.py` rejects App private-key variables; App JWT signing and installation-token minting live in `services/signer`." (L165-L168) | path/status | current | `credentials.py`, `settings.py`, `services/signer` | — | pending | Three current-state assertions about key custody. |
| C11 | "Base path: `/v1`." ... "Request body limit: 2 MiB for webhooks and API JSON. Reject larger bodies before parsing." (L175, L182-L183) | schema/count | target | service API router and body-limit middleware | — | pending | Base path and exact size cap. |
| C12 | "Error contract: `401` unauthenticated, `403` role/tenant denied, `404` for both missing and cross-tenant resources ... `409` conflict/idempotency replay with a different body, `422` verification or schema failure, `429` rate limit, `503` dependency unavailable." (L185-L189) | schema/behavior | target | service API error mapping | — | pending | Seven status-code mappings; 404 deliberately conflates missing/cross-tenant. |
| C13 | "\| `POST` \| `/v1/connect/github/start` \| Begin GitHub OAuth login/install; returns authorize URL and one-time state \| none (state-bound) \|" (L197) | endpoint/permission | target | versioned connect API | — | pending | Quoted row is first of the L197-L205 table; methods, paths, and minimum roles are the contract. |
| C14 | "One installation binds to exactly one tenant; one repo/project belongs to exactly one tenant. A repo cannot be silently re-bound; re-binding requires owner confirmation and audit." (L209-L211) | authority/behavior | target | installation/repo binding persistence | — | pending | Exact-match binding plus audited re-bind. |
| C15 | "GitHub App webhooks use one **App-scoped** HMAC secret ... the service MUST route by `installation.id` and enforce the installation-to-tenant binding before parsing or persisting the event." (L215-L219) | schema/behavior | target | webhook verification/routing | — | pending | Order matters: verify, route by installation id, authorize binding, then parse/persist. |
| C16 | "A request moves through `pending -> approved \| denied \| expired \| cancelled`; only a root-signed approval ... can make it effective." ... "Every request has an expiry (default 24 hours)" (L276-L280) | behavior/timing | target | break-glass request state machine | — | pending | Four terminal states plus 24-hour default. |
| C17 | "Authorization-code flow with a single-use `state` bound to the pre-login session, exact `client_id`/`redirect_uri`, and a 10-minute state TTL (current default at `auth.py:38`)." ... "Minimal scope: `read:user`; no repository write scope." (L328-L332) | timing/permission | mixed (target + current default) | `control_plane.auth`, GitHub OAuth adapter | — | pending | 10-minute state TTL and minimal scope. |
| C18 | "Cookie: `__Host-ch_session`, `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`, no `Domain`. Idle timeout 30 minutes; absolute timeout 8 hours, configured by policy. The skeleton's current 1-hour session TTL (`auth.py:39`) is an example, not a production decision." (L380-L383) | schema/timing | mixed (target + current skeleton value) | session cookie and expiry handling | — | pending | Cookie flags, 30-minute idle, 8-hour absolute, current 1-hour skeleton TTL. |
| C19 | "Service-side defaults, subject to policy before launch: raw webhook body `0` (never persisted); delivery/idempotency records 30 days; evidence/canary index 180 days after the change is superseded ... audit 400 days; break-glass/incident records 3 years." (L474-L477) | count/timing | target | retention policy/worker | — | pending | Five retention classes/values. |
| C20 | "`GET /ui/login` (landing), `GET /ui/login/start` (OAuth state redirect), `GET /ui/callback` (success redirect or fixed HTML error page), `GET /ui/` (dashboard), `GET /ui/config`, `GET /ui/evidence`, `POST /ui/logout`, and `GET /ui/assets/app.css`." (L900-L903) | path/endpoint | current | `services/control-plane/src/control_plane/remote_ui/web.py`, `assets.py` | — | pending | Route list omits `/metrics` and `/ui/audit` named in the correction block at L884-L888; treat list as partial. |

## Findings

- Not judged. Claims C01-C10 are current/implemented-status assertions or current constraints; C09 and C11-C19 are target or mixed requirements.
- Doc-internal tension: the current-state table row at C05 lists only `/healthz`, `/readyz`, `/version`, and webhook routes, while the later correction says the experimental service also has `/metrics` and `/ui/audit`.
- Doc-internal tension: C08 current `apps.yaml` permissions (adjudicator `checks:write`/`contents:read`; merger `contents:write`/`checks:read`) differ from the target permission sets at L156-L159 (which add `metadata:read`, `pull_requests:read`, and `pull_requests:write`).
- Design/implementation conflict (if any): not assessed here.
- Target claim that is correctly not implemented: not assessed here.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: none
- `owner_decision`: no
- Next action: code verifier maps C01-C20 to the named surfaces; no source or doc change from this reader.
