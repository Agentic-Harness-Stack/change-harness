# ADR 0041: Final-state hosted control plane, Managed App, Remote UI, and private GitLab

- Status: Accepted (owner direction), **Target**, 2026-12-09; amended by ADR
  0042/0043/0044 and by the 2026-12-10 owner clarification that keeps R3 as a
  product capability while allowing a consumer without an R3 path to deploy at
  R2.
- Implementation: none. v0.1 ADR 0040 remains the current repository authority
  until the gates in this decision are met.
- Amends: ADR 0007 (per-deployment App qualification), ADR 0038 (experimental
  service boundary), ADR 0040 (v0.1 no-root/control-plane quarantine).
- Related: ADR 0042, ADR 0043, ADR 0044, ADR 0045, #672, `docs/design/architecture/directory-structure.md`,
  `docs/design/hosts/host-adapters.md`, ADR 0036, ADR 0037.

## Context

The owner has chosen a final-state target rather than a shadow/advisory product
phase: GitHub Managed + Remote UI + private GitLab. The product target supports
**R3**, and the 2026-12-09 rollout plan set the first live PPTForge PR at R3
after sandbox rehearsal is run twice. The owner clarified on 2026-12-10 that R3
is a product capability, not a mandatory consumer path: a consumer may
truthfully have no R3 path and may deploy at an **R2** ceiling. R0/R1/R2/R3 are
risk classes, not rollout gates (ADR 0042). The target is not live, and no
consumer R3 claim follows from this ADR. The existing accepted ADRs describe a
different v0.1 boundary:

- ADR 0040 makes v0.1 a no-root preview and quarantines
  `services/control-plane` as experimental.
- ADR 0038 requires a full control plane with App keys/auth/tenancy/Remote UI/HA
  to be a separate service package/runtime target with its own security review.
- ADR 0007 requires per-deployment App identities, while a public Managed App
  would be a project-owned registration installed per consumer.
- #672 was closed without applying the verdict/root-approval check in the
  reference repository; the live ruleset still does not require it.

Without this amendment, implementing the final state would silently override
accepted authority. This ADR records the owner direction and the conditions
under which it may be implemented.

The owner also fixed the product/repository model: `change-harness` is one
product repository. The final product compiles and deploys one tool/image/chart;
the open-source base includes both the hermetic core and the service package;
commercial/enterprise features are a private, license-gated overlay in the same
build system. A separate Git repository for the base control plane is rejected
because it raises user install/build cost and causes version skew between the
gate core and the service.

## Decision

1. **Final target.** The final architecture supports GitHub Managed (public),
   self-hosted GitLab (private), Remote UI, user-owned reviewers, and a
   hermetic gate. The product supports **R3** and defines the final R3 policy
   and profile. A consumer may truthfully have no R3 path and may deploy at an
   **R2** ceiling; PPTForge Phase B is such a consumer deployment. That choice
   is consumer policy, not a product limitation and not an R3 claim. A real
   PPTForge R3 change live remains the release-freeze condition (ADR 0042).
   R0/R1/R2/R3 are risk classes, not rollout gates. No shadow advisory phase;
   sandbox rehearsal and rollback/break-glass remain mandatory.
2. **Gate remains hermetic.** `verify`, admission, permit, receipt, and root code
   must not import the control plane, FastAPI, a forge SDK, or any server
   dependency. The gate remains usable offline and in CI without a control-plane
   process. The control plane is an optional publisher/UX surface, never the
   decision engine.
3. **Full control plane is a separate service package/runtime target in this
   repository.** The existing `services/control-plane` remains an experimental
   skeleton. The production service (Managed App, Remote UI, auth, tenancy,
   persistence, HA, audit) grows there as the `change-harness-control-plane`
   package, with a server entrypoint and `deploy/control-plane` Dockerfile; the
   helm chart target belongs there too. Core and service are one product build:
   one version/release/SBOM/manifest/chart, with the service package tracking
   the core version. The service is not shipped in the core `change-harness` wheel
   and is not in the admission import closure. One image may contain the `ch`
   CLI and the server, but they run as separate processes with separate
   entrypoints; the optional `server` extra keeps server dependencies out of
   CLI-only installs. The service security review and deployment/SLO gates still
   apply before production credentials or traffic.
4. **Managed App qualification.** For public GitHub, the project may register a
   project-owned GitHub App installed per consumer. The Managed App must be
   split into an adjudicator (`checks:write`, no `contents:write`) and a merger
   (`contents:write`, no `checks:write`). The App private key is **app-global**,
   held in an HSM/KMS by a separate signer/publisher; installation access tokens
   are per installation/environment, and there is no per-installation private
   key. Self-hosted/private GitHub deployments create their own Apps; private
   GitLab uses a user-owned bot/token and self-hosted control plane. See ADR
   0044.
