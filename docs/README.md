# Documentation Index

Canonical current status: [`program-status.md`](program-status.md). `status.md` is H1 history and must not override current enforcement.

- [Historical H1 status](status.md)
- [Glossary](glossary.md)
- [Roadmap](roadmap.md)
- [Plan](plan.json)
- [ADRs](adr/README.md)
- [Active design contracts](design/README.md)
- [RFCs](rfc/)
- [Review registry](reviews/README.md)
- [Operational runbooks](operations/README.md)
- [Reports and historical snapshots](reports/README.md)
- [Release notes](releases/)
- [Shadow reports](shadow/)
- [Repository assets](assets/README.md)

## Directory contract

- `operations/` holds current runbooks and operating instructions.
- `reviews/` holds findings; `reviews/README.md` is the only active registry.
- `reports/` holds dated audits and historical snapshots. Canary and smoke-drill
  notes belong in `reports/smoke/`, never as loose files at the `docs/` root.
- `assets/` holds repository-local images referenced by the READMEs; presentation
  only, never a gate input.
- `shadow/` holds read-only shadow-run observations; `design/`, `adr/`, and
  `rfc/` hold their respective design records.

The root is reserved for this index, the glossary, the roadmap/plan, and the two
status documents named by the integrity baseline. Do not invent parallel
`ops/` or `review/` directories.

Current boundary: R0-only preview (`root/authority.yaml`), while the policy declares R3 as the target ceiling. R1-R3 are not enabled until admission/quorum/verification and the secret boundary land; #672 is closed without the ruleset verdict/root-approval control.
