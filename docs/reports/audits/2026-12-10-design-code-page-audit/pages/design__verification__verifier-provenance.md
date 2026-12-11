# Page audit: docs/design/verification/verifier-provenance.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (Proposed ADR 0047; implementation `none`; enforce-mode only)
Audit state: design-judged
Doc reader: Kilo (batch4-target-4)
Code verifier: Kilo (same pass, read-only inspection at base; no tests executed)

Labeling: **correct**. The page says "Status: **target design**, 2026-12-10. ...
It is **enforce-mode only** ... It is not a current implementation claim; the
current trusted main workflow does not emit verifier-run provenance" (L3-6).
The index records ADR 0047 Proposed / implementation `none` / scope `target`
(`docs/adr/status.json:482-489`; `docs/adr/README.md:73`). No target object is
presented as current.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **target design**, 2026-12-10. ... It is **enforce-mode only** ... not a current implementation claim; the current trusted main workflow does not emit verifier-run provenance." (L3-6) | status | target | Page L3-6; `docs/adr/status.json:482-489`; no SLSA/provenance emitter in `src/change_harness`; the active workflows do not emit it. | verified | Correct target label. |
| C02 | The gate trusts the verifier because it runs main-side; that is an assumption, not evidence; a compromised runner, stale base, wrong policy, PR-controlled cache/artifact, or replayed run can produce valid-looking evidence (L20-26). | problem | target | Page L20-26; `docs/design/verification/trusted-verifier.md:3-6,11-32` describes the current trusted main workflow; no provenance/measurement in the base gate. | verified | The assumption is real; current docs do not claim a proven verifier. |
| C03 | Tekton Chains observes a completed build, formats provenance, signs/stores it, and the workload never formats its own provenance (L23-26). | design model | target | Page L23-26; Tekton Chains is external and not a dependency; `docs/reports/audits/2026-12-10-tuf-tekton-witness-teardown.md` is the research reference. | verified | Model only; no Tekton/Kubernetes dependency. |
| C04 | Separate the verifier sandbox from the provenance observer/signer: the sandbox has no signing key and no write permission to the provenance subject; the observer reads completed run status/results, verifies the handoff digest, builds SLSA provenance, and signs it outside the sandbox (L28-31, L49-62). | authority/isolation | target | Page L28-31, L49-62; no observer/sandbox separation or provenance signer exists at base; the current verifier signs evidence/permit with verifier keys (`docs/design/verification/trusted-verifier.md:11-27`). | not-found | Target only. |
| C05 | Threat model: compromised runner/test sandbox, signing key reachable by candidate code, wrong base/head/candidate tree, wrong policy/gates.lock/trust root, PR-controlled cache/artifact, replay/stale run, tampered/missing provenance, builder impersonation, hosted-runner overclaim, and TOCTOU each have a required property (L33-47). | threat model | target | Page L33-47; the threat list is coherent with the current main-side trust model (`trusted-verifier.md:3-6,90-110`) and with landing/root/evidence target pages. | verified | Threat model is sound; no implementation. |
| C06 | Use SLSA v1 `Provenance` inside an in-toto statement; publish the custom `buildType` schema; subject contains evidence + result tree, not the DecisionReceipt; predicate includes buildDefinition inputs, resolvedDependencies, runDetails builder/byproducts (L64-123). | schema | target | Page L64-123; no SLSA v1 provenance builder or verifier; `src/change_harness/evidence/intoto.py` emits an in-toto Statement v1 with a **change-harness/evidence v0.1** predicate, not verifier provenance. | not-found | Target only. Do not cite the existing in-toto evidence envelope as SLSA provenance. |
| C07 | Inputs are immutable digests/commit SHAs, not branches/tags; the verifier snapshots inputs and hashes the snapshot it executes to close TOCTOU; `candidate_tree` is a sha256 tree digest and appears in resolvedDependencies as well as externalParameters (L125-132). | verification | target | Page L125-132; base permit/evidence bind head/base/result tree and policy, but there is no immutable snapshot/TOCTOU proof or candidate tree at base; `merge-permit.schema.json:7` has no candidate tree or provenance. | not-found | Target only. |
| C08 | Policy, `gates.lock`, and trust root are read from the base tree or an out-of-band pin, never the candidate tree; a candidate that changes C0 inputs goes through the C0 path (L132-134). | authority | target | Page L132-134; the current verifier loads policy/C0 from main/base (`trusted-verifier.md:11-27`; `src/change_harness/verification/verify.py` path handling), but there is no provenance binding. | verified | Direction matches current base-tree policy loading; provenance is target-only. |
| C09 | Subject excludes the DecisionReceipt that embeds the provenance digest; the decision is signed after provenance, avoiding a circular digest (L135-137). | design | target | Page L135-137; base receipt schema has no provenance/DecisionReceipt fields (`spec/admission/schemas/receipt.schema.json:7`); no circular-digest object exists. | verified | Design rule is internally consistent; no implementation. |
| C10 | `invocationId` is gate-issued and unique per landing attempt; `gate_nonce` is in externalParameters; uniqueness scope is `(deployment, repo, change, invocation)` and is recorded in the ledger; if multiple concurrent verifier runs exist, the gate selects one provenance digest and records the selection (L138-145). | replay/freshness | target | Page L138-145; base permit has `nonce`, `epoch`, `expires_at`, but no invocation id/checkpoint/provenance selection; base ledger is local and unsigned (`ledger.py:29-158`). | not-found | Target only. |
| C11 | Builder id is derived from certificate issuer/SAN/workflow claims and the verifier key id, not free text; the key is in the verifier role of the root manifest; root/policy pin builder.id plus certificate constraints; a valid key with an unpinned builder is `claimed`, not `verified` (L147-154). | identity | target | Page L147-154; no RootManifest/verifier role or builder-id code; base root approval is a single root key (`root-approval.schema.json:7,20-24`); no builder pin. | not-found | Target only; depends on ADR 0046. |
| C12 | No PR-controlled cache/artifact/env/tool install in verifier/observer jobs; secrets stripped; hosted runners record `observed:<provider-id>` rather than a sha256 image digest; digest pinning is required for self-hosted/R2+; builder identity preference is OIDC+KMS/HSM or cosign keyless with pinned identity/issuer, not a shared secret (L156-162). | isolation/coverage | target | Page L156-162; current workflows use hosted/ECS labels and no runner-image digest (`docs/operations/r1/r1-readiness.md:6-9`); no observer identity. | not-found | Target only. |
| C13 | The observer signs DSSE PAE with the verifier key/certificate (Sigstore bundle v0.3 or detached DSSE); store in CAS/OCI and record the digest in DecisionReceipt/Permit/ledger; verification order: signature/chain, builder/cert pin, nonce/invocation/epoch/checkpoint/expiry, tree/policy/gates/trust digests, runner/tool policy (or observed), subject evidence/result tree, then verified/INCOMPLETE (L164-179). | signing/storage | target | Page L164-179; DSSE PAE and keyless primitives exist (`src/change_harness/evidence/dsse.py`; `verification/keyless.py:76`); no provenance bundle, CAS/OCI store, or receipt/permit/ledger binding. | partial | Primitives exist; the provenance object/storage/verification are absent. |
| C14 | Integration: DecisionReceipt includes `verifier_provenance_digest`, `invocation_id`, `builder_id`, `root_manifest_digest`, `epoch`, `checkpoint_seq`, and coverage rated verified/claimed/unverified; Permit references evidence/collection + provenance; root pins verifier key/builder; evidence collection requires provenance; landing authority binds the landing object but provenance does not authorize (L181-195). | integration | target | Page L181-195; base permit/receipt schemas have no provenance/root-manifest/checkpoint fields (`merge-permit.schema.json:7`; `receipt.schema.json:7`); ADR 0046/0048 are Proposed/none; landing authority is target. | contradicted | Target integration is materially inconsistent with current objects; every consumer must change. |
| C15 | Failure modes (missing/invalid/unpinned/stale provenance, tree/policy mismatch, candidate-controlled policy, replay, epoch/checkpoint mismatch, runner/tool unpinned, subject mismatch, signing key in sandbox) fail closed; minimum credible v0 is a signed SLSA v1 statement from a main-controlled observer with workflow ref/commit, base/head/candidate tree, policy/gates/trust digests, gate nonce/invocation id, epoch, one builder identity, hosted-runner coverage, and DecisionReceipt/Permit binding; defer HSM/SPIFFE/byproducts/Rekor/multi-observer. Current: trusted main workflow + App check, no provenance; target: observer-signed provenance required for enforce. Open questions: observer implementation, builder-id scheme, hosted-runner coverage, required SLSA level, Rekor timing, redaction/retention ownership (L197-246). | failure/scope/status | target | Page L197-246; no implementation; `trusted-verifier.md` current notes say no `merge_group` re-gating/receipt; no DecisionReceipt; no provenance. | not-applicable | Target only. The minimum-v0 is clear; "R1+ first" (L215) should be reconciled with ADR 0042's R3-first target to avoid implying an R1 rollout. |

