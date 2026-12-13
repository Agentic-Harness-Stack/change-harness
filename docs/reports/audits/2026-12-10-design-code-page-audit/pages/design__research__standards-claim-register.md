# Page audit: docs/design/research/standards-claim-register.md

Base: `74b3f62` (current-main page; ledger `base_sha`)
Lifecycle: research/reference (target vocabulary, not a conformance certificate)
Audit state: design-judged
Doc reader: kilo (page-first audit)
Code verifier: kilo (page-first audit)

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| S01 | "Status: research/reference … single vocabulary for standards claims … not a conformance certificate and does not grant a runtime dependency" (L3-8) | status | research | Status line; `docs/design/inventory.md:70` labels it research/reference | verified | Explicit lifecycle label. |
| S02 | Claim levels: `uses` requires "a named object/field and a verification or conformance test"; `aligns` requires a mapping; `conforms` requires published profile + independent test evidence (L12-18) | definition | design | Page-internal rule; no conflicting definition found in the linked registers | verified | This rule is the basis for S07/S11/S13/S14 below. |
| S03 | "No `conforms` claim exists today. No coverage badge (‘10/10’) is a claim." (L20) | claim policy | current | Register uses no `conforms`; `docs/design/design-contract.md:985-988` also says do not claim “conforms” before gates; `docs/design/research/competitor-design-adoption.md:353,369` repeats uses/aligns/none | verified | Consistent with sibling design docs. |
| S04 | in-toto v1 `uses`: statement/attestation envelope for evidence, verifier provenance, ACA (L26) | format/implementation | current/design | `src/change_harness/evidence/intoto.py`, `src/change_harness/intoto.py`; `spec/admission/conformance/fixtures/intoto-statement.json`; `spec/admission/conformance/README.md:48` | verified | Evidence/ACA statement shape exists; verifier-provenance predicate is target (ADR 0047). |
| S05 | DSSE `uses`: v1 interoperability uses a `dsseEnvelope` with unique `payloadType`; signatures cover PAE (L27) | format/implementation | current | `src/change_harness/evidence/dsse.py:21-24,65-72,110-119,188-198`; `spec/admission/conformance/fixtures/dsse-envelope.json`; conformance tests referenced at `spec/admission/conformance/README.md:47` | verified | Unique `application/vnd.in-toto+json`; PAE verification implemented. |
| S06 | Sigstore bundle v0.3 `uses`: container for DSSE/certificate/tlog material (L28) | format/implementation | current | `src/change_harness/verification/keyless.py:61` (`application/vnd.dev.sigstore.bundle.v0.3+json`), bundle parsing at `:69-80,196-270,318-333`; keyless tests | verified | Container use only; certificate/tlog verification explicit, as the limit says. |
| S07 | SLSA v1 `aligns / uses`: "Verifier provenance shape (buildDefinition/runDetails); ACA is change provenance" (L29) | format/implementation | current/design | No `buildDefinition`/`runDetails` in `spec/**` or `src/**`; only target design docs (`docs/design/verification/verifier-provenance.md:75-142`, `docs/design/verification/conformance-vectors.md:27-64`) and research notes | not-found | The `uses` half lacks a named implemented object/field and a test, contrary to S02; the row's own limit says "add SLSA provenance for verifier runs" (future). |
| S08 | TUF `aligns`: root metadata/rotation/checkpoint lifecycle model; no TUF runtime/targets/delegations/snapshot in v0.1 (L30) | design/dependency | current limit | No TUF dependency in `src/`, `services/`, `tools/`; TUF appears as target reference in `docs/design/authority/root-manifest-lifecycle.md`/ADR 0046 | verified | Correctly a borrowed concept, not a runtime dependency. |
| S09 | Tekton Chains / in-toto Witness / C2SP checkpoint-witness `aligns`: borrowed provenance/collection/checkpoint semantics; no runtime dependency (L31-33) | design/dependency | current limit | No Kubernetes/Tekton/Witness/Rekor/Trillian dependency in `src/`, `services/`, `tools/`; target docs only (`docs/design/verification/evidence-collection.md`, ADR 0046/0048) | verified | No runtime claim. |
| S10 | Git AI standard v3 `uses (optional)`: `refs/notes/ai` line-level attribution as observed material (L34) | format/implementation | current/design | No adapter or `refs/notes/ai` reader in `src/`, `services/`, `tools/`; only target design (`docs/adr/0045-local-first-evidence-observation.md:79-80`, competitor design) | not-found | `uses` overstates current implementation; optional target design only. |
| S11 | OIDC / workload identity `uses`: builder/verifier/merger workload identity; short-lived credentials (L35) | implementation | current | `.github/workflows/verdict.yml:102-123,1574-1588` (OIDC token/inspection); `src/change_harness/policy/identity.py:1-106`; `src/change_harness/verification/keyless.py:60,283` | verified | Implemented, no IdP runtime. |
| S12 | CycloneDX / SPDX `partial`: ACA materials mapped to AIBOM fields where known (L36) | mapping | current/design | SBOM generation exists (`tools/artifact_freeze.py:355-370,624-686`; `tools/supply_chain_audit.py`), but no ACA→AIBOM mapping schema/code; only target design text (`docs/design/research/competitor-design-adoption.md:31,342`) | not-found | `partial` may be a permitted future claim; no implemented mapping to point at. |
| S13 | MCP authorization `partial`: record server/version/tool-definition digests or `unobserved` (L37) | mapping | current/design | No MCP capture/recording code found in `src/`, `services/`, `tools/`; only design references (external register, ADR 0047/0048) | not-found | No implementation for the named fields; `partial` should be labeled target or downgraded to `none` until a recorder exists. |
| S14 | A2A/AGNTCY `none`; RFC 3161/SCITT/Rekor/Trillian `none/deferred` (L38-41) | claim/absence | current | No agent-card/messaging, TSA, SCITT, Rekor, or Trillian implementation/dependency in `src/`, `services/`, `tools/`; external register uses DEFER/REFERENCE_ONLY | verified | Correctly non-claims. |
| S15 | NIST AI RMF/CAISI, ISO/IEC 42001 `aligns`; EU AI Act `partial`; OWASP LLM/ASI `aligns` with no certification/badge (L42-46) | mapping | design | No certification claim in the register; external register row says "BORROW_CONCEPT … no conforms claims"; no control-ID crosswalk artifact found | verified | Relationship claims only, as labeled. |

