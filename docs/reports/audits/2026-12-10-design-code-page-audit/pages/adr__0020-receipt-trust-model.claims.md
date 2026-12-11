# Page audit: docs/adr/0020-receipt-trust-model.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (accepted decision with shipped schema/code; verification record is historical; ADR 0045 terminology amendment)
Audit state: claims-extracted
Doc reader: Kilo (batch2-doc-3)
Code verifier: unassigned

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C1 | "Accepted by ADR 0040 (2026-12-09); shipped receipt schema/code." (L3) | status | current | `docs/adr/0020-receipt-trust-model.md`; ADR 0040; `spec/admission/schemas/`; `src/change_harness/receipt.py` | — | pending | Verify the schema/code was actually shipped and ADR 0040 acceptance is recorded. |
| C2 | "Merged under the owner's standing instruction that changes to this repository may be landed without per-change root signature." (L5-6) | authority | current | ADR text; `docs/design/authority/c0-and-root.md` | — | pending | Owner authority claim; check it is still the standing instruction. |
| C3 | "Baseline: measured against `main` at `e385a54`, synced 2026-11-30." (L7) | baseline | historical | Git history; `main` | — | pending | Point-in-time baseline; do not compare to current `main` without noting the base. |
| C4 | "the "receipt" in this ADR is the landed-result record (now called **LandingReceipt**)." (L11-12) | terminology/status | current | ADR 0045; `src/change_harness/receipt.py`; design docs | — | pending | ADR 0045 terminology amendment. |
| C5 | "ADR 0045 adds a separate **DecisionReceipt** ... It follows the same rule: no embedded signature; it names a detached signature bundle and is not authority. The permit remains the only merge authorization." (L12-15) | authority/schema | current | ADR 0045; `src/change_harness/receipt.py`; permit verification | — | pending | Distinguish LandingReceipt from DecisionReceipt; do not conflate. |
| C6 | "`receipt.schema.json` required `signatures` to contain at least one entry." (L19) | schema | historical | `spec/admission/schemas/receipt.schema.json`; Git history | — | pending | Describes the pre-decision schema; compare only against the historical revision. |
| C7 | "The permit schema does the opposite and pins the same array to `const: []`" (L20) | schema | current | `spec/admission/schemas/merge-permit.schema.json` | — | pending | — |
| C8 | "Embedded signatures are NOT a trust input. Trust comes only from the external cosign bundle verified by cli.py / merge_pr.mjs; verify.py never reads this array. It MUST be empty..." (L22-25) | authority/schema | current | `src/change_harness/verification/verify.py`; `scripts/ops/merge_pr.py`; permit verification | — | pending | `cli.py`/`merge_pr.mjs` are not repo paths; identify the actual consumers. |
| C9 | "the only actor that assembles a receipt is the component that performed the merge" (L28-29) | behavior/authority | current | Merger code (`scripts/ops/merge_pr.py`, `src/change_harness/`); receipt assembly | — | pending | Architecture/behavior claim; check whether any other producer now assembles receipts. |
| C10 | "`signatures` becomes `const: []`." (L50) | schema | current | `spec/admission/schemas/receipt.schema.json` | — | pending | — |
| C11 | "The receipt gains `permit_bundle_digest` (required, `sha256:<64 hex>`) naming the detached cosign bundle over the permit it describes, and `signed_payload_digest` (optional) naming the payload that signature covered." (L50-53) | schema/fields | current | `spec/admission/schemas/receipt.schema.json`; `src/change_harness/receipt.py` | — | pending | Required/optional status and digest pattern are testable. |
| C12 | "An agent may assemble the receipt. It still cannot make one authoritative, because everything it writes is checked against evidence it cannot forge." (L55-56) | authority/behavior | current | Receipt verification; permit binding checks | — | pending | — |
| C13 | "L1 shape ... `change_harness.receipt.shape_errors`" (L64) | path/symbol | current | `src/change_harness/receipt.py`; `src/change_harness/verification/receipt.py` | — | pending | Symbol location to verify; page names `change_harness.receipt`. |
| C14 | "L2 binding ... `permit_id`, `head_sha` and `landed_tree_sha` equal the permit's, and `git rev-parse <merge_commit_sha>^{tree}` equals `landed_tree_sha`" (L65) | fields/behavior | current | Receipt/permit binding code; `git` | — | pending | Exact field set and comparison target. |
| C15 | "`cosign verify-blob --key root/trusted-permit.pub --bundle <bundle> <permit.json>`, with the key digest pinned in `root/gates.lock`" (L66) | command/path | current | `root/trusted-permit.pub`; `root/gates.lock`; cosign verification path | — | pending | Check the command form and key path against current scripts. |
| C16 | "L4 provenance ... `sha256` of the bundle file equals `permit_bundle_digest`" (L67) | behavior | current | Receipt verification; bundle hashing | — | pending | — |
| C17 | "L3 is what stops a merger from lying: it can write any `landed_tree_sha` it likes, but the permit's `result_tree_sha` was signed before the merge and L2 compares them." (L69-70) | authority/security | current | Permit schema/verification; receipt binding | — | pending | — |
| C18 | "A receipt never proves anything by itself. Reading one means running L1-L4" (L74-75) | behavior/authority | current | Receipt verification docs/code | — | pending | — |
| C19 | "`tests/test_receipt.py` previously used an embedded signature as its *positive* case ... That case is now negative." (L76-77) | test behavior | current | `tests/unit/test_receipt.py` | — | pending | Page path omits `tests/unit/`; locate actual test. |
| C20 | "Any existing receipt with a non-empty `signatures` array no longer validates. None exist: no code in this repository had ever produced a receipt." (L78-79) | behavior/status | historical | Receipt schema validation; repository receipt artifacts | — | pending | Point-in-time emptiness claim; may be stale. |
| C21 | "The two places that hardcode `"signatures_verified": False` to mean "not checked" (`scripts/policy_verify_report.py`, `scripts/trusted_evidence.py`) now report a value that cannot be confused with "checked and failed"." (L80-84) | path/behavior | current | `scripts/policy_verify_report.py`; `scripts/trusted_evidence.py` | — | pending | Exact field value and semantics. |
| C22 | "Against a permit issued by `scripts/permit_issue.py` over `fd0725e..ac59bc5` on the real repository, a receipt was built and checked" (L88-89) | historical evidence | historical | `scripts/permit_issue.py`; historical commits | — | pending | Point-in-time verification record. |
| C23 | "receipt_id ... rcpt_8157c5b834f8ab592a0ede09e89ec1df" (L92); "permit_bundle_dig  sha256:f3135bb1f6812..." (L94); "landed_tree        54b94df6af7c" (L95) | schema/evidence | historical | Receipt artifacts/verification output | — | pending | Recorded values; not necessarily reproducible today. |
| C24 | "Reverse checks: a receipt carrying one embedded signature is rejected; removing `permit_bundle_digest` is rejected; a malformed digest is rejected. Emptying the verifier's rules makes the suite fail 23 assertions rather than pass silently." (L100-102) | behavior/test count | current | `tests/unit/test_receipt.py`; receipt shape/chain checks | — | pending | Count claim: 23 assertions. |

## Scope notes

- ADR status: Accepted by ADR 0040 (2026-12-09); shipped receipt schema/code (L3). The page also carries an ADR 0045 terminology note (L11-15): this ADR's "receipt" is now LandingReceipt, and a separate DecisionReceipt follows the same no-embedded-signature rule.
- Lifecycle is mixed: C1/C10-C18 are the accepted/shipped current rule; C3, C6, C20, C22, C23 are historical baseline/verification records; C20 explicitly claims no receipts had ever been produced, which is point-in-time.
- C5's "permit remains the only merge authorization" is an authority claim separate from the receipt schema claims; do not treat a receipt as authorization.
- C8 names `cli.py` and `merge_pr.mjs`, which are not paths in this repository at base; the candidate consumer surface is `scripts/ops/merge_pr.py` and the CLI package. The quote is retained verbatim as a claim.
- C13 names `change_harness.receipt.shape_errors`; the implementation surface should be located rather than assumed.

## Proposed disposition

- `drift_type`: unclassified pending code verification
- `design_disposition`: accepted; terminology amended by ADR 0045
- `repair_target`: none pending verification
- `owner_decision`: no
- Next action: code verifier to check schema fields, symbol paths, test count, and the two report scripts.
