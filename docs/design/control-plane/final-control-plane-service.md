# Hosted Control Plane Service Contract and Security Specification

Status: **Target specification** (2026-12-09; single-tenant SQLite persistence,
read-only Remote UI app wiring, and the live GitHub OAuth exchange/session
revocation layer implemented). Refines ADR 0041, ADR 0042, ADR 0043, and
ADR 0044. Implementation: persistence plus tenant-scoped read-only Remote UI
pages, with the service-authority slice split into
`services/{control-plane,signer,publisher,merger}`. App-key signing now lives
only in `services/signer`; the control plane receives short-lived installation
tokens and has no in-process App JWT signer. The publisher and merger packages
expose injected verification/host interfaces; a control-plane intake coordinator
can bind stored publication rows to them, but there is no HTTP trigger, durable
intake queue, or live host publication/merge drill. A publication success is
never merge authority.
`services/control-plane/src/control_plane/persistence/store.py` implements schema v2 of
the single-tenant SQLite `Store` (tenant/repo bindings, config snapshots,
evidence index, hash-chained audit, retention, deterministic export, and
hashed-only OAuth/session state with an optional repository claim) and a
read-only `StoreViewProvider`; schema v1 session tables migrate in place.
`control_plane.oauth` now provides the live authorization-code adapter with an
injectable HTTP transport (state plus PKCE, code exchange, user fetch,
org/repo/operator binding), and `control_plane.auth`/`persistence.Store` provide durable
single-use OAuth state and server-side session revocation. The optional Remote
UI builds that adapter by default through `build_remote_ui()`/`create_app()`
(using a durable store when supplied), binds the GitHub user to the single
tenant/repository/operator, and revokes the durable session on logout; an
injected exchange hook remains available for the previous network-free path.
State-changing UI routes require an allowed Origin/Referer plus the
session-derived CSRF token, login rotates the browser session and revokes the
previous one, revoke-all and idle/absolute expiry are enforced, and backend
protocols describe the session/state surface a future shared store must
implement (SQLite is still the only implementation). Origin checks also accept
the configured OAuth redirect origin, so a TLS-terminating ingress does not
have to rewrite request URLs.
No live credentials or sockets are used by the tests. Target deployment assets
(control-plane image/compose/systemd/Helm, the signer, and the single-tenant
Remote UI) exist as **experimental preview**; they are not evidence that the
production contract is implemented. The versioned production API, multi-tenant
service, production-grade HA, Managed App HSM/KMS custody, live production
OAuth traffic, and the §6.3 acceptance gates remain unimplemented. The current
signer deployment mounts a PEM for a self-hosted/private deployment; it does not
implement the ADR 0044 Managed App HSM/KMS path. The production service is a
separate package/runtime target in this repository (`services/control-plane`
plus `deploy/control-plane`); it is **not live**, and no production credentials,
consumer traffic, Remote UI traffic, or a PPTForge merge at either ceiling may
depend on it until the acceptance gates in §6.3 pass.

> Terminology (ADR 0045): "result tree" in this document means the
> candidate/landing tree that the permit authorizes, not the PR head. "Receipt"
> means the gate decision/landing record; target receipts are DSSE envelopes
> (v0.1 detached bundles are legacy) and are never authority. The control plane never substitutes for the gate, permit, or
> authoritative ledger.

This document is R3 truth material, not policy, a pin, or an ADR. `MUST`/`MUST
NOT` statements are requirements on the future service package/runtime target
and its operators. Current authority remains ADR 0040 / ADR 0037 / ADR 0038
until cutover (ADR 0042 §1). The current `services/control-plane` code is an
experimental, single-tenant skeleton and is **not** evidence that this contract
is implemented.

## 0. Current code boundary and migration input

The target service starts from these existing boundaries; none of them is
production-ready as-is.

| Current artifact | Boundary today | Target disposition |
|---|---|---|
| `services/control-plane/src/control_plane/api/app.py` | FastAPI factory exposes `GET /healthz`, `GET /readyz`, `GET /version`, and enabled webhook routes; optional FastAPI extra; one settings object | Replace with the authenticated, versioned API in §2 in the service package; do not grow this factory into the multi-tenant service |
| `services/control-plane/src/control_plane/service.py` | `ControlPlaneService` verifies, calls an injected `gate`, and publishes exactly one status; it never merges or approves | Keep the "publish only" rule; **remove** trust in an injected `Decision`; publish only from verified gate-signed artifacts |
| `services/control-plane/src/control_plane/signer_client/` | `SignerClient` requests a short-lived installation token; `InstallationTokenProvider` caches it. No App PEM and no JWT signing exists in the control plane | Keep key custody in the signer; the service receives only short-lived installation tokens, never a private key |
| `services/control-plane/src/control_plane/tenancy/__init__.py` | `TenantBinding` is exactly one tenant, provider, target, and optional operator; wildcard and multi-target bindings are rejected | Keep exact-match authorization as a primitive; replace the one-binding assumption with a tenant registry in the multi-tenant phase (§3.3) |
| `services/control-plane/src/control_plane/auth/__init__.py` | OAuth state and sessions are backed by the SQLite persistence layer; the in-memory store remains a test/fallback path, and HMAC claims are only one layer | Keep the durable single-use state store and add full server-side session revocation; keep HMAC claims as one layer, not the whole session model |
| `services/control-plane/src/control_plane/audit/__init__.py` | Append-only, hash-chained JSONL with fsync and a file lock; schema rejects raw bodies, headers, and secrets by name | Keep the event schema and tamper-evidence idea; store in the service DB/object store with replication and export, not a local file |
| `services/control-plane/src/control_plane/settings.py` | One environment-backed `Settings` validates all exposed providers; outbound secrets are optional until publishing; App private-key variables are refused | Move tenant secrets to a secret manager; config rows contain references, never secret values |
| `src/change_harness/hosts/` and `services/control-plane/src/control_plane/webhooks/__init__.py` | Pure verification/parsing/payload building for GitHub, GitLab, and Gerrit lives in the core hosts package; the service keeps webhook dispatch and fail-closed errors | Keep the adapters provider-neutral; webhook routing and persistence belong to the service |
| `services/control-plane/src/control_plane/clients.py:174` | `HostClient` publishes check-runs, commit statuses, or labels through an injected transport; no merge method | Keep "no merge/approval/queue/repository-settings method"; the merger is a separate identity |
| `src/change_harness/host_contract.py:150,178` | `HostEvent` binds provider/repo/base/head/actor/labels/raw digest; `Decision` carries verdict/risk/reasons/evidence digests | Do not treat either as authority; the permit/evidence verification result is authority |
| `root/apps.yaml` | Records adjudicator App 5871655 (`checks:write`, `contents:read`) and merger App 5875157 (`contents:write`, `checks:read`, no check creation) | Keep the split; move key custody to HSM/KMS and make both Apps per-deployment or Managed-App-qualified per ADR 0044 |

The gate import closure (`verify`, admission, permit, receipt, root) MUST NOT
import this service, FastAPI, a forge SDK, or any server dependency (ADR 0038
§1, ADR 0041 §2). The service MAY import the released hermetic verifier as a
library; the dependency never points the other way.

## 1. Trust boundary

### 1.1 Authority layers

