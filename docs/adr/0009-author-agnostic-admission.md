# ADR 0009: Author-agnostic admission and reviewer-only independence

## Status

Proposed on 2026-11-25. Amends the identity and self-review rules in ADR 0005 and RFC 0001. Root and C0 authority are unchanged.

## Context

The change is the unit of trust, not the submitter. Admission already treats the change as untrusted: risk is computed from the base-tree policy and the real diff, evidence is recomputed, and attestations are bound to the exact tree. Identity of the submitter adds no trustworthy signal to that decision.

The earlier design made author identity a quorum input anyway. It required reviewers to differ from the author and fixer, and it forbade self-review. That created three problems:

- Author identity is often unavailable, unverifiable, or hidden by an agent framework. A claimed identity can be forged, so a gate built on it can be satisfied by a false claim.
- Requiring a reviewer to differ from the author in vendor, model family, framework, or context is an author-framework inequality requirement. It makes admission depend on the author's environment rather than on the change and the reviewer's independence.
- Self-review prevention is an organizational and employment-policy concern. Encoding it in admission requires knowing the author, creates a false sense of enforcement, and does not generalize across human, agent, and service submitters.

Reviewer independence does not need the author. It needs reviewers who can form independent judgments. The properties this system can actually check are distinct seat names and the vendor, model-family, framework and context fields carried on each attestation. There are no credential or trust-domain fields in `Attestation`, so those two dimensions are not verified here; a deployment that depends on them must enforce them outside admission.

## Decision

1. **Admission is author-agnostic.** The admission subject is the change: repository, base/head/tree, policy, and evidence. Author identity, vendor, model, framework, context, and provenance are not gate, quorum, routing, or self-review inputs. If an external audit tool records an author, admission must not read it. The optional `author` field in the planned v0.1 change-contract schema is audit metadata only and is never read by admission; changing or removing that C0-pinned schema is a separate root-approved change.

2. **Reviewer independence is among reviewers only.** Two reviewers are independent when they occupy different seats and, where the quorum policy requires it, differ in vendor, model family, framework and context. Those four fields are self-reported; `verify_quorum` accepts them as distinctness inputs, not as evidence that the reviewers reasoned independently. Credential and trust domain are not comparable, because `Attestation` does not carry them - this ADR does not claim a check the code cannot perform.

3. **R1 quorum is reviewer-only.** R1 requires one independent reviewer, R2 two independent reviewers, R3 two independent reviewers plus a root-signed standing grant, and C0 root approval. No risk class requires the author or fixer to differ from a reviewer.

4. **Self-review prevention is out of scope.** Change Harness does not resolve author identity. A deployment that wants to prevent the same principal from authoring and reviewing must add a separate org policy with author identity and an auditable binding. That policy is not part of admission and must not be represented as reviewer independence.

5. **No author-framework inequality requirement.** Reviewer selection must not require a reviewer's framework, vendor, model, or context to differ from the author's.

## Consequences

- The gate stays portable across forges and agent frameworks: it never needs to resolve a PR author or trust framework-supplied author metadata.
- An author who also holds a reviewer credential can approve the change. Deployments that care about that separation must enforce it with the separate org policy; the gate does not claim to prevent it.
- Reviewer collusion remains addressed by distinct trust domains, randomized seats or blind verdicts where available, and provenance-aware model claims.
- Audit records reviewer seats and their attestations. It does not record an author as an admission fact.
- Existing admission code that accepts `author_principal`, excludes author/fixer principals, and rejects self-review is now a model gap. Retiring those inputs is a follow-up code change; this ADR is the decision record, not evidence that the code is already author-agnostic.
- The optional `author` field in the planned change-contract schema remains for audit metadata. It is not an admission input; changing the C0-pinned schema is a separate root-approved change.

## Alternatives considered

- **Keep self-review prevention with an author identity.** Rejected: the identity is unverifiable or unavailable, and it turns an org policy into an admission gate.
- **Require reviewer vendor/framework to differ from the author.** Rejected: it is an author-framework inequality requirement, and framework claims are often self-reported.
- **Use the forge's PR author field.** Rejected: it is provider-specific, absent on other forges, and not a statement about the change.

## References

- `docs/design/admission/role-contract.md`
- `docs/adr/0002-agent-native-authority.md`
- `docs/adr/0005-human-minimal-operating-policy.md`
- `docs/rfc/0001-change-harness.md`
