# Documentation Index

Canonical current status: [`program-status.md`](program-status.md). `status.md` is H1 history and must not override current enforcement.

- [User guide](user-guide.md) — task-oriented manual for deploying and operating the gate
- [Historical H1 status](status.md)
- [Glossary](glossary.md)
- [Roadmap](roadmap.md)
- [Plan](plan.json)
- [ADRs](adr/README.md)
- [Design contracts and coverage](design/README.md)
- [Product](product/README.md)
- [Security](security/README.md)
- [Service](service/README.md)
- [RFCs](rfc/)
- [Review registry](reviews/README.md)
- [Operational runbooks](operations/README.md)
- [Reports and historical snapshots](reports/README.md)
- [Release notes](releases/)
- [Shadow reports](reports/shadow/)
- [Repository assets](assets/README.md)

## Directory contract

- `design/` is organized by domain (`authority`, `architecture`, `admission`,
  `verification`, `permits`, `hosts`, `control-plane`, `adoption`, `research`,
  `history`); each domain has its own `README.md`.
- `product/`, `security/`, and `service/` hold the final-state product, security,
  and service domain indexes. They link target designs; they are not evidence
  that the target capability is live.
- `operations/` is organized by reader task (`start`, `root`, `r1`, `gate`,
  `pilots`, `providers`, `history`) with `known-gaps.md` at the root.
- `reviews/` holds findings; `reviews/README.md` is the only active registry and
  historical reviews live in `reviews/archive/`.
- `reports/` holds dated audits, smoke drills, and read-only shadow observations
  in `reports/audits/`, `reports/smoke/`, and `reports/shadow/`.
- `assets/` holds repository-local images referenced by the READMEs; presentation
  only, never a gate input.
- `adr/` and `rfc/` hold their respective decision records; ADRs remain flat by
  number and are not reorganized into topic folders.

The root is reserved for this index, the glossary, the roadmap/plan, and the two
status documents named by the integrity baseline. Do not invent parallel
`ops/` or `review/` directories.

Current boundary: R0-only preview (`root/authority.yaml`), while the policy declares R3 as the target ceiling. R1-R3 are not enabled until admission/quorum/verification and the secret boundary land; #672 is closed without the ruleset verdict/root-approval control. The product supports R3, but consumer policy is separate: PPTForge Phase B may declare an R2 ceiling with no effective R3 path, without claiming R3 or lifting the release freeze.
