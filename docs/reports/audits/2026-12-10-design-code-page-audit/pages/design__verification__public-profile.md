# Page audit: docs/design/verification/public-profile.md

Base: `74b3f6244283726798a613248e4259de9bccce66`
Lifecycle: target (draft public profile; the ledger triage says "current", which is wrong)
Audit state: design-judged (current-artifact checks included)
Doc reader: kilo (coverage-3)
Code verifier: kilo (same pass, read-only repo inspection)

Labeling: the page is correctly self-labeled: "Status: **draft target profile**,
2026-12-12 ... a design contract, not a published schema or conformance claim.
`spec/public/profile.md` and the versioned JSON Schemas remain required
implementation artifacts; until they exist, this page must not be cited as 'the
public contract' or 'conforms'." (L3-7). The ledger's `lifecycle: "current"` for
this page conflicts with that label; the page is target/draft.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | Status draft target profile; `spec/public/profile.md` and versioned JSON Schemas are required; do not cite as public contract or `conforms` until they exist (L3-7). | status/dependency | target | Page L3-7; `spec/public/` does not exist (`ls spec/public` fails); no public schemas; standards register says no `conforms` claim (`docs/design/research/standards-claim-register.md:10-20`) | verified | Correct label and missing-artifact statement. |
| C2 | Public objects: ACA, EvidenceCollection, EvidencePolicy, EvidenceSummary, DecisionReceipt, LandingReceipt; internal authorization objects: Permit, RootManifest, RootCheckpoint, FreezeRecord, C0Approval; ACA is an observation predicate, receipts record proof/coverage but never authorize, only a permit bound to the landing object authorizes (L31-43). | boundary/authority | target | Page L31-43; no ACA/DecisionReceipt/LandingReceipt implementation in `src/`; current receipt is `change-harness/receipt/v0.1` (`spec/admission/schemas/receipt.schema.json:7-38`); permit is the authorization object (`merge-permit.schema.json:7-30`) | not-applicable | Target boundary; it matches ADR 0045/D43 but is not implemented. |
| C3 | Every public object is a DSSE v1 envelope; `payloadType` unique per object type; signatures over PAE and excluded from the payload; JCS (RFC 8785) canonicalization unless the predicate defines its own; detached Sigstore/DSSE bundle may carry signatures; no bare `messageSignature` in v1; no private envelope where in-toto/DSSE/Sigstore exists (L47-56). | envelope/schema | target | Page L47-56; current DSSE module hardcodes `application/vnd.in-toto+json` and rejects other types (`src/change_harness/evidence/dsse.py:21,110-113`); canonicalization is sorted compact JSON, not RFC 8785 (`src/change_harness/evidence/canonical.py:15-25`); no per-object payload types | contradicted | Target only. The current DSSE primitive cannot carry the planned public object types, and canonicalization is not JCS. |
| C4 | Planned payload types table (ACA, EvidenceCollection, EvidencePolicy, EvidenceSummary, DecisionReceipt, LandingReceipt; Permit/RootManifest/RootCheckpoint internal) (L58-69). | schema/payloadType | target | Page L58-69; no `spec/public` schema/payload types; no such strings in `src/`/`spec/` (`grep` for `application/vnd.change-harness` finds no implementation) | not-found | Target only, explicitly marked draft/planned. |
| C5 | Schema `$id`s must be immutable and versioned by path; incompatible field additions create a new version and never edit an existing `$id` (L71-73). | schema/versioning | target | Page L71-73; no public schema `$id`s exist | not-applicable | Target policy; no implementation. |
| C6 | Evidence item fields: kind, type, digest, signer, subject (repo/base/head/head_tree/candidate_tree/diff_digest/policy_digest), coverage, policy_digest, expires_at, nonce, epoch; every item binds its own subject; review may bind head tree for R1/R2 but target R3 binds candidate tree; tests/scans bind candidate tree and require base-controlled/hidden or digest-pinned inputs (L77-98). | schema/fields | target | Page L77-98; no evidence-collection schema under `spec/`; no item model in `src/change_harness/evidence/` (only artifact/dsse/intoto/junit/test_manifest) | not-found | Target only. |
| C7 | Required-type mapping: verifier_provenance -> SLSA provenance; test -> change-harness/test-report/v1; policy_decision -> policy-decision/v1; dependency_scan -> dependency-scan/v1; review_attestation -> review-attestation/v1; sbom -> CycloneDX/SPDX; aibom -> aibom/v1; a policy may add types only after the mapping is published (L100-113). | schema/mapping | target | Page L100-113; no EvidencePolicy schema/type mapping in `spec/` or `src/`; integration manifests are format descriptors, not this mapping (`integrations/README.md`; `spec/integrations/`) | not-found | Target only. |
| C8 | EvidenceCollection payload fields (schema/repo/change_ref, base/head/candidate tree, diff_digest, policy_digest, evidence_policy_digest, root_manifest_digest, epoch, root checkpoint seq/digest/state, freeze seq/record digest, ledger checkpoint seq/digest, seat registry digest/version/epoch, items, conflicts, coverage) and JCS digest preimage excluding collection_digest/trust/summary, items sorted/deduped; invalid if subject binding missing or item from another subject (L117-144). | schema/digest | target | Page L117-144; no EvidenceCollection class/schema; no JCS implementation; only illustrative vectors (`docs/design/verification/conformance-vectors.md:86-186`) | not-found | Target only. The digest preimage is a design definition, not executable. |
| C9 | Required types must be `verified`; `claimed` and `raw` never satisfy a required type; missing/expired/conflicting/below-trust evidence is `INCOMPLETE`, never `PASS` (L146-148). | policy/trust | target | Page L146-148; design decisions D25/D26 support the rule (`design-decision-register.md:41-43`); no EvidencePolicy/collection implementation to enforce it | not-applicable | Target rule; dependency on the missing collection/policy objects. |
| C10 | EvidenceSummary is verifier-signed and maps PASS/BLOCKED/INCOMPLETE to ALLOW/DENY/INCOMPLETE; PASS only with a valid permit; summary carries per-item raw/claimed/verified, coverage, reasons, collection digest, verifier signature; PASS is not a permit (L152-166). | schema/verdict | target | Page L152-166; no EvidenceSummary implementation; current gate report/verdict is a different object (`gate/github/check_run.mjs`; `spec/admission/schemas/policy-decision.schema.json`) | not-found | Target only; do not conflate with the current gate verdict. |
| C11 | DecisionReceipt/LandingReceipt bind permit digest, landing object/candidate tree, policy/epoch, evidence collection/summary/provenance digests, root/checkpoint/freeze/ledger/consumption, coverage, detached signature bundle, no embedded signature; `RECEIPT_PENDING` is operational, a missing receipt is not a successful landing; current v0.1 receipt is not the target public object (L170-182). | schema/receipt | target + current | Page L170-182; current `receipt.schema.json:7-38` is `change-harness/receipt/v0.1` with `permit_bundle_digest`, empty `signatures`, landed tree; it is a landing receipt, not the target DecisionReceipt/LandingReceipt v1; no DecisionReceipt implementation | verified | Current v0.1 half is accurate; target receipts are absent. |
| C12 | VerificationBundle: self-contained non-secret bundle with root manifest/checkpoint, freeze record, revocations, seat registry, policy, evidence collection/summary, permit, receipt, public keys/certs; replayable offline; missing current anchor => INCOMPLETE/FROZEN, never PASS (L186-207). | schema/offline | target | Page L186-207; no `VerificationBundle` type/module in `src/`/`spec/` (`grep` returns no implementation) | not-found | Target only. |
| C13 | Error semantics: missing required type / expired / wrong subject / unsigned / untrusted functionary / duplicate conflict / tampered collection / unsupported schema / valid summary without permit / missing freeze-anchor map to INCOMPLETE, DENY, FROZEN, or incident; no error path yields PASS or a permit (L211-224). | error/authority | target | Page L211-224; no collection/summary/verification-bundle implementation to exercise the table; current gate fail-closed behavior is separate | not-applicable | Target contract; needs executable vectors. |
| C14 | Existing artifacts: ledger-event signature has a cross-language (Node/Python) vector; R2 collection/summary/policy vector is illustrative and must be executable; negative vectors cover forged check, self-graded test, wrong tree, expired evidence, replay, incomplete collection (L228-235). | test/status | current | `tests/fixtures/ledger-event-signature.json:1-24`; Python `tests/unit/admission/test_ledger.py:337-350`; Node `gate/github/tests/merge_pr.test.mjs:633-665`; R2 vector marked illustrative (`conformance-vectors.md:186-195,220`); negative table includes V-N/E-N/L-N cases (`conformance-vectors.md:276-299`) | verified | Accurate. |
| C15 | Before claiming interoperability: publish `spec/public/profile.md` + payload types; publish schemas for ACA/EvidenceCollection then Policy/Summary/Receipt; make the R2 vector executable; add external producer and consumer; decide D6 neutral home before using `change-harness.dev` publicly (L237-247); open items include ACA fields, $id namespace, Sigstore bundle, D6/D8, executable vectors/adoption (L249-255). | status/blockers | target | Page L237-255; no `spec/public/profile.md`; no public schemas; R2 vector illustrative; no external producer/consumer; D6/D8 recommended (`design-decision-register.md:22,24`) | not-applicable | Correct gate list; none of the gates is met. |

