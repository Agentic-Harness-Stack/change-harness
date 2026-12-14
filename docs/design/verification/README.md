# Verification Design

Status: current v0.1 verifier path; no required verdict/root approval in the live
ruleset.

- [Trusted verifier](trusted-verifier.md) — current path and target caveats.
- [Verification profiles](verification-profile.md) — adopter-owned profile contract.
- [Keyless signing mode](keyless-signing-mode.md) — implemented Sigstore mode.
- [Transparency modes](transparency-modes.md) — evidence trust modes.
- [Verifier provenance](verifier-provenance.md) — **target**: SLSA v1
  verifier-run provenance (ADR 0047).
- [Evidence collection](evidence-collection.md) — **target**: signed
  EvidencePolicy over functionary-mapped attestations (ADR 0048).
- [Public receipt/bundle fixtures](fixtures/public-profile-bundles/README.md) — **draft**: receipt and verification-bundle examples.
- [Schema drafts](schemas/README.md) — design source; the EvidenceCollection v1 draft is now published under `spec/public/`.
- [Phase 0 implementation spec](phase0-implementation-spec.md) — R1 code gates; not code or live authorization.
- [Formal models](formal/README.md) — **target**: executable bounded landing/permit/ledger model.
- [Public profile](public-profile.md) — **target draft**: objects, envelope, canonicalization, required-type mapping, VerificationBundle.
- [Public profile fixtures](fixtures/README.md) — **target draft**: executable R2 positive/negative corpus.
- [Conformance vectors](conformance-vectors.md) — **target**: verifier/evidence
  JSON fixtures and negative cases; not executable tests.
