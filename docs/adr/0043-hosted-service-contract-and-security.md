# ADR 0043: Hosted control-plane service contract, tenancy, Remote UI, and private GitLab

- Status: Accepted (owner direction), **Target**, 2026-12-09.
- Amends/supersedes: ADR 0038 (experimental service boundary) and refines
  ADR 0041 (final-state target) at cutover.
- Related: ADR 0041, ADR 0042, ADR 0044, #672.

## Context

ADR 0041 requires the production control plane (Managed App, Remote UI, auth,
tenancy, persistence, HA, audit) to live in a separate service repository. The
current `services/control-plane` is an 18-file skeleton in this repository:
single-tenant, unauthenticated webhook routes, an App-JWT/installation-token
client, OAuth/session helpers, and a publisher that accepts an injected
`Decision`. It is pinned, not production-ready, and cannot become the
multi-tenant service in place.

## Decision

1. **Separate service repository.** The production control plane is a separate
   repository/service with its own release cadence, deployment, SLO, and
   security review. It is not shipped in the `change-harness` wheel and is not
   in the admission import closure. The current skeleton is archived or deleted
   after a parity review, in a C0 pin move with a real root.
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
   gate-signed receipt/ledger.
9. **Release/CI security.** The service repo has unit/contract/integration
   tests, import-boundary tests, tenant-isolation tests, OAuth/CSRF tests,
   webhook-replay tests, SBOM, image signing, staging, migration, canary, and
   rollback. Production credentials/traffic wait for #672 and root ceremony.
10. **Migration.** The 18-file skeleton is not production; parity tests compare
    pure host adapters/payloads before extraction. The service repo owns
    auth/tenants/credentials/webhooks/app/settings/clients/audit/Remote UI/
    persistence; the factory repo keeps at most the pure host-adapter library.

## Consequences

- The full control plane cannot grow in this repository; the current skeleton
  is inert until archived.
- Remote UI has no authority over grants/merges; root signing remains local.
- The service can be multi-tenant without becoming a gate dependency.
- The current service tests remain in the factory repo until the service CI and
  migration parity exist; the service tests move with the service repo.

## Alternatives

- **Keep the service in this repository.** Rejected by ADR 0038/0041 and the
  security review.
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
