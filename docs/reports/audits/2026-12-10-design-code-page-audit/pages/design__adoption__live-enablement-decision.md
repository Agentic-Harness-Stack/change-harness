# Page audit: docs/design/adoption/live-enablement-decision.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main; ledger base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`)
Lifecycle: mixed (current-state snapshot, option analysis, and a self-declared path-B decision/brief)
Audit state: code-verified
Doc reader: Page Auditor (wave 2-1)
Code verifier: Page Auditor (wave 2-1)

This page is new since the ledger base. No ledger, source, or existing doc was edited.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **decision recorded: B**, 2026-12-14. This authorizes planning a single R1 design-partner deployment; it does not authorize live enforcement, a root ceremony, or an external claim." (L3-L5) | status/authority | current | commit `84edd119` added the brief; `docs/design/inventory.md:30` labels it `research` and "not an authorization"; `docs/design/adoption/README.md:12` says "decision brief; not an authorization"; no live-scope decision in `docs/design/research/design-decision-register.md` | contradicted | The page's own index calls it a brief, not a recorded decision. |
| C02 | Related links to design contract, adoption experience, external review packet, public profile, assurance plan (L8-L12) | dependency | current | all five paths exist at HEAD | verified | none |
| C03 | "Design contract, public v1 draft schemas, R2 fixtures, bounded formal model, and external review packet are merged." (L16-L17) | status/dependency | current | `docs/design/design-contract.md`; `spec/public/profile.md`; `docs/design/verification/fixtures/public-profile/`; `tests/formal/landing_model.py`; `docs/design/research/external-review-packet.md`; fixture/formal tests pass | verified | Packet is preparation, not an external review result. |
| C04 | "Live ceiling remains R0-preview" (L18) | live-control | current | `PYTHONPATH=src python3 tests/contract/authority/root_state_audit.py` -> `authority: R0-only-preview / R0`; `docs/status.md:46,50`; `root/authority.yaml:21-24` | verified | none |
| C05 | "R1+ routing ... [is] not live" (L18-L19) | behavior | current | `docs/status.md:50`; `scripts/trusted_evidence.py:1650-1660` refuses R1+ without signed registry/attestations/quorum; live main ruleset requires only `test`, `test-311`, `ledger-integrity` | verified | R1 code path exists but is not admitted live. |
| C06 | "C0Approval v2 ... [is] not live" (L18-L19) | behavior | current | `src/change_harness/root/c0_approval.py:1-4` says "not yet wired"; `spec/admission/schemas/root-approval.schema.json:5-7` is still root-only; HEAD #986 explicitly keeps it unwired | verified | The verifier primitive is merged but not wired; description is correct. |
| C07 | "persistent lease/fencing ... [is] not live" (L18-L19) | behavior | current | lease/fencing exists only in `tests/formal/landing_model.py:8-12,149-180`; `docs/design/design-contract.md:1077-1080` records it as not live | verified | Model-only. |
| C08 | "test isolation ... [is] not live" (L18-L19) | behavior | current | `docs/design/design-contract.md:1086`; hidden/trusted runners exist (`scripts/run_admission_tests.py`, `scripts/trusted_tests.py`) but `run_admission_tests.py:1-30` states the same-interpreter and non-OS-sandbox limits | verified | Partially built; "isolation" is not complete. |
| C09 | "root-pinned ledger key ... [is] not live" (L18-L19) | behavior | current | `docs/design/design-contract.md:1077`; no ledger key is passed in `.github` workflows (grep); `src/change_harness/verification/ledger.py:44-143` supports trusted keys but has no root-pin path | verified | Signing/trusted-key support exists; root pin does not. |
| C10 | "No independent external review, external producer/consumer, benchmark, or neutral-home decision." (L20-L21) | status | current | `docs/design/research/external-review-packet.md:3-5,89-91` (packet only); `docs/design/research/design-assurance-plan.md:21-24`; D6/D8 remain `recommended` in `design-decision-register.md:22,24` | verified | none |
| C11 | Option B prerequisites: code, root ceremony, evidence repo, independent review, rollback (L32-L40) | plan | target | no C0Approval v2 wiring; root audit shows no active signer; no design-partner repo; no external review; no freeze/rollback drill | not-found | All five prerequisites remain open. |
| C12 | "Scope: R1 only; R2/R3/C0 remain target. Success: one real landing with a replayable receipt and a blocked adversarial case." (L42-L43) | plan | target | `docs/operations/root/r1-design-partner-plan.md:13-21,94-97` matches this scope and exit | verified | Design is internally consistent. |
| C13 | Options C and D: full R1-R3/C0 live; external proof first (L45-L55) | plan | target | option C additions are target-only; option D matches the assurance plan | not-applicable | Alternatives, not current behavior. |
| C14 | "**B after the code blockers and an independent review; D in parallel.**" (L59-L60) | recommendation | target | matches the page's option analysis; no separate owner record | verified | Recommendation is not an authorization. |
| C15 | Decision table owners/evidence and "Until these are recorded, this page is a brief, not an authorization." (L64-L74) | process/authority | current | table fields are unfilled; no named reviewer, neutral namespace, rollback owner, or live-scope record | contradicted | Directly tensions with C01's "decision recorded". |

## Findings

- `C01`/`C15`: the page and its indexes disagree on status. The page declares "decision recorded: B", while `docs/design/inventory.md:30` and `docs/design/adoption/README.md:12` call it a research brief and not an authorization, and the page's own closing line says it is a brief until the decisions are recorded. This is a status/authority contradiction, not a code defect. The decision table at L64-L72 is entirely unfilled.
- `C04`-`C09`: the current-state section is accurate at HEAD. The strongest nuance is that C0Approval v2 is not absent: #986 added `root/c0_approval.py` and tests, but the module is deliberately unwired and the root-approval schema remains root-only. The page should say "primitive merged, not wired" rather than implying no code exists.
- `C08`/`C09`: test isolation and ledger signing are partial, not zero. The hidden-test runner has explicit residual limits, and the ledger verifier supports trusted keys and signing but is not root-pinned or wired in the workflows. The "not live" label is defensible; the page should distinguish "partial primitive" from "absent".
- `C10`: the external review packet is merged, but no independent review result, external producer/consumer, benchmark, or neutral-home decision exists. The page correctly separates the packet from a review.
- `C11`: the path-B prerequisites are all unmet. This is expected for a plan, but the page's "decision recorded" wording makes the gap easier to misread as authorization.

## Proposed disposition

- `drift_type`: sync-drift (status/authority contradiction), with valid-unimplemented prerequisites.
- `design_disposition`: update-doc; keep the option analysis and path-B plan.
- `repair_target`: doc.
- `owner_decision`: yes — record or reject live scope B explicitly, fill the owner/evidence table, and reconcile the page status with `inventory.md`/`adoption/README.md`; no live enablement follows from this page.
- Next action: replace "decision recorded" with "proposed B / planning authorized, enforcement not authorized" unless an owner record is added; name the root holder, reviewer/partner, neutral namespace, and rollback owner before execution.