| Layer | May decide admission? | May sign? | May merge? | Keys held | Network |
|---|---|---|---|---|---|
| Gate (hermetic) | **Yes** — policy, verify, admission, permit, receipt, root verification | Gate/permit keys only in the offline/root path | No | Public root material; no service keys | Must work offline and in CI |
| Consumer root helper | No; it executes root signing locally | Root key, locally or via external signer | No | Consumer root private key (never exported) | Local/offline; may upload public artifacts |
| Hosted service | **No** — publisher/UX only | No; requests signing from the signer boundary | No | No root, reviewer, model, App private, or private-deployment bot keys | Public HTTPS; private service network |
| Signer/publisher | No | Managed App JWT/installation tokens via HSM/KMS | No | App-global private keys in HSM/KMS | Private; outbound to host APIs |
| Adjudicator App | No | No | No | Installation token only, `checks:write` | Host API |
| Merger App | No | No | **Yes**, after permit verification/consumption | Installation token only, `contents:write` | Host API |
| Host CI / base-ref workflow | Produces evidence, not the verdict | Evidence key only | No | No root/App keys | Host CI |
| Reviewer / author | Produces review attestations and changes | Reviewer key, user-owned | No | Reviewer key and model token, user-owned | User-controlled runner |

The service is an **optional publisher and UX surface**. A total service outage
MUST NOT block offline gate use; it blocks only hosted publication/UX, which is
fail-closed by design.

One product image may contain both the `ch` CLI and the server, but they run as
separate processes with separate entrypoints. Co-deployment does not merge
trust boundaries: the gate process never imports the service, and neither
process holds root, reviewer, model, or App private keys. The App key stays in
HSM/KMS behind the signer/publisher (ADR 0044).

### 1.2 Publisher rule (normative)

A check-run conclusion, commit status, or Gerrit label is **never** merge
authority (ADR 0044 §5). Before publishing success, the publisher MUST verify:

1. The evidence/permit envelope signature by a key trusted by the active,
   root-signed policy; the signing key is not revoked and its epoch is not
   below the policy/ledger floor.
2. Exact bindings: repository/project, base SHA, head SHA, and result tree SHA
   match the event and the verified artifact; the host's current PR/MR
   base/head are re-read from the host API immediately before publication.
3. Policy and gate digests match the pinned policy/release in force.
4. Attestation TTL is valid; nonce/delivery replay checks pass; the evidence is
   not expired, superseded, or revoked.
5. For merges, the merger verifies the **consumed** permit and ledger state, not
   merely a successful check-run.

If any check is missing, ambiguous, stale, timed out, or fails, the publisher
MUST NOT publish success. The only allowed outcomes are `failure` or
`action_required`/blocking; there is no fallback to neutral, skipped, or a
control-plane `Decision`. The current `ControlPlaneService` injected-gate path
(`service.py:119-192`) is therefore not the target publisher contract.

The publisher MUST be idempotent per `(tenant, repo, base, head, tree, policy
digest)` and delivery id. It MUST write an audit event before reporting a
successful publication; if the audit sink is unavailable, publication fails
closed.

### 1.3 Key and secret custody

The service, its database, its workers, its backups, and the Remote UI MUST NOT
hold or receive:

- consumer root private keys, passphrases, or root signing material;
- gate, permit, verifier, merger, ledger, checkpoint, or seat private keys;
- reviewer private keys, reviewer model tokens, or reviewer inference
  credentials/costs;
- Managed App private keys;
- private-deployment GitLab bot tokens or any host credential that can merge.

The Managed App private key is **app-global** and lives in an HSM/KMS controlled
by the signer/publisher (ADR 0044 §1). It is an explicit **vendor trust domain**,
not the same trust model as a consumer root; Regulated deployments must use a
BYO App or a consumer-controlled merger. Installation access tokens are
per-installation, short-lived, and cached no longer than their expiry minus a
safety margin. There is no per-installation private key. The service stores
secret **references** (KMS key ids, secret-manager paths) only; a secret broker
resolves a reference for one outbound call and never logs it.

Adjudicator and merger use separate App registrations, separate keys, and
separate permissions:

- adjudicator: `checks:write`, `metadata:read`, `contents:read`,
  `pull_requests:read`; no `contents:write`;
- merger: `contents:write`, `metadata:read`, `checks:read`,
  `pull_requests:write`; no `checks:write`.

A compromised adjudicator cannot write code; a compromised merger cannot forge
the verdict. The merger MUST require an active permit/lease bound to the exact
result tree before merging. #672 remains required even with both Apps.

Current-state correction (2026-12-10): `credentials.py` is a refusal shim and
`settings.py` rejects App private-key variables; App JWT signing and
installation-token minting live in `services/signer`. The service calls a signer
API and receives a short-lived token or publication capability. The target
service never holds an App private key.

## 2. Service API

### 2.1 General contract

- Base path: `/v1`. All request/response bodies are JSON unless explicitly
  stated; all responses include a request id and no secrets.
- Browser endpoints authenticate with a server-verified session cookie (§3.4)
  and CSRF protection. Machine endpoints use workload identity/mTLS or a
  short-lived signed token; no shared static bearer token.
- Every mutation is idempotent via `Idempotency-Key` (or a host delivery id) and
  is recorded in the audit log. Duplicate keys return the original result.
- Request body limit: 2 MiB for webhooks and API JSON. Reject larger bodies
  before parsing. No endpoint accepts arbitrary raw PR bodies, diffs, or source
  archives.
- Error contract: `401` unauthenticated, `403` role/tenant denied, `404` for
  both missing and cross-tenant resources (do not disclose existence), `409`
  conflict/idempotency replay with a different body, `422` verification or
  schema failure, `429` rate limit, `503` dependency unavailable. Errors carry a
  stable code and request id, never stack traces, secrets, or raw payloads.
- All cross-tenant object access is by server-side tenant scope only; client
  supplied tenant ids are never trusted as the authorization decision.

### 2.2 Install and connect

| Method | Path | Purpose | Minimum role |
|---|---|---|---|
| `POST` | `/v1/connect/github/start` | Begin GitHub OAuth login/install; returns authorize URL and one-time state | none (state-bound) |
| `GET` | `/v1/connect/github/callback` | Validate state/code, create operator session, list installations | state/session |
| `POST` | `/v1/connect/github/install` | Return a GitHub App installation URL/nonce for this tenant | `operator` |
| `POST` | `/v1/installations/{installation_id}/bind` | Bind installation + selected repo/project to a tenant | `tenant_owner` or `operator` with admin proof |
| `GET` | `/v1/installations` | List installations visible to the session tenant | `viewer` |
| `DELETE` | `/v1/installations/{installation_id}` | Suspend the binding and revoke service tokens; does not delete host data | `tenant_owner` |
| `POST` | `/v1/connect/gitlab/start` | Begin GitLab OAuth; state + PKCE | none (state-bound) |
| `GET` | `/v1/connect/gitlab/callback` | Validate state/PKCE, create session | state/session |
| `POST` | `/v1/projects/{project_id}/bind` | Bind a GitLab project to a tenant | `tenant_owner` or `operator` with maintainer proof |

Binding rules:

1. One installation binds to exactly one tenant; one repo/project belongs to
   exactly one tenant. A repo cannot be silently re-bound; re-binding requires
   owner confirmation and audit.
2. The operator must prove admin/maintainer authority on the installation or
   repository at bind time (host API check, fresh token), not merely claim it.
3. The service stores the installation id, provider, repo/project id, tenant id,
   default branch, and status. It does not store the App private key.
4. GitHub App webhooks use one **App-scoped** HMAC secret (GitHub does not issue
   per-installation webhook secrets); after verification, the service MUST
   route by `installation.id` and enforce the installation-to-tenant binding
   before parsing or persisting the event. GitLab webhook tokens are
   per-deployment/project and are resolved from the secret manager by reference.

### 2.3 Configuration

