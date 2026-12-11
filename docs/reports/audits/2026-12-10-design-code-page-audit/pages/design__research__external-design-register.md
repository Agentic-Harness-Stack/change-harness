# Page audit: docs/design/research/external-design-register.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: research (design-only register; no runtime dependency)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Resolved every Markdown link in the register.
- Checked the ADR statuses used as design locations against `docs/adr/status.json` and ADR 0003/0045-0048.
- Did not evaluate any external project or the accuracy of its design claims.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: **design-only**, 2026-12-10. ... It introduces no runtime dependency and changes no code." (L3-L5) | lifecycle/authority | research | Header is explicit; the page is a research register and does not claim enforcement. | verified | Correct non-enforcement banner. |
| C2 | Modes list: `ADOPT_FORMAT`, `BORROW_CONCEPT`, `REFERENCE_ONLY`, `DEFER`, `REJECT`, `ALREADY_HAVE` (L7-L14) | taxonomy | current register | The six modes are defined on the page. | verified | Taxonomy exists but is not used consistently (C3). |
| C3 | Rows use `REJECT_NOW` (SPIFFE, W3C VC/DID, FROST, Cedar, Nix, A2A, Notation) and `ADAPTER / REFERENCE` (Chainloop/Bernstein/Skylos/AGT/git-ai) (L24-L41) | label/schema | current register | `REJECT_NOW` and `ADAPTER / REFERENCE` are not defined in the Modes list; `REJECT` is defined but is not the row label. `REFERENCE_ONLY / DEFER` and `BORROW_CONCEPT (docs)` are also compounds. | contradicted | Undefined mode values make the register's own taxonomy non-conforming. |
| C4 | "ADR 0046", "ADR 0047", "ADR 0048" as design locations for C2SP, SPIFFE, Tekton Chains, Witness, etc. (L20-L40) | dependency | target/reference | ADR 0046, 0047, and 0048 exist and are `Proposed, Target`; the linked root-lifecycle, verifier-provenance, and evidence-collection design pages exist. | verified | Design locations are target ADRs, not live authority. |
| C5 | "SPIFFE / SPIRE — REJECT_NOW — workload identity vocabulary (reference only) — full SPIFFE deployment, SVID issuance, SPIRE server" (L24) | label/decision | research | ADR 0003 is Accepted and records "Adopt SPIFFE/SPIRE identities for agents/services"; the register rejects the full deployment while claiming only vocabulary. The scopes may be compatible, but the labels do not state the relationship. | contradicted | Reconcile `REJECT_NOW` with ADR 0003's accepted adoption target; if the register means "defer the runtime," use `DEFER`. |
| C6 | "No row grants a runtime dependency. Any future adoption needs the upstream pin, license, manifest, conformance, fallback/exit, and C0 approval gates." (L49-L51) | authority/process | current register | The rules section repeats the no-runtime/no-code-copy constraints; Cordum is marked BUSL-1.1 and design-only. | verified | No runtime claim. |
| C7 | Related links: competitor-design-adoption, prior-art, authority-philosophy, ADR 0045-0048 (L59-L67) | dependency | research | All linked paths exist at base. | verified | No broken Markdown link. |
| C8 | "A `BORROW_CONCEPT` row is not an implementation claim; it is a design input." (L51-L52) | label/scope | research | The rules explicitly separate design input from implementation; the rows do not claim code adoption. | verified | Correct target/implementation separation. |

## Findings

- `C3` is the main structural defect: the register defines a six-value mode enum, then uses two undefined values (`REJECT_NOW`, `ADAPTER / REFERENCE`) and several compounds. The Rules section gives `REJECT_NOW` a revisit meaning, but it is still not in the Modes list and is not distinguished from `REJECT`. Use the defined enum or add the new values explicitly.
- `C5`: the SPIFFE/SPIRE row says `REJECT_NOW` while ADR 0003 is Accepted and says "Adopt SPIFFE/SPIRE identities for agents/services." The row's "reference only / no full deployment" scope may be a narrower decision, but the register does not say that. This needs an owner reconciliation, not an implementation change.
- `C4`/`C7`: all design-location ADRs and links exist; ADR 0045-0048 are Proposed targets, which the register's design-only status keeps from becoming current guidance.
- `C6`/`C8`: the no-runtime-dependency and design-input rules are explicit. No implementation or enforcement claim is made.
- The register retains research value as an adoption/avoid register; it is not obsolete current guidance because it is labeled design-only.

## Proposed disposition

- `drift_type`: schema/label drift (C3); cross-page decision-label tension (C5).
- `design_disposition`: update-label
- `repair_target`: doc
- `owner_decision`: yes (SPIFFE/SPIRE decision label vs ADR 0003)
- Next action: define `REJECT_NOW` and `ADAPTER / REFERENCE` in the Modes list or map them to the existing enum; state whether the SPIFFE row means full-runtime `DEFER` or a narrower vocabulary-only `REFERENCE_ONLY`. Keep the design-only banner.

## Repair applied 2026-12-11T02:20Z

REJECT_NOW/ADAPTER definitions and SPIFFE reference-only label.
