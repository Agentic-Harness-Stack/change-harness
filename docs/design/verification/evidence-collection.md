# Evidence collection

Status: **target design**, 2026-12-10. This page incorporates the in-toto
Witness teardown and ADR 0048. It is **enforce-mode only**: observe mode uses raw
DSSE/in-toto envelopes and does not require an EvidenceCollection or
EvidencePolicy. It is not a current implementation claim.

Related: [verifier provenance](verifier-provenance.md),
[trusted verifier](trusted-verifier.md),
[permit and ledger](../permits/ledger.md),
[landing authority](../admission/landing-authority.md),
[root lifecycle](../authority/root-manifest-lifecycle.md),
[ADR 0011](../../adr/0011-third-party-integrations.md),
[ADR 0020](../../adr/0020-receipt-trust-model.md),
[ADR 0045](../../adr/0045-local-first-evidence-observation.md),
[ADR 0048](../../adr/0048-evidence-collection.md).

## 1. The problem

Evidence is currently a pile of files with no common contract: test reports,
reviewer attestations, scan receipts, agent traces, policy decisions, and vendor
findings. Without a collector/policy model:

- it is unclear which evidence types a risk class requires;
- a signed vendor finding is mistaken for a verified fact;
- a missing/expired/duplicate collection looks like a clean pass;
- evidence from different trees can be mixed;
- offline verification cannot distinguish "not observed" from "nothing
  happened".

Witness provides the proven pattern: an attestation collection is signed,
verified against a signed policy, mapped to trusted functionaries, checked for
artifact consistency, and evaluated by Rego; expired policies fail. Change
Harness borrows that model for **enforce mode** only.

## 2. Mode gating and non-goals

- **Observe**: raw DSSE/in-toto envelopes, local trace/receipts, no
  EvidenceCollection, no EvidencePolicy, no Rego, no permit. Observe is
  developer feedback, never authority.
- **Enforce**: a thin collection manifest over existing signed envelopes,
  required types/functionaries/freshness/coverage, and a permit binding. The
  collection does not create a second PKI, policy engine, or evidence warehouse.
- **Non-goals**: collector engine, evidence warehouse/UI, scanning/analysis,
  and a second policy language. Witness/Chainloop/Skylos/git-ai/OPA/cosign/SBOM
  remain producers; Change Harness owns the trust/coverage decision and the
  permit binding.

The evidence requirements must reuse the existing signed policy bundle and the
root/seat/verifier identity registry; do not create a parallel policy digest or
PKI.

## 3. Threat model

| Threat | Failure without a collection contract | Required property |
|---|---|---|
| Missing evidence | Absence looks like pass | Required types per risk/stage; missing => INCOMPLETE |
| Wrong signer | Any signature counts | Functionary mapping to pinned keys/roots |
| Tampered/duplicate/conflicting evidence | One forged/duplicate item wins | Signature + canonical collection digest + conflict detection |
| Mix-and-match across trees | Evidence from another tree is reused | Each envelope binds its own subject/materials; collection binds the landing object |
| Expired/stale evidence | Old evidence accepted | Explicit expiry/max-age; expired => INCOMPLETE |
| Unsigned vendor receipt | Vendor claim becomes authority | Trust ladder; unsigned = raw, excluded from enforce |
| Policy bypass | Collection evaluated against a weaker/other policy | Signed policy id/version/audience/epoch; policy digest in permit; Rego deny |
| Offline ambiguity | "Not observed" treated as "nothing happened" | Collection-level executed/observed/unobserved coverage |
| Rego fail-open | OPA error/undefined treated as pass | strict-builtin-errors; error/undefined => BLOCKED |
| Replay across repos/epochs | A valid policy/collection from another context is reused | Audience + epoch + root manifest digest + nonce |

## 4. EvidenceCollection

An EvidenceCollection is an ordered, digest-bound set of evidence envelopes for
one landing object. The digest covers the **full canonical collection**,
including the header:

```
schema: change-harness/evidence-collection/v1
repo, change_ref
base: {commit, tree}
head: {commit, tree}
candidate_tree: {tree, strategy} | null
policy: {id, version, digest, engine, epoch}
root_manifest_digest, epoch, checkpoint_seq
coverage: {
  executed: [...], observed: [...], unobserved: [...], reasons: [...]
}
items: [
  {
    kind: test|review|scan|agent-trace|verifier|policy|sbom|license|other,
    type: <in-toto predicate type or receipt schema>,
    digest: <envelope digest>,
    signer: {kind: key|certificate|workload, identity, key_id},
    subject: {base, head, head_tree, candidate_tree, policy_digest},
    trust: raw|provenance|verified,
    coverage: {executed, observed, unobserved, reasons[]},
    expires_at, nonce, epoch
  }
]
collection_digest: <JCS(canonical collection including header)>
```

