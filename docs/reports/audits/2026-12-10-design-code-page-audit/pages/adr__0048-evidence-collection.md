# Page audit: docs/adr/0048-evidence-collection.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (Proposed design decision; not a current implementation claim)
Audit state: design-judged
Doc reader: Kilo (batch4-target-2)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: explicit and correct. L3 says "Proposed, **Target**, 2026-12-10"; the
Review record says "This is a design decision, not an implementation claim. It
does not enable R1+ or change the current v0.1 authority" and "remains Proposed
until the collection/policy contract, functionary map, and root/C0 gates are
accepted" (L85-92). The status index agrees: 0048 is Proposed, implementation
`none`, scope `target` (`docs/adr/status.json:493-499`). The related design page
has the same status language (`docs/design/verification/evidence-collection.md:1-6`).

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: Proposed, **Target**, 2026-12-10"; "This is a design decision, not an implementation claim"; "remains Proposed until the collection/policy contract, functionary map, and root/C0 gates are accepted." (L3, L85-92) | status | target | `docs/adr/0048-evidence-collection.md:3-8,85-92`; `docs/adr/status.json:493-499`; `docs/design/verification/evidence-collection.md:1-6`. | verified | Correctly target/Proposed. No claim that EvidenceCollection or EvidencePolicy is live. |
| C02 | "Evidence is currently a set of artifacts rather than a contract. There is no uniform way to say which evidence types a risk class requires, which signer is a trusted functionary, whether evidence is fresh, or whether all items describe the same landing object. A signed vendor finding can be mistaken for a verified fact, and missing evidence can look like a pass." (L12-16) | current gap | current | `spec/admission/schemas/` has `evidence-bundle.schema.json` but no evidence-collection/policy schema; `src/change_harness/evidence/` has artifact/DSSE/in-toto/JUnit primitives but no collection contract; `src/change_harness/verification/permit.py:157` binds only `evidence_bundle_digest`; no functionary map exists. | verified | The gap description is accurate at base. Existing bundle/attestation primitives are not the collection contract. |
| C03 | "Enforce mode only. Observe uses raw DSSE/in-toto envelopes and local trace; it does not require an EvidenceCollection/EvidencePolicy/Rego and never produces a permit." (L25-27) | mode boundary | target | `docs/design/verification/evidence-collection.md:39-46`; `docs/adr/0045-local-first-evidence-observation.md` (observe vs enforce); `docs/design/verification/evidence-collection.md:1-6` (enforce-only). | not-applicable | Target mode split is coherent; neither the observe collection nor the enforce collection exists. |
| C04 | "Evidence is a thin EvidenceCollection ... an ordered, JCS-canonical, digest-bound manifest over existing signed envelopes for one landing object; the digest covers the full collection including the header." (L28-30) | data contract | target | `docs/design/verification/evidence-collection.md:68-121` defines the target shape; no `spec` schema and no `src/change_harness/evidence/collection.py` exists; the nearest current object is `ArtifactManifest` (`src/change_harness/evidence/artifact.py:1-90`), which is not a signed-envelope collection. | not-found | Target only. No collection schema, canonicalizer, or digest binding exists. |
| C05 | "Policy is a signed, expiring profile inside the existing policy bundle. It declares id/version/issued_at/expires/audience/root manifest/epoch, required types, functionaries, digest-bound Rego rules, and artifact bindings. It references the root/seat/verifier registry; no second PKI." (L31-34) | policy/authority | target | `spec/admission/schemas/policy-profile.schema.json` has no expiry/issued_at/audience/root-manifest/epoch/functionary fields; `policies/*.policy.json` are path maps, not evidence profiles; root policy bundle signing exists for root/trust policy, not this EvidencePolicy. | not-found | Target only. The existing policy schema and signature path cannot carry the claimed profile. |
| C06 | "Functionary mapping is mandatory. A valid signature by an unlisted key is `raw` and excluded from enforce; `verified` requires signature + pinned functionary + freshness + per-item artifact consistency." (L35-37) | trust ladder | target | No functionary map or `raw`/`verified` ladder exists in `spec/admission/schemas/` or `src/change_harness/verification/`; `Attestation` has vendor/model fields but no evidence-functionary registry (`src/change_harness/verification/attestation.py:106-180`). | not-found | Target only. Reviewer identity fields are not an evidence-functionary map. |
| C07 | "All evidence binds the landing object. Each envelope binds its own subject/materials; a collector cannot label arbitrary bytes as tree-bound. Cross-tree or mix-and-match evidence is refused." (L38-40) | evidence binding | target | Current permit binds `evidence_bundle_digest` (`src/change_harness/verification/permit.py:157` at base) and receipt carries it (`receipt.py:44`); the current bundle subject is base/head/tree, not a collection landing object. ADR 0045/landing authority is the dependency. | not-applicable | Target only. Per-envelope subject binding and cross-collection refusal are not implemented; current bundle digest is not a collection digest. |
| C08 | "Rego is fail-closed. Modules are digest-bound; strict-builtin-errors; error/undefined or non-empty `deny` blocks the stage." (L41-42) | policy engine | target | `policies/parity/README.md` says OPA is a **shadow** implementation; `upstream/pins.yaml` classifies OPA as `experimental`, `trusted_path: false`; no Rego authority switch in the admission verifier. | not-applicable | Target only. OPA/Rego is a shadow/parity tool, not the admission authority. |
| C09 | "Coverage and multiplicity are explicit. Collection-level executed/observed/unobserved and incomplete reasons are first-class; per-type min/max and all-must-pass are defined; distinct functionary keys count for seats; missing/expired/conflicting evidence is INCOMPLETE." (L43-46) | coverage | target | Current `evidence-bundle.schema.json` has line/branch coverage metrics and a verdict enum with INCOMPLETE (L243-278), but not collection-level executed/observed/unobserved or per-type multiplicity; no collection object exists. | not-applicable | Partial conceptual overlap only. Collection-level coverage/multiplicity is target. |
| C10 | "Collectors are untrusted ports. Witness/Chainloop/Skylos/git-ai/OPA/cosign/SBOM collectors produce evidence; the verifier derives trust. No collector is a trust root." (L47-49) | trust boundary | target | `docs/design/verification/evidence-collection.md:39-46` (non-goals); no collector engine or trust delegation exists in code; `src/change_harness/evidence/` primitives are pure parsers/builders. | verified | The design correctly refuses collector authority. No collector implementation exists to violate it. |
| C11 | "Storage is pointer-based and offline-verifiable. CAS/OCI plus a ledger pointer; retention has an audit floor; offline verification needs the collection, policy, root manifest + revocation set, keys/roots, landing object, and trusted time/checkpoint; stale/unknown time is INCOMPLETE." (L50-53) | storage/evidence | target | `docs/design/verification/evidence-collection.md:216-236`; `docs/design/permits/ledger.md:76` mentions CAS/object store; no CAS/OCI store, pointer schema, retention floor, or offline verifier was found in `src/`. | not-found | Target only. The design page itself leaves the storage backend open (`evidence-collection.md:277`). |
| C12 | "Non-goals. No collector engine, evidence warehouse/UI, scanning/analysis, or second policy language. Witness `artifactsFrom`/step graph is not implemented in v0.1; per-item subject binding is the substitute." (L54-56) | scope | target | `docs/design/verification/evidence-collection.md:39-46,260-268`; no collector engine/warehouse/second policy module exists. | verified | Non-goals are consistent. `artifactsFrom` is explicitly deferred. |
| C13 | "Witness is a model, not a dependency. Consume its DSSE collections/policies where useful; Change Harness owns the permit/ledger authority." (L57-58) | dependency | target | No Witness package/import in `src/`, `pyproject.toml`, or workflows; `docs/design/verification/evidence-collection.md:208-213` lists Witness concepts as adapted, not vendored. | verified | Correct non-dependency. The in-tree DSSE/in-toto/JUnit primitives remain the implementation base. |
| C14 | "Enforce mode requires a collection digest, signed policy, functionary map, and coverage; a permit is not issued for INCOMPLETE evidence. ... DecisionReceipt/Permit/ledger gain collection/policy/evidence digests. ... The current evidence artifacts remain a preview until the collection/policy contract and trust ladder are implemented." (L62-70) | consequences | target | Current permit/receipt carry `evidence_bundle_digest`, not a collection/policy/functionary digest; `spec/admission/schemas/merge-permit.schema.json` has no collection/policy fields; INCOMPLETE is an enum value but not collection-driven. | not-applicable | Target only. The current permit binds a bundle digest, which is a useful foundation but not the claimed collection/policy contract. |

