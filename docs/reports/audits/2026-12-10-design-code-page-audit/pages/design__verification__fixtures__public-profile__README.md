# Page audit: docs/design/verification/fixtures/public-profile/README.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main)
Audit bundle base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`; this page entered after that base (ledger triage base `3de7b8bb`)
Lifecycle: target/draft design corpus
Audit state: code-verified
Doc reader: Kilo (wave2-2)
Code verifier: Kilo (wave2-2, same session; commands re-run read-only)

## Verification basis

- Read: `docs/design/verification/fixtures/public-profile/README.md`, the five `r2-*.json` fixtures, `tests/contract/docs/test_public_profile_fixtures.py`, `docs/design/verification/conformance-vectors.md`, `spec/public/profile.md`, `spec/public/README.md`.
- Command run (read-only): `PYTHONPATH=src python3 -m unittest tests.contract.docs.test_public_profile_fixtures` (3 OK).
- Inspected each fixture's `expected.result`: `r2-positive.json` PASS; `r2-missing-dependency-scan.json`, `r2-wrong-candidate.json`, `r2-forged-review.json`, `r2-one-seat.json` INCOMPLETE.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **draft design corpus**, 2026-12-12." (L3) | status | current | README and fixture data are labeled draft design corpus; no production verifier is invoked. | verified | — |
| C02 | "These fixtures are validated by `tests/contract/docs/test_public_profile_fixtures.py`." (L3-4) | test/path | current | The test loads this directory (`test_public_profile_fixtures.py:19`) and evaluates all five fixtures; ran 3 OK. | verified | — |
| C03 | "They are not a production verifier or a published schema." (L4-5) | status | current | The fixtures are JSON design inputs; the test is a design-contract evaluator, not a production verifier. The published schemas live under `spec/public/schemas/`, not here. | verified | — |
| C04 | `r2-positive.json` expected PASS. (L9) | fixture/behavior | current | Fixture `expected.result` = PASS; test evaluates it and passes. | verified | — |
| C05 | `r2-missing-dependency-scan.json` expected INCOMPLETE. (L10) | fixture/behavior | current | Fixture `expected.result` = INCOMPLETE with `missing: ["dependency_scan"]`; test passes. | verified | — |
| C06 | `r2-wrong-candidate.json` expected INCOMPLETE. (L11) | fixture/behavior | current | Fixture `expected.result` = INCOMPLETE; the evaluator detects subject/candidate mismatch; test passes. | verified | — |
| C07 | `r2-forged-review.json` expected INCOMPLETE. (L12) | fixture/behavior | current | Fixture `expected.result` = INCOMPLETE; the evaluator rejects a signer outside the policy functionaries; test passes. | verified | — |
| C08 | `r2-one-seat.json` expected INCOMPLETE. (L13) | fixture/behavior | current | Fixture `expected.result` = INCOMPLETE; review quorum is below `min_seats`; test passes. | verified | — |
| C09 | The test checks each fixture's expected result and missing types, and negative fixtures state an incomplete reason. (L3-5; implied by "validated") | test | current | `test_public_profile_fixtures.py:190-199` asserts `result == expected["result"]`, sorted missing types, and a non-empty `incomplete_reasons` for non-PASS fixtures. | verified | — |
| C10 | The positive fixture uses two distinct review seats. (L9; implied by PASS) | behavior | current | `test_public_profile_fixtures.py:201-211` asserts at least two distinct review `key_id`s; the evaluator also enforces `min_seats`. | verified | — |
| C11 | Links to the public profile and conformance vectors: `../../public-profile.md`, `../../conformance-vectors.md`. (L15-16) | path | current | Both target files exist: `docs/design/verification/public-profile.md`, `docs/design/verification/conformance-vectors.md`. | verified | Links are relative to this README and resolve. |
| C12 | The corpus is design-level, not production code or a conformance certificate. (L4-5) | status | current | Test module docstring says it validates the design contract, not a production verifier (`test_public_profile_fixtures.py:1-4`). | verified | — |

## Findings

- No drift found. All five fixtures exist, match their stated expected results, are exercised by the named test, and the positive fixture has two distinct review seats.
- Dependency note for the external review packet: this corpus covers missing required type, wrong candidate, forged signer, and one-seat quorum, but not expired evidence, tampered collection, or replay as executable fixtures. The conformance-vectors page lists those as illustrative vectors (`conformance-vectors.md:306-310`). This page does not overclaim; keep it that way when describing external conformance.
- The README's "not a production verifier or a published schema" is accurate for this directory; the published v1 draft schemas are elsewhere (`spec/public/schemas/`). Do not read this sentence as a statement that no schemas are published.

## Proposed disposition

- `drift_type`: `none`.
- `design_disposition`: `keep-current`.
- `repair_target`: none.
- `owner_decision`: no.
- Next action: none for this page. When the external review packet is updated, describe this corpus as covering the four executable negative cases, with expired/tampered/replay still illustrative until executable vectors exist.
