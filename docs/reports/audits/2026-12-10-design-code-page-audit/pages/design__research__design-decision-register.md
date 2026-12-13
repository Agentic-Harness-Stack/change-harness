# Page audit: docs/design/research/design-decision-register.md

Base: `74b3f62` (current-main coverage; page `base_sha`)
Lifecycle: research/governance decision register (ledger says target)
Audit state: design-judged
Doc reader: Kilo (current-main coverage)
Code verifier: Kilo (current-main coverage)
Evidence: full page read; decision-status counts; linked design pages and ADRs;
design-contract and design-assurance cross-checks at `74b3f624`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **research/governance decision register**, 2026-12-11 ... It is not a contract and does not authorize implementation." (L3-L9) | status/authority | research | Header is explicit; the page is a decision register, not a current or target product page. | verified | Lifecycle label in the ledger (`target`) is imprecise. |
| C02 | Status vocabulary is `decided`, `recommended`, `open`, `deferred`, `blocked-on-root`, `rejected`; `decided` means the design default is chosen, not implemented. (L11-L13) | decision rule | research | Rule is stated; the register uses the vocabulary in its tables. | verified | Correct decision-state semantics. |
| C03 | D1: public category is the merge gate for agent-written changes; audit-grade is the enterprise/technical category. (L17) | product/decision | decided | Matches design-contract 2.2 (`docs/design/design-contract.md:79-88`). | verified | Consistent. |
| C04 | D2: split DecisionReceipt/LandingReceipt/ACA/permit; receipts never authorize. (L18) | architecture/decision | decided | Design-contract 10.11 says ACA never authorizes and receipts are proof records (`design-contract.md:784-797`); permit-signing says a receipt is evidence, a permit is authorization (`docs/design/permits/permit-signing.md:75-97`). | verified | Consistent target decision. |
| C05 | D5: public "constitutional" language is blocked on root ceremony, #672, C0 drill, amendment/succession. (L21) | status/decision | blocked-on-root | Design-contract 16 repeats the block (`design-contract.md:1020-1023`); ADR 0045 gates the word (`docs/adr/0045-local-first-evidence-observation.md:121`). | verified | Correctly blocked; owner action remains. |
| C06 | D6/D8/D16 are `recommended`: ACA neutral home, first external producer/consumer, managed/BYOK assurance. (L22, L24, L32) | external/decision | recommended | Design-assurance-plan 4 lists the same four recommendations and zero open decisions (`docs/design/research/design-assurance-plan.md:120-127`); design-contract 16 repeats the open list (`design-contract.md:1005-1016`). | verified | Open external/product decisions remain; no implementation claim. |
| C07 | D7: base admission is author-agnostic; ADR 0009 overlay only excludes matching attestations. (L23) | admission/decision | decided | Role contract states the base is author-agnostic and the overlay is exclusion-only (`docs/design/admission/role-contract.md:5,58-60,80-87`). | verified | Consistent. |
| C08 | D10/D14: v0.1 anchor is a signed Git-tag checkpoint; Rekor deferred; cadence/freshness decided with the anchor. (L26, L30) | ledger/decision | decided | ADR 0046 keeps the public constitutional/root claims gated and describes the checkpoint discipline (`docs/adr/0046-root-lifecycle.md:74,94`); root lifecycle is the linked source. | verified | Target decision; no live Rekor claim. |
| C09 | D35/D40: R1 one seat; R2 two distinct; R3 owner + independent/security; C0 root + two scoped; no universal three-seat rule. (L51, L56) | seat/quorum | decided | Role contract rows R1/R2/R3/C0 match (`role-contract.md:28-31`); D40 explicitly rejects the universal three-seat rule. | verified | Consistent as a decision. |
| C10 | D38: reviewer setup default (TUI vs local UI vs both) is `recommended`, next action choose the primary path. (L54) | product/decision | recommended | V3 resolved defaults instead says "local UI primary, TUI secondary" (L85); design-contract lists D38 as recommended/open (`design-contract.md:1012`); design-assurance counts it as recommended. | contradicted | Internal register contradiction: a recommended/open decision is presented as resolved in the V3 defaults table. |
| C11 | D43: ACA + EvidenceCollection is the draft target public profile; Permit/RootManifest/RootCheckpoint stay internal; no public-contract claim until schemas/vectors/external adopter exist. (L59) | standards/decision | decided | Conformance vectors are explicitly target design fixtures, not executable tests (`docs/design/verification/conformance-vectors.md:3-8`); design-assurance says there is no external producer/consumer yet (`design-assurance-plan.md:129-132`). | verified | Correctly draft; external adopter is still missing. |
| C12 | D47: every C0 scope uses per-change root approval + two C0-scoped seats; C0 standing grants rejected; break-glass only with incident/freeze record. (L63) | C0/decision | decided | `docs/design/admission/c0-standing-grants.md:3-7,51-61` rejects C0 standing grants and requires per-change root approval plus two scoped seats; design-contract repeats the rule. | verified | Consistent. |
| C13 | D49: first 60-second workflow is a local exact-landing refusal demo with stale base/candidate mismatch/replay/forged authorization; ephemeral keys are non-authoritative. (L65) | first-value/decision | decided | The decision exists, but the linked `first-value.md` uses a different matrix: allow clean, deny forged-check/stale/replay/tamper (`first-value.md:29-37,122-123`); design-contract uses stale/candidate/replay/forged authorization plus a corrected-permit allow (`design-contract.md:90-112`); adoption-experience uses allow docs/C0 deny/tamper/replay (`adoption-experience.md:225-260`). | verified | The decision is recorded; its linked scenario matrix is not stable across pages (see findings). |
| C14 | D51: R2+ excludes author and same-operator seats; R3 review binds the candidate; base admission must enforce before R2+ is unblocked. (L67) | admission/decision | decided | Role contract says the base path does not enforce this yet and R2+ is blocked until it does (`role-contract.md:58-60,85-87`); this is a target/blocked state, not live. | verified | Correctly not current; owner dependency remains. |
| C15 | Decision counts: 43 decided, 4 recommended, 3 deferred, 1 blocked-on-root. (L15-L67; design-assurance L120-127) | count/status | research | Automated parse of the 51 D-rows yields exactly 43/4/3/1; the three V3 recommendation rows are duplicates of D6/D8/D16. | verified | Counts are internally consistent. |