| Method | Path | Purpose | Minimum role |
|---|---|---|---|
| `GET` | `/v1/tenants/{tenant_id}/config` | Read effective configuration and policy digests | `viewer` |
| `PUT` | `/v1/tenants/{tenant_id}/config` | Update tenant-editable draft fields | `operator` |
| `GET` | `/v1/tenants/{tenant_id}/config/diff` | Show draft vs. effective policy | `viewer` |
| `POST` | `/v1/tenants/{tenant_id}/config/validate` | Validate without activating | `operator` |

Tenant-editable fields are limited to the consumer input contract in
`factory-product-consumer.md`: install/connect mode, repository/branch, reviewer
seat references, local root status, and enablement. Required checks, base-ref
verification, R3 policy/profile, evidence retention, merge mode, and break-glass
rules are policy defaults owned by the project's policy/security owners and are
read-only here. The only override is a root-signed, time-bounded waiver, which
the service verifies as a public artifact; the service cannot create or activate
one.

Configuration rows store secret references, never secret values. A config
change that would expand authority MUST be refused unless it matches a
root-signed policy/waiver artifact and its epoch/revocation checks.

### 2.4 Evidence and canary

| Method | Path | Purpose | Minimum role |
|---|---|---|---|
| `GET` | `/v1/tenants/{tenant_id}/evidence` | List evidence/canary metadata, filter by repo/base/head/result | `viewer` |
| `GET` | `/v1/evidence/{digest}` | Read a gate-signed public artifact/manifest by digest | `viewer` |
| `POST` | `/v1/tenants/{tenant_id}/canary-runs` | Submit a host/gate-signed canary report | `operator` or machine evidence publisher |
| `GET` | `/v1/canary-runs/{run_id}` | Read canary status and evidence digests | `viewer` |

The service is not an evidence authority. It MAY store and present signed
artifacts, but it MUST NOT synthesize a pass, mutate a signed artifact, or
publish green from metadata alone. A canary upload is accepted only when its
envelope signature, subject digests, policy digest, TTL, and nonce verify
against trusted keys. Evidence bodies are content-addressed and served as
immutable tenant-scoped artifacts; any public sharing requires tenant policy and
must contain no source or secrets. The service index is a cache, not authority.

The current gate-signed evidence/permit/receipt and ledger remain the source of
truth. The service cannot rewrite them (ADR 0043 §8). The local `ch protection`
snapshot remains a local observation cache (`local-ui.md`), not a hosted
protection badge.

### 2.5 Break-glass requests

| Method | Path | Purpose | Minimum role |
|---|---|---|---|
| `POST` | `/v1/tenants/{tenant_id}/break-glass/requests` | Create a pending request with scope, reason, incident ref, expiry | `operator` |
| `GET` | `/v1/tenants/{tenant_id}/break-glass/requests` | List requests and states | `viewer` / `auditor` |
| `POST` | `/v1/tenants/{tenant_id}/break-glass/requests/{id}/cancel` | Cancel a pending request | `operator` / `tenant_owner` |
| `POST` | `/v1/tenants/{tenant_id}/break-glass/requests/{id}/approval` | Attach a root-signed public approval | one-time root-helper handoff |

Break-glass is **recorded, not granted, by the service**. A request moves
through `pending -> approved | denied | expired | cancelled`; only a
root-signed approval (or host-native freeze/suspension by the root principal)
can make it effective. The service MUST NOT provide an admin bypass, a
service-signed waiver, an approval button that changes host state, or a merge
path. Every request has an expiry (default 24 hours), an incident reference, and
a post-incident review audit event. Re-enabling after freeze requires root
action.

### 2.6 Audit

| Method | Path | Purpose | Minimum role |
|---|---|---|---|
| `GET` | `/v1/tenants/{tenant_id}/audit` | Query append-only events by cursor/time/actor/action/result | `auditor` / `tenant_owner` |
| `GET` | `/v1/tenants/{tenant_id}/audit/export` | Export signed JSONL plus head digest | `auditor` / `tenant_owner` |

The audit schema may follow `change-harness/audit-event/v0.1`
(`audit.py:34`): timestamp, actor, tenant, action, target, result, sequence,
previous digest, and digest. Required properties:

- append-only, hash-chained, replicated, and exportable with a signed head;
- no raw request bodies, headers, tokens, keys, or reviewer model prompts;
- tenant-scoped reads, with cross-tenant access indistinguishable from missing;
- the service's audit is operational evidence, subordinate to gate-signed
  receipts/ledger; a service audit edit cannot rewrite gate authority.

### 2.7 Root helper boundary

The Remote UI and service are **readers and drafters**. The root helper is the
only component allowed near root signing.

- `POST /v1/root-helper/handoff` (session + CSRF) returns a one-time,
  tenant/operator-bound nonce, expiry (default 10 minutes), and the public
  artifacts to fetch. It never returns a private key, passphrase, or signing
  capability.
- `POST /v1/root-helper/artifacts` accepts only signed **public** root
  documents/approvals/waivers over a one-time code. The service verifies
  signature, key id, epoch, revocation, TTL, and exact subject/repo/tree before
  recording; it rejects private keys, key shares, passphrases, and arbitrary
  blobs by schema and size.
- The helper runs locally or with an external/offline signer, signs root
  documents, and uploads public results. The browser receives only a status and
  a one-time command/flow.
- A same-user OS keychain is a convenience seal, not a boundary against a local
  agent (ADR 0006/0042). The service never treats a keychain unlock as root
  authorization.
- There is no service endpoint that signs, approves, activates a grant, or
  merges. Root approval remains local/external (host-adapters.md §Remote UI).

## 3. Identity, sessions, and tenancy

### 3.1 GitHub OAuth

- Authorization-code flow with a single-use `state` bound to the pre-login
  session, exact `client_id`/`redirect_uri`, and a 10-minute state TTL
  (current default at `auth.py:38`). The code is exchanged server-side with the
  client secret; the secret never reaches the browser.
- Minimal scope: `read:user`; no repository write scope. Repository metadata is
  read through the installation token at the signer/publisher boundary, not a
  user token.
- GitHub OAuth apps do not issue OIDC ID tokens. The service binds the
  authorization code to its configured client and fetches the user over TLS; it
  does not accept a client-supplied login or email as identity. Any OIDC token
  used elsewhere MUST validate exact issuer and audience.
- Installation binding is a separate proof: the operator must have admin
  authority on the installation/repo, checked through the host API at bind time.

### 3.2 GitLab OAuth

- GitLab OAuth/OIDC with `state` and PKCE (S256). Validate exact issuer,
  audience (`client_id`), nonce, redirect URI, and code binding. Minimal scopes:
  `read_user` plus the narrow API scope required to prove maintainer/owner
  status; no broad `api` scope by default.
- Private GitLab deployments run the self-hosted service with a consumer-owned
  bot/token in the consumer's secret manager. The token is per-deployment,
  rotated, never in the service DB/UI, and never installed by the project on a
  private deployment (ADR 0044 §4). Remote UI never receives it.

### 3.3 Single-tenant to multi-tenant transition

Current `TenantBinding` is deliberately single-tenant: one tenant, provider,
target, and optional operator, with no wildcard (`tenants.py:238-352`). The
service evolves in two explicit phases; it MUST NOT silently widen the binding.

**Phase S1 — single-tenant deployment.** One service deployment serves one
tenant. Every row still carries `tenant_id`; authorization is exact-match; the
deployment refuses to start with an ambiguous or wildcard binding. This phase is
a compatibility wrapper, not the multi-tenant product.

**Phase S2 — multi-tenant service.** Replace the one-binding process state with
a tenant registry:

1. Add a unique `(provider, installation_id)` binding and a unique
   repo/project-to-tenant binding; ambiguous rows abort migration.
