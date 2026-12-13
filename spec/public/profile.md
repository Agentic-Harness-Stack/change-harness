# Public evidence profile v1

Status: **published public draft v1**, 2026-12-13. C0 publication is authorized
by the root principal; this is not a conformance certificate, a stable
interoperability guarantee, or a claim that an external implementation exists.
The EvidenceCollection schema is published at
[`schemas/evidence-collection.schema.json`](schemas/evidence-collection.schema.json);
the other object schemas remain planned and are marked below.

The neutral namespace/home (D6) is still open. `changeharness.dev` IDs in this
v1 are versioned publication IDs; a future neutral home adds a new version or
redirect, never edits these bytes in place.

Related: [design contract](../../docs/design/design-contract.md),
[EvidenceCollection](../../docs/design/verification/evidence-collection.md),
[verifier provenance](../../docs/design/verification/verifier-provenance.md),
[conformance vectors](../../docs/design/verification/conformance-vectors.md),
[permit and ledger](../../docs/design/permits/ledger.md),
[root lifecycle](../../docs/design/authority/root-manifest-lifecycle.md),
[standards claim register](../../docs/design/research/standards-claim-register.md),
[ADR 0045](../../docs/adr/0045-local-first-evidence-observation.md),
[ADR 0048](../../docs/adr/0048-evidence-collection.md).

## 1. Purpose and boundary

The profile is the smallest interoperable surface for an external producer or
consumer:

- a producer can emit evidence and observation records without importing Change
  Harness code;
- a consumer can verify subject binding, signatures, coverage/trust, policy
  requirements, and receipt/ACA contents without a private SDK;
- a deployment can replace the producer or consumer without changing the
  authorization model.

Public/draft objects:

- ACA (observation predicate);
- EvidenceCollection, EvidencePolicy, EvidenceSummary;
- DecisionReceipt, LandingReceipt.

Internal authorization objects:

- Permit, RootManifest, RootCheckpoint, FreezeRecord, C0Approval.

ACA is an observation predicate, not a receipt and not authorization. A
receipt records proof/coverage; it never authorizes. Only a permit bound to the
landing object authorizes.

## 2. Envelope and canonicalization

Every public object is a DSSE v1 envelope:

- `payloadType` is unique per object type;
- signatures are over DSSE PAE (`PAE(type, payload)`) and the `signatures` field
  is excluded from the signed payload;
- the payload is UTF-8 JSON canonicalized with JCS (RFC 8785), unless the
  underlying predicate (e.g. in-toto Statement) defines its own canonical form.
  The current design fixtures use an ASCII/integer subset; full RFC 8785
  boundary vectors are a conformance gate before publishing the schema;
- a detached Sigstore/DSSE bundle may carry the signatures/transparency
  material; a bare `messageSignature` is not the v1 interoperability profile;
- no private envelope is introduced where in-toto/DSSE/Sigstore already exists.

Payload types (v1 draft; only EvidenceCollection has a published schema):

| Object | `payloadType` | Role | Public |
|---|---|---|---|
| ACA | `application/vnd.change-harness.aca.v1+json` | observation predicate | draft |
| EvidenceCollection | `application/vnd.change-harness.evidence-collection.v1+json` | evidence set | draft |
| EvidencePolicy | `application/vnd.change-harness.evidence-policy.v1+json` | requirements | draft |
| EvidenceSummary | `application/vnd.change-harness.evidence-summary.v1+json` | verification result | draft |
| DecisionReceipt | `application/vnd.change-harness.decision-receipt.v1+json` | adjudication proof | draft |
| LandingReceipt | `application/vnd.change-harness.landing-receipt.v1+json` | landing proof | draft |
| Permit | internal | sole authorization | internal |
| RootManifest / RootCheckpoint | internal | trust anchor/freshness | internal |

A **design draft** of the EvidenceCollection schema is
[schemas/evidence-collection.schema.json](schemas/evidence-collection.schema.json);
it is not a published C0 schema. Schema `$id`s are immutable and versioned by path. The published
EvidenceCollection schema uses
`https://changeharness.dev/spec/public/v1/evidence-collection.schema.json`;
incompatible changes add a v2 path and never edit v1.

