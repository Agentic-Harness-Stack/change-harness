# ADR 0002: Agent-native authority for R0-R3

> ADR 0045 terminology note (2026-12-10): “independent attestations” in this
> ADR means attestations in distinct claimed seats. Verified independence
> requires supporting registry evidence (or credential/trust-domain evidence
> once those target fields exist); the base contract does not prove pairwise
> independence.

## Status

Accepted for the target architecture; **ADR 0040 (2026-12-09):** target only; current containment is R0-only. R0-only remains the current containment until independent tests, mandatory seat registry, and the secret boundary land.

## Decision

The target is **human-out-of-the-loop admission**:

- R0-R3 changes are admitted by a deterministic verifier plus an independent signed agent quorum; there is no per-PR human review.
- R3 additionally requires a root-signed standing grant covering the paths and two independent attestations. Root authority is satisfied by the grant, not by a human clicking per PR.
- C0-scoped changes require a root-signed standing grant, two independent agent attestations, and deterministic evidence.
- C0-critical changes (root, gate/verifier, signing keys, agent permissions, required checks) require per-change root approval or an explicit root bypass and must never be self-authorized by an agent.

## Consequences

- `RolePlan.root_required` means "root authority is required"; it does not mean a human review per PR. R3 can satisfy it with a signed standing grant.
- The R0-only gate is temporary containment, not the product target.
- Opening R1-R3 requires: mandatory seat registry, policy/evidence-bound attestations, independent test evidence, merge queue/candidate-tree recheck, and the protected-environment/external-signer secret boundary.
- A missing grant, registry, quorum, or signature fails closed.