## Findings

- The design is coherent and advanced: separating the verifier sandbox from an
  observer/signer, removing the key from candidate code, using SLSA v1,
  immutable inputs, base/out-of-band policy, nonce/invocation uniqueness, and
  pinned builder identity addresses a real trust gap.
- C06/C07/C10/C11/C12/C14 are absent at base. There is no SLSA provenance
  builder, observer, invocation id, builder id, runner digest, CAS/OCI store,
  or receipt/permit/ledger binding. The existing `evidence/intoto.py` is an
  in-toto evidence envelope, not verifier-run provenance.
- C13 is a partial foundation: DSSE PAE and keyless primitives exist, but they
  sign evidence/attestations, not a provenance statement from an observer.
- The page correctly says the current trusted main workflow is not a "proven
  verifier" and does not claim enforce. That boundary is accurate.
- There is no DecisionReceipt object at base. The permit/receipt schemas lack
  `verifier_provenance_digest`, `invocation_id`, `builder_id`,
  `root_manifest_digest`, and `checkpoint_seq`; the evidence collection object
  (ADR 0048) and root manifest (ADR 0046) are Proposed/none.
- C14 is target-vs-current schema mismatch. The page labels it target, but the
  integration cannot be implemented without changing every consumer schema and
  accepting ADR 0046/0048.
