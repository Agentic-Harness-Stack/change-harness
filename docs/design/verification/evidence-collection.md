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

An EvidenceCollection is an ordered, digest-bound set of **raw** evidence
envelopes for one landing object, produced by a collector or observer. It is not
the final trust assessment; that is the verifier's EvidenceSummary. The digest
covers the header + canonically sorted items + `conflicts` and **excludes**
`collection_digest`, `trust`, and summary fields (there is no circular hash).

```
schema: change-harness/evidence-collection/v1
repo, change_ref
base: {commit, tree}
head: {commit, tree}
candidate_tree: {tree, strategy} | null
diff_digest
policy: {id, version, digest, engine, epoch}
root_manifest_digest, epoch, root_checkpoint_seq, root_checkpoint_digest, root_checkpoint_state, freeze_seq, freeze_record_digest, ledger_checkpoint_seq, ledger_checkpoint_digest, seat_registry_digest, seat_registry_version, seat_registry_epoch
coverage: {
  executed: [...], observed: [...], unobserved: [...], reasons: [...]
}
items: [
  {
    kind: verifier|test|policy|scan|review|agent-trace|receipt|sbom|aibom|license|other,
    type: <in-toto predicate type or receipt schema>,
    digest: <DSSE envelope digest; identity for sorting/dedupe/binding>,
    payload_digest: <JCS payload digest>,
    signer: {kind: key|certificate|workload|seat, identity, key_id},
    subject: {repo, base, head, head_tree, candidate_tree, diff_digest, policy_digest},
    coverage: {executed, observed, unobserved, reasons[]},
    expires_at, nonce, epoch
  }
]
conflicts: [ {kind, type, digests[], reason} ]
collection_digest: <JCS(header + canonical items + conflicts, excluding this field)>
```

Rules:

- Canonicalization is JCS (RFC 8785) over the header + canonically sorted items
  + `conflicts`, excluding `collection_digest`, `trust`, and summary fields. Items are ordered by
  `(kind, type, signer.key_id, digest)`; dedupe by `(signer.key_id, digest)` **before** hashing;
  conflicting duplicates are retained in a canonical `conflicts` list **before**
  hashing so the conflict is part of the digest.
- Every item's own `subject`/materials must bind repo/base/head/head_tree/
  candidate_tree/diff_digest/policy; the collection header is not a substitute
  for per-item binding. A collector cannot label arbitrary bytes as tree-bound.
- Binding classes are **additional** requirements, not replacements: review
  additionally binds `head_tree + policy`; tests/scans additionally bind
  `base + candidate_tree + policy`; agent trace additionally binds `head_tree`
  (observed); verifier provenance additionally binds `candidate_tree + policy +
  root/epoch`.
- `candidate_tree: null` is allowed only for pre-queue observation. An enforce
  permit/collection requires a candidate tree; a null candidate in enforce is
  INCOMPLETE.
- The collector signs only the raw collection; it does not assert `trust`. The
  verifier emits a separate **EvidenceSummary** with:
  - `raw`: unsigned/unregistered, never satisfies a required type;
  - `claimed`: signed with provenance but no functionary match, never satisfies
    a required type;
  - `verified`: signature + pinned functionary + freshness + per-item artifact
    consistency; a required type must have a `verified` item.
- Sandbox-origin bytes are `raw` unless an observer/collector outside the
  sandbox wraps and signs them. A sandbox-held key never establishes trust.
- A test result is `verified` only when both the result channel and the test
  inputs/config are outside candidate control: separate process/container,
  clean import path, pinned launcher/config, a result/exit code the candidate
  cannot rewrite, and a base-controlled/hidden or digest-pinned test corpus.
  Candidate changes to tests, `conftest.py`, `sitecustomize.py`, `.pth`, pytest
  config, or startup hooks invalidate a required test or escalate to C0. If the
  verifier executes candidate code in the same interpreter that writes the
  result, or the candidate can change the tests, the report is `claimed`, even
  with valid SLSA provenance, and cannot satisfy a required `test` type for R2+.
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
    required: [dependency_scan, sbom]
    rego: [...]
artifacts:
  bind: [base, head, candidate_tree, diff_digest]
