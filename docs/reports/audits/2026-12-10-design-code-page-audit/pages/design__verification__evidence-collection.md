# Page audit: docs/design/verification/evidence-collection.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (enforce-mode only; ADR 0048 is Proposed and the page says it is not a current implementation claim)
Audit state: design-judged
Doc reader: Kilo (batch4-target-3)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: explicit and correct. The header says "Status: **target design**,
2026-12-10", "**enforce-mode only**", and "It is not a current implementation
claim" (L3-6). The current/target boundary is repeated at L263-271. Observe mode
is explicitly excluded (L38-40). The page does not present EvidenceCollection,
EvidencePolicy, functionary mapping, or Rego deny as current.

Code evidence is read at base `2420fd8`; the working tree is `c632d80`.
Post-base changes are noted only where they move a dependency.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **target design**, 2026-12-10. ... It is **enforce-mode only** ... It is not a current implementation claim." (L3-6) | status | target | Same page L3-6, L263-271; `docs/adr/status.json` 0048 (Proposed, implementation `none`, scope `target`); `docs/adr/0048-evidence-collection.md:3,85-92`. | verified | Correct target label. |
| C02 | "Evidence is currently a pile of files with no common contract: test reports, reviewer attestations, scan receipts, agent traces, policy decisions, and vendor findings. ... it is unclear which evidence types a risk class requires; a signed vendor finding is mistaken for a verified fact; a missing/expired/duplicate collection looks like a clean pass; evidence from different trees can be mixed; offline verification cannot distinguish 'not observed' from 'nothing happened'." (L20-29) | problem/current gap | current | `spec/admission/schemas/evidence-bundle.schema.json:7-45` is a flat bundle, not a collection contract; no evidence-collection/evidence-policy schema under `spec/admission/schemas/`; no collection module under `src/change_harness/evidence/`; the permit binds only `evidence_bundle_digest` (`merge-permit.schema.json:24`). | verified | The gap description is accurate at base. Existing DSSE/in-toto/JUnit primitives are producers, not the collection contract. |
| C03 | "Observe: raw DSSE/in-toto envelopes, local trace/receipts, no EvidenceCollection, no EvidencePolicy, no Rego, no permit. ... Enforce: a thin collection manifest over existing signed envelopes ... The collection does not create a second PKI, policy engine, or evidence warehouse." (L38-43) | mode boundary | target | Page L38-43; `docs/adr/0045-local-first-evidence-observation.md` (observe/enforce split); no collection/policy implementation exists. | not-applicable | Target mode split is coherent; neither mode's collection exists. |
| C04 | "The evidence requirements must reuse the existing signed policy bundle and the root/seat/verifier identity registry; do not create a parallel policy digest or PKI." (L49-51) | authority/reuse | target | Page L49-51; the existing policy bundle is a path map (`spec/admission/schemas/policy-profile.schema.json:5-64`); a seat registry exists (`src/change_harness/custody/registry.py:1-25`; `root/seat-registry.example.json:1-20`); no evidence-policy profile or functionary map exists. | not-applicable | Reuse direction is correct, but the policy schema cannot carry the EvidencePolicy fields yet. |
| C05 | EvidenceCollection schema: `schema`, repo/change_ref, base/head commits and trees, candidate_tree or null, policy id/version/digest/engine/epoch, root_manifest_digest/epoch/checkpoint_seq, coverage executed/observed/unobserved/reasons, items with kind/type/digest/signer/subject/trust/coverage/expires/nonce/epoch, and `collection_digest` over the full canonical collection (L70-98). | schema/data contract | target | Page L70-98. No `evidence-collection` schema or collection module was found; the nearest current object is the evidence bundle (`evidence-bundle.schema.json:7-45`), which has no collection digest, item list, per-item trust, or candidate-tree binding. | not-found | Target only. No collection schema, canonicalizer, or digest binding exists. |
| C06 | Canonicalization is JCS over the full collection including the header; items ordered by `(kind, type, signer.key_id, digest)`; dedupe by digest before hashing; per-item subject binds base/head/head_tree/candidate_tree/policy; `candidate_tree: null` is observation-only; trust is verifier-derived `raw`/`provenance`/`verified`; duplicates conflict unless policy defines multiplicity; empty collection is INCOMPLETE; unsigned collection is observation (L102-123). | canonicalization/coverage | target | Page L102-123. No collection/canonicalizer/trust ladder exists; current bundle subject is base/head/tree/patch digest (`evidence-bundle.schema.json:15-38`) and has no per-item trust enum. | not-found | Target only. This is the core collection contract. |
| C07 | EvidencePolicy is a signed, expiring profile inside the existing policy bundle, with id/version/issued_at/expires/audience/root_manifest_digest/epoch, policy-role signer key ids, per-stage required types/functionaries/Rego modules, and artifact bindings; expired/wrong-audience or unlisted-key policies fail; Rego is strict-builtin-errors; policy changes are C0/policy-digest changes (L127-169). | policy/authority | target | Page L127-169. `policy-profile.schema.json:5-64` is a path-to-risk map with no issued_at/expires/audience/root-manifest/epoch/functionary/required-type/Rego fields; OPA is a shadow implementation, not authority (`policies/parity/README.md:3-22`; `upstream/pins.yaml:32-52`). | not-found | Target only. The existing policy schema and OPA authority cannot carry this profile. |
| C08 | Verification pipeline: verify each envelope signature/certificate chain; map signer to functionary (unlisted => raw); check freshness/nonce/epoch/root manifest; check per-item subject binding and collection artifact consistency; evaluate Rego with strict-builtin-errors; check required types/coverage/multiplicity; produce an EvidenceSummary; bind collection digest into DecisionReceipt and Permit (L173-183). | verification/authority | target | Page L173-183. No collection pipeline or EvidenceSummary exists; the current verifier checks a bundle and permit, not a collection/functionary/Rego sequence; no DecisionReceipt type exists. | not-found | Target only. The current verifier is a bundle/permit verifier, not the collection pipeline. |
| C09 | A collector is a small port, not a trust root: `collect`, `sign`, `store`, `query`, `capabilities`; collectors may wrap Witness/Chainloop/Skylos/git-ai/PR-Agent/OpenQodex/OPA/cosign/SLSA/SBOM/native scripts; unsigned output is `raw` and excluded from enforce (L187-202). | trust boundary | target | Page L187-202; no collector engine or collector port exists; `src/change_harness/evidence/` contains pure DSSE/in-toto/artifact/JUnit primitives (`artifact.py`, `canonical.py`, `dsse.py`, `intoto.py`, `junit.py`, `test_manifest.py`). | verified | The design correctly refuses collector authority; no collector implementation exists to violate it. |
| C10 | Witness mapping is conceptual, not wire-compatible: attestation collection -> items; policy -> EvidencePolicy; functionary mapping -> policy functionaries; `artifactsFrom`/step graph is **not implemented** in v0.1; Rego deny and policy expiry are adapted; timestamp authorities are target (L204-214). | dependency/scope | target | Page L204-214; no Witness package/import in `src/`, `pyproject.toml`, or workflows; no step graph. | verified | Correct non-dependency. The design keeps per-item subject binding as the v0.1 substitute. |
| C11 | Store collections in CAS/OCI; the ledger/receipt carries `{uri, digest, media_type, retention_class}`; retention has an audit floor; offline verification needs collection, policy, root manifest + revocation set, keys/roots, landing object, and trusted time/checkpoint; stale/unknown time or missing revocation data => INCOMPLETE; graph storage is optional (L218-228). | storage/offline | target | Page L218-228. No CAS/OCI store, pointer schema, retention floor, or collection-aware offline verifier was found; the ledger checkpoint is a record checkpoint (`ledger.py:26,324-395`), not an evidence/collection pointer. | not-found | Target only. The storage backend and trusted-time input are unresolved (L277-281). |
| C12 | Integration: DecisionReceipt carries `evidence_collection_digest`, per-check `evidence_digest`, `root_manifest_digest`, `epoch`, `checkpoint_seq`, and coverage; Permit references the collection/evidence digest and is not issued for INCOMPLETE; verifier provenance is a required item; root lifecycle invalidates old evidence; landing authority binds candidate/landing tree; ACA is observation, not authority (L232-244). | schema/integration | target | Page L232-244. `merge-permit.schema.json:7,24-30` has `evidence_bundle_digest`/`epoch` but no collection/root manifest/checkpoint/provenance; `receipt.schema.json:7,20` has optional `evidence_bundle_digest`, not a DecisionReceipt/ACA; no collection digest in the ledger event schema (`ledger-event.schema.json:8-42`). | not-applicable | Target only. The current permit binds a bundle digest, a useful foundation but not the claimed collection/policy contract. |
| C13 | Failure modes: required type missing => INCOMPLETE; policy expired/unsigned/wrong audience/epoch => refused; unlisted signer => raw/excluded; invalid signature => refused; tree/policy mismatch => re-collect; duplicate/conflicting => INCOMPLETE; expired evidence/stale checkpoint => INCOMPLETE; Rego deny => BLOCKED; Rego error/undefined => BLOCKED; raw item in enforce => refused; collector unavailable => INCOMPLETE; missing revocation/trusted time => INCOMPLETE (L250-261). | failure behavior | target | Page L250-261. The current evidence bundle has an INCOMPLETE verdict enum and failure reasons, but not collection-level coverage/functionary/Rego failure modes; no collection implementation. | not-applicable | Target-only failure matrix. The fail-closed direction matches the existing verifier, but the objects do not exist. |
| C14 | "Current: evidence is a set of artifacts; third-party receipts are consumed without a uniform trust ladder; no signed EvidencePolicy/functionary map; no collection digest in the permit." / "Target: EvidenceCollection/EvidencePolicy (enforce only), functionary mapping, Rego deny, freshness/coverage, offline verification, collection digest in DecisionReceipt/Permit/ledger." (L263-271) | status | current/target | Same page L263-271; schemas above; no collection/policy module; permit binds only `evidence_bundle_digest`. | verified | Correct current/target split. |
| C15 | Open questions: where EvidencePolicy lives; CAS/OCI vs graph storage; per-type multiplicity; vendor trust-ladder rules; retention/expiry and offline staleness; whether to add a step graph (L273-281). | open design questions | target | Page L273-281; ADR 0048 remains Proposed (`docs/adr/status.json` 0048). No owner decision resolves them. | not-applicable | Unresolved design inputs; a deferral reason. |

