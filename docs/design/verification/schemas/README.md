# Public profile schema drafts

Status: **design sources**, 2026-12-14. The v1 public schemas are published
under `spec/public/schemas/`; owner-bootstrap publication is not a root-signed
C0 approval. A Standard 2-of-3 root is still required for C0/live.

The EvidenceCollection, EvidencePolicy, and EvidenceSummary v1 drafts are
published under `spec/public/schemas/`. DecisionReceipt, LandingReceipt, and
VerificationBundle v1 drafts are also published there. This directory keeps design sources; the published v1 schemas are under
`spec/public/schemas/`:

- [EvidenceCollection draft](evidence-collection.schema.json) — validates all
  five R2 fixtures with Draft 2020-12.

Publication gate: schema `$id`, versioning, DSSE payloadType, executable
vectors, and an external producer/consumer.
