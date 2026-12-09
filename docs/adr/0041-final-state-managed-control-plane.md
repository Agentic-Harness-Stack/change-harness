# ADR 0041: Final-state hosted control plane, Managed App, Remote UI, and private GitLab

- Status: Accepted (owner direction), **Target**, 2026-12-09; amended by ADR 0042/0043/0044.
- Implementation: none. v0.1 ADR 0040 remains the current repository authority
  until the gates in this decision are met.
- Amends: ADR 0007 (per-deployment App qualification), ADR 0038 (experimental
  service boundary), ADR 0040 (v0.1 no-root/control-plane quarantine).
- Related: ADR 0042, ADR 0043, ADR 0044, #672, `docs/design/directory-structure.md`,
  `docs/design/host-adapters.md`, ADR 0036, ADR 0037.

## Context

The owner has chosen a final-state target rather than a shadow/advisory product
phase: GitHub Managed + Remote UI + private GitLab, with the first live PPTForge
PR planned against the final policy at R0, then R1/R2/R3 canaries. The target is
not live. The existing accepted ADRs describe a
different v0.1 boundary:

- ADR 0040 makes v0.1 a no-root preview and quarantines
  `services/control-plane` as experimental.
- ADR 0038 requires a full control plane with App keys/auth/tenancy/Remote UI/HA
  to be a separate service/repository with its own security review.
- ADR 0007 requires per-deployment App identities, while a public Managed App
  would be a project-owned registration installed per consumer.
- #672 still does not require the verdict/root-approval check in the reference
  repository.

Without this amendment, implementing the final state would silently override
accepted authority. This ADR records the owner direction and the conditions
under which it may be implemented.

## Decision

1. **Final target.** The final architecture supports GitHub Managed (public),
   self-hosted GitLab (private), Remote UI, user-owned reviewers, and a
   hermetic gate. The first live PPTForge PR runs the final policy at **R3**;
   R0/R1/R2 are risk classes and later canaries, not rollout gates. No shadow
   advisory phase; sandbox rehearsal and rollback/break-glass remain mandatory.
2. **Gate remains hermetic.** `verify`, admission, permit, receipt, and root code
   must not import the control plane, FastAPI, a forge SDK, or any server
   dependency. The gate remains usable offline and in CI without a control-plane
   process. The control plane is an optional publisher/UX surface, never the
   decision engine.
3. **Full control plane is a separate service.** The existing
   `services/control-plane` remains an experimental skeleton. The production
   service (Managed App, Remote UI, auth, tenancy, persistence, HA, audit) lives
   in a separate service repository with its own release cadence, deployment,
   and security review. It is not shipped in the `change-harness` wheel and is
   not in the admission import closure.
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
   is enforced. If final-state evidence is not ready, do not enable PPTForge;
   do not substitute a shadow phase.
10. **Authority precondition.** #672 (required verdict/root-approval check) is a
    hard acceptance gate. The v0.1 no-root preview is not evidence that the
    root-backed path was exercised.

## Consequences

- v0.1 remains honestly described as the current repository state until this
  ADR's implementation gates pass; this ADR is a target authorization, not a
  claim that the final state is live.
- The full control plane/Remote UI cannot grow inside the factory repository.
  The experimental skeleton may be archived, quarantined, or deleted when the
  separate service is accepted.
- A project-owned Managed App introduces a vendor trust domain for public
  GitHub; enterprise/private deployments retain their own App/bot identities.
- PPTForge cannot claim R3 or enforce until the sandbox and final acceptance
  gates in the final-state plan are complete.
- Directory moves and production service creation require their own security
  review and, where they touch pins, a C0 lock update.

## Alternatives considered

- **Stay at v0.1 offline gate only.** Rejected by owner direction; it does not
  provide Managed/Remote UI or private GitLab final state.
- **Build Remote UI/control plane inside `services/control-plane`.** Rejected:
  it violates ADR 0038's separate-service requirement and puts App keys/auth/UI
  in the factory repo.
- **Shadow PPTForge first.** Rejected by owner direction; sandbox rehearsal is
  the substitute.
- **Managed reviewer pool.** Rejected: reviewer tokens/costs are user-owned;
  the project does not supply reviewer inference.

## Revisit triggers

- A separate control-plane service repository and security review are accepted.
- #672 is fixed and the root-backed path is exercised.
- The owner changes the no-shadow or Managed App direction.

## Review record

Owner direction is recorded here. Security/architecture/delivery review of the
separate service, Managed App key custody, Remote UI auth/tenancy, and GitLab
private deployment must be completed before production credentials or consumer
traffic are enabled.
