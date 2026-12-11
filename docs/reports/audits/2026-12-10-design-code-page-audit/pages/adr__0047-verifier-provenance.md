# Page audit: docs/adr/0047-verifier-provenance.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (Proposed design; implementation `none`; enforce-mode only)
Audit state: design-judged
Doc reader: batch4-target-1 (Design Evaluator)
Code verifier: read-only evidence at base; no tests executed
Target labeling: correct — "Status: Proposed, Target" and "This is a design decision, not an implementation claim. It does not enable R1+ or change the current v0.1 authority."

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: Proposed, **Target**, 2026-12-10." / "This is a design decision, not an implementation claim. It does not enable R1+ or change the current v0.1 authority." (L3, L85-86) | status/authority | target | `docs/adr/README.md` records ADR 0047 Proposed, implementation `none`; ADR 0040 remains current v0.1 authority. | verified | Correct target label. |
| C02 | "The gate trusts the verifier because the verifier runs on the main side. That is an assumption, not evidence. A compromised runner, a wrong base/policy, a PR-controlled cache/artifact, or a replayed run can produce a valid-looking evidence bundle..." (L11-17) | threat/problem | target | The threat analysis is consistent with `docs/design/verification/verifier-provenance.md:1-60`; current workflows trust the main-side run and do not emit provenance. | verified | Sound problem statement; no implementation claim. |
| C03 | "An observer/signer outside the verifier sandbox emits an in-toto statement with SLSA v1 provenance ... The sandbox has no signing credential." (L21-24) | authority/security | target | No observer/provenance emitter exists in `src/change_harness`; DSSE/in-toto primitives exist (`evidence/dsse.py:64`, `evidence/intoto.py`), but no SLSA provenance builder. | not-applicable | Target-only; correctly not implemented. |
| C04 | "`resolvedDependencies` includes base/head Git commits, sha256 candidate tree, policy, `gates.lock`, trust root, root manifest/epoch/checkpoint, gate nonce/invocation id, and every evidence input. Missing dependency => INCOMPLETE." (L25-28) | schema/dependency | target | `merge-permit.schema.json` has `nonce`, `policy_digest`, `gate_digest`, `epoch`, `revocation_digest`; no provenance statement, root manifest, or checkpoint. `root/gates.lock` is invalid YAML at base (`:35-41`). | not-applicable | Target-only; C04 depends on ADR 0046 root manifest/checkpoint, which is Proposed/none, and on a valid gates.lock. |
| C05 | "Policy/trust inputs come from the base or an out-of-band pin. The candidate cannot supply the policy/trust root that judges it; a candidate C0 input change goes through the C0 path." (L29-31) | authority | target | Current policy can be loaded from a base tree or explicit path (`verify.py:1694-1700`); there is no provenance enforcement. | partial | Direction is consistent with ADR 0013/0014; provenance binding is absent. |
| C06 | "`builder.id` comes from certificate issuer/SAN/workflow claims, not free text; its key is in the verifier role; root/policy pin the id/cert constraints. An unpinned or unverifiable builder is `claimed`, not `verified`." (L32-35) | identity/authority | target | No verifier identity, builder role, or certificate-constraint code; gate nonce exists but no builder id. | not-applicable | Target-only. |
| C07 | "The observer and verifier run from a main-controlled workflow/runner with no PR-controlled cache/artifact/env/tool install. Self-hosted/R2+ require a runner image digest; a hosted provider-managed image is recorded as `observed:<provider-id>`." (L36-40) | isolation | target | Current workflows use hosted/ECS labels; no runner-image digest or `observed:<provider-id>` recording. `evidence.yml` was moved to `ubuntu-latest` in #542, but that is not provenance. | not-applicable | Target-only. |
| C08 | "Use DSSE/Sigstore bundle (ADR 0020/0028/0045); store in CAS/OCI; bind its digest into the DecisionReceipt, Permit, and ledger." (L41-43) | schema/storage | target | DSSE and keyless messageSignature support exist (`evidence/dsse.py`, `verification/keyless.py:76`); no CAS/OCI store; no `DecisionReceipt`; permit/receipt schemas lack provenance fields. | partial | Primitives exist; the provenance object and bindings do not. |
| C09 | "No circular digest. The provenance subject is evidence + result tree, not the DecisionReceipt that embeds the provenance digest; the decision is signed after provenance." (L44-46) | design | target | No implementation; the design rule is internally consistent with ADR 0020's detached-signature model. | not-applicable | Target-only. |
| C10 | "Gate nonce + invocation id uniqueness, epoch/checkpoint seq, base/head/candidate tree, and expiry are checked. A reused invocation or stale provenance is refused/INCOMPLETE." (L47-49) | behavior | target | `merge-permit.schema.json` requires `nonce`, `epoch`, `expires_at`; `verification/publisher.py` checks seen nonces/replay signals; no invocation id/checkpoint. | partial | Replay primitives exist for permits/evidence; provenance replay/checkpoint binding is absent. |
| C11 | "Tekton Chains is a model, not a dependency ... no Kubernetes/Tekton requirement." (L50-51) | dependency | target | No Tekton/Kubernetes dependency in the repository. | verified | Correct scope. |
| C12 | "Provenance is not authority. It proves who produced the evidence; the permit/ledger remain the only authorization." (L52-53) | authority | target | ADR 0020 receipt/permit model and ADR 0045 observe/enforce split agree; only the permit authorizes. | verified | Consistent with the existing trust model. |
| C13 | "Minimum credible v0: signed SLSA v1 statement from a main-controlled observer, workflow ref/commit, base/head/candidate tree, policy/gates.lock/trust-root digests, gate nonce/invocation id, epoch, one builder identity, hosted-runner coverage semantics, and DecisionReceipt/Permit binding. Defer HSM/SPIFFE/byproducts/Rekor/multi-observer." (L54-58) | scope | target | No implementation; minimum scope is narrower than the full design and depends on root manifest/checkpoint/DecisionReceipt. | not-applicable | Target-only; scope is reasonable but dependencies are not ready. |
| C14 | Consequences: "Missing/unpinned provenance blocks enforce; the current trusted workflow is not described as 'proven verifier' until this lands. The DecisionReceipt/Permit/ledger gain provenance digest, builder id, and invocation id fields. Root rotation/revocation invalidates old verifier keys/builder ids." (L60-70) | status/schema | target | Current docs describe the verifier as trusted, not proven; `docs/design/verification/verifier-provenance.md` repeats "not a current implementation claim"; schemas lack the fields. | verified | Correct; no overclaim found. |
| C15 | Review record: "The 2026-12-10 four-role review ... returned APPROVE WITH CHANGES; this revision incorporates the observer separation, no-key-in-sandbox, immutable inputs, nonce/epoch/root binding, builder derivation, hosted-runner coverage, decision ordering, and minimum-v0 changes. The ADR remains Proposed until the verifier identity, provenance generation/storage, and root/C0 gates are accepted." (L82-92) | review/status | target | Review record is self-contained; ADR status remains Proposed/none; no acceptance evidence in the repo. | verified | Correct gating. |

