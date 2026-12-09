# Design Contract Index

Status legend:

- **Current**: the v0.1 decision or behavior that this repository actually
  implements; code and live control still win over prose.
- **Target**: accepted/planned design that is not live yet (ADR 0041-0044).
- **Historical**: a record of an earlier design, smoke, or decision; not current
  guidance.
- **Gap**: no complete design/runbook exists yet.

The current v0.1 authority is ADR 0040. The final-state target is ADR 0041-0044
and is **not live**. Read [the design coverage matrix](coverage-matrix.md) before
treating any target page as a current contract. `tests/test_docs_index.py`
enforces that every page in this directory is linked below.

## Coverage and gaps

- [Design coverage matrix](coverage-matrix.md) — domain-by-domain map of
  decisions, design contracts, runbooks, implementation evidence, and open gaps.

## Current v0.1 contracts

- [C0, embedded root, and trusted gate](c0-and-root.md)
- [Repository layout boundaries](repository-layout.md)
- [Trusted verifier](trusted-verifier.md)
- [Role contract](role-contract.md)
- [Verification profiles](verification-profile.md)
- [Runtime contract](runtime-contract.md)
- [Keyless signing mode](keyless-signing-mode.md)
- [Persistent merge ledger](ledger.md)
- [Permit signing and consumption](permit-signing.md)
- [Merger identity](merger-identity.md)
- [Mechanism token](mechanism-token.md)
- [Transparency modes](transparency-modes.md)
- [Factory, product, and consumer modes](factory-product-consumer.md)
- [Host adapters and control plane](host-adapters.md) — v0.1 skeleton; the
  hosted service remains target.
- [New-project bootstrap](new-project-bootstrap.md)
- [Local console (`ch ui`)](local-ui.md)
- [Author-principal aliases in admission inputs](author-principal-mapping.md)
- [Root key ceremony](root-ceremony.md) — offline root procedure; unused by the
  reference repository while it has no active root.

## Target designs

Target pages are not evidence that the capability is live.

- [C0 standing grants and reviewer quorum](c0-standing-grants.md)
- [R1 live admission](r1-live-admission.md)
- [Hosted control-plane service contract and security](final-control-plane-service.md)
- [gh-aw integration](gh-aw-integration.md)
- [Adoption experience: from demo to enforced R0](adoption-experience.md)
- [Provisioning and onboarding](provisioning-and-onboarding.md)
- [Upstream adoption](upstream-adoption.md)
- [OSS integration backlog](oss-integration-backlog.md)
- [Directory structure and migration plan](directory-structure.md)
- [Source and test layout specification](source-layout.md)

## Historical and reference pages

These pages are retained for traceability. They are not current contracts.

- [A1 evidence](a1-evidence.md)
- [Branch hygiene](branch-hygiene.md)
- [Console information architecture](console-ia.md)
- [Design references](design-references.md)
- [Lightweight enforce](lightweight-enforce.md)
- [Prior art and standards adoption](prior-art.md)
- [Production secrets for R0](production-secrets.md)
- [R0 verdict smoke](r0-smoke.md)
- [Retirement without a key](retirement-without-key.md)
- [Root establishment](root-establishment.md)
- [Root lifecycle](root-lifecycle.md)
- [Setup experience](setup-experience.md)
- [Signature stack decision](signature-choice.md)

## Related indexes

- [ADRs](../adr/README.md)
- [Operational runbooks](../operations/README.md)
- [Active review findings](../reviews/README.md)
- [Reports and snapshots](../reports/README.md)
- [Third-party integration registry](../../integrations/README.md)
