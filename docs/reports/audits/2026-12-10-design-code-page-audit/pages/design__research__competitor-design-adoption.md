# Page audit: docs/design/research/competitor-design-adoption.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: research/target (reviewed target design; not current enforcement; base `origin/main` at `eb34c6e`)
Audit state: design-judged
Doc reader: batch4-target-1 (Design Evaluator)
Code verifier: read-only evidence at base; no tests executed
Target labeling: correct — §Status says "reviewed target design, not current enforcement"; the page is a design/research synthesis, not an implementation claim.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **reviewed target design**, 2026-12-10. Not current enforcement. Base: `origin/main` at `eb34c6e`." (L3-4) | status/provenance | target | The page is a new design page; ADR 0045/0048 are Proposed/none; no observe/trace code exists. | verified | Correct target label. |
| C02 | "The exact-tree, role-separated, human-root admission model remains the product's moat. None of the three competitors has it." (L15-16) | product verdict | research | External competitor teardown (`docs/reports/audits/2026-12-10-competitor-teardown.md`) is the source; not independently re-verified in this audit. | external | Research claim; keep the teardown as the evidence artifact. |
| C03 | Five design gaps: first value too far; evidence capture missing at agent boundary; decision not a first-class replayable object; policy author has no local loop; standards story incomplete. (L17-33) | problem | target | Each gap is plausible against base: no `ch trace/observe/demo`, no `ch policy` loop, OPA is shadow-only (`docs/design/research/upstream-adoption.md`), and the current receipt is not a per-check decision object. | partial | The gaps are design hypotheses; the page presents them as reviewed conclusions. |
| C04 | "borrow the adoption surface, not the scope. Chainloop's provenance, AGT's policy/identity vocabulary, and Skylos' developer experience are inputs. Change Harness stays the authorization layer for the exact tree." (L34-36) | design principle | target | Consistent with ADR 0003/0011 (reuse proven primitives; third-party integrations are adapters) and the observe/enforce split in ADR 0045. | verified | Correct boundary; no vendor becomes authority. |
| C05 | Two modes: observe (unsigned in-toto + local observation receipt; no permit; no account/App/root) and enforce (signed evidence bundle/permit/exact-tree/quorum; merge yes). (L38-47) | authority/design | target | ADR 0045 (Proposed) defines the same observe/enforce split; no code implements `ch observe` or the local observation receipt. | not-applicable | Target-only; correctly not implemented. |
| C06 | "observe ... never consumes a permit"; "incomplete is never displayed as pass"; "enforce is the only mode that can produce a permit"; distinct schemas/commands; enforce never reads unsigned local artifacts/commit trailers/hooks/`.git/change-harness/`; forged local PASS denied by test; receipts state coverage. (L48-63) | authority/behavior | target | No observe/enforce implementation; ADR 0045 states the same rules; current receipt schema has no coverage fields. | not-applicable | Target-only; the security separation is well specified but unbuilt. |
| C07 | Source reuse register and exact decisions: Chainloop/Skylos/Bernstein/git-ai Apache-2.0; AGT MIT; Cordum BUSL-1.1 design-only; copied files retain headers, are listed in `integrations/<name>.json` and the pin registry, and carry a modification note; C0 copy needs an ADR and root approval. (L68-119) | license/process | target | `integrations/` contains 20 JSON entries (including `open-code-review.json`); ADR 0011 requires the registry/manifest; the external licenses are not re-verified here. | partial | Correct license guardrails; Cordum design-only is the critical constraint. |
| C08 | Standards/provenance sources: TUF model only (no runtime or spec prose copying without legal review); Tekton Chains model only (no K8s/Tekton dependency); in-toto Witness model/interface; `artifactsFrom`/step graph not implemented in v0.1. (L120-126) | dependency/standards | target | ADR 0046/0047/0048 are Proposed/none; no TUF/Tekton/Witness runtime dependency in the repo; DSSE/in-toto primitives exist. | verified | Correct scope; dependencies are target only. |
| C09 | "No copy into a C0 path without an ADR and root approval ... Prefer an adapter over a fork ... Vendor only small, stable, license-compatible primitives ... No vendor is a trust root." (L128-139) | authority/process | target | ADR 0011's integration registry and ADR 0003's reuse rule align; no vendored competitor code found. | verified | Correct; implementation must follow the registry/pin process. |
| C10 | `TraceProvider` contract: install/uninstall hooks, session events, capabilities; missing transcript => incomplete; redaction metadata/version; commit trailer session IDs; hooks degrade only when the tool is unavailable. (L143-164) | interface/design | target | No `TraceProvider`, `TraceSession`, or `SessionMaterial` in `src/change_harness`; no agent-session capture code. | not-applicable | Target-only. |
| C11 | Split objects: EvidenceEnvelope (collector/verifier), ReviewAttestation (seat key), ACA (observation), Permit (authorizes merge), DecisionReceipt (records decision), LandingReceipt (records landing); only Permit authorizes; receipts name detached bundles and never embed a signature. (L166-224) | authority/schema | target | Current schemas: `attestation`, `evidence-bundle`, `merge-permit`, `receipt`; no `DecisionReceipt`, `LandingReceipt`, `EvidenceEnvelope`, or ACA. ADR 0020 already requires empty embedded signatures and a detached permit bundle. | not-applicable | Target-only; the object model overlaps existing receipt/permit/attestation and needs reconciliation. |
| C12 | `DecisionReceipt` shape: schema `change-harness.decision/v1`, mode observe/enforce, coverage executed/observed/unobserved and verified/claimed/unverified, checks with pass/fail/incomplete, evidence trust levels, identity, root manifest/epoch/checkpoint, verifier provenance/evidence collection digests, permit/ledger, nonce, verdict, `signatures: []`, `authorizes_merge: false`. (L180-224) | schema | target | No such schema; current `receipt.schema.json` is a merge receipt with `signatures` const `[]` and `permit_bundle_digest`, not this decision object. | not-applicable | Target-only; this is a new object, not an update to the current receipt. |
| C13 | ACA pre-merge/landing post-merge: subject result tree + diff manifest; materials base/head/policy/gates/trust root/agent trace/tests; provider/gateway/framework/self-reported provenance ladder; Git AI notes observed; MCP servers recorded by digest or unobserved; Sigstore bundle v0.3 over DSSE PAE or bare DSSE; redaction failure incomplete. (L226-281) | schema/security | target | DSSE/PAE and keyless `messageSignature` exist (`evidence/dsse.py:64`, `verification/keyless.py:76`); no ACA schema or Git AI/MCP capture. | not-applicable | Target-only; the signing-envelope statement matches the current keyless parser. |
| C14 | `EvidencePort`; declared trust level is a claim, not a result; the verifier derives raw/provenance/verified from a signature/registered identity/trust root; unsigned third-party receipts are raw and never count toward quorum. (L283-299) | interface/authority | target | No `EvidencePort`/adapter collection; current evidence trust is not modeled this way. | not-applicable | Target-only; this is a prerequisite for the ACA/receipt object model. |
| C15 | Policy developer loop `ch policy init` / `lint` / `eval` / `test`; "OPA is the enforce authority; a simple YAML default policy is the first-run experience"; generate schema/validator from one source. (L301-312) | interface/authority | target | `ch` has no `policy` subcommand; OPA is shadow-only (`docs/design/research/upstream-adoption.md`); `ch doctor` exists. | not-applicable | Target-only; OPA authority is also target, not current. |