2. Sessions carry the selected tenant; membership is checked server-side on
   every request. A tenant switch requires a fresh authorization or an explicit
   server-side switch with a new CSRF token. One operator session is never
   shared across tenants.
3. Backfill `tenant_id` on all rows with a non-null constraint; deny reads
   without tenant scope; no "first tenant" or "default tenant" fallback.
4. Keep a rollback flag to S1 behavior until parity, but never allow S1 fallback
   to bypass tenant checks for S2 data.

### 3.4 Sessions, CSRF, and browser policy

- Cookie: `__Host-ch_session`, `Secure`, `HttpOnly`, `SameSite=Lax`,
  `Path=/`, no `Domain`. Idle timeout 30 minutes; absolute timeout 8 hours,
  configured by policy. The skeleton's current 1-hour session TTL
  (`auth.py:39`) is an example, not a production decision.
- Rotate the session id at login and privilege change; revoke on logout,
  password/identity change, tenant suspension, and incident. Maintain a
  server-side session/revocation record so the stateless HMAC token is not the
  only check.
- CSRF: synchronizer token bound to the session plus double-submit/Origin check.
  Every state-changing browser request requires `Origin`/`Referer` exact match,
  JSON content type, and the CSRF token. No state change on `GET`.
- CSP: `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'
  data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none';
  form-action 'self'`. No inline scripts, no third-party embeds. Add HSTS,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and
  COOP/CORP. Sensitive pages are not cached.
- OAuth state must use a shared, single-use store (DB/Redis) so HA nodes and
  restarts fail closed without accepting a replayed state. The current
  in-memory `CSRFStateStore` (`auth.py:350-407`) is a single-process primitive
  only.

### 3.5 Roles

| Action | tenant_owner | operator | viewer | auditor | machine publisher |
|---|---|---|---|---|---|
| Bind/unbind installation | yes | with admin proof | no | no | no |
| Read config/evidence | yes | yes | yes | yes | metadata only |
| Edit tenant config draft | yes | yes | no | no | no |
| Submit signed canary/evidence | yes | yes | no | no | yes |
| Request break-glass | yes | yes | no | no | no |
| Attach root-signed approval | root helper only | root helper only | no | no | no |
| Publish verdict | no | no | no | no | yes, from verified artifact |
| Merge | no | no | no | no | merger identity only |
| Read/export audit | yes | no | no | yes | no |
| Delete tenant | yes + re-auth | no | no | no | no |

Root signer/approver is **not** a service role. It is an external principal
whose signed artifacts the service verifies. No service role can sign grants,
waive policy, or merge.

## 4. Data contract

### 4.1 Ownership

- The consumer owns the repository, root documents, policy artifacts, reviewer
  keys, reviewer runners/model tokens, evidence content, and the gate ledger.
- The service owns tenant/installation metadata, repo/project bindings, draft
  config/requests, the evidence **index**, operational audit, idempotency
  records, and publication attempts.
- The service is a custodian of copies, not the owner of gate authority. Losing
  the service MUST NOT destroy the consumer's ability to verify offline.

### 4.2 Data classes and prohibitions

MUST NOT store, log, trace, or export:

- raw pull-request/MR bodies, diffs, source files, or arbitrary webhook bodies;
- tokens, private keys, passwords, cookies, authorization headers, reviewer
  model prompts/tokens, or App JWTs;
- consumer root private material or unredacted secret-manager values.

Store only: identifiers, SHAs/digests, verdict metadata, signed gate/root
artifacts, secret references, and audit metadata. The webhook body may be
processed in memory for signature/parse and reduced to a digest plus normalized
event fields; it is then discarded. Status payloads contain only check name,
SHAs, verdict summary, reasons, and digests (current adapter rule,
`services/control-plane/README.md` §Security model).

### 4.3 Minimum data model

| Table | Key | Required isolation |
|---|---|---|
| `tenants` | `tenant_id` | status, provider, created_at; no secret columns |
| `installations` | `(tenant_id, provider, installation_id)` | unique host installation; status; secret references only |
| `repo_bindings` | `(tenant_id, provider, repo_id)` | unique repo-to-tenant; default branch; policy digest |
| `operators` | `(provider, subject)` | login/avatar metadata only; no host token |
| `memberships` | `(tenant_id, operator_id)` | role; unique; revocation time |
| `sessions` | `session_id_hash` | operator, tenant, CSRF secret hash, idle/absolute expiry, revoked_at |
| `evidence_index` | `(tenant_id, digest)` | subject JSON, signer key id, TTL, object URI; no raw body |
| `canary_runs` | `(tenant_id, run_id)` | signed report digest, result, subject |
| `break_glass_requests` | `(tenant_id, request_id)` | scope, reason, incident ref, expiry, state, approval digest |
| `audit_events` | `(tenant_id, seq)` | prev/digest chain, actor/action/target/result |
| `idempotency` | `(tenant_id, key)` | request digest, response state, expiry |
| `drafts` | `(tenant_id, draft_id)` | repo/reviewer/grant request drafts; no signed authority |

Every table with tenant data has a non-null `tenant_id`, a tenant-leading index,
and a query path that rejects missing tenant scope. Cross-tenant reads must be
tested for every endpoint; a leaked object id returns `404`.

### 4.4 Evidence retention

- Gate-signed evidence/permit/receipt retention is policy-owned (C0). The
  service MUST NOT delete, shorten, or rewrite consumer/gate copies or the
  ledger.
