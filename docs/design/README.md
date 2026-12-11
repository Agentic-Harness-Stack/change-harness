# Design Contract Index

> **Canonical synthesis:** [design-contract.md](design-contract.md) is the
> single product → architecture → module contract. It is authoritative for
> cross-layer decisions, terminology, invariants, risk classes, and module
> boundaries. The domain pages below remain authoritative for module mechanics
> and detailed schemas. If they disagree, fix one; do not keep two normative
> statements.

> Not every page here is current enforcement: ADR 0040 is the current v0.1
> authority, ADR 0041-0044 are the final-state target, ADR 0045 is a reviewed
> local-first evidence target, and ADR 0046-0048 are reviewed targets for root
> lifecycle, verifier provenance, and evidence collection. Historical design
> pages are marked or linked as such. Do not read a target page as live.

- **Current**: the v0.1 decision or behavior this repository implements; code
  and live control still win over prose.
- **Target**: accepted/planned or reviewed design that is not live (ADR
  0041-0044, plus ADR 0045 for local-first evidence/landing authority and ADR
  0046-0048 for root lifecycle/verifier provenance/evidence collection).
- **Historical**: a record of an earlier design; not current guidance.
- **Gap**: no complete design/runbook exists yet.
- **Research/mixed/index**: reference material, current-plus-target pages, or navigation.

### Status dimensions

Do not collapse these into one word:

- **Lifecycle**: `current`, `target`, `historical`, `transitional`, `mixed`.
  `target` means “not live”, regardless of whether its ADR is accepted or proposed.
- **Document kind**: `index`, `research`, `audit`, `governance`, or a contract page.
- **Decision state**: ADR accepted/proposed/deferred/rejected; a target page can
  cite a Proposed ADR and is still not live.
- An **audit** page is historical evidence, not a contract; a **research** page
  is reference, not authority.

See the complete [design status inventory](inventory.md) and the
[2026-12-10 semantic audit](../reports/audits/2026-12-10-design-page-audit.md) and
[v2 audit](../reports/audits/2026-12-10-design-page-audit-v2.md).

The current v0.1 authority is ADR 0040. The final-state service target is
ADR 0041-0044. ADR 0045 is a **reviewed target** for observe/enforce evidence,
split objects, coverage, and landing authority; ADR 0046-0048 are reviewed
targets for root lifecycle, verifier provenance, and evidence collection. They
are **not live** and do not enable R1+. Start with the [design coverage matrix](coverage-matrix.md)
before treating any target page as a current contract.

## Status refresh (2026-12-10)

The authority/release pass refreshed the program status, control-plane service
status, adoption design, coverage matrix, layout/contracts, local UI, host
adapters, OSS backlog snapshot, and the release-channel note. ADRs, RFCs, and
`history/` pages were **not deleted**: they are decision evidence and remain
marked current/target/historical as appropriate. No page met the
"completely wrong with no historical value" deletion bar; stale pages were
refreshed or explicitly labeled instead.

## Domain indexes

- [Authority](authority/README.md) — C0, root, gate authority.
- [Architecture](architecture/README.md) — layout, runtime, product modes.
- [Admission](admission/README.md) — roles, identity, quorum, R1.
- [Verification](verification/README.md) — verifier, profiles, evidence modes.
- [Permits and ledger](permits/README.md) — permit, ledger, merger, token.
- [Hosts](hosts/README.md) — GitHub/GitLab/gh-aw adapters.
- [Control plane](control-plane/README.md) — hosted service and Remote UI target.
- [Adoption](adoption/README.md) — bootstrap, local UI, onboarding.
- [UI design](ui/README.md) — local console and experimental Remote UI charter, page inventory, page specs, design system, accessibility, and testing; includes the [UI v2 product system](ui/product-system-v2/README.md).
- [Research](research/README.md) — prior art and external references.
- [History](history/README.md) — retired and historical designs.

## Coverage and gaps

The [coverage matrix](coverage-matrix.md) maps each domain to its ADR, design
contract, runbook, implementation evidence, and current/target/gap status. It is a
governance map, not an enforcement claim.

## Related indexes

- [ADRs](../adr/README.md)
- [Operational runbooks](../operations/README.md)
- [Active review findings](../reviews/README.md)
- [Reports and snapshots](../reports/README.md)
- [Third-party integration registry](../../integrations/README.md)
