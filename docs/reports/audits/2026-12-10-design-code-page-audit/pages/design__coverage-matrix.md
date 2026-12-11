# Page audit: docs/design/coverage-matrix.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current governance map (not an enforcement claim)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Resolved every Markdown link in the matrix at base.
- Checked the ADR statuses named in the coverage verdict against `docs/adr/README.md` and `docs/adr/status.json`.
- Checked the docs-index test named at the end of the page (read-only run).
- Did not verify every implementation-evidence path or claim in the table.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: current governance map (2026-12-10). This page is not an enforcement claim. Code, the live ruleset, and root-owned artifacts win over prose." (L3-L4) | lifecycle/authority | current | Header is explicit; ADR 0040/0037 and `program-status.md` are the current authority sources. | verified | Correct non-enforcement banner. |
| C2 | "Current: no active root in this repo; target: versioned/thresholded RootManifest lifecycle (0046)." (L13) | current/target | current + target | ADR 0037 says the reference repository has no active root private key; ADR 0040 Q2 is the no-root preview; ADR 0046 is `Proposed, Target`. | verified | Current and target are separated. |
| C3 | "Current, with #672/root-approval gap." (L14) | status | current | ADR 0037/0040 and `docs/program-status.md` record #672 closed without the verdict/root-approval control. | verified | Gap is stated, not hidden. |
| C4 | "Current for shadow/R0; R1+ remains target; 0045 adds coverage/authority target." (L15) | status | mixed | `docs/operations/r1/r1-readiness.md:13-22` says R0 is ready and "R1 live gate: blocked"; ADR 0045 is `Proposed, Target`. | verified | Mixed status is explicitly labeled. |
| C5 | "Current v0.1; hidden-test oracle exists, with D-15 residual; verifier provenance/evidence policy are target (0047/0048)." (L16) | status | mixed | ADR 0047/0048 are `Proposed, Target`; D-15 is recorded in r1-readiness and launch gates. | verified | Target rows are not presented as live. |
| C6 | "ADR 0045 (local-first evidence) is a **reviewed target** ... ADR 0046-0048 are **reviewed targets** ..." (L34-L38) | label/status | current governance summary | ADR 0045-0048 are `Proposed, Target` in the ADR body and `status.json`; "reviewed target" is not one of the ADR status enum values (`Proposed`, `Accepted`, `Superseded`, `Withdrawn`, `Rejected`, `Deferred`, `Experimental`). | verified | Non-canonical shorthand; use "Proposed target" or "target design (Proposed)". |
| C7 | "Docs structure Phase 1 (this index) is complete when `tests/contract/docs/test_docs_index.py` passes; moving historical pages into an archive is Phase 2." (L43-L45) | process/status | conditional | The test exists. A read-only run at base fails on `reports/audits/2026-12-10-design-code-page-audit/plans/README.md` not indexing `valid-unimplemented-roadmap.md`. The sentence is a completion condition, not a claim that the test currently passes. "This index" is ambiguous between `docs/README.md` and this matrix. | not-applicable | Clarify the index and keep the conditional wording; do not claim Phase 1 is complete. |
| C8 | "Reference/target; six-competitor teardown informs 0045; live upstream use is partial." (L23) | research/status | reference | The 2026-12-10 teardown covers six projects (Chainloop, AGT, Skylos, Bernstein, Cordum, git-ai); ADR 0045 names it as a source. | verified | No dependency broken. |

## Findings

- `C6` is the material label issue: the matrix uses "reviewed target" for ADRs that the canonical index calls `Proposed` and `Target`. This is not a current-enforcement claim and the ADRs do have review records, but "reviewed target" is not a canonical decision state. Use the ADR status enum in a governance index.
- `C1`-`C5`: current/target/mixed labels are consistent with ADR 0040, ADR 0037, ADR 0045-0048, ADR 0047/0048, and r1-readiness. The page correctly says the matrix is not evidence of live capability.
- `C7`: the docs-index test exists but currently fails because the audit bundle's `plans/README.md` does not list its own `valid-unimplemented-roadmap.md`. The matrix only states a completion condition, so this is not a false status claim, but "this index" should name `docs/README.md` and the condition should not be read as already satisfied.
- All matrix links resolve at base, including the ADR, design, operations, and research targets. `history/production-secrets.md` is explicitly labeled historical; `operations/history/zizmor-triage.md` is a dated triage report but is not labeled historical in the row.
- No broken dependency was found in the matrix itself.

## Proposed disposition

- `drift_type`: status-label drift (C6); ambiguous index wording (C7).
- `design_disposition`: update-label
- `repair_target`: doc
- `owner_decision`: no
- Next action: replace "reviewed target" with "Proposed target" (or "target design, Proposed"), and name `docs/README.md` in C7. Keep the matrix's non-enforcement banner and its current/target split.

## Current-main revalidation 2026-12-10T15:10Z

Revalidated against `origin/main` `91e32e7` in clean worktree `/tmp/kilo/ch-audit-current`; audit base `2420fd8`. Only the changed claims below were rechecked; source and existing docs were not edited.

| Claim ID | Changed claim | Evidence | Status |
|---|---|---|---|
| C6 (target labels) | Final-state target bullet now says "R3-capable product with a consumer R2 Phase B path allowed" and "the R2 path is not R3 evidence" (L31-34); Final-state rollout row now says product supports R3, PPTForge may deploy at R2 with no R3 path (Phase B), real R3 change live remains the release-freeze condition, and links the Phase B R2 kit (L21). | ADR 0042 §4 and `docs/adr/status.json` (`Accepted`, target) separate product R3 capability from consumer R2 policy; `docs/operations/release-channels.md:5-11,42-43`; `docs/operations/pilots/pptforge-pilot.md:3-25`; `examples/pptforge/phase-b/README.md:1-15`. `tests/contract/docs/test_pptforge_policy_reconciliation.py` 9 tests OK; `test_docs_layout` link check OK; link resolves to `examples/pptforge/phase-b/README.md`. | fixed |
| C6 (label wording) | "ADR 0045 ... **reviewed target**" and "ADR 0046-0048 are **reviewed targets**" (L35, L38). | Canonical statuses remain `Proposed` + scope `target` in `docs/adr/status.json`; "reviewed target" is still not an enum value (`Proposed`, `Accepted`, `Superseded`, `Withdrawn`, `Rejected`, `Deferred`, `Experimental`). | remaining |
| C7 | "Docs structure Phase 1 (this index)..." (L44-45). | `tests/contract/docs/test_docs_index.py` passes in the clean worktree (1 test, OK); the failure recorded at base was caused by the audit bundle's `plans/README.md`, not current main. Wording remains ambiguous about which index. | remaining (minor) |

**Remaining gaps**

- Replace "reviewed target" with "Proposed target"/"target design (Proposed)".
- Name `docs/README.md` explicitly in the Phase 1 sentence; keep the conditional wording.
- The rollout row's release-freeze summary also omits the Phase B canary/rollback gate half stated in `release-channels.md:5-11`/ADR 0042:75 (same minor precision gap as G12).

**New issues**

- None material.

## Repair applied 2026-12-11T01:45Z

Proposed-target labels, docs/README index reference and Phase B canary wording corrected.