## Findings

- The page is correctly labeled target/enforce-only. No EvidenceCollection,
  EvidencePolicy, functionary map, collection digest, or Rego authority exists
  at base. The current/target split is honest.
- C05/C06: no collection schema or module exists. The nearest artifact is the
  flat evidence bundle (`evidence-bundle.schema.json:7-45`), which has
  `subject.base_sha/head_sha/tree_sha/patch_digest` but no candidate-tree
  binding, item list, per-item trust, collection coverage, or collection
  digest. The page's JCS full-collection digest has no current counterpart.
- C07: the policy profile is a path-to-risk map. It has no `issued_at`,
  `expires`, `audience`, `root_manifest_digest`, `epoch`, required-type,
  functionary, or Rego fields. The root/trust policy signature is a different
  object. "Inside the existing policy bundle" requires a schema and signing
  expansion, not just a new module.
- C07/C08: OPA is a shadow/parity implementation. `policies/parity/README.md:3-22`
  says the Python classifier remains the gate and an authority switch needs a
  signed/pinned bundle, rollback path, and conformance window;
  `upstream/pins.yaml:32-52` marks OPA `experimental`, `trusted_path: false`.
  EvidencePolicy Rego authority is target only.
- C08/C12: the current permit binds `evidence_bundle_digest`
  (`merge-permit.schema.json:24`), and the receipt has optional
  `evidence_bundle_digest` (`receipt.schema.json:20`), but there is no
  collection digest, root manifest/checkpoint binding, per-check evidence
  digest, or DecisionReceipt/ACA. The current objects are a bundle-based
  foundation, not the collection contract.
