# ADR 0038: The control plane is an optional service boundary, not a gate dependency

- Status: Experimental (owner direction), 2026-12-09; experimental code is packaged in the v0.1.0.dev0 release; current scope is 58 tracked files at the 2026-12-11 checkpoint, single-tenant, with no HA/tenant routing.
- Amended by ADR 0041 and ADR 0043 for the final-state hosted service target;
  this v0.1 experimental/quarantine classification remains current until the
  same-repository service package/runtime target and its security review exist.
- Implementation note (2026-12-09): the service-authority slice moved App JWT
  signing to `services/signer`; the control plane imports only
  `control_plane.signer_client` and `control_plane.api.app` is the canonical API
  module.
- Implementation note (2026-12-10, owner direction): the v0.1.0.dev0 release may
  include the experimental target service package/image/Helm/signer assets.
  This does not remove the quarantine from the gate/admission boundary or
  promote the service to production; publisher/merger live behavior, HA,
  multi-tenant, and Managed HSM/KMS remain unimplemented.
- Implementation note (2026-12-09, hosts slice): the pure host adapters moved
  to `src/change_harness/hosts/`; the service keeps webhook dispatch, settings,
  and clients, and retains `control_plane.hosts.*` as a compatibility shim.
- Related: ADR 0001 (target layout), ADR 0036 (minimal C0), ADR 0037
  (no-root reference bootstrap), `docs/design/architecture/directory-structure.md`,
  `docs/design/hosts/host-adapters.md`, #672.

## Context

`services/control-plane` is now an experimental service package:

- the pure host adapters for GitHub, GitLab, Gerrit, and webhook verification
  now live in the core `src/change_harness/hosts/` package, with
  `control_plane.hosts.*` kept as a compatibility shim;
- a pure webhook dispatch/settings layer;
- injectable outbound clients for check-run/commit-status/label publication;
- a single-tenant FastAPI skeleton with `GET /healthz` and three webhook
  receivers;
- auth, credentials, tenant-binding, service-orchestration, and audit modules.

FastAPI is optional: `control_plane.api.app` imports without it, and `create_app`
raises `FastAPIUnavailableError` when the `server` extra is absent. The package
has its own `pyproject.toml`, `deploy/control-plane/Dockerfile`, and a
dependency on `change-harness`. It has single-tenant auth/tenant/credentials,
SQLite persistence, a preview Remote UI, and a `service-authority` CI job plus
container smoke. It has no multi-tenant routing, HA, or host mutation from the
routes. The service files are already pinned
in `GATE_SCRIPT_FILES`; moving them changes `root/gates.lock` and is a C0
change by composition (ADR 0036).

The product is a hermetic change-admission gate: verifier, permit, receipt, and
root code must work offline and in CI without a network service. The control
plane is an optional host-integration and UX surface, not the decision engine.
The current separate package is a real skeleton, not a pure library; it should
be treated as an experimental service boundary, not folded into the gate.

Owner direction fixes the repository model: `change-harness` is one product
repository. The final product compiles and deploys one tool/image/chart, with
the service as a separate package/runtime target in the same build. A separate
Git repository for the base control plane is rejected because it raises user
install/build cost and creates version skew between the gate core and the
service.

## Decision

1. **The control plane is not in the trust boundary.** `verify`, `consume`,
   admission, permit, receipt, and root code must not import the control plane,
   FastAPI, a forge SDK, or a server dependency. The gate remains usable with no
   network and no control-plane process.
2. **Split the control plane into three layers:**
   - **host-adapter library** — pure adapters, parsing, and status payload
     construction; no server dependency. Target (now implemented):
     `src/change_harness/hosts/` (or merged with `host_contract`).
   - **experimental service skeleton** — the FastAPI app, webhook dispatch,
     settings, and injectable clients; remains a separate, single-tenant,
     optional package in `services/control-plane/`. It consumes the host
     library; the library never imports the service. It is not a gate
     dependency and is not in the core wheel.
   - **full control plane** — auth, tenancy, persistence, remote UI, HA; a
     separate service package/runtime target in this product repository
     (`services/control-plane` plus `deploy/control-plane`), released and
     versioned with the product as one version/release/SBOM/manifest/chart,
     with its own security review.
