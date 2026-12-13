# Public profile schema drafts

Status: **design drafts**, 2026-12-13. These schemas are not published C0
contracts and do not have stable `$id`s. `spec/public/profile.md` and the
versioned production schemas still require root/C0 approval.

- [EvidenceCollection draft](evidence-collection.schema.json) — aligns with
  [public profile](../public-profile.md) §4 and the R2 fixtures; locally
  validated against all five R2 fixtures with JSON Schema Draft 2020-12.
- Planned: EvidencePolicy, EvidenceSummary, DecisionReceipt, LandingReceipt,
  VerificationBundle.

Publication gate: schema `$id`, versioning, DSSE payloadType, executable
vectors, and an external producer/consumer.
