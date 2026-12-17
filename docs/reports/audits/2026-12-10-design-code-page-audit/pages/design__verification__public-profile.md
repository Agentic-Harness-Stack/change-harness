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

## Post-merge revalidation 2026-12-17

**Basis.** `HEAD` = live `origin/main` = `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98`
(checked via `gh api repos/Agentic-Harness-Stack/change-harness/commits/main`).
#998 (`01443f24`, commit `faa4350b`, merged 2026-12-15) changed this page and
`spec/public/**`; 67 commits landed since the prior audit base. Read-only checks
at 5d98d0fd:

- `spec/public/README.md:3-31` and `spec/public/profile.md:3-10` now label the
  publication **published public draft v1**, owner-bootstrap (not a root-signed
  C0 approval; Standard 2-of-3 root still required).
- Seven schemas exist under `spec/public/schemas/` with `$id` prefix
  `https://changeharness.dev/spec/public/v1/`: evidence-collection,
  evidence-policy, evidence-summary, decision-receipt, landing-receipt,
  verification-bundle, dsse-envelope. ACA remains planned
  (`spec/public/README.md:12-19`).
- Tests (all OK): `tests.contract.docs.test_public_profile_fixtures` (3),
  `tests.contract.schemas.test_public_schemas` (4),
  `tests.contract.schemas.test_public_bundle_fixtures` (4),
  `tests.contract.schemas.test_public_negative_fixtures` (1),
  `tests.formal.test_landing_model` (10) — 22 tests total.
- Local design draft
  `docs/design/verification/schemas/evidence-collection.schema.json` fails all
  five R2 fixtures (`unexpected field 'issued_at'`) because it was not updated
  by #998; the published schema passes.