## Findings

- The design is coherent and deliberately conservative. It reuses the existing
  policy bundle, root/manifest/seat/verifier registry, and permit/ledger
  authority rather than creating a second PKI or policy language. It treats
  collectors as producers, not trust roots, and keeps Witness as a model. Those
  are the right boundaries.
- No EvidenceCollection contract exists. There is no `evidence-collection`
  schema under `spec/admission/schemas/`, no collection module under
  `src/change_harness/evidence/`, and no collection digest in the permit or
  ledger. The existing primitives (DSSE PAE, in-toto statement, JUnit parser,
  artifact manifest) are the raw material, not the contract.
- No EvidencePolicy exists. The current policy profile schema is a path-to-risk
  map with no expiry, issued_at, audience, root-manifest, epoch, required-type,
  functionary, or Rego fields. The root/trust policy is signed, but that is a
  different object. The ADR's claim that the policy lives "inside the existing
  policy bundle" requires a schema and signing change, not only an implementation
  module.
- The functionary ladder is absent. Reviewer attestations carry vendor/model/
  framework/context and a seat registry exists, but there is no evidence-
  functionary map that converts a signature into `raw`/`verified`. A signed
  vendor finding can still be read as evidence today, which is exactly the
  problem the ADR names.
- Rego is not authority. OPA is a shadow implementation (`policies/parity/README.md`)
  and an experimental pinned binary. The fail-closed Rego rule is target only
  until the policy authority switch is reviewed and rolled back.
