# Page audit: docs/adr/0001-layout.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (accepted target sketch; ADR 0040 keeps the current flat tree authoritative)
Audit state: design-judged
Doc reader: batch4-target-1 (Design Evaluator)
Code verifier: read-only evidence at base; no tests executed
Target labeling: correct — §Status and ADR 0040 explicitly say this is a target sketch, not a move authorization. The page is mixed only in the sense that Rule 4 and the first Phase 1 slice are already current.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Accepted as the target layout; implementation is phased. ... ADR 0040 ... current flat tree is authoritative; no directory moves; this remains a target sketch." (L5) | status/authority | target | `docs/adr/README.md:35` records Accepted/partial, "Amended by ADR 0040: current flat tree authoritative; no moves; target sketch"; ADR 0040 Q3 (L69-76) says the same. | verified | Correct target labeling. |
| C02 | "The repository is a prototype-grade modular monolith. ... `src` is flat, `scripts` mixes production gates with development utilities, docs have duplicate status/review surfaces, and tests are mostly unit-level." (L13) | characterization | current | `src/change_harness/` contains flat modules plus domain packages (`policy/`, `verification/`, `root/`, `evidence/`, `review/`); `scripts/` has `ceremony/`, `ci/`, `ops/`; `docs/status.md` and `docs/program-status.md` coexist; tests are mostly `tests/unit` and `tests/contract`. | verified | Historical framing remains broadly true. |
| C03 | "Moving directories changes C0 pins (`src/**`, `scripts/**`, `.github/**`, `policies/**`, `root/gates.lock`) and breaks gate/trust verification if treated as cleanup." (L13) | dependency/authority | current | `scripts/check_trust_policy.py:22` pins `GATE_SCRIPT_FILES` (src, scripts, services, templates, policies); `GATE_WORKFLOW_FILES` (L428) pins workflows; `root/gates.lock` is the C0 pin object. | verified | Correct; pin coupling is the core constraint. |
| C04 | "`src/change_harness/{domain,ports,application,adapters,cli}`" (L20) | layout | target | `2420fd8:src/change_harness/` has `cli/` but no `domain/`, `ports/`, `application/`, or `adapters/`; ADR 0039 Slice 0 only is normative. | not-applicable | Target-only; correctly not implemented. |
| C05 | "`gate/github/` pinned production Node gate ... `gate/admission-tests/` pinned main-controlled admission tests; never tests/" (L21-22) | path/pin | current | `gate/github/{check_run.mjs,merge_pr.mjs,verify_oidc.mjs,package.json}` and `gate/admission-tests/{test_invariants.py,test_r1_guards.py}` exist; both are in `GATE_SCRIPT_FILES` (`scripts/check_trust_policy.py:116-129`). | verified | First Phase 1 slice landed. |
| C06 | "`scripts/{ci,ops/root,dev}` thin entrypoints only" (L23) | layout | target | `scripts/` contains `ceremony/`, `ci/`, `ops/`; there is no `scripts/ops/root` or `scripts/dev`. | not-applicable | Target-only; current tree still mixes authority tooling and dev helpers. |
| C07 | "`tests/{unit,contract,integration,workflows,package,e2e,fixtures}`" (L24) | layout | target | All seven directories exist; the target is the boundary rule, not the set. | verified | Layout target is already mostly present; the rule that `tests/` is PR-editable and must not host main-controlled admission tests is the material part. |
| C08 | "Keep `root/authority.yaml`, `root/apps.yaml`, and `root/*.example.*` as root-owned/config in v0.1. Moving templates to `examples/root` is a deferred Phase 2 architecture change" (L40) | authority/layout | current + target | `root/authority.yaml`, `root/apps.yaml`, and the `root/*.example.{yaml,json}` templates exist at base; `examples/root` does not exist. | verified | Rule 5 is current; `examples/root` correctly deferred. |
| C09 | "Make gate pin patterns recursive and fail on unpinned new gate files; regenerate `gates.lock` ..." (L39) | control | current | `scripts/check_trust_policy.py:514-543` defines flat and recursive `GATE_SCRIPT_PATTERNS`/`GATE_WORKFLOW_PATTERNS` and fails on unpinned gate candidates; `tests/test_check_trust_policy.py` covers the closure. | verified | Recursive pin logic landed, but see the `gates.lock` blocker below. |
| C10 | "`root/gates.lock`" must be regenerated / pinned (L39) and "C0 changes must not leave unresolved gate-pin or truth-doc drift" (L55) | control/status | current | `root/gates.lock:35-41` contains committed `<<<<<<< HEAD` / `=======` / `>>>>>>>` conflict markers at base and at HEAD; `yaml.safe_load` fails with a scanner error. Both sides of the conflict contain identical digests, so it is a merge artifact, not a semantic disagreement. | contradicted | P0 blocker: the pin object cannot be parsed, so Rule 4 cannot be completed or verified until the lock is repaired. |
| C11 | "`tests/` is PR-editable and must never host them" (L43); "Do not create empty test directories" (L42) | authority/path | current | Main-controlled invariants live only under `gate/admission-tests/`; `tests/` has no `test_invariants.py` or `test_r1_guards.py`; the seven test directories are non-empty. | verified | Rule 8 is implemented; Rule 7 is respected. |
| C12 | "No microservices or multi-repository split for v0.1." (L44) | authority/scope | current | Four experimental service packages exist (`services/{control-plane,signer,publisher,merger}`); ADR 0040 (L80) quarantines the control plane as experimental, and ADR 0043 keeps it in one repository with separate processes. | partial | Tension to clarify: "no microservices" should be scoped to the v0.1 admission path; the experimental service packages are not a second authority. |
| C13 | Phases: Phase 1 "move Node gates with package/tests/pins; move the main-controlled admission tests"; Phase 2 "`src` layering ... deferred until an owner-approved architecture change"; Phase 3 packaging/community (L48-51) | plan/timing | target | Phase 1 move is present (`gate/`); the `src` target dirs are absent; ADR 0039 is Proposed/partial (Slice 0 only) and ADR 0040 forbids moves for v0.1. | partial | Phase 1 is partially landed; Phase 2 is explicitly owner-gated. |
| C14 | "The target is an auditable layered modular monolith. Until the migration completes, the current tree remains authoritative ..." (L55) | status | target/current | ADR 0040 (L69-76, L115-117) says the flat tree and current tests remain the implementation; ADR 0039 Slice 0 is the only code prerequisite. | verified | Correct; the page does not claim the target is live. |

