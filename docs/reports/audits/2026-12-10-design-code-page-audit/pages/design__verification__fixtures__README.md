# Page audit: docs/design/verification/fixtures/README.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main; ledger base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`)
Lifecycle: target/draft (design fixtures; not production code or conformance)
Audit state: code-verified
Doc reader: Page Auditor (wave 2-1)
Code verifier: Page Auditor (wave 2-1)

This page is new since the ledger base. No ledger, source, or existing doc was edited.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **target/draft fixtures**, 2026-12-12. These are design-level fixtures, not production code or a conformance certificate." (L3-L4) | status/boundary | current | subpage statuses; `tests/contract/docs/test_public_profile_fixtures.py:1-9`; `tests/contract/schemas/test_public_bundle_fixtures.py:1-4`; `tests/contract/schemas/test_public_negative_fixtures.py:1-4` | verified | The umbrella date predates two of the three corpora (2026-12-13). |
| C02 | "Public profile fixtures ... R2 positive/negative corpus" (L6) | content/status | current | `docs/design/verification/fixtures/public-profile/README.md:6-14`; five fixtures; expected PASS/INCOMPLETE cases; fixture test passes | verified | none |
| C03 | Public profile fixtures link resolves (L6) | dependency | current | `docs/design/verification/fixtures/public-profile/README.md` exists | verified | none |
| C04 | "Public profile receipt/bundle fixtures ... DecisionReceipt/LandingReceipt/VerificationBundle examples" (L7) | content | current | `public-profile-bundles/README.md:6-11`; `decision-receipt.json`, `landing-receipt.json`, `decision-bundle.json`, `landing-bundle.json`; bundle tests pass | verified | none |
| C05 | Receipt/bundle fixtures link resolves (L7) | dependency | current | `docs/design/verification/fixtures/public-profile-bundles/README.md` exists | verified | none |
| C06 | "Public schema negative fixtures ... cases the published schemas must reject" (L8) | content | current | `public-profile-negative/README.md:6-14`; eight fixtures; negative test passes for all eight | verified | none |
| C07 | Negative fixtures link resolves (L8) | dependency | current | `docs/design/verification/fixtures/public-profile-negative/README.md` exists | verified | none |
| C08 | "These are design-level fixtures, not production code" (L3-L4) | boundary | current | all fixtures live under `docs/design/verification/fixtures/`; tests describe them as design contracts, not a production verifier | verified | none |
| C09 | "not a conformance certificate" (L4) | boundary | current | `public-profile/README.md:3-5`; `public-profile-bundles/README.md:3-5`; `public-profile-negative/README.md:3-4` | verified | none |
| C10 | Umbrella status date 2026-12-12 applies to all listed corpora (L3) | metadata | current | public-profile README is 2026-12-12; bundles and negative fixtures are 2026-12-13 | contradicted | Stale umbrella date; update to 2026-12-13. |

## Findings

- All three links and all three corpora are present. The public-profile fixture test (`tests.contract.docs.test_public_profile_fixtures`), the receipt/bundle fixture test (`tests.contract.schemas.test_public_bundle_fixtures`), and the negative fixture test (`tests.contract.schemas.test_public_negative_fixtures`) pass at HEAD.
- `C10`: the only drift is the umbrella status date. Two of the three sub-corpora were added on 2026-12-13, so the 2026-12-12 umbrella date is stale.
- The page correctly distinguishes design fixtures from production code and from a conformance certificate. The linked subpages make the same distinction.

## Proposed disposition

- `drift_type`: sync-drift (metadata only).
- `design_disposition`: keep-current; update the umbrella date.
- `repair_target`: doc.
- `owner_decision`: no.
- Next action: change the status date to 2026-12-13 (or make it date-agnostic); no code or test change.
