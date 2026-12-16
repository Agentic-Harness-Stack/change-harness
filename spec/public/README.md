# Public profile specifications

Status: **published public draft v1**, 2026-12-14. `spec/` is a C0 path;
owner-bootstrap publication was authorized in session, but this is **not** a
root-signed C0 approval and does not authorize live C0. A Standard 2-of-3 root
ceremony is still required before C0/live use. It is not a conformance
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
| [`schemas/dsse-envelope.schema.json`](schemas/dsse-envelope.schema.json) | v1 draft | DSSE v1 wrapper for payload schemas |
| ACA schema | planned | observation predicate; payloadType reserved |

Design examples for DecisionReceipt/LandingReceipt/VerificationBundle live in
`docs/design/verification/fixtures/public-profile-bundles/`.

Rules:

- versioned `$id`; never edit published bytes in place;
- D6 neutral namespace/home remains open; `changeharness.dev` v1 IDs are
  publication IDs and may be redirected/new-versioned, not rewritten;
- no conformance claim until an external producer and independent consumer pass
  the published vectors and negative cases;
- `spec/**` changes require root review.