- Service-side defaults, subject to policy before launch: raw webhook body `0`
  (never persisted); delivery/idempotency records 30 days; evidence/canary index
  180 days after the change is superseded (never less than the referenced
  artifact's TTL); audit 400 days; break-glass/incident records 3 years.
- A tenant cannot configure retention below the policy floor. Deleting a
  service index row does not delete a signed artifact reference held by the
  consumer.
- Backups follow the same class limits and expire on a documented schedule;
  restore drills verify hash-chain and artifact integrity.

### 4.5 Tenant isolation

- Database: tenant-scoped foreign keys, unique constraints, and (if PostgreSQL)
  row-level security as defense in depth. Application queries always include
  tenant scope; migrations fail on NULL/ambiguous tenant ids.
- Object store: keys `tenants/{tenant_id}/...`; per-tenant encryption context;
  signed URLs scoped to one object and short TTL.
- Caches/queues: tenant id in every key/message; workers re-check tenant
  authorization; no cross-tenant worker reuse of credentials.
- Rate limits/timeouts: per tenant, per installation, and per IP; one tenant
  cannot exhaust another's publication queue.
- Tests: IDOR matrix for every path, cross-tenant session/tenant mismatch,
  object-key traversal, queue message replay, and log redaction.

### 4.6 Deletion and export

- **Export:** asynchronous job produces JSON metadata, the evidence manifest
  with digests, and signed JSONL audit plus head digest. It excludes secrets,
  private keys, raw bodies, and consumer root material. Download URLs expire
  within 1 hour and are audited.
- **Deletion:** `tenant_owner` plus re-authentication and typed confirmation.
  The service immediately disables the tenant, revokes sessions/tokens, and
  fails closed; hard deletion follows after a 30-day grace period, with backups
  expiring within 35 days. Legal hold suspends deletion and is audited.
- Deletion of service data MUST NOT delete the consumer repository, root
  documents, gate ledger, or signed evidence. The service cannot delete or
  rewrite gate authority.
- The export/deletion process is itself audited with actor, scope, and result.

## 5. Deployment and operations

### 5.1 One product repository, separate service package/runtime target

`change-harness` is one product repository and one build. The core
(`src/change_harness`), the service package (`services/control-plane`), and the
deployment assets (`deploy/control-plane` Dockerfile; helm chart target) version
and release together: one version, release, SBOM, image manifest, and chart
(ADR 0041 §3, ADR 0043 §1). The service package tracks the core version; a
change to the shared host/permit contract lands atomically with the core.

The service is not shipped in the core `change-harness` wheel and is not in the
admission import closure. The core keeps at most the pure host-adapter library;
auth, tenants, credentials, webhooks, persistence, Remote UI, and audit belong
to the service package (ADR 0043 §10). The service may import the released
hermetic verifier as a library; the core never imports the service. Server
dependencies are an optional `server` extra, so a CLI-only install does not pay
the service install/build cost. The product target is one `ch`/server image: it
may include both the `ch` CLI and the server, but they run as separate
processes with separate entrypoints and separate key access.

The open-source base includes both core and service. Commercial/enterprise
features are a private, license-gated overlay built in the same build system
and shipped in the same version/release/SBOM/manifest/chart, not a mandatory
second repository. The overlay must not alter the gate trust boundary, make the
core import the service, or move root/reviewer/model/App private keys into the
service (ADR 0043 §11).

The current 33-file experimental service is upgraded in place behind parity tests, or its
obsolete code is archived/deleted in a C0 pin move with a real root (ADR 0042
§5, ADR 0043 §1). No extraction to a second service repository is planned; the
service target stays here. Until the upgrade lands it remains experimental and
inert.

### 5.2 Managed and self-hosted

| Concern | Managed | Self-hosted |
|---|---|---|
| Operator | Project runs the service | Consumer/platform admin runs the same product image/chart |
| GitHub identity | Project-owned Managed App, installed per consumer; app-global key in HSM/KMS | Consumer creates its own Apps via the manifest flow; own keys/custody |
| GitLab | Private GitLab is self-hosted by the consumer | Consumer owns bot/token, secret manager, webhook secrets, rotation |
| Root | Consumer local/offline root; service reads public docs only | Same; service never holds root |
| Data | Project-operated DB/object store, tenant-isolated | Consumer-operated DB/object store and backups |
| Reviewers | User-owned; no managed reviewer pool | User-owned; consumer supplies reviewers |
| Security review | Project service + Managed App HSM/KMS review | Consumer deployment review plus project image/SBOM guidance |

No project key is installed on a private deployment. A Managed App may be
project-owned only for public GitHub, and it is an explicit vendor trust domain
(ADR 0044 §3).

### 5.3 Runtime components

```text
Ingress/WAF (TLS, rate limit, body limit)
  -> API (stateless, authenticated browser/machine endpoints)
  -> worker/queue (webhooks, publication, export, retention)
  -> PostgreSQL (tenants, bindings, sessions, evidence index, audit, idempotency)
  -> object store (signed evidence artifacts, exports; versioned/encrypted)
  -> secret manager/KMS (secret references, per-tenant envelope keys)
  -> signer/publisher (private network; App-key HSM/KMS; adjudicator/merger split)
  -> observability (logs/metrics/traces/audit export; no payload secrets)
```

This deployment is built from the one product image/chart; the `ch` CLI may be
present in the same image but runs as a separate process. The signer/publisher
is a separate trust boundary even when co-deployed. The service has no route
that returns an App private key or mints a check-run from an internal
`Decision`.

### 5.4 HA, fail-closed behavior, and observability

- HA: at least three API instances across availability zones, multi-AZ DB with
  failover, durable queue, replicated/versioned object store, idempotent
  workers, and backward-compatible expand/contract migrations. A single-node
  deployment is self-hosted-only and must document its reduced availability.
- Fail-closed matrix:

| Failure | Required behavior |
|---|---|
| DB unavailable | Reject mutations/webhooks with `503`; no publication; UI read-only or unavailable |
| Queue unavailable | Do not accept a publishable event as success; bounded retry or `503` |
| Audit sink unavailable | No success publication; record locally only if integrity/export is provable |
| Signer/HSM unavailable | No installation token/publication; blocking status, never stale success |
| Evidence missing/expired/revoked | `action_required`/`failure`; no green |
| Host API unavailable | Bounded retry; if current head cannot be re-read, no success |
| Tenant/binding lookup ambiguous | Deny and alert; never fall back to another tenant |

- Observability: structured JSON logs with request id, tenant id, action, and
  result but no payload/secrets; metrics for publication outcomes, verification
  failures, queue age, signer latency, and tenant-isolation denials; traces with
  redaction; alerts for forged/replayed deliveries, cross-tenant attempts,
  audit-chain breaks, key rotation, and stale evidence. Runbooks cover key
  rotation/revocation, signer outage, break-glass, tenant deletion, restore, and
  rollback.
- Release: unit/contract/integration tests, import-boundary tests,
  tenant-isolation tests, OAuth/CSRF/CSP tests, webhook replay tests, SBOM,
  image signing/provenance, staging, migration rehearsal, canary, and rollback
  (ADR 0043 §9).

## 6. Threat model, review checklist, and acceptance gates

### 6.1 Threat model

| ID | Threat | Impact | Required control | Verification |
|---|---|---|---|---|
| T1 | Service becomes a gate dependency or decision engine | Forged admission, outage blocks gate | Hermetic import boundary; publisher verifies signed artifacts only | Import-closure test; no service in gate wheel |
| T2 | Forged green check from injected `Decision`/webhook replay | Unauthorized merge | Signed permit/evidence binding; current head re-read; delivery idempotency/replay store | Forged Decision, stale/replayed event, wrong tree tests |
| T3 | App private-key compromise | Global check/merge compromise | HSM/KMS, separate adjudicator/merger keys, least privilege, rotation/revocation | Key-custody review; rotation drill |
| T4 | Merger merges without a permit | Bypass of admission | Merger verifies active permit/lease and post-merge consumed state; #672 required check; no admin bypass | Negative merge test; ruleset inspection |
| T5 | Cross-tenant IDOR or shared operator session | Data leak, wrong-tenant publish | Tenant-scoped queries/RLS, session tenant claim, explicit switch, 404 on cross-tenant | IDOR matrix; session-mismatch tests |
| T6 | OAuth login CSRF/account takeover | Tenant compromise | Single-use state, PKCE/issuer/audience checks, exact redirect, session rotation | OAuth/CSRF tests |
| T7 | Session theft/XSS | Operator impersonation | HttpOnly/Secure/SameSite cookie, CSP, short TTL, revocation | Browser/header tests; pen test |
| T8 | Webhook forgery/replay | False event/publish | Constant-time HMAC/token, App-scoped secret + installation binding, replay/idempotency | Signature, replay, body-limit tests |
| T9 | Malicious PR content/log injection | Secret leak, log forgery | No raw bodies, structured logs, escaping, size limits | Redaction/fuzz tests |
| T10 | Insider service admin abuses authority | Unauthorized grant/merge | RBAC separation, no keys, audit, per-change root approvals, dual control for break-glass | Access review; audit replay |
| T11 | Supply-chain compromise | Service/verification compromise | Pinned dependencies, SBOM, signed images, isolated signer | Provenance verification |
| T12 | Data exfiltration via export/logs/object store | Confidentiality loss | Minimization, encryption, tenant-scoped URLs, audited export | Export/authorization tests |
| T13 | DoS via webhooks/queue | Publication outage | Rate limits, body limits, quotas, timeouts, backpressure | Load test; fail-closed test |
| T14 | Break-glass abuse | Emergency bypass persists | Root principal only, incident ref, expiry, post-review, audit | Break-glass rehearsal |

### 6.2 Required security review checklist

The service security review MUST cover, with evidence:

- [ ] Trust boundary: gate hermetic; no service import in the gate closure; the
      service publishes only from verified signed artifacts.
- [ ] App split: adjudicator and merger have separate IDs, keys, and permissions;
      no key in service/UI/product repo; HSM/KMS custody, rotation, revocation,
      and incident response documented.
- [ ] Publisher: exact repo/base/head/tree/policy binding; current-head re-read;
      expired/revoked/replayed artifact refusal; no injected `Decision` path.
- [ ] Root helper: no private key/passphrase endpoint; one-time handoff;
      public-artifact-only upload; root signing local/external.
- [ ] OAuth: GitHub and GitLab flows, state/PKCE, issuer/audience/redirect
      checks, minimal scopes, no browser token exposure.
- [ ] Sessions/CSRF/CSP: cookie flags, idle/absolute TTL, rotation, server-side
      revocation, CSRF on all mutations, strict CSP/headers.
- [ ] RBAC: role matrix enforced server-side; root signer is not a service role;
      no self-service elevation; break-glass recorded not granted.
- [ ] Tenancy: S1/S2 migration, unique bindings, tenant-scoped queries/RLS,
      cross-tenant 404s, no shared operator session.
- [ ] Data: no raw PR bodies/source/secrets; evidence retention policy floor;
      tenant isolation; export/deletion/backups; audit chain.
- [ ] Deployment: separate package/runtime target in the one product repo and
      release (one version/release/SBOM/manifest/chart), managed/self-hosted split,
      DB/object store, HA, fail-closed matrix, observability, DR/rollback.
- [ ] Supply chain: pinned deps, SBOM, signed image/provenance, staging/canary.
- [ ] Docs truth: status remains Target until all gates have evidence; no
      present-tense "live" claim.

### 6.3 Acceptance gates

| Gate | Requirement | Evidence |
|---|---|---|
| G1 | #672 applied: verdict/root-approval check required; no admin bypass without incident record | Ruleset/check inspection and negative test |
| G2 | Active per-deployment root and root ceremony complete; no-root exception not extended | Root ceremony record; C0 pin update |
| G3 | Reviewers are user-owned; no managed pool, reviewer keys, or model tokens in service | Key inventory; isolation test |
| G4 | Managed App split with HSM/KMS custody, rotation/revocation, break-glass rehearsed | Custody review; rotation drill |
| G5 | Publisher rejects forged/injected Decision, wrong binding, expired/revoked/replayed artifact, signer failure | Negative/contract test suite |
| G6 | Gate import closure proves no service/FastAPI/forge SDK dependency; service not in wheel | Import-boundary CI in the one product build |
| G7 | Service package/runtime target accepted in the one product release with CI/security review; skeleton parity and C0 pin move/replacement done with real root | Release review; parity report; pin move |
| G8 | Tenant isolation, OAuth/CSRF/CSP, webhook replay/idempotency tests pass | Test report; pen-test findings closed |
| G9 | Data retention/export/deletion and no-raw-body/no-secret controls verified | Audit/log/object-store inspection |
| G10 | HA, fail-closed matrix, observability, backup/restore, rollback rehearsed | Drill records and runbooks |
| G11 | Security review sign-off for service, Managed App custody, Remote UI auth/tenancy, and private GitLab | Signed review record |
| G12 | Sandbox rehearsal twice, break-glass/rollback rehearsed, then the first live PPTForge PR at its declared ceiling. An R2 Phase B deployment is consumer policy with no R3 claim; its R2 canary and rollback/break-glass rehearsal are part of G12. A real PPTForge R3 change live is the separate release-freeze condition. | Rehearsal evidence; live admission record; real R3 change record |

Passing G1-G11 is required before production credentials, consumer traffic, or
Remote UI traffic. G12 is required before the first live PPTForge merge at
either ceiling. The release freeze additionally requires a real PPTForge R3
change live; an R2 Phase B canary does not satisfy it. For Phase B, the R2
canary and rollback/break-glass rehearsal are still required before the first
live merge at that ceiling. Nothing in this document
authorizes a shadow/advisory product phase (ADR 0041 §9, ADR 0042 §4).

## 7. Non-goals and dependencies

### 7.1 Explicit non-goals

- Not a decision engine; the gate remains the only admission authority.
- Not a signer, root custodian, or approval authority; no root signing or
  service-held root key.
- Not a reviewer pool or model provider; no reviewer model tokens, inference,
  runners, or costs.
- Not a merger; no merge, approval, queue, or repository-settings mutation.
- Not a policy author or C0 override; policy/waiver changes require root.
- Not a raw PR/source/diff archive; no raw webhook body persistence.
- Not a consumer secret store; secret references only.
- Not a per-installation private-key model; GitHub App keys are app-global.
- Not the experimental `services/control-plane` skeleton, and not evidence that
  the hosted service is live.
- Not a replacement for host CI, base-ref tests, the ledger, or #672.

### 7.2 Dependencies

- **#672** — required verdict/root-approval check; hard acceptance gate (ADR
  0041 §10, ADR 0042 §2).
