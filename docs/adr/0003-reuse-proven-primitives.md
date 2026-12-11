# ADR 0003: Reuse proven primitives and standards

## Status

Accepted.

## Implementation status (2026-12-11)

- OPA remains a **shadow** implementation; the Python classifier is the current
  policy authority. The authority switch is target.
- SPIFFE/SPIRE is a **target/deferred** identity direction; no runtime, SVID, or
  SPIRE deployment exists.
- TUF four-role metadata is **target**; the signed trust policy plus epoch/validity
  is not a TUF snapshot/timestamp implementation.

## Decision

- Adopt the in-toto Statement v1 envelope; keep a custom predicate until a faithful SLSA mapping is verified.
- Use OPA as the policy authority and Conftest as the policy test harness; do not use Gatekeeper/Kyverno for source admission.
- Adopt SPIFFE/SPIRE identities for agents/services; adapt GitHub/GitLab OIDC as bootstrap/normalization.
- Adopt TUF-shaped root/targets/snapshot/timestamp metadata for gates, policies, and revocations.
- Adapt Bors/Zuul/Prow/GitHub candidate-tree semantics behind a provider-neutral MergeQueuePort.
- Do not use agent orchestration frameworks as authority.

## Consequences

- Policy, identity, root trust, and queue behavior become standard-shaped and auditable.
- External dependencies require license/security/version pinning and a parity test before authority switch.
- The local classifier remains a shadow oracle during migration; it is not a second authority.
- No vendor queue or agent framework becomes the trust root.