## 3. Subject and evidence item fields

A public evidence item must carry:

```
kind: verifier|test|policy|scan|review|agent-trace|receipt|sbom|aibom|license|other
type: <in-toto predicate type or versioned Change Harness type URI>
digest: sha256:<DSSE envelope digest; identity for sorting/dedupe/binding>
payload_digest: sha256:<JCS payload digest>
signer: {kind: key|certificate|workload|seat, identity, key_id}
subject: {
  repo, base, head, head_tree, candidate_tree,
  diff_digest, policy_digest
}
coverage: {executed[], observed[], unobserved[], reasons[]}
expires_at, nonce, epoch
```

`epoch` is item-level, not part of the signed subject object. Every item binds
its own subject; the collection header is not a substitute. A review item may
bind the head tree for R1/R2, but target R3 review binds the candidate tree (or
adds a delta attestation when `head_tree != candidate_tree`). Tests/scans bind
the candidate tree and are accepted only with base-controlled/hidden or
digest-pinned inputs/config.

Required-type mapping:

| Policy required type | Item kind | Item `type` |
|---|---|---|
| `verifier_provenance` | verifier | `https://slsa.dev/provenance/v1` |
| `test` | test | `change-harness/test-report/v1` |
| `policy_decision` | policy | `change-harness/policy-decision/v1` |
| `dependency_scan` | scan | `change-harness/dependency-scan/v1` |
| `review_attestation` | review | `change-harness/review-attestation/v1` |
| `sbom` | scan | CycloneDX or SPDX |
| `aibom` | scan | `change-harness/aibom/v1` |

A policy may add types, but the mapping must be published before an external
producer can satisfy it.

## 4. EvidenceCollection canonical digest

The collection payload contains:

```
schema, repo, change_ref,
base {commit, tree}, head {commit, tree},
candidate_tree {tree, strategy} | null,
diff_digest,
policy {id, version, digest, engine, epoch},
root_manifest_digest, epoch,
root_checkpoint_seq/digest/state,
freeze_seq/freeze_record_digest,
ledger_checkpoint_seq/digest,
seat_registry_digest/version/epoch,
coverage {executed[], observed[], unobserved[], reasons[]}
```

Items and conflicts are outside the header. Digest preimage:

```
JCS({
  header: <all collection header fields above, excluding collection_digest>,
  items: <items sorted by (kind, type, signer.key_id, digest), deduped by (signer.key_id, digest)>,
  conflicts: <canonical conflict list>
})
```

Exclude `collection_digest`, `trust`, and summary fields. A collection digest
without a subject binding, or with an item from another base/head/candidate/
policy, is invalid.

Required types must be `verified`; `claimed` and `raw` never satisfy a required
type. A missing, expired, conflicting, or below-required-trust item is
`INCOMPLETE`, never `PASS`.

## 5. EvidenceSummary result

EvidenceSummary is verifier-signed and maps collection results to a result:

```
summary_result: PASS | BLOCKED | INCOMPLETE
```

Mapping to the gate verdict:

- `PASS` → `ALLOW` only if the permit is also valid;
- `BLOCKED` → `DENY`;
- `INCOMPLETE` → `INCOMPLETE`.

The summary must carry per-item `raw|claimed|verified`, activity/independence
coverage, reasons, collection digest, and verifier signature. `PASS` is not a
permit and never authorizes.

## 6. Receipts

Receipts are public DSSE-enveloped proof records, not permits. They split by
time:

**DecisionReceipt** (pre-landing, after adjudication and before permit): decision
id, landing object/candidate tree, policy/epoch, evidence collection/summary/
provenance digests, root manifest/checkpoint, freeze record, ledger checkpoint
seq+digest, seat registry digest/version/epoch, `independence_class`
(`claimed|verified`), verdict/coverage, optional `aca_digest`, and a DSSE
signature. It does not bind a permit digest; the permit envelope binds
`decision_receipt_digest`. It does not contain a landed tree or consumption seq; ACA is
observation-only and not an enforce requirement.