- **Root** — active offline root/external signer per deployment; root ceremony
  and C0 pin move (ADR 0042 §3, §5). Root loss is re-onboard, not service
  recovery.
- **Reviewers** — user-owned reviewers, keys, runners, and model tokens;
  isolation from PR-head code (ADR 0041 §6).
- **Managed App** — project-owned registration installed per consumer,
  app-global key in HSM/KMS, adjudicator/merger split (ADR 0044). Secret
  scanning/rotation/revocation and incident response must be reviewed.
- **C0/pins** — archiving or replacing the 33-file experimental service is a pin-coupled C0
  change; it requires the root-backed path and must not silently extend the
  no-root exception (ADR 0042 §5).
- **Service package/runtime target** — `services/control-plane` plus
  `deploy/control-plane` in the same product repository; one
  version/release/SBOM/manifest/chart with the core; own deployment, SLO,
  security review, and tests (ADR 0038/0041/0043).
- **Host capabilities** — GitHub auto-merge/merge queue, GitLab MWPS/merge
  train, Gerrit submit; no live private GitLab or merge-queue round trip has
  been exercised (`services/control-plane/README.md` "Not implemented yet").
- **Policy/profile owners** — required checks, base-ref verification, evidence
  retention, merge mode, and break-glass defaults remain project-owned defaults;
  consumers get only root-signed, time-bounded waivers.

### 7.3 Technical clarifications for implementers

- GitHub App webhooks are App-scoped, not per-installation: verify the App HMAC
  secret, then route and authorize by `installation.id`. GitLab tokens are
  per-deployment/project. Do not claim per-installation GitHub webhook secrets;
  ADR 0043's isolation requirement is met by App-secret verification plus
  installation-to-tenant routing.
- GitLab does not document `action_required` as a commit-status state
  (`README.md` Security model). Use a documented failing/pending state or an
  external status check; never map unknown to success.
- The Managed App's App-scoped OAuth/user-authorization model is distinct from
  installation tokens; the service must choose and review one before G4.
- HSM/KMS vendor, key ceremony, and rotation schedule are open implementation
  decisions; they are gated by G4/G11, not by this document.

## 8. Publisher verification trust status (2026-12-09)

The hermetic publisher core (`src/change_harness/verification/publisher.py`) now loads and
verifies a root-signed trust policy (`src/change_harness/verification/trust_policy.py`)
before selecting a publisher anchor. It is still a verifier only: it does not
decide policy, merge, hold private keys, or perform network I/O.

- **Default (no trust policy, verifier, or public key):** structural checks may
  still report `success`, but the result is `signature_verification:
  "unavailable"` and `cryptographic_trust: false`. This is not cryptographic
  trust.