3. **v0.1 keeps the service experimental.** Do not fold the FastAPI skeleton
   into the core distribution, and do not delete the separate package while it
   is being developed. Add a dedicated CI job for its pure tests and a hosted
   Docker/import build when it is accepted as a deliverable; otherwise mark it
   experimental and do not ship it in the gate.
4. **v0.2 may move the pure host adapters into the main package.** That is a
   code move, not a service decision: it gives the CLI/tests one host-adapter
   library while keeping the FastAPI app in `services/control-plane/`. If the
   service is dropped instead, delete the service package and Dockerfile; do
   not keep a half-service.
5. **Add import-boundary tests.** Importing `change_harness` and the admission
   closure must not import `control_plane`, FastAPI, or a forge SDK; host
   adapters may depend only on the standard library and `host_contract`. The
   tests must fail if a server dependency enters the core import path.
6. **Use the names precisely.** `hosts` is the library; `control-plane` is the
   experimental service. A directory/package called "service" must have a
   server entrypoint and a deployment artifact.
7. **One product repository and one build.** Core (`src/change_harness`),
   service package (`services/control-plane`), and deployment assets
   (`deploy/control-plane`) version, release, SBOM, manifest, and chart
   together. Open source is the base product with both core and service;
   commercial/enterprise features are a license-gated overlay in the same
   build system, not a mandatory second repository. Co-location does not relax
   key custody: the core never imports the server, and the service holds no
   root, reviewer, model, or App private keys.

## Consequences

- The gate remains hermetic; a control-plane outage cannot block admission.
- `services/` remains a top-level experimental service for v0.1; `templates/hosts/`
  remains a top-level pinned consumer-template surface. Neither is moved to
  unpinned `examples/`.
- The service target stays in this repository; only obsolete skeleton code may
  be archived or deleted after parity. The product builds one
  version/release/SBOM/manifest/chart, so gate and service versions cannot
  drift.
- The host-adapter library can become part of the main package in v0.2 without
  pulling FastAPI into the gate.
- The directory target and migration are recorded in
  `docs/design/architecture/directory-structure.md`; the current tree remains authoritative
  until the change lands.
- #672 was closed without applying the control: the reference repository's
  ruleset still does not require the C0 verdict/root-approval check; ADR 0037's
  owner bootstrap applies.

## Alternatives considered

- **Call it a library and fold everything into the main package now.**
  Rejected: the FastAPI app, settings, and clients are a service skeleton; they
  would put optional server dependencies and a separate deployment lifecycle in
  the core distribution.
- **Delete the service package now.** Rejected: the skeleton is implemented and
  pinned; deleting it is a product decision, not directory cleanup. If the
  service is not on the roadmap, delete it explicitly in a later ADR.
- **Move the full control plane to a separate Git repository.** Rejected: the
  product is one repository and one compile/deploy artifact; a separate repo
  would make users install and build two trees and would skew the gate-service
  contract and release versions. The service remains a separate package/runtime
  target in this repository.

## Revisit triggers

Promote the experimental service when:

- a host cannot run CI/CLI and must receive webhooks centrally; or
- central check/status publication is required for more than one deployment.

Promote the package to the production service runtime target (same repository,
one product release) when:

- GitHub App private keys, webhook secrets, auth, tenancy, remote UI,
  persistence, or HA are required; or
- the service needs its own deployment/SLO, security review, and SBOM entry.

Until one of these is true, the service stays experimental and the gate stays
independent.

## Review record

Five expert roles reviewed the associated directory plan: chief architect,
security/governance, delivery/ops, code/DX, and red team. The original draft
assumed the control plane was five pure adapters; by `6ad3e74` it had a FastAPI
skeleton, settings, webhooks, and injectable clients. This ADR reflects the
revised three-layer boundary rather than a binary library-vs-service choice.