- C09: the collectors-as-untrusted-ports boundary is sound and consistent with
  the existing pure DSSE/in-toto/JUnit primitives. The current primitives
  (`src/change_harness/evidence/dsse.py:64`, `intoto.py`, `junit.py`) are
  reusable building blocks; `verification/keyless.py` already targets Sigstore
  bundle v0.3 and a `messageSignature` over PAE. These reduce implementation
  risk but are not the collection/policy contract.
- C11: no CAS/OCI pointer, retention floor, or collection-aware offline
  verification exists. The ledger's existing checkpoint is a record-set
  checkpoint, not an evidence collection checkpoint; it cannot substitute for
  the page's trusted-time input.
- The dependency cluster is wide: ADR 0045 (landing/observe), ADR 0046 (root
  lifecycle), ADR 0047 (verifier provenance), ADR 0048 acceptance, a policy
  schema expansion, a functionary map, OPA authority, and a storage backend.
  This is not a single-page implementation.
- Target claims correctly not implemented (not stale): C05-C08, C11-C13. The
  absence is explicitly disclaimed by the page.

## Dependencies and blockers

- ADR 0048 acceptance and a decision on whether EvidencePolicy lives in the
  existing policy bundle or a separate signed profile.
- ADR 0045 (landing authority/observe-enforce), ADR 0046 (RootManifest/
  checkpoint), and ADR 0047 (verifier provenance). All are Proposed or target.
- A policy-profile schema expansion (identity/audience/expiry/epoch/
  functionary/required-type/Rego) and a policy-role signature path.