## Findings

- `C10` is an internal contradiction: D38 is `recommended` with "choose primary
  path" as the next action, while the V3 resolved defaults table asserts "local
  UI primary, TUI secondary" (L85). `design-contract.md:1012` still describes
  D38 as open. Product must either decide D38 or remove it from the resolved
  defaults.
- `C09`/`C10` seat rules conflict with the v2 UI pages: D40 says R1 one seat and
  rejects a universal three-seat rule, but `information-architecture.md:38,65`
  and `product-design-system.md:61` require "minimum 3". Current code is split:
  `reviewer_onboarding.py:705-706` requires exactly three plan seats, while the
  role contract says R1 one. This needs an Admission/Product decision, not a
  copy edit.
- `C13` is recorded as decided but has no stable dependency: first-value,
  design-contract, adoption-experience, and D49 name different demo scenarios.
  The shipped `ch demo` is a policy/reviewer scaffold, not any of those
  contracts (`src/change_harness/demo.py:43-94`). Product owns the freeze.
- `C05`, `C06`, `C11`, `C14` correctly describe open/blocked/target states and
  do not claim implementation. D5 remains blocked on the root ceremony; D6/D8/
  D16 remain external/product decisions; D43 has no external adopter; D51
  remains blocked behind base admission.
- All 12 Markdown links in the register resolve.

## Dependencies

- The register is authoritative for decision state, but the linked pages own the
  details: design-contract, role contract, root lifecycle, landing authority,
  verifier provenance, evidence collection, seat registry, reviewer onboarding.
- Current code anchors: `review/reviewer_onboarding.py`, `review/r3_seats.py`,
  `docs/design/admission/c0-standing-grants.md`; design assurance counts are in
  `design-assurance-plan.md`.

## Proposed disposition

- `drift_type`: design-gap (internal D38 contradiction; cross-page D40/D49
  dependency drift), not an implementation drift.
- `design_disposition`: keep the register as the decision-state source; resolve
  D38 and freeze D49's scenario matrix; align the v2 UI seat wording with D40.
- `repair_target`: doc.
- `owner_decision`: yes.
- Owner decisions: Product decides D38 and D49; Admission decides D40 vs the v2
  UI's three-seat wording; Security/Root owns D5; Standards/Ecosystem own D6/
  D8; Product/Security owns D16.
- Next action: update the register's V3 default row for D38, publish the demo
  scenario/schema decision, and route the seat-count conflict to the Architecture
  Review Group.