- The base `root/gates.lock` is invalid YAML (conflict markers at lines 35-41),
  so the `gates.lock` digest input cannot be trusted until repaired.
- Target claims correctly not implemented: observer/signer, SLSA provenance,
  builder identity, runner measurement, storage, replay/checkpoint binding,
  DecisionReceipt/Permit/ledger fields, and evidence collection binding.
  Missing code is not stale documentation.

## Dependencies and blockers

- ADR 0047 acceptance and owner/security approval of the enforce-mode minimum
  v0; it remains Proposed/none.
- ADR 0046 root manifest/epoch/checkpoint and a content-derived verifier role;
  the root is not active and no manifest exists.
- ADR 0048 evidence collection and its functionary/policy contract; Proposed/
  none.
- ADR 0045 split objects (EvidenceEnvelope/ReviewAttestation/Permit/
  DecisionReceipt/LandingReceipt/ACA); Proposed/none.
- Landing authority and an authoritative ledger; target only.
- A DecisionReceipt object and provenance fields in Permit/ledger; absent.
- An observer/signer outside the sandbox, a builder identity, a CAS/OCI store,
  and a main-controlled runner policy; absent.
- A valid `root/gates.lock` (base conflict markers) and a pinned root/verifier
  identity.
- Negative tests for missing/unpinned/stale provenance, replay, root rotation,
  candidate-controlled policy, and subject mismatch.