- **Root-signed policy loading:** `TrustPolicy`/`load_trust_policy` accept a
  policy document, an opaque reference, or a `TrustPolicySource` locator plus
  an optional injectable `loader`; the loader may return the document,
  `(document, signature_envelope)`, or a wrapper carrying loader-reported
  `path`/`repo`/`tenant`/`digest` provenance. The loader is the only I/O
  boundary. A root signature is mandatory. It is checked over the canonical
  policy bytes with the signature field removed; both
  `change-harness/root-signature/v0.1` sidecars and DSSE root envelopes are
  verified (DSSE over the exact PAE of the canonical policy payload), and an
  embedded payload or document fingerprint must match those bytes.
  Registry-style `{key_id, payload, digest, value}` envelopes remain accepted.
- **Pinned source:** `TrustPolicySource` names an immutable policy location:
  a repository/path/tenant, a `sha256:` content digest, and the root public key
  or root fingerprint the caller already trusts. A reference alone is
  live-mutable and is refused. The loaded policy must match the content digest
  and any loader-reported path/repository/tenant; the root key must match the
  pin or fingerprint. A key embedded in the policy or its envelope is never
  trusted merely because the policy also carries a signature from it. The
  source digest and root key/fingerprint are echoed only as provenance in
  `TrustPolicy`; no path, key, or secret value enters a publisher result.
  `verify_publisher_input` exposes `trust_policy_source`,
  `trust_policy_verifier`, `trust_policy_root_public_key`, and
  `trust_policy_expected_epoch`, and `select_trust_anchor` accepts the same
  locator.
- **Policy contents:** the signed document carries the policy `epoch`,
  `epoch_floor`, `issued_at`/`expires_at`, revocation list, repository/tenant
  bindings, and one or more publisher `keys` (`key_id`, inline `public_key`,
  `epoch`, `issued_at`/`expires_at`, optional `revoked`, `repo`, `tenant`).
  The policy repository/tenant must match the event; the selected key must
  match the gate signature's key id, be at or above both the policy epoch and
  the epoch floor, be unexpired and unrevoked, and agree with the event
  repository/tenant. A pinned source additionally requires an exact expected
  epoch and a bounded policy expiry.
- **Pin/rotation preparation (preview only):** `tools/trust_policy_pin.py`
  builds a frozen `change-harness/trust-policy-pin/v0.1` record from a local
  policy file. The pin carries the canonical policy digest (signature fields
  removed, so it stays stable when a root signature is added), an optional raw
  source digest, the pinned root public key/fingerprint, the expected epoch,
  the repository/tenant scope, and a canonical digest over the pin itself.
  `verify_pin` fails closed on a pin/policy or source digest mismatch, a
  repository/tenant or root key/fingerprint mismatch, an epoch below the floor
  or different from the pin, policy/key expiry, revocation, ambiguous active
  keys, and private/secret/path values; a root key embedded in the policy is
  accepted only when it matches the pin. The tool never signs, writes a file,
  or calls the network. Its structural mode binds a policy by digest for
  rotation review; `require_signature=True` delegates root-signature and
  active-key verification to `change_harness.verification.trust_policy`. Recording the pin
  in the root-owned allowlist/deployment record, rotating it, and publishing a
  revoked policy are separate root/operator actions, and the HSM/root ceremony
  stays external (§1.3, §5.3, §6.3 G2/G4/G5/G11).
- **Rotation/revocation batch (preview only):** `TrustPolicyRotation`
  (with `TrustPolicyRotationState`) in `src/change_harness/verification/trust_policy.py`
  builds a deterministic, unsigned batch from the current/next epoch, added
  publisher keys, revoked key ids, batch expiry, and repository/tenant scope.
  Its canonical signed payload is compact key-sorted JSON with signature
  fields removed (`canonical_trust_policy_rotation_bytes`), so key order,
  JSON formatting, and an attached signature do not change the bytes.
  `validate`/`validate_trust_policy_rotation` fail closed on an epoch
  rollback, a current/next policy epoch mismatch or reused key material,
  multiple active or overlapping added keys, a removal without revocation, a
  dropped or missing revocation, an unannounced next-policy key, a
  non-overlapping or non-extending policy window, an expired batch or key, and
  any root-key assertion, private key, secret, or absolute-path value.
  `tools/trust_policy_pin.py` adds `build_rotation_pin`/`verify_rotation_pin`
  and a `--next-policy` CLI preview: the rotation pin carries the canonical
  **current and next** policy digests (both required), the rotation digest,
  both raw source digests, root key/fingerprint, epoch transition, expiry, and
  added/revoked key ids. `verify_rotation_pin` requires both policy digests,
  binds policy content by digest in structural mode, and can delegate both
  root signatures to `change_harness.verification.trust_policy`; it never signs, writes, or
  uses the network.
- **Fail closed:** a missing or bad root signature, an unsigned or tampered
  DSSE/sidecar envelope, unsupported/malformed schema, expired or not-yet-valid
  policy or key, an epoch below the policy floor, caller minimum, or expected
  epoch, a revoked or unknown signing key, duplicate key ids/material, multiple
  active keys, a wrong source/repo/tenant/path binding, a digest mismatch, a
  missing root key/fingerprint pin, a malformed or failing loader/store, and
  private, path, or secret values are all blocking.
- **Verified state:** `signature_verification: "verified"` and
  `cryptographic_trust: true` are reported only when the policy root
  signature, the selected anchor, the gate signature, and the
  evidence/permit/event bindings all pass. A signature that verifies over
  mismatched bindings is downgraded to `"failed"`. Expired and replayed
  permits remain non-success outcomes. When a trust policy or pinned source is
  requested, the result can never be `success` with `signature_verification:
  "unavailable"`; a missing verifier falls back to local public-key-only
  verification or fails closed.
- **Public-key-only fallback:** without an injected root verifier, a pinned
  root public key uses the local `root.root_custody.verify_payload` Ed25519
  primitive. The publisher gate signature likewise falls back to that
  primitive when an anchor supplies the key. Private key material, absolute
  paths, and secret values are refused and never copied into a result, reason,
  or error.

Remaining trust-anchor and HSM gaps (not closed by this core):

- The service/operator must still supply the root-signature verifier (or pin
  the root public key) and the policy loader/store, and must populate the
  `TrustPolicySource` pins from a root-owned allowlist or signed deployment
  record. `TrustPolicySource` proves that a loader result matches caller-chosen
  pins; it does not discover, refresh, or authorize those pins. No live policy
  store, root-signed rotation-batch/next-policy distribution, pin
  distribution/rotation, or root key ceremony is implemented here; those
  remain obligations under §1.2 and §6.3 (G4/G5/G11).
  `tools/trust_policy_pin.py` only prepares and checks candidate policy and
  rotation pins; root-signing the rotation payload, distributing both policy
  documents and the pin, the root-owned allowlist update, rotation approval,
  and revocation publication remain external.
- Revocation is enforced only from the root-signed policy/rotation documents
  the caller supplies. There is no live revocation feed, revocation freshness
  proof, or emergency key-compromise propagation path in this module; an
  operator must still root-sign, publish, distribute, and reload revoked
  policies and rotation batches.
- There is no HSM/KMS signer boundary, key ceremony, rotation drill, or
  hardware-backed signing in this module; production App and gate signing
  remain external signer responsibilities (§1.3, §5.3). Root and publisher
  private keys are never read, stored, or requested by the publisher core.
- Sigstore keyless/certificate identity, transparency-log inclusion, and
  host-current-head re-read are not established here; the injected verifier
  contract only proves possession of the selected public key over the exact
  signed bytes. A local Ed25519 fallback proves the same possession, not
  hardware custody or ceremony provenance.