## Dependency findings

- **The design is broad and mostly unbuilt.** There is no `ch trace`, `ch observe`, `ch demo`, or `ch policy` CLI; no `TraceProvider`, `EvidencePort`, `LandingPort`, `DecisionReceipt`, `LandingReceipt`, or ACA schema; no Git AI/MCP capture. The only current pieces are DSSE/PAE, in-toto helpers, the command reviewer adapter, the OCR integration, the receipt/permit/attestation schemas, and the integrations registry.
- **ADR dependencies are all Proposed/none.** ADR 0045 (observe/enforce), ADR 0046 (root lifecycle), ADR 0047 (verifier provenance), ADR 0048 (evidence collection), and `docs/design/admission/landing-authority.md` are target designs, not accepted implementations. The page references them as the design frame, which is correct, but the first implementation slice cannot be enforce-mode.
- **Object model needs reconciliation.** The page proposes `DecisionReceipt`/`EvidenceEnvelope`/`ACA`/`LandingReceipt` on top of the existing `receipt`/`permit`/`attestation` schemas. ADR 0020 already defines the receipt as a merge receipt that names a detached permit signature; the new `DecisionReceipt` is a different object. Without an explicit mapping, implementers will either duplicate or conflict with ADR 0020/0047/0048.
- **License/attribution guardrails are correct but external.** Cordum is BUSL-1.1 design-only; Chainloop/Skylos/Bernstein/git-ai are Apache-2.0; AGT is MIT. The repo's `integrations/` registry is the right place to record copies, but the external license facts were not re-read; keep the teardown/pin registry as evidence.
- **The "first value" gap is real but large.** The P0 list contains six sizeable items: local trace, `ch demo`, `ch onboard --tier shadow`, `ch doctor`, policy loop, and hook installer. `ch doctor` exists; the others do not. The page's P0 is not a single slice.
- **Open decisions are unresolved.** Nine open decisions include the ACA namespace, one-bundle vs split objects, adapter-first vs ports, ledger anchor, observe receipt signing, root lifecycle, author-agnostic default, permit constraints, and first external producer/consumer. These are architecture decisions, not implementation details.
- **No contradiction with current authority.** The page repeatedly says observe is not enforce, no vendor is a trust root, and no local evidence is a permit. Current code does not claim otherwise. The risk is scope/object duplication, not an authority overclaim.
- **`root/gates.lock` is invalid YAML** (`:35-41`), which blocks the C0/pin path any copied code or new schema would need.

