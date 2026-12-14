# Page audit: docs/design/verification/formal/README.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main; ledger base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`)
Lifecycle: target/assurance (executable bounded model; not production code or proof)
Audit state: code-verified
Doc reader: Page Auditor (wave 2-1)
Code verifier: Page Auditor (wave 2-1)

This page is new since the ledger base. No ledger, source, or existing doc was edited.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **target/assurance artifacts**, 2026-12-13. These are executable design models, not production code and not a proof certificate." (L3-L4) | status/boundary | current | `docs/design/verification/formal/landing-model.md:3-5`; `tests/formal/landing_model.py:1-12` | verified | none |
| C02 | Link to "Landing/permit/ledger model" (L6-L7) | dependency | current | `docs/design/verification/formal/landing-model.md` exists | verified | none |
| C03 | Landing model contains "bounded state-space model, invariants, negative traces, and limits" (L6-L7) | content | current | `landing-model.md` sections 1-6; invariants FM1-FM12; negative traces; §6 limits | verified | none |
| C04 | "Executable model: `tests/formal/landing_model.py`." (L8) | path | current | file exists; `explore(max_depth=5)` and state transitions implemented | verified | none |
| C05 | "Tests: `tests/formal/test_landing_model.py`." (L9) | path | current | file exists; 10 tests | verified | none |
| C06 | Tests pass at HEAD (implied by target assurance artifact) | test | current | `PYTHONPATH=src python3 -m unittest tests.formal.test_landing_model` -> 10 tests OK; the 137-test Phase 0 command set also passes | verified | none |
| C07 | Model is bounded; test explores reachable states to depth 5 (landing-model.md L98) | model limit | current | `landing-model.md:98-100`; `tests/formal/test_landing_model.py:14` | verified | none |
| C08 | Model state covers subjects, permits, leases, landing, consumption, freeze, reissue, checkpoints (landing-model.md L24-L40) | content | current | `landing-model.md:24-40`; `landing_model.py` dataclasses/actions | verified | none |
| C09 | Invariants FM1-FM12 map to the design contract (landing-model.md L70-L96) | content | current | `landing-model.md:70-96`; test assertions | verified | none |
| C10 | "not a TLA+ proof" (L3-L4; landing-model.md L3-L5, L98-L100) | boundary | current | exact statements in both files | verified | none |
| C11 | Related links: design contract, landing authority, ledger, evidence collection, assurance plan (landing-model.md L7-L12) | dependency | current | all five paths exist | verified | none |

## Findings

- The formal README is accurate. The model is executable, bounded to depth 5, and its 10 tests pass. It is correctly labeled as assurance material, not production code or a proof.
- Cross-page dependency drift: `docs/design/research/design-assurance-plan.md:21-24` still says there is "no formal model of landing/root/ledger", and `docs/design/design-contract.md:1090` still lists formal model work among not-live items. A bounded landing/permit/ledger model now exists; the root state machine and an independent formal proof do not. Those dependency pages should distinguish the bounded model from the still-missing root model/TLA+ proof.
- No contradiction inside the audited page.

## Proposed disposition

- `drift_type`: none for this page; dependency pages are stale.
- `design_disposition`: keep-current.
- `repair_target`: doc (other pages only).
- `owner_decision`: no.
- Next action: update `design-assurance-plan.md` and `design-contract.md` §16 to say a bounded landing/permit/ledger model exists while the root model, TLA+/Alloy proof, and independent review remain open; do not change this page.