- The landing-object binding is only partially anticipated. The current permit
  binds a bundle digest and a result tree, but not a collection or per-envelope
  subject. The target depends on ADR 0045 landing authority and a collection
  schema; neither exists.
- Coverage is not collection-level. The current evidence bundle has line/branch
  coverage metrics and an INCOMPLETE verdict, which is a useful start but does
  not express executed/observed/unobserved, reasons, or per-type multiplicity
  across a collection.
- Target claims correctly not implemented: EvidenceCollection, EvidencePolicy,
  functionary mapping, Rego deny, CAS/OCI storage, collection digests in
  permit/receipt/ledger, and offline verification. Missing implementation is not
  stale documentation; the page says so itself.
- The dependency cluster is wide: ADR 0045 (landing/observe), ADR 0046 (root
  lifecycle), ADR 0047 (verifier provenance), the evidence-collection design,
  the root/seat/verifier registry, OPA authority, and a storage backend. This is
  not a single-page implementation.

## Dependencies and blockers

- ADR 0045 local-first evidence/landing authority; ADR 0046 root lifecycle;
  ADR 0047 verifier-run provenance. All are Proposed target designs.
- `docs/design/verification/evidence-collection.md` is the detailed target; its
  open questions include where EvidencePolicy lives, the v0.1 storage backend,
  per-type multiplicity, vendor trust ladder, retention, and whether to add a
  step graph.
- Signed policy bundle and policy profile schema expansion (identity, audience,
  expiry, epoch, root manifest).
- Functionary registry/map derived from the root/seat/verifier registry; no
  second PKI.