## Dependency findings

- **Phase 1 evidence exists.** `gate/github/` and `gate/admission-tests/` are real and pinned; `src`/`scripts`/`tests` layering is still partly flat (`src/change_harness` has both flat modules and packages). This supports the "first slice landed" statement.
- **Rule 4 is blocked by `root/gates.lock`.** The recursive pin patterns and unpinned-file refusal are implemented (`scripts/check_trust_policy.py:514-543`), but the lock is invalid YAML at base and HEAD (`root/gates.lock:35-41`). Any regeneration, re-signature, or pin-verification claim in this ADR is currently unverifiable. This is the audit's P0 finding and is a prerequisite for any directory move.
- **Rule 5 is current, not target.** `root/authority.yaml`, `root/apps.yaml`, and all `root/*.example.*` templates are present; `examples/root` is absent. Moving them remains a Phase 2 owner decision.
- **Rule 9 needs a scope note.** The repository now has four experimental service packages. ADR 0040 quarantines the control plane; ADR 0043 keeps the service in the same repository/build. That is consistent with "no multi-repository split", but "no microservices" should be read as "no second admission authority" rather than "no service packages", or the sentence should be amended.
- **Phase 2 has a hard gate.** ADR 0040 says no directory moves for v0.1; ADR 0039 is Proposed with Slice 0 only. A future Phase 2 move requires an owner-approved architecture change and the `gates.lock` repair first.
- **Contradiction:** the page's own consequence ("no unresolved gate-pin ... drift") is false at base because the committed lock contains conflict markers. The target itself is not wrong; the repository state contradicts the precondition.

## Scorecard

Scale: 1 (poor/absent) to 5 (strong/ready).

| Dimension | Score | Rationale |
|---|---|---|
| Problem validity | 5 | The pin coupling, flat `src`, and mixed `scripts` are real; the migration is correctly framed as a C0 change rather than cleanup. |
| Authority/security fit | 5 | Moves are C0/root migrations; pin regeneration and re-signature are explicit; the current tree stays authoritative. |
| Advancedness | 3 | A layered modular monolith is sound but conventional; the value is in the pin discipline, not novelty. |
| Dependency readiness | 2 | Phase 1 is partial; Phase 2 is owner-gated; the invalid `gates.lock` blocks the pin path. |
| Operability | 3 | Rules and phases are clear, but there is no migration tooling and the pin object is broken. |
| Alternatives | 2 | No alternatives section; ADR 0040 supplies the effective counter-decision ("no moves"). |
| Cost/benefit | 2 | High migration cost for modest near-term benefit; the phased, post-v0.1 approach is the right compromise. |

## Recommendation

**implement-later** (narrowly staged).

Prerequisites:

1. Repair `root/gates.lock` (remove the conflict markers) and verify `check_trust_policy.py` against the repaired lock before any pin or move work.
2. Keep the ADR 0040 flat tree for v0.1; do not authorize Phase 2 directory moves.
3. Allow only Phase 1 boundary work that is already reviewed (docs/tests/scripts boundaries, `gate/` moves) and require the recursive-pin test for every new gate file.
4. Add a scope sentence for Rule 9: the experimental service packages are not a second admission authority and do not create a multi-repository split.
5. Revisit Phase 2 (src layering, `examples/root`) only after ADR 0039 Slice 0 and an owner-approved architecture change.

## Architecture Review packet (proposed)

- Packet: **AR-B4T1-01** (proposed; not filed in `decisions/architecture-review.md`)
- Pages/claims: `docs/adr/0001-layout.md` C01, C04, C09-C12.
- Decision requested: Ratify the staged disposition — repair the pin object now, keep the flat tree for v0.1, and defer Phase 2 directory moves; clarify that Rule 9 does not forbid the quarantined service packages.
- Audit recommendation: implement-later, with the `gates.lock` repair as a blocking prerequisite.
- Prerequisites: `root/gates.lock` valid YAML; recursive-pin test green; ADR 0040 remains current; owner approval for any Phase 2 move; scope note for service packages.
- Owner decision: yes (layout moves and the v0.1/Phase 2 boundary are owner decisions).
- Evidence: `docs/adr/0001-layout.md:5,13,20-44,48-55`; `docs/adr/README.md:35,69-76`; `root/gates.lock:35-41`; `scripts/check_trust_policy.py:22,428,514-543`; `gate/admission-tests/`; `gate/github/`.