## Findings

- `S07`: the SLSA row is the clearest internal inconsistency. The page's own `uses` definition requires a named object/field plus a verification/conformance test; there is no `buildDefinition`/`runDetails` implementation or test in `spec/**`/`src/**`, only target design docs. The limit already says SLSA provenance for verifier runs must be added. This should be `aligns` (or `aligns / uses (target)`) until the target lands.
- `S10`/`S12`/`S13`: the Git AI `uses`, CycloneDX/SPDX `partial`, and MCP `partial` rows describe design intentions, not implemented objects/fields. The page does say `uses` is a design/format claim that becomes a product claim only when evidence exists, but the table's "What we may claim" reads as present capability. Mark these as target/design-only or downgrade them.
- `S04`/`S05`/`S06`/`S11`: the core format/identity claims are backed by code, fixtures, and conformance tests; no contradiction.
- `S03`/`S15`: no `conforms` or coverage-badge claim was found; the register's prohibition is consistent with the design contract.
- Dependencies resolve: `external-design-register.md`, `prior-art.md`, `competitor-design-adoption.md`, ADR 0045-0048 all exist; the register is referenced by the design inventory and sibling research pages.

## Proposed disposition

- `drift_type`: `design-gap` (claim-level precision; no false runtime dependency)
- `design_disposition`: keep the vocabulary and the no-`conforms` rule; split current vs target for SLSA, Git AI, CycloneDX/SPDX AIBOM, and MCP, or downgrade unsupported `uses`/`partial` claims.
- `repair_target`: doc (register and, if a claim level changes, the relevant ADR/design page per L56-57)
- `owner_decision`: yes — the page itself makes claim-level changes design decisions.
- Next action: annotate S07/S10/S12/S13 as target/design-only with the missing evidence named; keep S04-S06/S11 as current; no runtime dependency is implied.