```

Rules:

- The policy is a signed DSSE document with `id/version/issued_at/expires/
  audience/epoch`; an expired or wrong-audience policy fails.
- It is signed by the policy role threshold from the root manifest; a policy
  signed by an unlisted key is not authoritative.
- Functionaries are references to the root-signed [seat registry](../admission/seat-registry.md)
  and verifier registry; a valid signature by an unlisted key is `claimed`, and
  unsigned evidence is `raw`.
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

1. Verify the raw collection signature and each envelope's certificate/key
   chain; a sandbox key is not a trust signer.
2. Map the signer to a functionary in the signed policy; unlisted => `claimed`
   (never satisfies a required type).
3. Check freshness/expiry, nonce/epoch, root manifest digest.
4. Check per-item subject binding and collection artifact consistency:
   base/head/candidate tree/diff/policy digest match the landing object and
   across stages.
5. Evaluate Rego policies with strict-builtin-errors; collect `deny`.
6. Check required types/coverage/multiplicity; missing/unobserved => INCOMPLETE.
7. Produce and sign an **EvidenceSummary** referencing `collection_digest`:
   per-item `raw|claimed|verified` + coverage + aggregate
   PASS/BLOCKED/INCOMPLETE.
8. Bind the collection digest and summary digest into the DecisionReceipt and
   Permit.

## 7. Collectors

A collector is a small port, not a trust root:

```
EvidenceCollector:
  kind
  collect(context, required_types) -> raw envelopes
  sign(collection) -> signed raw collection | null
  store(collection) -> pointer
  query(pointer) -> collection
  capabilities() -> {types, signer, offline, retention}
```

Collectors may wrap Witness, Chainloop, Skylos, git-ai, PR-Agent/OpenQodex,
OPA, cosign/SLSA/SBOM, or native scripts. A collector's output is raw evidence;
the verifier derives the assessment. A collector that cannot sign produces
`raw` items. In enforce mode, sandbox-origin bytes must be wrapped and signed by
an observer/collector outside the sandbox; the sandbox never holds the trust key.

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
  `{uri, digest, media_type, retention_class, expires_at}`.
- Define retention classes per evidence kind (`decision`, `audit`, `debug`,
  `ephemeral`) and an audit floor tied to the permit/ledger horizon; GC must
  not delete evidence needed to re-verify a recorded decision. `ephemeral` is
  never allowed for a required enforce item.
- Redaction happens **before** the digest is computed; the collection records
  the redaction ruleset/version, count, and any redaction failure as
  INCOMPLETE. Raw secrets/PII are never written to the ledger or receipt.
- Evidence storage is access-controlled and encrypted at rest; the retention
  policy names the legal/privacy owner. Redacted transcripts are marked as
  weaker coverage, not silently treated as full evidence.
- Offline verification needs the collection, policy, root manifest + revocation
  set, keys/roots, landing object, and a trusted time/checkpoint reference.
  Stale/unknown time or missing revocation data => INCOMPLETE.
- Archivista-like graph storage is an optional index, not authority; the
  collection/policy digests are the source of truth.
- Deduplicate by digest; retain conflicting items for audit when a conflict is
  detected.

## 9. Integration

- **DecisionReceipt**: includes `evidence_collection_digest`,
  `evidence_summary_digest`, per-check `evidence_digest`,
  `root_manifest_digest`, `epoch`, `root_checkpoint_seq`,
  `root_checkpoint_digest`, `root_checkpoint_state`, `ledger_checkpoint_seq`, `ledger_checkpoint_digest`,
  `evidence_expires_at`, and coverage.
- **Permit**: references the collection and summary digests; a permit is not
  issued for an INCOMPLETE collection or a summary that is not verifier-signed.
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
| Signer not a functionary | Claimed; excluded from required types |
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

Canonical status, owner, dependency, and next action are tracked in the
[design decision register](../research/design-decision-register.md). This page records context only; it does not
duplicate the open-decision list.

## 13. References

- [Witness teardown](../../reports/audits/2026-12-10-tuf-tekton-witness-teardown.md)
- [ADR 0048](../../adr/0048-evidence-collection.md)
- Witness v0.12.0 `docs/concepts/policy.md`,
  `docs/about/how-witness-works.md`, `docs/tutorials/getting-started.md`.
- in-toto attestation and DSSE specifications.
