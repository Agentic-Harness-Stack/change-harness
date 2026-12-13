# Design assurance plan

Status: **research/governance plan**, 2026-12-11. This plan turns the internal
design audit into external evidence. It is not a certification, a release claim,
or an implementation plan. Code/workflow changes stay with their owners.

Related: [design contract](../design-contract.md),
[external review packet](external-review-packet.md),
[design audit v2](../../reports/audits/2026-12-10-design-page-audit-v2.md),
[standards claim register](standards-claim-register.md),
[design decision register](design-decision-register.md),
[authority philosophy](authority-philosophy.md),
[conformance vectors](../verification/conformance-vectors.md).

## 1. Why this plan exists

The design audit can show internal consistency, but it cannot prove that the
design is advanced or correct in the field. The remaining evidence gaps are:

- no independent expert review;
- no formal model of landing/root/ledger;
- no second implementation or external producer/consumer of ACA/evidence;
- no public benchmark against baselines;
- no standards-body acceptance or neutral home for the ACA profile.

This plan defines the evidence required before using “advanced”, “industry-
leading”, or any conformance-adjacent language publicly.

## 2. Workstreams

### A. Independent design review

Scope: exact-tree permit/landing, role separation, root lifecycle, verifier
provenance, evidence collection, observe/enforce boundary, and standards claims.

Reviewers: at least one security/cryptography expert and one distributed-systems
expert independent of the maintainers; a standards/agent-safety reviewer is
preferred.

Inputs: ADR 0045–0048, landing authority, root lifecycle, verifier provenance,
evidence collection, decision/standards registers, conformance vectors.

Output: written verdict per area, P0/P1 findings, accepted residual risks, and a
public review record (redacted if needed).

Acceptance: no unresolved P0 finding; every P1 either fixed or explicitly
accepted with an owner and expiry.

### B. Formal model

Scope: landing object/permit/ledger state machine, candidate/landing tree
binding, replay/double-consume, root rotation/revocation/freeze, epoch/checkpoint
propagation, and batch/partial landing.

Tools: TLA+ or Alloy for the state machine; property-based tests for
canonicalization/digests where appropriate. No production code changes in this
workstream.

Properties to check:

1. no two live permits/leases for one landing object;
2. a permit only authorizes the exact landing object it names;
3. consumed permits cannot be replayed with a different slot/nonce;
4. root freeze/rotation/revocation invalidates old-epoch permits/approvals;
5. a base/candidate/tree change invalidates the permit or triggers re-verify;
6. batch landing is either atomic or reported as a partial-landing incident;
7. checkpoint truncation/reorder is detected.

Acceptance: model checked for the stated bounds; assumptions and limits published.

### C. Conformance and interoperability

Inputs: `verification/conformance-vectors.md` (provenance, collection, summary,
policy, negative cases).

Deliverables:

1. versioned JSON Schemas for ACA, EvidenceCollection, EvidenceSummary,
   EvidencePolicy, Permit references, and LandingReceipt;
2. a conformance runner/fixture set independent of the Change Harness code;
3. at least one external producer and one external consumer:
   - producer candidate: Chainloop trace, Skylos done receipt, an agent hook, or
     a CI evidence bundle;
   - consumer candidate: an independent verifier or a deployment-side policy
     check;
4. a published mapping to in-toto/SLSA/Sigstore/CycloneDX/SPDX/Git AI;
5. a document stating what is **not** interoperable (messageSignature profile,
   deferred standards).

Acceptance: external producer/consumer passes the positive vectors and rejects
the negative vectors; no custom envelope is required for interoperability.

### D. Adversarial benchmark

Corpus (minimum): forged CI check, workflow self-edit, deleted/skipped tests,
rebase/squash, stale base, replay, permit tampering, evidence tampering,
reviewer collusion/duplicate seat, prompt-injection-in-repo, dependency
hallucination, redaction failure, batch partial landing.

Baselines: GitHub rulesets + merge queue, required checks, cosign/Sigstore,
Chainloop/Witness evidence, Skylos PR gate, PR-Agent/OpenQodex review. Use
documented versions and reproducible fixtures.

Metrics: false allow, false deny, INCOMPLETE rate, time-to-decision, evidence
completeness, reproducible replay success, human comprehension time. Publish the
method and raw results; do not publish only a headline score.

Acceptance: an external team can reproduce the benchmark and get the same
verdicts within a documented tolerance.

### E. Standards and neutral home

1. Publish the ACA predicate and evidence-policy profile as a draft in a neutral
   venue (in-toto/SLSA working group, OpenSSF, or a new profile repository).
2. Keep the local `change-harness.dev` namespace as a versioned draft until the
   neutral home accepts it (D6).
3. Map claims only at the `uses/aligns/partial` levels until a conformance
   program exists.
4. Record every external review/benchmark/standard response as evidence, not
   marketing copy.

Acceptance: a public draft, at least one external reviewer, and an explicit
decision on the neutral home (D6) and first producer/consumer (D8).

## 3. Sequencing

| Phase | Work | Gate |
|---|---|---|
| 1 | Independent review of ADR 0045–0048 + core pages | no unresolved P0 |
| 2 | Schema + conformance vectors + first external adapter | producer/consumer passes |
| 3 | Formal model of landing/root/ledger | properties checked, limits published |
| 4 | Adversarial benchmark vs baselines | reproducible public results |
| 5 | Standards draft + neutral home | external review + decision |

The design docs are the source; this plan does not authorize code changes.

## 4. Current status (2026-12-11)

- Design audit: complete at design level; PR #786 is merged. The
  [design contract](../design-contract.md) now synthesizes the product,
  architecture, and module decisions.
- Decision register: 43 decided, 4 recommended (D6 ACA home, D8 first external
  producer/consumer, D16 managed/BYOK assurance, D38 reviewer setup), 0 open,
  3 deferred, 1 blocked-on-root.
- Conformance vectors: ledger-event signature has a cross-language vector; no
  external producer/consumer implementation yet.
- Independent review/formal model/benchmark: a bounded executable
  landing/permit/ledger model exists; TLA+/independent review and benchmark are
  not started.
- Standards claim level: `uses/aligns/partial` only; no `conforms`.

## 5. Non-goals

- Building the implementation in this workstream.
- Claiming certification, conformance, or industry leadership before the gates.
- Replacing implementation owners or CI/release owners.
- Adding a new platform dependency to satisfy a benchmark.

## 6. References

- [Design audit v2](../../reports/audits/2026-12-10-design-page-audit-v2.md)
- [Conformance vectors](../verification/conformance-vectors.md)
- [Standards claim register](standards-claim-register.md)
- [Design decision register](design-decision-register.md)
- [Authority philosophy](authority-philosophy.md)
- [External design register](external-design-register.md)