## Findings

- The page is correctly draft/target and does not claim a published contract or
  conformance. `spec/public/profile.md` and public schemas do not exist, and the
  standards register has no `conforms` claim. The page's warning is accurate.
- `C3` is the main technical gap: the current DSSE module is an in-toto-only
  primitive (`PAYLOAD_TYPE = application/vnd.in-toto+json`,
  `evidence/dsse.py:21,110-113`), and canonical JSON is sorted compact JSON, not
  RFC 8785 JCS (`evidence/canonical.py:15-25`). The target profile's "unique
  payloadType per object" and JCS rule require new code, not just schemas.
- `C8`/`C10`/`C12`: EvidenceCollection, EvidenceSummary, and VerificationBundle
  have no implementation or schema. The only related artifacts are illustrative
  conformance vectors, which the page correctly says must be made executable.
- `C11`: the current v0.1 receipt is a landing receipt that names a detached
  permit bundle and forbids embedded signatures
  (`spec/admission/schemas/receipt.schema.json:7-38`). It is not the target
  public DecisionReceipt/LandingReceipt, and the page says so. That half is
  verified.
- `C14`: the cross-language ledger-event vector is real: the same fixture is
  verified by a Python test and a Node test. The R2 collection/summary/policy
  vector remains illustrative. The negative-vector table is design text, not an
  executable suite.