Rules:

- Canonicalization is JCS (RFC 8785) over the full collection, including the
  header. Items are ordered by `(kind, type, signer.key_id, digest)`; dedupe by
  digest **before** hashing; conflicting duplicates are retained and marked.
- Every item's own `subject`/materials must bind base/head/head_tree/
  candidate_tree/policy; the collection header is not a substitute for
  per-item binding. A collector cannot label arbitrary bytes as tree-bound.
- Binding classes: review binds `head_tree + policy`; tests/scans bind
  `base + candidate_tree + policy`; agent trace binds `head_tree` (observed);
  verifier provenance binds `candidate_tree + policy + root/epoch`.
- `candidate_tree: null` is allowed only for pre-queue observation. An enforce
  permit/collection requires a candidate tree; a null candidate in enforce is
  INCOMPLETE.
- `trust` is derived by the verifier, not the collector: `raw` (unsigned/
  unregistered), `provenance` (signed with provenance but no functionary match),
  `verified` (signature + pinned functionary + freshness + artifact
  consistency). Raw items are excluded from enforce collections; they may be
  retained as metadata only.
- Duplicate kinds conflict => INCOMPLETE unless the policy defines multiplicity
  for that type; all defined items must pass.
- Expired items are INCOMPLETE; an empty collection is INCOMPLETE, not PASS.
- The collection is signed or its digest is bound into the DecisionReceipt/
  Permit; an unsigned collection is observation.

## 5. EvidencePolicy

The EvidencePolicy is a signed profile **inside the existing policy bundle**;
it references the root/identity registry rather than defining a new PKI:

```
schema: change-harness/evidence-policy/v1
id, version
issued_at, expires
audience: {repo, risk_class}
root_manifest_digest, epoch
signer: {role: policy, key_ids: [...]}
stages:
  verifier:
    required: [verifier_provenance, test, policy_decision]
    functionaries: [{type: key|certificate|root, id: <registry ref>}]
    rego: [{name, module_digest, module_b64}]
  review:
    required: [review_attestation]
    min_seats: 1|2
    functionaries: [...]
  security:
    required: [scan, sbom]
    rego: [...]
artifacts:
  bind: [base, head, candidate_tree, diff_digest]
```

Rules:

- The policy is a signed DSSE document with `id/version/issued_at/expires/
  audience/epoch`; an expired or wrong-audience policy fails.
- It is signed by the policy role threshold from the root manifest; a policy
  signed by an unlisted key is not authoritative.
- Functionaries are references to the root/seat/verifier registry; a valid
  signature by an unlisted key is `raw`.
- Rego modules are digest-bound; evaluate with strict-builtin-errors and treat
  error/undefined as BLOCKED. A non-empty `deny` set fails the stage.
- A required type must be satisfied by a `verified` item, not merely a present
  raw item.
- Multiplicity per type is explicit: `min`/`max`, all-must-pass, and conflict
  behavior. Distinct **functionary keys** count for seats, not distinct items.
- Policy changes are C0/policy-digest changes; the policy digest is bound into
  the permit and decision receipt. A routine content edit that does not change
  keys/roles is a policy-digest change, not an epoch bump.

## 6. Verification pipeline

1. Verify each envelope's signature and certificate/key chain.
2. Map the signer to a functionary in the signed policy; unlisted => raw.
3. Check freshness/expiry, nonce/epoch, root manifest digest.
4. Check per-item subject binding and collection artifact consistency:
   base/head/candidate tree/diff/policy digest match the landing object and
   across stages.
5. Evaluate Rego policies with strict-builtin-errors; collect `deny`.
6. Check required types/coverage/multiplicity; missing/unobserved => INCOMPLETE.
7. Produce an **EvidenceSummary** (separate from the collector):
   per-item trust/coverage + aggregate verdict PASS/BLOCKED/INCOMPLETE.
8. Bind the collection digest into the DecisionReceipt and Permit.

## 7. Collectors

A collector is a small port, not a trust root:

```
EvidenceCollector:
  kind
  collect(context, required_types) -> unsigned/raw envelopes
  sign(collection) -> signed collection | null
  store(collection) -> pointer
  query(pointer) -> collection
  capabilities() -> {types, signer, offline, retention}
```

