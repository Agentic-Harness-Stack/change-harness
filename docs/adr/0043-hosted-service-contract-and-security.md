# ADR 0043: Hosted control-plane service contract, tenancy, Remote UI, and private GitLab

- Status: Accepted (owner direction), **Target**, 2026-12-09.
- Amends/supersedes: ADR 0038 (experimental service boundary) and refines
  ADR 0041 (final-state target) at cutover.
- Related: ADR 0041, ADR 0042, ADR 0044, #672.
- Implementation note (2026-12-09): the service-authority slice adds
  `services/{signer,publisher,merger}` and the control-plane package boundaries
  `api/`, `remote_ui/`, `auth/`, `tenancy/`, `audit/`, `webhooks/`,
  `persistence/`, `signer_client/`, and `publication_requests/`. The App key is
  no longer in the control plane. The hosted multi-tenant service, live OAuth
  traffic, HA, and acceptance gates remain unimplemented.

## Context

ADR 0041 requires the production control plane (Managed App, Remote UI, auth,
tenancy, persistence, HA, audit) to be a separate service package/runtime target
in this product repository (`services/control-plane` plus
`deploy/control-plane`), built and released with the core. The current
`services/control-plane` is an 18-file skeleton: single-tenant, unauthenticated
webhook routes, an App-JWT/installation-token client, OAuth/session helpers, and
a publisher that accepts an injected `Decision`. It is pinned, not
production-ready, and cannot become the multi-tenant service in place.

## Decision

1. **Separate service package/runtime target in one product repository.**
   `change-harness` is one product repository. The production control plane is
   the `services/control-plane` package (`change-harness-control-plane`) with a
   server entrypoint and `deploy/control-plane` Dockerfile; the helm chart
   target belongs there too. It is not shipped in the core `change-harness`
   wheel and is not in the admission import closure. Core, service, and deploy
   assets are built and released together as one
   version/release/SBOM/manifest/chart; the service package tracks the core
   version. The product target is one `ch`/server image: it may contain both
   the `ch` CLI and the server, but they run as separate processes with
   separate entrypoints, and the optional `server` extra keeps server
   dependencies out of CLI-only installs. The current skeleton is upgraded in place behind parity
   tests, or its obsolete code is archived/deleted in a C0 pin move with a real
   root; the service target itself stays in this repository.
2. **Versioned API.** The service exposes a versioned API for installation
   binding, webhook intake, evidence/receipt presentation, reviewer/grant
   requests, and audit. The gate remains the only decision engine; the service
   is a publisher/UX surface.
3. **Tenant model.** One installation is one tenant binding. The service must
   enforce cross-tenant isolation for repo/installation metadata, secrets,
   reviewer/grant requests, audit, and rate limits. It may not share one
   operator session across tenants.
4. **Authentication.** Remote UI uses OAuth/session/CSRF with explicit
   issuer/audience checks, RBAC, session revocation, secure cookie flags, and
   tenant-scoped authorization. Webhooks verify per-installation secrets,
   delivery IDs, replay windows, and idempotency.
5. **Remote UI authority.** Remote UI is a **reader and drafter**: it may show
   evidence/audit and draft repo/reviewer/grant requests. It cannot sign or
   activate grants, approve/merge, hold root/reviewer keys, or receive App
   private keys. Root signing stays a local/external-signer operation.
6. **Publisher.** The service may request publication, but only a trusted
   publisher that verifies a gate-signed permit/evidence for the exact
   repo/base/head/tree may publish success. The control plane cannot mint a
   green check from an injected `Decision`; the merger verifies the consumed
   permit before merge. Failure/timeout/credential errors are blocking.
7. **Private GitLab.** Private GitLab uses a self-hosted service with a
   user-owned bot/token stored in a secret manager, per-deployment webhook
   secrets, rotation, and replay protection. Remote UI never receives the token.
8. **Persistence/HA/audit.** The service owns tenant/installation state,
   idempotency, audit, retention, backup/restore, HA/SLO, and break-glass
   records. Audit is anchored and exportable; the service cannot rewrite a
   gate decision/landing records and the authoritative ledger. Target receipts
   use DSSE envelopes over PAE; the v0.1 detached signature is legacy. A receipt
   never authorizes a merge.
9. **Release/CI security.** The service package participates in the one product
   release and CI: unit/contract/integration tests, import-boundary tests,
   tenant-isolation tests, OAuth/CSRF tests, webhook-replay tests, SBOM, image
   signing, staging, migration, canary, and rollback. One
   version/release/SBOM/manifest/chart covers core and service. Production
   credentials/traffic wait for #672 and root ceremony.
10. **Migration.** The 18-file skeleton is not production; parity tests compare
    pure host adapters/payloads before the in-place upgrade. The service package
    owns auth/tenants/credentials/webhooks/app/settings/clients/audit/Remote UI/
    persistence; the core package keeps at most the pure host-adapter library.
    Both stay in this repository and are built/released together; there is no
    extraction to a second service repository.
11. **Edition model.** The open-source base repository includes both the
    hermetic core and this service package and is the lead-generation product.
    Commercial/enterprise features are a private, license-gated overlay built
    in the same build system and shipped with the same
    version/release/SBOM/manifest/chart, not a mandatory second repository. The
    overlay must not change the gate trust boundary, make the core import the
    service, or move root/reviewer/model/App private keys into the service.

## Consequences

- The full control plane grows as this package/runtime target in the same
  repository; the current skeleton is inert until upgraded or replaced. One
  product build avoids a second install tree and gate-service version skew.
- Remote UI has no authority over grants/merges; root signing remains local.
- The service can be multi-tenant without becoming a gate dependency.
- The current service tests stay in this repository and run in the product CI;
  migration parity tests gate the in-place upgrade. No tests move to a second
  repository.

## Alternatives

- **Split the service into its own Git repository.** Rejected by owner
  direction: two repositories raise user install/build cost and cause version
  skew between the gate core and the service. The product is one repository,
  one build, one image/chart; enterprise is an overlay in the same build.
- **Put FastAPI/server dependencies in the core install.** Rejected: CLI-only
  users would pay the server install/build cost; the `server` extra keeps the
  core hermetic while the product image/chart can still include both.
- **Let the control plane publish from its own decision.** Rejected: it would be
  a second authority and could forge green checks.
- **Let Remote UI configure grants directly.** Rejected: it would create a
  service-side quorum path without root signing.
- **Share one App key across tenants.** See ADR 0044; rejected as an unowned
  vendor trust without HSM custody.

## Review record

The service contract, tenant isolation, Remote UI auth, publisher verification,
and private GitLab custody were the top security gaps in the final-state review.
This ADR makes them explicit; a service security review is still required before
production credentials or consumer traffic.