- A rollout decision: "R1+ first" must not contradict ADR 0042's R3-first
  target; clarify whether the first enforce evidence is R1 or R3.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | Trusting a main-side verifier without provenance is a real assumption; the threat list is credible and well scoped. |
| Authority/security fit | strong | Observer outside the sandbox, no key in the sandbox, provenance-is-not-authority, base/out-of-band policy, and no circular digest are correct. |
| Advancedness | strong | SLSA v1, DSSE, builder derivation, replay/epoch/checkpoint binding, and hosted-runner coverage are advanced and standards-aligned. |
| Dependency readiness | very weak | ADR 0047 Proposed/none; ADR 0046/0048 Proposed/none; no root manifest, DecisionReceipt, provenance object, or checkpoint; malformed lock. |
| Operability | weak | The minimum-v0 needs a new observer/signer, builder identity, store, runner measurement, and schema changes; none exist. |
| Alternatives | strong | The ADR rejects trusting the main workflow, workload-emitted provenance, Tekton as a dependency, and a shared verifier secret with sound reasons. |
| Cost/benefit | moderate | High security value for enforce/R2+, high implementation cost; not a v0.1 requirement and correctly gated. |

## Proposed disposition

- `recommendation`: **implement-later** (enforce-mode minimum v0 after the
  root/evidence/landing dependencies land).
- `drift_type`: `valid-unimplemented` target; C14 is a target-vs-current schema
  mismatch, correctly labeled as target.
- `repair_target`: design and implementation (DecisionReceipt/schemas,
  observer/signer, storage, consumer fields), plus a C0 repair of
  `root/gates.lock`.
- `owner_decision`: yes (ADR 0047 acceptance, verifier identity/builder scheme,
  runner coverage, provenance minimum, and the enforce/R1-vs-R3 rollout).
- Prerequisites: (a) accept ADR 0047; (b) accept/implement ADR 0046 root
  manifest/epoch/checkpoint and a verifier role; (c) accept ADR 0045/0048 and
  define the DecisionReceipt/EvidenceCollection objects; (d) add provenance
  fields to Permit/ledger/receipt; (e) implement the observer/signer, builder
  identity, CAS/OCI store, and runner policy; (f) add negative/replay/rotation
  tests; (g) repair `root/gates.lock`; (h) reconcile the first enforce risk
  class with ADR 0042 R3-first.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T4-06.
- **Pages/claims**: `design/verification/verifier-provenance` C04-C15; related
  `adr/0047`, `adr/0046`, `adr/0048`, `adr/0045`,
  `design/admission/landing-authority`, `design/verification/trusted-verifier`,
  `spec/admission/schemas/merge-permit.schema.json`,
  `spec/admission/schemas/receipt.schema.json`.
- **Decision requested**: Approve the minimum-v0 verifier provenance scope and
  dependency order (ADR 0045/0046/0048 first), or defer provenance until the
  root lifecycle/evidence collection/landing objects are accepted?
- **Options**:
  - A. Defer implementation; accept ADR 0047 as the target and sequence it
    after root/evidence/landing.
  - B. Implement only the minimum-v0 observer/signed SLSA statement after
    ADR 0046/0048 acceptance, without HSM/SPIFFE/Rekor/multi-observer.
  - C. Trust the main workflow without provenance (rejected by the ADR as the
    assumption it removes).
- **Evidence**: Proposed/none; no SLSA/observer/DecisionReceipt/provenance
  fields; DSSE/keyless primitives only; ADR 0046/0048 Proposed/none; malformed
  base `gates.lock`; current workflow does not emit provenance.
- **Recommendation (proposed)**: A, with B as the only allowed first slice after
  the root/evidence/landing dependencies are accepted. Keep the "not a proven
  verifier" wording until the observer, storage, and root/C0 gates are
  evidenced.
- **Decision owner**: owner + architecture/security review; owner sign-off for
  verifier identity, root lifecycle, and the enforce-mode rollout.
