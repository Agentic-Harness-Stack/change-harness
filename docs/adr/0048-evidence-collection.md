# ADR 0048: Evidence collection is a signed policy over functionary-mapped attestations

- Status: Proposed, **Target**, 2026-12-10.
- Related: ADR 0011 (third-party integrations), ADR 0020 (receipt trust model),
  ADR 0045 (local-first evidence), ADR 0046 (root lifecycle), ADR 0047
  (verifier provenance).
- Source: [TUF/Tekton/Witness teardown](../reports/audits/2026-12-10-tuf-tekton-witness-teardown.md),
  [evidence collection design](../design/verification/evidence-collection.md).

## Context

Evidence is currently a set of artifacts rather than a contract. There is no
uniform way to say which evidence types a risk class requires, which signer is a
trusted functionary, whether evidence is fresh, or whether all items describe
the same landing object. A signed vendor finding can be mistaken for a verified
fact, and missing evidence can look like a pass.

Witness provides the proven pattern: a signed attestation collection, a signed
policy with public keys/roots/timestamp authorities, step-to-functionary
mapping, artifact consistency across steps (`artifactsFrom`), Rego `deny`
policies, and policy expiry.

## Decision

1. **Enforce mode only.** Observe uses raw DSSE/in-toto envelopes and local
   trace; it does not require an EvidenceCollection/EvidencePolicy/Rego and
   never produces a permit.
2. **Evidence is a thin raw EvidenceCollection plus a verifier Summary.** The
   collection is an ordered, JCS-canonical, digest-bound manifest over raw
   evidence envelopes; the digest covers header + canonically sorted items +
   conflicts but excludes `collection_digest`, `trust`, and summary fields. The verifier emits a
   separate signed EvidenceSummary with per-item trust/coverage and the
   aggregate verdict.
3. **Policy is a signed, expiring profile inside the existing policy bundle.**
   It declares id/version/issued_at/expires/audience/root manifest/epoch,
   required types, functionaries, digest-bound Rego rules, and artifact
   bindings. It references the root/seat/verifier registry; no second PKI.
4. **Functionary mapping is mandatory.** A valid signature by an unlisted key is
   `claimed`, not `verified`; unsigned evidence is `raw`. Neither satisfies a
   required type. Only `verified` = signature + pinned functionary + freshness +
   per-item artifact consistency counts.
5. **All evidence binds the landing object.** Each envelope binds its own
   subject/materials; a collector cannot label arbitrary bytes as tree-bound.
   Cross-tree or mix-and-match evidence is refused.
6. **Rego is fail-closed.** Modules are digest-bound; strict-builtin-errors;
   error/undefined or non-empty `deny` blocks the stage.
7. **Coverage and multiplicity are explicit.** Collection-level
   executed/observed/unobserved and incomplete reasons are first-class; per-type
   min/max and all-must-pass are defined; distinct functionary keys count for
   seats; missing/expired/conflicting evidence is INCOMPLETE.
8. **Collectors are untrusted ports.** Witness/Chainloop/Skylos/git-ai/OPA/
   cosign/SBOM collectors produce evidence; the verifier derives trust. No
   collector is a trust root.
9. **Storage is pointer-based and offline-verifiable.** CAS/OCI plus a ledger
   pointer; retention classes have an audit floor; redaction happens before the
   digest, and secrets/PII never enter the ledger/receipt. Offline verification
   needs the collection, summary, policy, root manifest + revocation set,
   keys/roots, landing object, and trusted time/checkpoint; stale/unknown time
   is INCOMPLETE.
10. **Non-goals.** No collector engine, evidence warehouse/UI, scanning/analysis,
    or second policy language. Witness `artifactsFrom`/step graph is not
    implemented in v0.1; per-item subject binding is the substitute.
11. **Witness is a model, not a dependency.** Consume its DSSE collections/
    policies where useful; Change Harness owns the permit/ledger authority.

## Consequences

- Enforce mode requires a collection digest, signed policy, functionary map, and
  coverage; a permit is not issued for INCOMPLETE evidence.
- Third-party receipts gain a trust ladder; unsigned vendor claims cannot count
  toward quorum.
- DecisionReceipt/Permit/ledger gain collection/policy/evidence digests.
- Root rotation/revocation invalidates old functionaries; re-collection is
  required.
- The current evidence artifacts remain a preview until the collection/policy
  contract and trust ladder are implemented.

## Alternatives

- **Keep a flat list of artifacts.** Rejected: no required-type, functionary,
  freshness, or cross-tree checks.
- **Let the collector decide trust.** Rejected: the collector is not the trust
  root.
- **Use Witness as the authority.** Rejected: Witness verifies a policy but does
  not authorize a Change Harness landing; the permit/ledger remain authoritative.
- **Treat unsigned receipts as verified.** Rejected: no identity/functionary
  binding; raw only.

## Review record

This is a design decision, not an implementation claim. It does not enable R1+
or change the current v0.1 authority. The 2026-12-10 four-role review (security,
distributed systems, standards, product) returned APPROVE WITH CHANGES; this
revision incorporates enforce gating, full-collection canonicalization, policy
identity/audience/epoch, registry reuse, raw-evidence exclusion, coverage/
multiplicity, retention/offline, and non-goal changes. The ADR remains Proposed
until the collection/policy contract, functionary map, and root/C0 gates are
accepted.