- A functionary map derived from the root/seat/verifier registry; no second PKI.
- OPA/Rego authority switch: signed/pinned bundle, rollback, conformance
  window. OPA is currently shadow/experimental.
- CAS/OCI storage, pointer schema, retention floor, and trusted time/checkpoint
  for offline verification.
- Permit/ledger/DecisionReceipt schema changes for collection/policy/
  functionary digests.
- Root/C0 gates and #672; no v0.1 authority change. The base
  `root/gates.lock` also has committed conflict markers (`git show
  2420fd8:root/gates.lock:35-41`), which affects any trusted policy/root input.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | The gap between a pile of artifacts and a signed, functionary-mapped, coverage-aware collection is real; missing evidence and signed vendor claims are genuine failure modes. |
| Authority/security fit | strong | Reusing the existing registry, root manifest, policy bundle, permit/ledger, and collector-as-producer boundary is the right shape. The policy/functionary/Rego details are not accepted. |
| Advancedness | strong | Collection-as-manifest, per-item subject binding, functionary ladder, fail-closed Rego, coverage/multiplicity, and offline pointer model are advanced and coherent. |
| Dependency readiness | very weak | ADR 0045/0046/0047/0048, a policy schema change, functionary registry, OPA authority, and storage backend are all missing. |
| Operability | weak | No collection, policy, functionary map, storage, or offline verifier exists; only bundle/attestation primitives do. |
| Alternatives | adequate | Flat artifact list, collector-decides-trust, Witness-as-authority, and unsigned-receipts-as-verified are rejected with sound reasons. |
| Cost/benefit | moderate | The benefit is a real trust ladder for third-party evidence; the cost is a new contract across policy, permit, ledger, storage, and verification, and it is not a v0.1 authority change. |

## Proposed disposition

- `recommendation`: **defer** (Proposed target; do not implement or cite as an
  authority until the collection/policy contract, functionary map, policy
  schema, OPA authority, and root/C0 gates are accepted).
- `drift_type`: `valid-unimplemented` target; no contradiction with current
  authority because the page explicitly disclaims implementation.
- `repair_target`: design and implementation; the design page is coherent but
  its open questions and schema dependencies must be resolved first.
- `owner_decision`: yes for accepting the EvidenceCollection/EvidencePolicy
  contract, the policy-schema expansion, the OPA authority switch, and the
  storage/offline-time model.
- Prerequisites: (a) accept or narrow ADR 0048; (b) decide whether EvidencePolicy
  lives in the existing policy bundle or a separate signed profile; (c) add
  collection/policy/functionary schemas and permit/ledger/DecisionReceipt
  digests; (d) derive the functionary map from the root/seat/verifier registry;
  (e) decide CAS/OCI vs graph storage and the offline trusted-time/revocation
  inputs; (f) accept ADR 0045/0046/0047; (g) complete the root/C0 and review
  gates; (h) decide per-type multiplicity, retention, and vendor trust-ladder
  rules; (i) repair the base `gates.lock` before using it as a trusted input.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-06.
- **Pages/claims**: `design/verification/evidence-collection` C05-C08, C11-C12;
  related `adr/0048` C03-C11/C14, `adr/0045`, `adr/0046`, `adr/0047`,
  `design/admission/landing-authority`,
  `spec/admission/schemas/policy-profile.schema.json`,
  `spec/admission/schemas/merge-permit.schema.json`,
  `spec/admission/schemas/receipt.schema.json`,
  `policies/parity/README.md`, `upstream/pins.yaml`.
- **Decision requested**: Accept the EvidenceCollection/EvidencePolicy target
  as the enforce-mode evidence contract, narrow it, or defer the whole cluster?
- **Options**:
  - A. Defer until ADR 0048 is accepted and ADR 0045/0046/0047 plus the policy
    schema/functionary/OPA/storage dependencies exist.
  - B. Accept the contract and implement in phases: collection schema/digest,
    then functionary map, then Rego authority, then storage/offline verification.
  - C. Narrow to a collection manifest over the existing bundle (no Rego
    authority, no new policy profile) and defer the rest.
- **Evidence**: C05/C06 no collection; C07 policy schema cannot carry
  EvidencePolicy; C07/C08 OPA shadow; C11 no storage/trusted time; C12 permit/
  receipt/ledger lack collection fields; ADR 0048 Proposed.
- **Recommendation (proposed)**: A, with C as the only allowed first slice if
  the owner wants a collection manifest before the full contract; do not
  promote OPA to authority without the signed bundle/rollback.
- **Decision owner**: owner + architecture/security/standards review; owner
  sign-off for the policy/OPA authority and storage model.