- Root-owned pins were not changed in this implementation, so
  `src/change_harness/verification/trust_policy.py` still needs a root pin/allowlist update
  before the gate pin check treats it as an accepted module; that is a
  separate C0/root-owned change.

## 9. Remote UI implementation status (2026-12-09)

> Current-state correction (2026-12-10): the experimental service now has a
> durable SQLite store/session backend, a default GitHub OAuth exchange adapter,
> `GET /version`, `GET /readyz`, `GET /metrics`, and `GET /ui/audit`; it is no
> longer only `/healthz` plus three webhook routes. The target below is still
> not production-ready.

> Current-state correction (2026-12-10): the experimental service now has a
> durable SQLite store/session backend, a default GitHub OAuth exchange adapter,
> `GET /version`, `GET /readyz`, `GET /metrics`, and `GET /ui/audit`; it is no
> longer only `/healthz` plus three webhook routes. The target below is still
> not production-ready.

- The optional, single-tenant Remote UI is now an HTML page layer in
  `services/control-plane/src/control_plane/remote_ui/web.py` with one inline
  stylesheet and escaped fragments in
  `services/control-plane/src/control_plane/remote_ui/assets.py`:
  `GET /ui/login` (landing), `GET /ui/login/start` (OAuth state redirect),
  `GET /ui/callback` (success redirect or fixed HTML error page),
  `GET /ui/` (dashboard), `GET /ui/config`, `GET /ui/evidence`,
  `POST /ui/logout`, and `GET /ui/assets/app.css`.
- Dashboard/config/evidence render only read-only HTML: tenant, repository,
  operator, reviewer/grant/verification status, config rows, and evidence links
  or an empty state. Status and evidence come from an injectable data provider
  (sync or async callable; no database or network), with the existing
  `config_reader`/`evidence_reader` still supported. Provider claims that
  disagree with the single-tenant binding fail closed.
- v0.2 publication/evidence view (2026-12-11): `GET /ui/publication` and
  `GET /ui/api/publication` render only injected, read-only publication data:
  recent publication-request state, one publisher/check outcome, format-checked
  evidence/permit digests, and recent decision summaries. `RemoteUI` accepts a
  `publication_provider` object (`publication()`, `publisher_outcome()`,
  `decisions()`) or the individual `publication_reader`, `publisher_reader`,
  and `decision_reader` callables, all sync or async; `build_remote_ui()` and
  `create_app()` pass the provider through. The page has no write route, cannot
  sign, mint a permit, authorize a merge, or change host state, and never
  renders a token, key, raw webhook body, OAuth/session secret, database path,
  or object URI. The SQLite store does not persist publication rows yet, so the
  page is empty without an injected provider; this remains experimental
  implementation evidence, not a live publication claim.
- `create_app(..., ui=None)` registers those routes only when a `RemoteUI`
  instance or router factory is supplied. A deployment can instead set
  `CHANGE_HARNESS_REMOTE_UI` (or `CONTROL_PLANE_REMOTE_UI`) to a true value and
  let `create_app()`/`ch server` build the UI from the existing OAuth/tenant
  environment; an absent or false flag leaves only `GET /healthz` and the three
  webhook routes. `build_remote_ui()` installs no exchange, so the callback
  fails closed until a deployment supplies one.
- The callback validates the single-use OAuth state plus a `__Host-` state
  cookie, calls an injected exchange function (no real network), binds the
  session to the configured `TenantBinding`, and audits a successful login
  through the existing hash-chained `AuditLog`. Sessions reuse the existing HMAC
  `SessionSigner`; the `__Host-ch_session` cookie is `Secure`, `HttpOnly`,
  `SameSite=Lax`, `Path=/`. Logout requires a session-derived CSRF token from
  the header, JSON body, or HTML form.
- Hardening status (2026-12-09): `POST /ui/logout` and `POST /ui/logout/all`
  require an allowed `Origin` (or `Referer`) in addition to the CSRF token;
  a missing or cross-site value returns a fixed `origin_rejected` page. The
  configured OAuth redirect origin and optional
  `CHANGE_HARNESS_REMOTE_UI_TRUSTED_ORIGINS` entries are trusted for a
  TLS-terminating ingress. UI responses add HSTS, COOP/CORP, a restrictive
  Permissions-Policy, and a `default-src 'none'` CSP with no script/connect
  sources. A successful callback issues a replacement session and revokes the
  previous browser session, so a replayed pre-login cookie is rejected.
  Sessions enforce idle and absolute expiry, tenant/operator/repository
  binding, and server-side revocation; `revoke_all_sessions` persists a
  tenant/operator-wide revocation (or bumps an in-process generation for the
  stateless path). `control_plane.auth` defines `OAuthStateBackend` and
  `SessionBackend` protocols (re-exported by `control_plane.persistence`) so a
  shared store can replace SQLite without changing the auth/UI API; SQLite
  remains the only implementation, and store/transport failures render fixed
  errors without tokens, secrets, or paths.
- Session, tenant, CSRF, and read-only checks still apply to every page.
  Dynamic values are HTML-escaped; known OAuth/session secrets, session
  tokens, authorization codes, and absolute filesystem paths are redacted or
  omitted. Config keys that name secrets are not rendered.
- Persistence status (2026-12-09): `control_plane.persistence.Store` is a
  single-tenant, local SQLite schema-v2 store with tenant-scoped queries,
  evidence metadata/digest indexing, a per-tenant hash-chained audit log,
  retention pruning with a chain anchor, deterministic export, and hashed-only
  optional OAuth/session state (schema-v1 session tables migrate in place).
  `StoreViewProvider` exposes tenant/repository, latest-config,
  evidence-metadata, and audit reads; `RemoteUI(store=...)`,
  `build_remote_ui(store=...)`, and `create_app(..., store=...)` inject it.
  `GET /ui/audit` renders the tenant-scoped audit chain. With a store,
  dashboard/config/evidence/audit read only from it, show empty states, and
  fail closed with a generic page on a store error; database paths and object
  URIs are never rendered. Without a store the previous in-memory/empty UI
  behavior is unchanged.
- Live OAuth adapter status (2026-12-09): `control_plane.oauth` implements the
  GitHub authorization-code exchange, user fetch, expected org/repo/operator
  binding, and an injectable HTTP transport; `GitHubOAuth` can use the SQLite
  `Store` for hashed single-use state and server-side session revocation. The
  Remote UI now wires that adapter: `build_remote_ui()`/`create_app()` build
  `GitHubOAuthAdapter` by default (using the supplied durable store and an
  injectable transport, including the `exchange_transport`/`oauth_transport`
  aliases), while an injected `exchange_code` preserves the previous path.
  The callback binds the verified GitHub user to the single
  tenant/repository/operator from the `TenantBinding`; transport failure,
  timeout, state replay/expiry, and binding mismatch render fixed errors with
  no token, secret, code, state, or path. Login state and sessions use the
  attached SQLite store, sessions survive a reopen, and `POST /ui/logout`
  revokes the session durably so the old cookie is rejected with `401` on the
  next request. Tests inject a fake transport/store and open no socket. Still
  not implemented or live: GitHub App install/bind routes, GitLab OAuth/PKCE,
  a shared/HA session/state store implementation (protocols and SQLite only),
  a Postgres backend, live-ingress/proxy origin and header validation, the
  versioned `/v1` API, multi-node HA, production deployment, live OAuth
  traffic, and the §6.3 acceptance gates. This status is local page-layer,
  persistence, and adapter-wiring evidence only, not a claim that Remote UI
  traffic or live OAuth is supported.