| Claim (current lines) | Status at 5d98d0fd | Evidence |
|---|---|---|
| C1 status/dependency (L3-9) | verified (superseded label) | Page now says "design source for published public draft v1"; matches `spec/public/README.md:3-7`; no `conforms` claim (`standards-claim-register.md:18-20`). |
| C2 public/internal object boundary (L33-45) | verified target | Matches `spec/public/profile.md:33-47`; no ACA/DecisionReceipt/LandingReceipt implementation in `src/`; authorization remains permit-only. |
| C3 DSSE/JCS (L49-60) | contradicted as implemented; target | `src/change_harness/evidence/dsse.py:21` still hardcodes `application/vnd.in-toto+json` and rejects other payload types (`:107-111`); `evidence/canonical.py:15-25` is sorted compact JSON, not RFC 8785 JCS. |
| C4 payload-type table (L62-73) | contradicted header; table matches spec | L62 "schema `$id` is not yet published" is false: seven published schemas carry versioned `$id`s; table matches `spec/public/profile.md:72-80` for six wire objects; ACA schema planned. |
| C5 immutable versioned `$id` (L75-79) | verified policy; stale surrounding text | Published schema `$id`s + `spec/public/README.md:26-28`; but L62/L275 still say schemas/$ids are unpublished. |
| C6 evidence item fields (L83-104) | contradicted (stale vs normative spec) | Page item block L96 lacks required `issued_at`; `spec/public/profile.md:104` and `spec/public/schemas/evidence-collection.schema.json` require it; all five R2 fixtures include it. |
| C7 required-type mapping (L106-119) | verified target | Matches `spec/public/profile.md:106-118`; no runtime mapping implementation. |
| C8 EvidenceCollection fields/digest (L121-155) | verified design; not production | Matches `spec/public/profile.md:121-155`; published schema validates R2 positive collection (`test_public_schemas.py:71-84`); executable fixture computes collection digest (`test_public_profile_fixtures.py`); no production JCS/collection engine. |
| C9 verified/claimed/raw rule (L153-155) | verified target / partial vectors | Matches spec; executable fixtures cover missing required type/wrong candidate/forged signer/one seat (`test_public_profile_fixtures.py:183-205`), not expired/conflict cases. |
| C10 EvidenceSummary (L157-173) | contradicted (coverage wording) | Page L171 says "activity/independence coverage"; `spec/public/profile.md:179-181` (from #998) says activity/**authority** coverage and independence as `independence_class` on receipts. Published summary schema validates R2 summary. |
| C11 receipts (L175-195) | contradicted (stale fields); legacy half verified | Page DecisionReceipt fields omit `issued_at/expires_at/nonce`, LandingReceipt omits `receipt_id/coverage/issued_at/nonce`; `spec/public/profile.md:190-201`, `decision-receipt.schema.json:151-175`, `landing-receipt.schema.json:7` require them. Current `receipt/v0.1` remains legacy (`verification/receipt.py:22-45`). |
| C12 VerificationBundle (L197-234) | contradicted (stale required sets) | Page L226-230 omits permit/keys requirements now in `spec/public/profile.md:231-240` (landing requires permit; decision permit optional/null; `keys` non-empty for landing). Published bundle schema + fixtures pass. |
| C13 error semantics (L236-251) | verified target | Matches spec §8; no production collection/summary engine to exercise table. |
| C14 existing artifacts (L253-270) | partially contradicted | Executable R2 corpus + cross-language ledger vector verified (`tests/unit/admission/test_ledger.py:337-352`; `gate/github/tests/merge_pr.test.mjs:874`). L266 "illustrative for the future schema" is stale: schemas are published and positive collection/policy/summary validate against them (`test_public_schemas.py:59-87`). |
| C15 interoperability gates/open items (L272-290) | contradicted (stale gate state) | L275-277 still says "publish ... EvidenceCollection (then Policy/Summary/Receipt)" and "make the positive R2 vector executable ... against the schema"; six schemas are published and the positive fixture is validated by `test_public_schemas.py:59-84`. Remaining gates: ACA schema, external producer/consumer, D6 neutral home, full JCS vectors. |

### Findings

- **#998 corrected the normative spec but not this design source.** A direct
  diff of `docs/design/verification/public-profile.md` against
  `spec/public/profile.md` shows this page is missing the #998 corrections:
  DSSE payload/wrapper distinction and digest definitions, `issued_at`, the
  activity/authority coverage split, receipt freshness fields, bundle required
  sets, and the updated conformance-artifact list. The page is still labeled
  "design source" next to a normative publication that now disagrees with it;
  that is a doc-to-doc contradiction, not just target-not-implemented.
- **Publication status is only partly fixed here.** L62 "schema `$id` is not
  yet published", L57 "before publishing the schema", and L275 item 2 remain
  stale after `spec/public` publication. L77 "not a published C0 schema" is
  technically true of the *local draft* but ambiguous because published v1
  drafts now exist with owner-bootstrap status.
- **The local draft schema is stale.** `docs/design/verification/schemas/evidence-collection.schema.json:1-4,50+`
  has draft `$id` and lacks `issued_at`; none of the five R2 fixtures validates
  against it. It is linked from this page L76 as the design draft.
- **Target implementation gaps remain real.** DSSE payload-type limitation,
  non-JCS canonicalization, and absent EvidenceCollection/EvidenceSummary/
  VerificationBundle runtime remain `valid-unimplemented`; the page should not
  be read as an implementation claim.
- **Ledger metadata (not edited):** the ledger still carries this page as
  `"lifecycle": "target"` with finding summary "target; spec/public absent";
  the latter is now stale. Coordinator should correct the ledger summary.
- **Cross-page:** `docs/design/research/external-review-packet.md:42,88` still
  calls this public profile "draft target" and lists spec/public publication as
  a blocker; `docs/design/verification/schemas/README.md:12-13` still claims
  the local draft validates all five fixtures (it does not).

### Proposed disposition (2026-12-17)

- `drift_type`: `sync-drift` (design source vs normative spec/public after
  #998) + `valid-unimplemented` for the target wire objects.
- `design_disposition`: `update-doc` — either port the #998 corrections into
  this design source or trim it to rationale + pointer to `spec/public/profile.md`
  (remove duplicated normative field lists that keep drifting). Do not keep
  two divergent normative descriptions.
- `repair_target`: doc (public-profile design source, schema draft, packet,
  schemas README); implementation remains future work.
- `owner_decision`: yes for D6 (neutral namespace/home) and D8 (first external
  producer/consumer); root ceremony/live C0 remains a root-owner decision
  (`spec/public/README.md:3-6`). No new owner decision needed for the
  owner-bootstrap publication label.
- Close verdict: **not closeable as `keep-current`**; close as `update-doc`
  after syncing the design source with #998. Target implementation stays open.
- Next action: sync L54-79, L96, L171-195, L226-230, L266-290 with
  `spec/public/profile.md`; fix or retire the local EvidenceCollection draft;
  update the packet/schemas README rows; then revalidate against the normative
  spec. No source, doc outside this report, or ledger edits from this task.