## Dependency findings

- **Aligned with the receipt/permit model.** ADR 0020's receipt schema requires empty `signatures` and a `permit_bundle_digest` (`spec/admission/schemas/receipt.schema.json`), and the permit schema requires `nonce`, `policy_digest`, `epoch`, `expires_at`, and empty `signatures`. ADR 0047's detached provenance bundle and "provenance is not authority" rule fit that model.
- **The primitives are present; the object is not.** `src/change_harness/evidence/dsse.py:64` implements PAE; `verification/keyless.py:76` parses `messageSignature` (matching the page's keyless claim); `evidence/intoto.py` exists. There is no SLSA v1 provenance builder, observer, CAS/OCI store, builder identity, invocation id, or `DecisionReceipt` schema.
- **Hard dependency on ADR 0046 and on a valid root.** C04/D2/C10 require `root manifest/epoch/checkpoint`. ADR 0046 is Proposed/none; the reference repo has no active root; `root/gates.lock` is invalid YAML (`:35-41`) and cannot supply a trustworthy `gates.lock` digest. C04 is therefore blocked independently of the provenance code.
- **ADR 0045/0048 are also Proposed/none.** ADR 0045 defines observe/enforce and the split objects; ADR 0048 defines evidence collection. ADR 0047 references both; neither is accepted/implemented. Implementing provenance before the collection/landing objects would create a field without a consumer.
- **The minimum-v0 is still large.** It requires an observer/signer outside the sandbox, main-controlled isolation, a builder identity, a store, DecisionReceipt/Permit/ledger fields, and replay/freshness checks. The page explicitly defers HSM/SPIFFE/Rekor, which is the right cut, but the remaining scope is not a small slice.
- **No contradiction in the current docs.** `docs/design/verification/verifier-provenance.md:3-6` says "target design ... not a current implementation claim"; the ADR and design page do not claim "proven verifier".
- **`#672` is closed without the verdict/root-approval control** (ADR 0022/0037/0040), which weakens the C0/root path that C04/C10 depend on; the provenance design cannot be the first live use of that path.

## Scorecard

Scale: 1 (poor/absent) to 5 (strong/ready).

| Dimension | Score | Rationale |
|---|---|---|
| Problem validity | 5 | Trusting the main-side verifier without provenance is a real assumption; the threat list is credible and well scoped. |
| Authority/security fit | 5 | Observer outside the sandbox, no key in the sandbox, provenance-is-not-authority, base/out-of-band policy, and no circular digest are all correct. |
| Advancedness | 5 | SLSA v1, DSSE, builder derivation, replay/epoch/checkpoint binding, and hosted-runner coverage are advanced and standards-aligned. |
| Dependency readiness | 2 | ADR 0045/0046/0048 are Proposed/none; no provenance object, DecisionReceipt, root manifest, or checkpoint; `gates.lock` invalid. |
| Operability | 3 | The minimum-v0 is defined and defers the right pieces, but deployment requires a new observer/signer, store, identity, and runner measurement. |
| Alternatives | 4 | The ADR rejects trusting the main workflow, workload-emitted provenance, Tekton as a dependency, and a shared verifier secret with sound reasons. |
| Cost/benefit | 3 | High security value for enforce/R2+, but high implementation cost; not a v0.1 requirement and correctly gated. |

## Recommendation

**implement-later** (enforce-mode minimum-v0 after the root/evidence dependencies land).

Prerequisites:

1. Accept/implement ADR 0046 root manifest/epoch/checkpoint and repair `root/gates.lock`; without them C04/C10 cannot be satisfied.
2. Accept ADR 0045 and ADR 0048 (observe/enforce split, split objects, evidence collection) so the provenance object has a defined consumer.
3. Add the `DecisionReceipt` (or equivalent) plus Permit/ledger provenance fields; bind `provenance_digest`, `builder_id`, and `invocation_id` without embedding a signature.
4. Implement the observer/signer outside the sandbox, with a main-controlled workflow/runner, builder identity from certificate/SAN/workflow claims, and a CAS/OCI pointer.
5. Add negative tests: missing/unpinned/stale provenance, replayed invocation, root rotation/revocation, and candidate-supplied policy/trust inputs.
6. Keep the "not a proven verifier" wording until the observer, storage, and root/C0 gates are accepted.

## Architecture Review packet (proposed)

- Packet: **AR-B4T1-04** (proposed; not filed in `decisions/architecture-review.md`)
- Pages/claims: `docs/adr/0047-verifier-provenance.md` C03-C10.
- Decision requested: Approve the minimum-v0 scope and dependency order (ADR 0045/0046/0048 first), or defer provenance until root lifecycle/checkpoint is accepted.
- Audit recommendation: implement-later; the design is sound, but it is not ready before the root/evidence objects.
- Prerequisites: ADR 0046 root manifest/checkpoint; valid `gates.lock`; ADR 0045/0048 acceptance; DecisionReceipt/Permit/ledger fields; observer/signer; CAS/OCI; runner image policy; negative replay/stale tests.
- Owner decision: yes (verifier identity, root lifecycle, and enforce-mode gates are owner/architecture decisions).
- Evidence: `docs/adr/0047-verifier-provenance.md:3,11-58,60-92`; `docs/design/verification/verifier-provenance.md:1-60`; `spec/admission/schemas/receipt.schema.json`; `spec/admission/schemas/merge-permit.schema.json`; `src/change_harness/evidence/dsse.py:64`; `src/change_harness/verification/keyless.py:76`; `src/change_harness/verification/verify.py:1694-1700`; `root/gates.lock:35-41`; `docs/adr/README.md` (0045-0048).
