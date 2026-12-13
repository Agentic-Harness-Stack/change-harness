# Public profile specifications

Status: **published public draft v1**, 2026-12-13. `spec/` is a C0 path; this
publication is authorized by the root principal. It is not a conformance
certificate or an external-validation claim.

| Document | Status | Notes |
|---|---|---|
| [`profile.md`](profile.md) | v1 draft | wire objects, envelope, canonicalization, required-type mapping, VerificationBundle, error semantics |
| [`schemas/evidence-collection.schema.json`](schemas/evidence-collection.schema.json) | v1 draft | JSON Schema 2020-12; validates the five R2 design fixtures |
| [`schemas/evidence-policy.schema.json`](schemas/evidence-policy.schema.json) | v1 draft | required types, stages, functionaries, audience |
| [`schemas/evidence-summary.schema.json`](schemas/evidence-summary.schema.json) | v1 draft | PASS/BLOCKED/INCOMPLETE summary |
| [`schemas/decision-receipt.schema.json`](schemas/decision-receipt.schema.json) | v1 draft | pre-landing decision proof; no permit binding |
| [`schemas/landing-receipt.schema.json`](schemas/landing-receipt.schema.json) | v1 draft | post-landing proof |
| [`schemas/verification-bundle.schema.json`](schemas/verification-bundle.schema.json) | v1 draft | decision/landing offline bundle |

Design examples for DecisionReceipt/LandingReceipt/VerificationBundle live in
`docs/design/verification/fixtures/public-profile-bundles/`.

Rules:

- versioned `$id`; never edit published bytes in place;
- D6 neutral namespace/home remains open; `changeharness.dev` v1 IDs are
  publication IDs and may be redirected/new-versioned, not rewritten;
- no conformance claim until an external producer and independent consumer pass
  the published vectors and negative cases;
- `spec/**` changes require root review.
