# Page audit: docs/design/architecture/source-layout.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed/transitional (current implementation notes plus an ADR 0039 candidate target)
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: the Proposed/transitional banner, separation of landed moves
from the non-normative candidate map, authority of `repository-layout.md`, and
dependency paths. Implementation parity is not required for the candidate map.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: Proposed/transitional for ADR 0039 ... This page remains historical/transitional and does not authorize moves. ... No further directory moves are authorized by this document." (L3-8) | status/authority | mixed (current implementation + proposed target) | `docs/adr/status.json:359-365` has ADR 0039 `Proposed`, `implementation: partial`; `docs/adr/README.md` lists 0039 Slice 0 only; the page repeats the no-further-moves boundary at L208-211 and L266-270. | verified | Explicit boundary; the page does not claim the candidate map is implemented. |
| C02 | "Slice 0 and owner-authorized domain/test/service moves landed ... those moves are experimental and the candidate map is non-normative." (L3-4) | status | current/mixed | `src/change_harness/{policy,root,verification,custody,hosts,review,cli,local_ui}/` exist; `services/control-plane/tests/` exists; ADR 0039 remains Proposed. | verified | Current packages are real; the normative status remains Proposed. |
| C03 | "The hosted `service-authority` job installs `-e . -e services/control-plane[server]`, runs the service discovery/count guard, and gates the required `test` check." (L10-13) | control/integration | current | `.github/workflows/ci.yml:111-150` installs both distributions and runs the service job; `test` depends on `service-authority` (`ci.yml:29,68-70`). | verified | Service-test move is wired into required CI. |
| C04 | "The local console package is now `src/change_harness/local_ui/`; wheel/clean-install CI and release dry runs exist." (L15-17) | path/timing | current | `src/change_harness/local_ui/{api,server,workspace}.py` and assets exist; wheel/clean-install steps exist in CI; `docs/design/adoption/local-ui.md:1-3` says v1 is implemented. | verified | Packaging claim is current, not historical. |
| C05 | "The `hosts`, `evidence`, `review`, `policy`, `root`, `verification`, `custody`, and `cli` slices have landed as packages." (L76-100) | layout | current | All eight package directories exist; representative modules (`root_approval`, `publisher`, `trust_policy`, `reviewer_onboarding`, `canonical`) are present at canonical package paths with flat shims. | verified | Structural move is real; ADR 0039 still Proposed. |
| C06 | "`protection` is split ... `tests/test_protection.py` covers both halves" (L124) | dependency/test path | current | The test is at `tests/unit/admission/test_protection.py`; `tests/test_protection.py` does not exist at base. | contradicted (stale path) | Broken dependency command in a current implementation note; path needs updating. |
| C07 | "The candidate ownership groups are ... `tests/support` ..." (L215-229) | target/layout | candidate (not current) | `tests/support/` does not exist; `tests/{contract,workflows,e2e,integration,unit}` and `services/control-plane/tests` do. | not-applicable (candidate) | Correctly introduced as candidate, not as a current directory list. |
| C08 | "ADR 0001 remains the accepted target sketch ... no further directory moves ... current contract and tree are authoritative." (L261-270) | authority | current | `docs/design/architecture/repository-layout.md:1-12` says it is the current machine-checked contract and source-layout is the module-level plan; `tests/contract/architecture/test_layout_contract.py` exists. | verified | Authority chain is consistent: repository-layout is current; source-layout is transitional. |

## Findings

- The status banner is unusually explicit: it separates landed owner-authorized
  moves from the non-normative candidate map and repeats that no further moves are
  authorized. The page therefore retains decision value without masquerading as a
  move plan.
- `C06` is a concrete broken dependency: the implementation note points at
  `tests/test_protection.py`, but the test moved into
  `tests/unit/admission/test_protection.py` during the test-layout split. The
  current source package split itself is verified.
- `C07` is not a broken dependency because `tests/support` is inside a section
  explicitly labeled "candidate ownership groups"; it should not be read as a
  current tree listing.
- `C08` is consistent with the current layout contract. `repository-layout.md`
  labels itself current and machine-checked; ADR 0001 remains target.
- `GATE_SCRIPT_FILES` is 187 entries at base, larger than the page's ~165 snapshot;
  that supports rather than contradicts the "current counts differ" caveat.

## Proposed disposition

- `drift_type`: `stale-path-in-current-note` (the design's status labels are sound)
- `design_disposition`: `update-label`
- `repair_target`: doc
- `owner_decision`: no
- Next action: update the `tests/test_protection.py` reference to
  `tests/unit/admission/test_protection.py`; keep the Proposed/transitional banner
  and the no-further-moves boundary unchanged.

## Repair applied 2026-12-10T21:30Z

doc-only repair applied; verifier GO.
