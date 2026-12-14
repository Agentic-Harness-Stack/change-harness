# Page audit: docs/design/verification/fixtures/public-profile-negative/README.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main; ledger base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`)
Lifecycle: target/draft (negative design fixtures; tests assert rejection)
Audit state: code-verified
Doc reader: Page Auditor (wave 2-1)
Code verifier: Page Auditor (wave 2-1)

This page is new since the ledger base. No ledger, source, or existing doc was edited.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **draft design fixtures**, 2026-12-13. Each file is intentionally invalid for the named published schema; tests assert rejection." (L3-L4) | status/test | current | `tests/contract/schemas/test_public_negative_fixtures.py:9-36`; test passes for all eight cases | verified | none |
| C02 | `collection-missing-ledger-digest.json` -> EvidenceCollection -> missing required `ledger_checkpoint_digest` (L8) | schema rejection | current | validator error: `$: missing required field 'ledger_checkpoint_digest'`; `spec/public/schemas/evidence-collection.schema.json:12` | verified | none |
| C03 | `collection-invalid-signer-kind.json` -> EvidenceCollection -> signer kind outside the enum (L9) | schema rejection | current | validator error: `$.items[0].signer.kind: 'human' is not one of ['key','certificate','workload','seat']`; schema `evidence-collection.schema.json:128` | verified | none |
| C04 | `decision-invalid-verdict.json` -> DecisionReceipt -> `PASS` is not a gate verdict (L10) | schema rejection | current | validator error: `$.verdict: 'PASS' is not one of ['ALLOW','DENY','INCOMPLETE']`; `decision-receipt.schema.json:30` | verified | none |
| C05 | `landing-missing-permit.json` -> LandingReceipt -> missing required `permit_digest` (L11) | schema rejection | current | validator error: `$: missing required field 'permit_digest'`; `landing-receipt.schema.json:7` | verified | none |
| C06 | `bundle-decision-missing-receipt.json` -> VerificationBundle -> decision bundle lacks a decision receipt (L12) | schema rejection | current | validator error: `$.decision_receipt: value matches 0 oneOf schemas`; fixture has `"decision_receipt": null` | verified | none |
| C07 | `policy-missing-stages.json` -> EvidencePolicy -> missing required stages (L13) | schema rejection | current | validator error: `$: missing required field 'stages'` | verified | none |
| C08 | `summary-invalid-result.json` -> EvidenceSummary -> `COMPLETE` is not a summary result (L14) | schema rejection | current | validator error: `$.summary_result: 'COMPLETE' is not one of ['PASS','BLOCKED','INCOMPLETE']`; `evidence-summary.schema.json:14` | verified | none |
| C09 | `summary-missing-verifier.json` -> EvidenceSummary -> missing required verifier key (L15) | schema rejection | current | validator error: `$: missing required field 'verifier_key_id'`; the field is `verifier_key_id`, not a `verifier` object | verified | Wording could name `verifier_key_id` exactly. |
| C10 | Test asserts rejection for every listed fixture (L4) | test behavior | current | `test_public_negative_fixtures.py:9-36` runs all eight; `python -m unittest tests.contract.schemas.test_public_negative_fixtures` passes | verified | none |

## Findings

- All eight fixtures exist and are rejected by the dependency-free validator for the stated reason. No fixture is accepted by its named schema.
- `C09` wording is imprecise: the fixture omits the required `verifier_key_id` string; there is no `verifier` object in the schema. The test name and file name still communicate the intended case.
- The page's status and boundary are correct: these are draft design fixtures, not production records or conformance evidence.

## Proposed disposition

- `drift_type`: none (one optional wording improvement).
- `design_disposition`: keep-current.
- `repair_target`: none (or doc-only wording for C09).
- `owner_decision`: no.
- Next action: optionally change "missing required verifier key" to "missing required `verifier_key_id`"; no code, schema, or test change.
