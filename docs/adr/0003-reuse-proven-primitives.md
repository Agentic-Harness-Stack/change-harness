# ADR 0003: Reuse proven primitives and standards

## Status

Accepted; implementation is partial and split by primitive:

- **Current:** in-toto Statement v1 with the custom predicate; the
  provider-neutral MergeQueuePort; upstream license/version/parity pins; and no
  agent framework as authority.
- **Target/deferred:** OPA as the policy authority (the Python classifier is the
  current authority and OPA is a shadow/parity check); SPIFFE/SPIRE identities;
  TUF four-role metadata.

## Implementation status (2026-12-11)

- **OPA is not the policy authority.** The Python classifier is the live
  authority; OPA runs shadow/parity only. No signed/pinned authority switch or
  rollback exists.
- SPIFFE/SPIRE is **target/deferred**; no runtime, SVID, or SPIRE deployment
  exists. OIDC normalization and an optional `spiffe_id` field are current.
- TUF four-role metadata is **target**; the signed trust policy plus
  epoch/validity is not a TUF snapshot/timestamp implementation.
- in-toto, the provider-neutral queue port, and upstream pin checks are current
  and tested.

## Decision

- **Current:** Adopt the in-toto Statement v1 envelope; keep a custom predicate until a faithful SLSA mapping is verified.
- **Target:** Use OPA as the policy authority and Conftest as the policy test harness; the Python classifier is the current authority and OPA is shadow/parity only. Do not use Gatekeeper/Kyverno for source admission.
- **Target/deferred:** Adopt SPIFFE/SPIRE identities for agents/services; current code normalizes GitHub/GitLab OIDC and accepts an optional `spiffe_id`, but has no SVID or workload identity.
- **Target:** Adopt TUF-shaped root/targets/snapshot/timestamp metadata for gates, policies, and revocations; the current signed policy is not TUF four-role metadata.
- **Current:** Adapt Bors/Zuul/Prow/GitHub candidate-tree semantics behind a provider-neutral MergeQueuePort.
- **Current:** Do not use agent orchestration frameworks as authority.

## Consequences

- Policy, identity, root trust, and queue behavior become standard-shaped and auditable.
- External dependencies require license/security/version pinning and a parity test before authority switch.
- The Python classifier is the **current** policy authority; OPA remains a shadow oracle during migration and must not be treated as a second authority. The OPA authority switch is target.
- No vendor queue or agent framework becomes the trust root.
