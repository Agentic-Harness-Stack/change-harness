# Page audit: docs/design/verification/conformance-vectors.md

Base: `74b3f62`
Lifecycle: target (illustrative design fixtures)
Audit state: design-judged
Doc reader: Kilo (coverage-2)
Code verifier: Kilo (coverage-2)
Evidence: full page read; JSON parsing of all four fenced vectors; reference
links; related public-profile/design-assurance status at `74b3f62`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **target design fixtures**, 2026-12-10. This page provides illustrative JSON vectors and negative cases for ADR 0047/0048. They are design fixtures, not executable tests; P1 turns them into conformance tests. No real keys, digests, or secrets." (L3-6) | status/scope | target | Header is explicit; all digests/keys are placeholders; no runner consumes this page. | verified | Correct target/non-executable label. |
| C02 | Related pages: public profile, verifier provenance, evidence collection, landing authority, root lifecycle, seat registry, decision register. (L8-14) | dependency/path | current | All seven linked files exist; links resolve. | verified | No broken dependency. |
| C03 | Verifier provenance vector uses in-toto Statement v1 + SLSA provenance v1 with subject evidence/tree, build definition, external/internal parameters, resolved dependencies and run details; acceptance requires pinned builder, matching digests, unique invocation, DSSE signature and freshness. (L16-84) | schema/protocol | target | Illustrative JSON parses; no `VerifierProvenance` schema or executable fixture exists. `docs/design/verification/public-profile.md:218-236` says the R2 vector is illustrative. | not-applicable | Target wire design; correctly not executable. |
| C04 | Raw EvidenceCollection vector: schema `change-harness/evidence-collection/v1`, subject repo/base/head/tree/policy/epoch, coverage, six items, conflicts, collection digest; JCS preimage covers header + items + conflicts, excludes collection_digest/trust/summary; item order `(kind, type, signer.key_id, digest)`. (L86-193) | schema/protocol | target | JSON parses; the page's two review items have different signers/digests; no schema file or executable vector exists. | not-applicable | Target design; no implementation. |
| C05 | EvidenceSummary vector: collection digest, verifier key, coverage activity/authority/incomplete reasons, six item trust reasons, `summary_result: PASS`, signature bundle; `PASS|BLOCKED|INCOMPLETE` maps to `ALLOW|DENY|INCOMPLETE`; executable fixtures required. (L195-224) | schema/protocol | target | JSON parses; no summary schema or runner. The mapping is consistent with the target contract (`design-contract.md:272-275`). | not-applicable | Target design; correctly not executable. |
| C06 | EvidencePolicy vector: `evidence-policy/v1`, id/version/issued/expires/audience, root manifest, epoch, per-type `max_age_seconds`/`required_coverage`/`min_trust`, stages, Rego module digests, artifact binding. (L226-267) | schema/protocol | target | JSON parses; no policy schema or Rego runner uses this vector. | not-applicable | Target design. |
| C07 | Negative cases V-N1-V-N9, E-N1-E-N10, L-N1-L-N4 with expected INCOMPLETE/REFUSED/FROZEN/REPLAY/INCIDENT outcomes. (L269-295) | test cases | target | Design fixtures; no executable tests named after these IDs. | not-applicable | Target negative-case catalog. |
| C08 | P1 mapping: schema validation fixtures for VerifierProvenance/EvidenceCollection/EvidenceSummary/EvidencePolicy; positive happy path; negative tests; conformance document; no runtime dependency or new signature format. (L297-306) | plan | target | No such conformance runner/fixtures exist; `design-assurance-plan.md:72-79` still lists this as phase work. | not-found | Target plan; not executed. |
| C09 | References: verifier provenance (ADR 0047), evidence collection (ADR 0048), landing authority, root lifecycle, standards claim register, decision register. (L308-315) | dependency/path | current | All six targets exist; links resolve. | verified | No broken links. |
| C10 | "Acceptance: this is an illustrative target vector, not yet an executable fixture." (L186-193) | status | target | Confirmed: no test imports this page or validates these blocks. | verified | Accurate non-claim. |
| C11 | "The R2 policy below requires two review seats; the collection now carries two distinct review items." (L189-193) | schema consistency | target | The collection contains two `review-attestation/v1` items with seat-a/seat-b signers; the policy in `C06` sets `review.min_seats: 2`. | verified | Internally consistent. |
| C12 | "No real keys, digests, or secrets." (L6) | security/non-claim | current | All key/digest values are angle-bracket placeholders; no PEM/private material. | verified | No secret material. |
| C13 | All four fenced JSON blocks are syntactically valid (not just illustrative prose). | fixture quality | current | Direct `json.loads` parse of each fenced block succeeded on 2026-12-13. | verified | Formatting only; one `ledger_checkpoint_digest` line is misindented but remains valid JSON. |

## Findings

- The page does what it claims: it is a target design fixture set, not an
  executable conformance suite. `C01`, `C08`, and `C10` are consistent.
- No implementation/schema/vector exists for these four documents; the page
  correctly says P1 must build them. `public-profile.md:228-236` confirms the R2
  vector is still illustrative.
- `C11` is internally consistent with the policy vector (two review seats, two
  review items). All JSON parses; the vectors are syntactically usable as a
  starting point.
- No broken links and no current-enforcement claim.
- Target claims correctly not implemented: executable schema validation,
  positive/negative fixtures, conformance document, and any external
  producer/consumer.
- No contradiction found. The only cosmetic issue is JSON indentation on
  `ledger_checkpoint_digest` (line 43), not a semantic error.

## Dependencies

- All referenced design pages, ADRs, and registers exist.
- No runtime dependency or new signature format is introduced by the page.

## Proposed disposition

- `drift_type`: none
- `design_disposition`: keep-current
- `repair_target`: none
- `owner_decision`: no
- Next action: none for this page. When P1 starts, turn the positive and
  negative vectors into executable schema/fixture tests and keep this page as
  the design source; do not cite it as a conformance claim before then.
