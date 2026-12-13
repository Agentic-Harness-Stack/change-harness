# Public profile receipt/bundle fixtures

Status: **draft design fixtures**, 2026-12-13. These are payload examples for
the published v1 public schemas, not production records or a conformance claim.

| Fixture | Role |
|---|---|
| [decision-receipt.json](decision-receipt.json) | pre-landing DecisionReceipt payload |
| [landing-receipt.json](landing-receipt.json) | post-landing LandingReceipt payload |
| [decision-bundle.json](decision-bundle.json) | decision-stage VerificationBundle |
| [landing-bundle.json](landing-bundle.json) | landing-stage VerificationBundle |

They are consumed by
`tests/contract/schemas/test_public_bundle_fixtures.py`; the published schemas
remain the normative shapes.