Collectors may wrap Witness, Chainloop, Skylos, git-ai, PR-Agent/OpenQodex,
OPA, cosign/SLSA/SBOM, or native scripts. A collector's output is evidence; the
verifier derives trust. A collector that cannot sign produces `raw` items,
which are excluded from enforce.

**Witness mapping (conceptual, not a wire-compatible import):**

| Witness | Change Harness | Status |
|---|---|---|
| attestation collection (DSSE) | EvidenceCollection items | Consumed/adapted |
| policy (DSSE, publickeys/roots) | EvidencePolicy profile | Adapted; root/identity registry references |
| functionary mapping | policy functionaries | Same idea |
| `artifactsFrom` / step graph | per-item subject binding + stages | **Not implemented**; no step graph in v0.1 |
| Rego `deny` | Rego modules with digest | Same idea; strict-builtin-errors |
| policy expiry | EvidencePolicy expiry | Same idea |
| timestamp authorities | checkpoint/TSA reference | Target, not v0.1 |

## 8. Storage, retention, and offline verification

- Store collections in CAS/OCI; the ledger/receipt carries a pointer
  `{uri, digest, media_type, retention_class}`.
- Retention has a floor tied to the permit/ledger audit horizon; GC must not
  delete evidence needed to re-verify a recorded decision.
- Offline verification needs the collection, policy, root manifest + revocation
  set, keys/roots, landing object, and a trusted time/checkpoint reference.
  Stale/unknown time or missing revocation data => INCOMPLETE.
- Archivista-like graph storage is an optional index, not authority; the
  collection/policy digests are the source of truth.
- Deduplicate by digest; retain conflicting items for audit when a conflict is
  detected.

## 9. Integration

- **DecisionReceipt**: includes `evidence_collection_digest`, per-check
  `evidence_digest`, `root_manifest_digest`, `epoch`, `checkpoint_seq`, and
  coverage.
- **Permit**: references the collection/evidence digest; a permit is not issued
  for an INCOMPLETE collection.
- **Verifier provenance**: the verifier's SLSA provenance is a required item and
  is itself verified.
- **Root lifecycle**: policy/functionary keys are root-pinned; rotation/
  revocation invalidates old evidence.
- **Landing authority**: all evidence binds the candidate/landing tree; a
  landing that changes the tree needs re-collection/re-verification.
- **Agent trace/ACA**: an observed session is an item, not authority; unsigned
  local trace is raw/observation.

## 10. Failure modes

| Condition | Result |
|---|---|
| Required type missing | INCOMPLETE |
| Policy expired/unsigned/wrong audience/epoch | Refused |
| Signer not a functionary | Raw; excluded from enforce |
| Signature invalid/tampered | Refused |
| Per-item/collection tree/policy digest mismatch | Refused; re-collect |
| Duplicate/conflicting evidence | INCOMPLETE unless policy allows multiplicity |
| Expired evidence / stale checkpoint | INCOMPLETE |
| Rego deny non-empty | BLOCKED |
| Rego error/undefined | BLOCKED |
| Raw/unsigned item in enforce | Refused |
| Collector unavailable | INCOMPLETE (not a pass) |
| Missing revocation/trusted time offline | INCOMPLETE |

## 11. Current / target boundary

- **Current**: evidence is a set of artifacts; third-party receipts are
  consumed without a uniform trust ladder; no signed EvidencePolicy/functionary
  map; no collection digest in the permit.
- **Target**: EvidenceCollection/EvidencePolicy (enforce only), functionary
  mapping, Rego deny, freshness/coverage, offline verification, collection
  digest in DecisionReceipt/Permit/ledger.
- Witness is a design reference, not a dependency.

## 12. Open questions

1. How much of EvidencePolicy lives in the existing policy bundle vs a separate
   signed profile.
2. Storage backend for v0.1: CAS/OCI vs a graph index.
3. Per-type multiplicity rules for multi-party collections.
4. Trust-ladder rules for vendor-signed receipts.
5. Retention/expiry per evidence kind and the offline staleness bound.
6. Whether to add a step graph (`artifactsFrom`) or keep per-item subject binding.

## 13. References

- [Witness teardown](../../reports/audits/2026-12-10-tuf-tekton-witness-teardown.md)
- [ADR 0048](../../adr/0048-evidence-collection.md)
- Witness v0.12.0 `docs/concepts/policy.md`,
  `docs/about/how-witness-works.md`, `docs/tutorials/getting-started.md`.
- in-toto attestation and DSSE specifications.
