# ADR 0047: Enforce-mode evidence requires verifier-run provenance

- Status: Proposed, **Target**, 2026-12-10.
- Related: ADR 0020 (receipt trust model), ADR 0028 (signing), ADR 0040 (v0.1
  authority), ADR 0045 (local-first evidence), ADR 0046 (root lifecycle).
- Source: [TUF/Tekton/Witness teardown](../reports/audits/2026-12-10-tuf-tekton-witness-teardown.md),
  [verifier provenance design](../design/verification/verifier-provenance.md).

## Context

The gate trusts the verifier because the verifier runs on the main side. That is
an assumption, not evidence. A compromised runner, a wrong base/policy, a
PR-controlled cache/artifact, or a replayed run can produce a valid-looking
evidence bundle that does not describe what actually happened. Tekton Chains
demonstrates the missing pattern: observe the completed run, emit SLSA
provenance, sign it, store it, and never let the workload format its own
provenance.

## Decision

1. **Verifier-run provenance is required in enforce mode.** An **observer/
   signer outside the verifier sandbox** emits an in-toto statement with SLSA v1
   provenance covering the evidence/result tree, builder identity, inputs, run
   details, and byproducts. The sandbox has no signing credential. Sandbox-
   origin bytes are `raw` until an observer/collector outside the sandbox wraps
   and signs them; a sandbox key never establishes trust.
2. **Inputs are immutable digests, not refs.** `resolvedDependencies` includes
   base/head Git commits, sha256 candidate tree, policy, `gates.lock`, trust
   root, root manifest/epoch/checkpoint, gate nonce/invocation id, and every
   evidence input. Missing dependency => INCOMPLETE.
3. **Policy/trust inputs come from the base or an out-of-band pin.** The
   candidate cannot supply the policy/trust root that judges it; a candidate C0
   input change goes through the C0 path.
4. **Builder identity is derived and pinned.** `builder.id` comes from
   certificate issuer/SAN/workflow claims, not free text; its key is in the
   verifier role; root/policy pin the id/cert constraints. An unpinned or
   unverifiable builder is `claimed`, not `verified`.
5. **Main-controlled isolation.** The observer and verifier run from a
   main-controlled workflow/runner with no PR-controlled cache/artifact/env/
   tool install. Self-hosted/R2+ require a runner image digest; a hosted
   provider-managed image is recorded as `observed:<provider-id>`, not a pinned
   digest.
6. **Provenance is signed by the observer and stored as a pointer.** Use
   DSSE/Sigstore bundle (ADR 0020/0028/0045); store in CAS/OCI; bind its digest
   into the DecisionReceipt, Permit, and ledger.
7. **No circular digest.** The provenance subject is evidence + result tree, not
   the DecisionReceipt that embeds the provenance digest; the decision is signed
   after provenance.
8. **Replay, concurrency, and freshness fail closed.** Gate nonce + invocation
   id uniqueness, epoch/root checkpoint seq/digest/state, base/head/candidate
   tree, and expiry are checked. Concurrent runs for one landing object must be
   deduplicated or deterministically selected; disagreement is INCOMPLETE, not
   a race. A reused invocation or stale provenance is refused/INCOMPLETE.
9. **Tekton Chains is a model, not a dependency.** Emit the SLSA shape from the
   Change Harness observer; no Kubernetes/Tekton requirement.
10. **Provenance is not authority.** It proves who produced the evidence; the
    permit/ledger remain the only authorization.
11. **Minimum credible v0.** Signed SLSA v1 statement from a main-controlled
    observer, workflow ref/commit, base/head/candidate tree, policy/gates.lock/
    trust-root digests, gate nonce/invocation id, epoch, one builder identity,
    hosted-runner coverage semantics, and DecisionReceipt/Permit binding. Defer
    HSM/SPIFFE/byproducts/Rekor/multi-observer.

## Consequences

- Enforce mode gains a verifier identity, runner-image pinning, provenance
  generation, signing, storage, and verification.
- Missing/unpinned provenance blocks enforce; the current trusted workflow is
  not described as "proven verifier" until this lands.
- The DecisionReceipt/Permit/ledger gain provenance digest, builder id, and
  invocation id fields.
- Root rotation/revocation invalidates old verifier keys/builder ids.
- The verifier's own provenance becomes a required evidence type; it is
  verified before it can contribute to quorum/authority.

## Alternatives

- **Trust the main workflow without provenance.** Rejected for enforce: it is
  the assumption this ADR removes.
- **Let the workload emit its own provenance.** Rejected: the workload can
  choose its inputs/outputs; Chains' observer model is safer.
- **Adopt Tekton Chains/Pipelines.** Rejected: Kubernetes dependency and scope;
  only the provenance shape is borrowed.
- **Use a single shared verifier secret.** Rejected: not a builder identity and
  not rotatable per run.

## Review record

This is a design decision, not an implementation claim. It does not enable R1+
or change the current v0.1 authority. The 2026-12-10 four-role review (security,
distributed systems, standards, product) returned APPROVE WITH CHANGES; this
revision incorporates the observer separation, no-key-in-sandbox, immutable
inputs, nonce/epoch/root binding, builder derivation, hosted-runner coverage,
decision ordering, and minimum-v0 changes. The ADR remains Proposed until the
verifier identity, provenance generation/storage, and root/C0 gates are
accepted.
