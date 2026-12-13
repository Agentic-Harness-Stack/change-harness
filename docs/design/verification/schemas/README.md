# Public profile schema drafts

Status: **design drafts**, 2026-12-13. These schemas are not published C0
contracts and do not have stable `$id`s. `spec/public/profile.md` and the
versioned production schemas still require root/C0 approval.

The EvidenceCollection, EvidencePolicy, and EvidenceSummary v1 drafts are
published under `spec/public/schemas/`. DecisionReceipt, LandingReceipt, and
VerificationBundle v1 drafts are also published there. This directory keeps the
design drafts and publication links:

- [EvidenceCollection draft](evidence-collection.schema.json) — validates all
  five R2 fixtures with Draft 2020-12.

Publication gate: schema `$id`, versioning, DSSE payloadType, executable
vectors, and an external producer/consumer.