- OPA/Rego authority switch with a signed bundle and rollback; OPA is currently
  shadow/experimental.
- CAS/OCI storage, pointer schema, retention floor, and trusted time/checkpoint
  for offline verification.
- Permit/ledger/receipt schema changes for collection/policy/functionary digests.
- Root/C0 gates and owner acceptance; the ADR remains Proposed until these are
  accepted. No v0.1 authority change.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | The gap between a pile of artifacts and a signed, functionary-mapped, coverage-aware collection is real; missing evidence and signed vendor claims are genuine failure modes. |
| Authority/security fit | adequate | Reusing the existing registry, root manifest, policy bundle, and permit/ledger authority is the right shape. The policy/functionary/Rego details are not implemented or accepted. |
| Advancedness | strong | The collection-as-manifest, functionary ladder, fail-closed Rego, coverage/multiplicity, and offline pointer model are advanced and coherent. |
| Dependency readiness | weak | ADR 0045/0046/0047, a policy schema change, functionary registry, OPA authority, and storage backend are all missing. |
| Operability | weak | No collection, policy, functionary map, storage, or offline verifier exists; only bundle/attestation primitives do. |
| Alternatives | adequate | Flat artifact list, collector-decides-trust, Witness-as-authority, and unsigned-receipts-as-verified are rejected with sound reasons. |
| Cost/benefit | moderate | The benefit is a real trust ladder for third-party evidence; the cost is a new contract across policy, permit, ledger, storage, and verification, and it is not a v0.1 authority change. |

## Proposed disposition

- `recommendation`: **defer** (Proposed target; do not implement or cite as an
  authority until the contract, functionary map, policy schema, and root/C0
  gates are accepted).
- `drift_type`: `valid-unimplemented` target; no contradiction with current
  authority because the page explicitly disclaims implementation.
- `repair_target`: design and implementation; the ADR itself is coherent.
- `owner_decision`: yes for accepting the EvidenceCollection/EvidencePolicy
  contract and for any change to v0.1 authority.
- Prerequisites: (a) accept or narrow the ADR 0048 contract; (b) decide whether
  EvidencePolicy lives in the existing policy bundle or a separate signed
  profile; (c) add collection/policy/functionary schemas and permit/ledger
  digests; (d) define the functionary map from the root/seat/verifier registry;
  (e) decide the storage backend and offline verification inputs; (f) accept
  ADR 0045/0046/0047 dependencies; (g) complete the root/C0 and review gates;
  (h) decide per-type multiplicity, retention, and vendor trust-ladder rules.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T2-04.
- **Pages/claims**: `adr/0048` C03-C11, C14; related `adr/0045`, `0046`,
  `0047`, `design/verification/evidence-collection`,
  `design/verification/verifier-provenance`.
- **Decision requested**: Accept the EvidenceCollection/EvidencePolicy target
  as the enforce-mode evidence contract, narrow it, or defer the whole cluster?
- **Options**:
  - A. Accept the contract and implement it in phases: collection schema/digest,
    functionary map, policy profile, coverage, then Rego authority and storage.
  - B. Narrow v0.1 to a collection digest over the existing evidence bundle plus
    functionary mapping; defer Rego, CAS/OCI, and offline verification.
  - C. Defer the cluster until ADR 0045/0046/0047 and the root/seat/verifier
    registry are accepted; keep the current preview artifacts.
- **Evidence**: no collection/policy/functionary/Rego/storage implementation;
  existing DSSE/in-toto/JUnit/artifact primitives; permit binds only a bundle
  digest; OPA is shadow/experimental; ADR 0045/0046/0047 are Proposed.
- **Recommendation (proposed)**: B first, with A's contract as the target and a
  later C0 decision for Rego/CAS/offline; do not claim enforce-mode evidence
  until the collection and functionary map are live.
- **Decision owner**: owner + architecture/security review; owner sign-off for
  any authority/policy-contract change.