- `C15`: D6 (neutral home) and D8 (first external producer/consumer) are
  recommended, not decided. The page cannot close interoperability without
  those owner/ecosystem decisions.
- Ledger label drift: `ledger.jsonl` records `"lifecycle": "current"` for this
  page, but the page says draft target. That is an audit-ledger label error, not
  a page contradiction. Do not edit the ledger in this task; the coordinator
  should correct it.
- No current-state overclaim in the page. The target objects and gates are
  clearly marked.

## Proposed disposition

- `drift_type`: `valid-unimplemented` (the public profile is a target design;
  the implementation artifacts are absent as stated). The only correction is the
  ledger lifecycle label, outside the page.
- `design_disposition`: keep the draft target profile. Do not publish or cite it
  as the public contract until `spec/public/profile.md`, the versioned schemas,
  the executable R2 vector, and an external producer/consumer exist.
- `repair_target`: none in the page; future implementation and owner/ecosystem
  decisions. Correct the ledger's `lifecycle` field from `current` to
  `target`/`research` as an audit-processing fix.
- `owner_decision`: yes for D6 (neutral home/namespace) and D8 (first external
  producer/consumer); the page cannot settle them.
- Next action: add `spec/public/profile.md` and schemas, make the R2 vector
  executable, then add an external producer/consumer. Keep the page's status
  warning until all five interoperability gates are met.
