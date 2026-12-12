# ADR 0009: Author-agnostic admission and reviewer-only independence

> **Current-state note (2026-12-11):** the base library is author-agnostic. The live verdict/enforce path binds tree and policy, exposes the ADR 0009 author overlay as an explicit repository-variable opt-in (`CHANGE_HARNESS_AUTHOR_OVERLAY`, default off), and warns when the overlay is off. Evidence/grant binding remains an approved target (`--evidence-digest`, `--grant-id` are not passed yet).
>
> **2026-12-12 amendment:** C0 standing grants are rejected by the canonical
> model. C0-scoped is a policy/schema scope requiring per-change root plus two
> C0-scoped seats; it is not a standing-grant route.

## Status

Proposed on 2026-11-25. Amends the identity and self-review rules in ADR 0005
and RFC 0001. Root and C0 authority are unchanged. Implementation note
(2026-12-10): the admission path no longer accepts author/fixer inputs and the
role contract follows this decision; the ADR remains Proposed for root/C0
acceptance. The advisory `cli.py self-review` command remains outside
admission.

## Context

The change is the unit of trust, not the submitter. Admission already treats the change as untrusted: risk is computed from the base-tree policy and the real diff, evidence is recomputed, and attestations are bound to the exact head tree (the landing object is bound at permit issuance; ADR 0045). Identity of the submitter adds no trustworthy signal to that decision.

The earlier design made author identity a quorum input anyway. It required reviewers to differ from the author and fixer, and it forbade self-review. That created three problems:

- Author identity is often unavailable, unverifiable, or hidden by an agent framework. A claimed identity can be forged, so a gate built on it can be satisfied by a false claim.
- Requiring a reviewer to differ from the author in vendor, model family, framework, or context is an author-framework inequality requirement. It makes admission depend on the author's environment rather than on the change and the reviewer's independence.
- Self-review prevention is an organizational and employment-policy concern. Encoding it in admission requires knowing the author, creates a false sense of enforcement, and does not generalize across human, agent, and service submitters.

Reviewer independence does not need the author. It needs reviewers who can form independent judgments. The properties this system can actually check are distinct seat names and the vendor, model-family, framework and context fields carried on each attestation. There are no credential or trust-domain fields in `Attestation`, so those two dimensions are not verified here; a deployment that depends on them must enforce them outside admission.

## Decision

1. **Admission is author-agnostic.** The admission subject is the change: repository, base/head/tree, policy, and evidence. Author identity, vendor, model, framework, context, and provenance are not gate, quorum, routing, or self-review inputs. If an external audit tool records an author, admission must not read it, except for the optional deployment overlay in decision 4 when the operator explicitly enables it. The optional `author` field in the planned v0.1 change-contract schema is audit metadata only and is never read by the base admission path; changing or removing that C0-pinned schema is a separate root-approved change.

2. **Reviewer independence is among reviewers only.** Two reviewers are independent when they occupy different seats and, where the quorum policy requires it, differ in vendor, model family, framework and context. Those four fields are self-reported; `verify_quorum` accepts them as distinctness inputs, not as evidence that the reviewers reasoned independently. Credential and trust domain are not comparable, because `Attestation` does not carry them - this ADR does not claim a check the code cannot perform.

3. **R1 quorum is reviewer-only.** R1 requires one registered reviewer with hidden/verification evidence; it is a conditional risk acceptance and does **not** claim strong independence. R2/R3 require two reviewer attestations in distinct seats (independence claimed; verified only with supporting evidence), plus a root-signed standing grant for R3. C0-C and C0-S require a per-change root threshold plus two C0-scoped seats; C0 standing grants are rejected. No risk class requires the author or fixer to differ from a reviewer.

4. **Self-review prevention is out of scope.** Change Harness does not resolve author identity in the base contract. A deployment that wants to prevent the same principal from authoring and reviewing may add the optional `author-principal-mapping` overlay (described in `docs/design/admission/author-principal-mapping.md`) with author aliases and an auditable binding. When enabled it excludes matching attestations from quorum, but it is additional deployment policy, not identity evidence, reviewer independence, or the base admission contract.

5. **No author-framework inequality requirement.** Reviewer selection must not require a reviewer's framework, vendor, model, or context to differ from the author's.

## Consequences

- The gate stays portable across forges and agent frameworks: it never needs to resolve a PR author or trust framework-supplied author metadata.
- An author who also holds a reviewer credential can approve the change. Deployments that care about that separation must enforce it with the separate org policy; the gate does not claim to prevent it.
- Reviewer collusion remains addressed by distinct trust domains (outside the current `Attestation` schema; the gate does not verify them), randomized seats or blind verdicts where available, and provenance-aware model claims.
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
