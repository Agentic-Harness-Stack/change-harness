# Standards claim register

Status: **research/reference**, 2026-12-11. This is the single vocabulary for
standards claims in Change Harness docs and product copy. It is not a
conformance certificate and does not grant a runtime dependency. `uses` here is
a design/format claim; it becomes a product claim only when the named
verification/conformance evidence exists. External-source adoption modes live in
[external-design-register.md](external-design-register.md).

## Claim levels

| Level | Meaning | Evidence required |
|---|---|---|
| **uses** | The design/implementation uses the standard's artifact or format | A named object/field and a verification or conformance test |
| **aligns** | The design addresses the standard's goal/controls | A mapping/crosswalk; no certification |
| **partial** | Some elements are covered, others are out of scope/unknown | Explicit gap list |
| **none** | Not supported/not claimed | No claim |
| **conforms** | Certified/validated conformance | Published profile + independent test evidence; **not currently used** |

No `conforms` claim exists today. No coverage badge (“10/10”) is a claim.

## Register

| Standard / framework | Level | What we may claim | Limit / evidence |
|---|---|---|---|
| **in-toto v1** | uses | Statement/attestation envelope for evidence, verifier provenance, ACA | We use the statement shape; this is not a SLSA certification |
| **DSSE** | uses | v1 interoperability uses a `dsseEnvelope` with a unique `payloadType`; signatures cover PAE | A detached `messageSignature` over PAE is a compatibility profile only, labeled non-interoperable |
| **Sigstore bundle v0.3** | uses | Bundle container for DSSE/certificate/tlog material | A bundle is a container, not proof; certificate/tlog verification must be explicit |
| **SLSA v1** | aligns / uses | Verifier provenance shape (buildDefinition/runDetails); ACA is change provenance | Not SLSA build-level certification; add SLSA provenance for verifier runs |
| **TUF** | aligns | Root metadata/rotation/checkpoint lifecycle model | No TUF runtime, targets, delegations, or snapshot claim in v0.1 |
| **Tekton Chains** | aligns | Observer-style SLSA provenance, builder id, inputs/outputs | No Kubernetes/Tekton dependency; not a build system |
| **in-toto Witness** | aligns | Signed EvidencePolicy, functionary mapping, collection, Rego deny, expiry | No Witness runtime; `artifactsFrom`/step graph is not implemented in v0.1 |
| **C2SP checkpoint/witness** | aligns | Signed checkpoint + external anchor + witness semantics | No hosted log service; Rekor/Trillian/SCITT deferred |
| **Git AI standard v3** | uses (optional) | `refs/notes/ai` line-level attribution as observed material | Notes are unsigned/observed; not review or authority |
| **OIDC / workload identity** | uses | Builder/verifier/merger workload identity; short-lived credentials | No IdP; no DID/VC/SPIFFE runtime (deferred) |
| **CycloneDX / SPDX** | partial | ACA materials mapped to AIBOM fields where known | Hosted model weights may be `unknown`; not a complete AIBOM |
| **MCP authorization** | partial | Record server/version/tool-definition digests or `unobserved` | Not an MCP gateway; no authorization/conformance claim |
| **A2A / AGNTCY** | none | Not supported | No agent-card/authorization/messaging claim |
| **RFC 3161 TSA** | none / deferred | Trusted time is a target after checkpoint | Not a current dependency or claim |
| **SCITT** | none / deferred | Signed statements/transparency architecture is a target reference | No profile adoption/claims |
| **Rekor / Trillian** | none / deferred | Inclusion proofs/transparency are reference concepts | No service dependency in v0.1 |
| **NIST AI RMF / CAISI** | aligns | Supports GOVERN/MAP/MEASURE/MANAGE for change authorization | Relationship, not certification; CAISI profiles unpublished |
| **ISO/IEC 42001** | aligns | AI-management-system evidence alignment | No certification/audit claim |
| **EU AI Act Art. 12/19/26** | partial | Supports change record-keeping and human-oversight evidence | Not an AI-system runtime log; retention/legal review required |
| **OWASP LLM Top 10 (2025)** | aligns | Selected controls (supply chain, excessive agency, prompt-injection resistance) | No control-ID claim without an edition-specific crosswalk |
| **OWASP ASI (2026)** | aligns | Selected agent-governance controls | No 10/10 badge; runtime/integration controls are out of scope |

## Rules

- Use only the level in this table. Do not upgrade “aligns” to “conforms” in
  presentation, README, sales copy, or issue templates.
- A standard claim must name the object/field or the mapping; “we support X” is
  not enough.
- A deferred/rejected standard stays in the external register; it does not
  become a dependency by mention.
- Changes to a claim level are design decisions: update this register and the
  relevant ADR/design page, with evidence.

## References

- [External design register](external-design-register.md)
- [Prior art](prior-art.md)
- [Competitor design adoption](competitor-design-adoption.md)
- ADR 0045–0048 (evidence/landing/root/provenance targets)
