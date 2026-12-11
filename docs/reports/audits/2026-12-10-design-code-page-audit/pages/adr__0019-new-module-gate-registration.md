# Page audit: docs/adr/0019-new-module-gate-registration.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical (superseded)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the supersession label against `docs/adr/README.md`, `docs/adr/status.json`, ADR 0036, and ADR 0040.
- Checked the baseline commit and the named gate-list symbols at `c15d24b`.
- Did not re-run the 2026-11-30 PR evidence or the proposed A1-A6 assertions.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "**Status:** Superseded by ADR 0036/0040 (2026-12-09); the static allowlist is authoritative." (L3) | lifecycle/status | historical | `docs/adr/status.json` marks 0019 `Superseded`, note "static allowlist is authoritative"; ADR 0040 Q5 lists 0019 as Superseded by ADR 0036/0040; ADR index agrees. | verified | The banner labels the decision as historical. |
| C2 | "**Classification of this change:** R0 (`docs/**`, `**/*.md`)." (L4-L6) | authority/classification | historical | The ADR file itself is `docs/adr/**`; at base `docs/**` is R0, but `docs/design/**` and `docs/reviews/**` are R3 and `docs/rfc/**` is R2. The parenthetical overgeneralizes the override order. | verified | Parenthetical is overbroad; this change is R0; "docs/**" as a blanket R0 statement is not exact. |
| C3 | "**Baseline:** every claim below was measured against `main` at `c15d24b` ... synced 2026-11-30." (L8-L10) | baseline/dependency | historical | `c15d24b` exists in this repository (`test(trusted): align the child-env tests... #443`, 2026-11-30). | verified | Baseline is explicit and reproducible. |
| C4 | "`GATE_SCRIPT_FILES` (`scripts/check_trust_policy.py:22`)" and "`GATE_R2_ALLOWLIST` (`scripts/check_trust_policy.py:117`)" (L24-L27) | path/line | historical | At `c15d24b`, `GATE_SCRIPT_FILES` starts at line 22 and `GATE_R2_ALLOWLIST` at line 117; `extra_gate_files` and `policy_is_c0` are at the cited later lines. | verified | Line anchors match the stated baseline, not the audit base. |
| C5 | "**Adopt route C, single source of truth = the policy.** ... `GATE_R2_ALLOWLIST` is reduced to a compatibility shim, then removed." (L160-L186) | authority/decision | historical | The status banner says the static allowlist is authoritative; this is the later supersession label and conflicts with the body decision unless the banner is read as "body decision superseded". | verified | The status label reverses the body's route C. The banner is the current label; the body remains historical rationale. |
| C6 | "A1-A5 are fail-closed ... A6 ..."; "none of them ship in this docs-only ADR." (L204-L238) | target/contract | target | The page explicitly separates the proposed assertions from the docs-only ADR; ADR status is Superseded and implementation `none` in `status.json`. | not-applicable | Correct target/contract statement; not a current enforcement claim. |
| C7 | "`#448` ... fixed at `fff550a` ... `#446` ... one line ..." (L240-L259) | history/PR status | historical | The PR and commit references are historical evidence; the PRs/issues are outside this repository's audit surface. | verified | No in-tree dependency is broken; issue state is not checked. |

## Findings

- `C1`: the superseded state is explicit and consistent across the page, ADR index, and `status.json`.
- `C5`: the status line "the static allowlist is authoritative" is a later label that points the opposite way from the body's route C ("policy is the single source of truth"). This is not a current-guidance problem because the page is superseded, but the banner should say explicitly that the body's route C was not adopted; otherwise a reader sees two authorities in one page.
- `C2`: `docs/**` is R0 at the top level but has R2/R3 subtrees. This is a historical classification statement for the ADR change itself, not a current policy summary.
- `C3`/`C4`: baseline and line anchors are reproducible and accurate.
- `C7`: proposed assertions A1-A6 are correctly labeled as not shipped in the ADR; no target claim is presented as implemented.
- Dependencies: ADR 0004, ADR 0012, ADR 0013 exist; `scripts/check_trust_policy.py`, `policies/change-harness.policy.json`, `.pre-commit-config.yaml`, and `tests/test_check_trust_policy.py` exist at base. No broken in-tree link or path was found.

## Proposed disposition

- `drift_type`: none for the historical record; label tension in C5.
- `design_disposition`: keep-labeled
- `repair_target`: none
- `owner_decision`: no
- Next action: none required. If the banner is edited, state that the body's route C was superseded and that the static allowlist is the retained current label; do not treat the body as current authority.