## Scorecard

Scale: 1 (poor/absent) to 5 (strong/ready).

| Dimension | Score | Rationale |
|---|---|---|
| Problem validity | 4 | The adoption gaps (first value, agent-session capture, decision UX, policy loop, standards) are plausible and grounded in the teardown; the "moat" claim is external. |
| Authority/security fit | 4 | Observe/enforce separation, no vendor trust root, receipt-is-not-permit, and detached signatures are strong; the new object model needs reconciliation with ADR 0020/0045/0047/0048. |
| Advancedness | 5 | Very advanced: ACA, coverage, provenance ladder, split objects, policy loop, standards register. |
| Dependency readiness | 1 | Almost everything is target-only; the ADR/design dependencies are Proposed/none; no trace/evidence/landing/decision objects. |
| Operability | 2 | Sixteen priorities and nine open decisions; the first slice is not bounded; no single owner/roadmap artifact yet. |
| Alternatives | 4 | Source-reuse decisions, "what not to borrow", license guardrails, and adapter-first guidance are strong. |
| Cost/benefit | 2 | High cost and diffuse benefit; without decomposition the work risks scope creep and duplicate objects. |

## Recommendation

**redesign** (decompose before implementation).

Prerequisites:

1. Split the page into staged ADRs/slices: (a) object model reconciliation with ADR 0020/0045/0047/0048, (b) observe mode + local trace, (c) policy loop, (d) hooks/adapters, (e) enforce-mode landing/provenance.
2. Decide the object model first: keep the current merge receipt and add `DecisionReceipt` as a distinct object, or extend the current receipt; map `EvidenceEnvelope`/`ACA`/`LandingReceipt` to existing schemas and ADR 0047/0048.
3. Approve ADR 0045/0046/0047/0048 and the landing-authority design before any enforce-mode slice; implement only observe mode until then.
4. Start with the smallest P0 slice: `ch trace init --local` + `ch observe` + receipt/coverage schema + forged-local-PASS negative test; do not start with six parallel P0 items.
5. Keep the license/attribution register and the "no vendor trust root" rule; record Cordum as design-only.
6. Repair `root/gates.lock` before any C0 copy or pin change.

## Architecture Review packet (proposed)

- Packet: **AR-B4T1-06** (proposed; not filed in `decisions/architecture-review.md`)
- Pages/claims: `docs/design/research/competitor-design-adoption.md` C05-C06, C10-C15.
- Decision requested: Approve a decomposition into staged ADRs/slices and reconcile the proposed decision/evidence/ACA/landing objects with the existing receipt/permit/attestation model; approve only the observe-mode first slice for implementation.
- Audit recommendation: redesign (decompose and reconcile), then implement-later for the observe-mode slice.
- Prerequisites: ADR 0045/0046/0047/0048 acceptance; object-model map; P0 slice scope; license/pin register; valid `gates.lock`; negative forged-local-PASS test.
- Owner decision: yes (object model, standards/namespace, and enforce-mode authority).
- Evidence: `docs/design/research/competitor-design-adoption.md:3-4,15-36,38-63,68-139,143-312`; `docs/design/research/upstream-adoption.md` (OPA shadow-only); `docs/design/admission/landing-authority.md:3-35`; `docs/design/verification/evidence-collection.md:1-6`; `docs/design/authority/root-manifest-lifecycle.md:1-6`; `spec/admission/schemas/receipt.schema.json`; `src/change_harness/evidence/dsse.py:64`; `src/change_harness/verification/keyless.py:76`; `src/change_harness/review/reviewers.py:333,481`; `integrations/`; `root/gates.lock:35-41`.