5. **Remote UI boundary.** Remote UI may show evidence/audit and **draft**
   repo/reviewer/grant requests, but it cannot sign or activate grants,
   approve, or merge. Root signing remains a local/external-signer operation.
   It never receives consumer root keys, reviewer keys, reviewer model tokens,
   App private keys, or private-deployment GitLab tokens. The browser never
   holds the Managed App private key. See ADR 0043.
6. **Reviewer ownership.** Reviewers, their model tokens, runners, keys and
   costs are user-owned. No managed reviewer pool is part of the final state.
   Reviewer review and signing must be isolated from PR-head code.
7. **Verdict publisher.** The trusted publisher must verify a gate-signed
   permit/evidence for the exact repo/base/head/tree before publishing success;
   it cannot publish green from an injected control-plane `Decision`. Timeout,
   credential failure, or missing evidence is blocking. The publisher does not
   merge; host-native auto-merge/queue executes merges and verifies the permit.
8. **Evidence.** Base-ref tests run in host CI from trusted base-owned
   configuration; hidden suite remains optional and owner-maintained. Evidence
   binds base/head/tree/policy/digests, attestation TTL/epoch/revocation, and is
   replayable. `r3.py` presence checks are not cryptographic authority.
9. **No shadow product.** All pre-live rehearsal happens in disposable/sandbox
   repos. PPTForge is not put into an advisory/shadow period. The first live PR
   at the deployment's declared ceiling is enforced. If final-state R3 evidence
   is not ready, do not enable the R3 path and do not substitute a shadow
   phase; a consumer with no R3 path may still enforce its declared R2 ceiling.
10. **Authority precondition.** #672 (required verdict/root-approval check) is a
    hard acceptance gate. The v0.1 no-root preview is not evidence that the
    root-backed path was exercised.
11. **Product and edition model.** `change-harness` is one product repository
    and one build. The open-source base is the lead-generation product and
    includes the hermetic core and the control-plane service package;
    commercial/enterprise features are a private, license-gated overlay compiled
    in the same build system and shipped with the same
    version/release/SBOM/manifest/chart, not a mandatory second repository. The
    overlay may add product capabilities, but it must not alter the gate trust
    boundary, make the core import the server, or move root/reviewer/model/App
    private keys into the service.

## Consequences

- v0.1 remains honestly described as the current repository state until this
  ADR's implementation gates pass; this ADR is a target authorization, not a
  claim that the final state is live.
- The full control plane/Remote UI grows as the `services/control-plane`
  package and `deploy/control-plane` assets in this repository, not as a second
  product repository. Obsolete skeleton code may be archived, quarantined, or
  deleted after parity; the service target itself stays.
- One repository/build avoids a second install tree and gate-service version
  skew, while allowing core, service, and deploy changes to land atomically.
- A project-owned Managed App introduces a vendor trust domain for public
  GitHub; enterprise/private deployments retain their own App/bot identities.
- PPTForge cannot claim R3 or enforce the R3 path until the sandbox and final
  acceptance gates in the final-state plan are complete. An R2 Phase B
  deployment makes no R3 claim and does not satisfy the release-freeze
  condition.
- Directory moves and production service creation require their own security
  review and, where they touch pins, a C0 lock update.

## Alternatives considered

- **Stay at v0.1 offline gate only.** Rejected by owner direction; it does not
  provide Managed/Remote UI or private GitLab final state.
- **Split the base control plane into a separate Git repository.** Rejected by
  owner direction: a second repository raises user install/build cost and
  causes version skew between the gate core and the service. The service stays
  a separate package/runtime target in this repository and is built/released
  with it.
- **Keep the service as a gate library with no runtime target.** Rejected: the
  final state needs an optional hosted publisher/UX runtime; it remains outside
  the core wheel and import closure.
- **Shadow PPTForge first.** Rejected by owner direction; sandbox rehearsal is
  the substitute.
- **Managed reviewer pool.** Rejected: reviewer tokens/costs are user-owned;
  the project does not supply reviewer inference.

## Revisit triggers

- The same-repository service package/runtime target passes its security review
  and the one-artifact release is accepted.
- #672 is fixed and the root-backed path is exercised.
- The owner changes the no-shadow or Managed App direction.

## Review record

Owner direction is recorded here. Security/architecture/delivery review of the
service package/runtime target, Managed App key custody, Remote UI auth/tenancy,
and GitLab private deployment must be completed before production credentials
or consumer traffic are enabled.