**LandingReceipt** (post-landing): decision receipt digest, permit digest,
landed tree, landed member set, consumption seq, ledger checkpoint seq+digest,
and a DSSE signature. It states what is not proven via coverage/unobserved; it
does not imply global completeness.

`RECEIPT_PENDING` is an operational state; a missing receipt is not a successful
landing. The current v0.1 detached receipt is not the target public object.

## 7. VerificationBundle

A consumer needs a non-secret bundle. `bundle_type` selects the proof stage:

```
VerificationBundle {
  schema: change-harness/verification-bundle/v1,
  bundle_type: decision | landing,
  root_manifest: DSSE | digest,
  root_checkpoint: DSSE | digest,
  freeze_record: DSSE | digest | null,
  revocations: DSSE | digest,
  seat_registry: DSSE | digest,
  policy: DSSE | digest,
  evidence_collection: DSSE | digest,
  evidence_summary: DSSE | digest,
  landing_object: DSSE | digest,
  ledger_checkpoint: DSSE | digest,
  consumption_proof: DSSE | digest | null,
  permit: internal DSSE | digest | null,
  decision_receipt: DSSE | digest | null,
  landing_receipt: DSSE | digest | null,
  aca: DSSE | digest | null,
  keys/certificates: only public material
}
```

Required sets:

- `decision`: root_manifest, root_checkpoint, freeze_record, revocations,
  seat_registry, policy, evidence_collection, evidence_summary, landing_object,
  ledger_checkpoint, decision_receipt, keys/certificates. `aca` is optional.
- `landing`: all decision-required objects plus consumption_proof,
  decision_receipt (if not already carried), and landing_receipt.

A digest-only field means the consumer must fetch the object from a pinned
channel; if it cannot, the result is `INCOMPLETE`/`FROZEN`, never `PASS`. No
private keys, secrets, tokens, or mutable control-plane credentials.

## 8. Error semantics

| Condition | Result |
|---|---|
| Missing required type | INCOMPLETE |
| Expired evidence/policy/checkpoint | INCOMPLETE |
| Wrong subject/base/head/candidate | INCOMPLETE/DENY |
| Unsigned/raw required item | INCOMPLETE |
| Functionary/key not trusted | INCOMPLETE |
| Duplicate/conflict | INCOMPLETE (no majority vote) |
| Tampered collection/checkpoint | INCOMPLETE/DENY + incident |
| Unsupported schema/version | DENY/INCOMPLETE (fail closed) |
| Valid summary but no valid permit | DENY |
| Missing current freeze/root anchor | FROZEN/INCOMPLETE |

No error path yields `PASS` or a permit.

## 9. Conformance and external adoption

Existing artifacts:

- the ledger-event signature has a cross-language (Node/Python) vector;
- an executable R2 design corpus now exists under
  `docs/design/verification/fixtures/public-profile/` and is validated by
  `tests/contract/docs/test_public_profile_fixtures.py` (positive, missing
  evidence, wrong candidate, forged review, one seat);
- the R2 collection/summary/policy vector is still illustrative for the future
  schema;
- negative vectors cover forged check, self-graded test, wrong tree, expired
  evidence, replay, and incomplete collection (see
  [conformance vectors](../../docs/design/verification/conformance-vectors.md)).

Before claiming interoperability:

1. keep `spec/public/profile.md` and its published schema `$id`s versioned;
2. publish versioned JSON Schemas for ACA and EvidenceCollection (then Policy/
   Summary/Receipt);
3. make the positive R2 vector executable and run it against the schema;
4. add an external producer (e.g. Chainloop/Skylos/hook) and an external
   consumer (independent verifier) that pass the vectors and reject the negative
   cases;
5. decide the neutral namespace/home (D6) before using a `change-harness.dev`
   namespace publicly.

## 10. Open items

- exact ACA predicate fields and observation-only schema;
- schema `$id` namespace and versioning policy;
- Sigstore bundle/transparency inclusion format;
- neutral home (D6) and first external producer/consumer (D8);
- executable vectors and external adoption evidence.
