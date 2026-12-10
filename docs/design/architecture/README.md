# Architecture Design

Status: mixed current/proposed. The layout contract is machine-checked; migration
plans are proposed.

- [Repository layout boundaries](repository-layout.md) — current contract.
- [Directory structure and migration plan](directory-structure.md) — historical rationale; current layout is in `repository-layout.md`.
- [Source and test layout specification](source-layout.md) — Slice 0 / transitional candidate; completed domain moves are owner-authorized.
- [Factory, product, and consumer modes](factory-product-consumer.md) — active
  product boundary.
- [Runtime contract](runtime-contract.md) — runtime inputs and limits.

ADR 0038/0039 govern the layout proposals; the current tree and
`repository-layout.md` win over migration prose.
