# Page audit: docs/reports/audits/2026-12-10-competitor-teardown.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical/research (point-in-time teardown)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the stated base commit `eb34c6e`.
- Checked the report's internal method/limits statements for consistency.
- Did not reproduce any external project trial or dependency.
- Cross-checked the Change Harness row against `docs/operations/r1/r1-readiness.md` and the existing merge-group audit.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: **point-in-time research report**, not an active finding or an authority on the current state. Base: `origin/main` at `eb34c6e`." (L3-L4) | lifecycle/authority | historical/research | Header is explicit; commit `eb34c6e` exists in this repository (2026-12-10, `feat(deploy): add signer container...`). | verified | Correct non-authority banner. |
| C2 | "Environment: Python 3.12 ... Docker was unavailable, so Chainloop's control plane and CAS were read, not deployed." (L21-L22) | method/evidence | historical | This directly contradicts the later section "The control plane was deployed locally with the repository's `devel/compose.labs.yml`..." (L161-L166) and the limits statement "Chainloop's control plane was deployed..." (L710-L711). | contradicted | Internal method contradiction; one of the two statements is false. |
| C3 | "The control plane was deployed locally ... With that, the control-plane flow worked" and the `attestation push` flow (L161-L193) | method/evidence | historical | This is the section that contradicts C2; the report also says the policy provider was not configured and the frontend was absent (L217-L222). | contradicted | Cannot be true together with "Docker was unavailable ... read, not deployed." |
| C4 | "Chainloop's control plane was deployed, but its policy provider was not configured and its frontend was not part of the stack; the policy gate is therefore from code/docs plus local `policy eval`, not a live control-plane enforcement run." (L710-L713) | limits/status | historical | The limits section is more precise and matches the later deployment section; it is still inconsistent with C2. | contradicted | Correct the early method statement to match the limits (or label the deployment as partial/workaround). |
| C5 | Cross-cutting table: "Merge queue binding — ... — Change Harness — Missing" (L595) | status/label | historical | `docs/operations/r1/r1-readiness.md:6,41` says the `merge_group` exact-tree workflow and `scripts/merge_group_check.py` were added, while the required-check and post-merge auto-revert remain open. "Missing" is at best imprecise; the full permit-to-candidate-tree binding is still incomplete. | verified | Qualify as "candidate-tree check exists; permit binding/required check/auto-revert missing" rather than "Missing". |
| C6 | "Local-first, no account ... Change Harness — No (`ch demo` missing)" (L585) | status | historical | No `demo` command exists in `src/change_harness/cli/main.py` at base; launch gates G-16 also marks `ch demo` open. | verified | Current and historical status agree. |
| C7 | "The synthesis: Change Harness should keep its exact-tree/role/root core, and borrow ..." (L54-L58) | research/decision | historical | This is a recommendation, not an implementation claim; ADR 0045 cites this report as a source. | not-applicable | Research value; not current guidance by itself. |
| C8 | "This report does not approve any dependency or integration. License, pin, CVE, and maintenance review remain required before adoption." (L718-L719) | authority/process | historical | The limits section repeats the non-approval; the report is a research artifact. | verified | Correct non-approval boundary. |

## Findings

- `C2`-`C4` are the material defect: the report says Docker was unavailable and the control plane was only read, then later says the control plane was deployed and the attestation flow ran. The limits section sides with "deployed, with policy provider/frontend gaps." The early method statement should be corrected; otherwise the evidentiary basis of the Chainloop section is ambiguous.
- `C5`: "Merge queue binding Missing" is too coarse. The candidate-tree workflow exists; the required-check/auto-revert and full permit binding are open. This is a status-label precision issue, not a claim that no workflow exists.
- `C1`: the point-in-time banner is explicit, and `eb34c6e` exists. The report does not claim to be current authority.
- `C6`: the `ch demo` gap is consistent with the current CLI and launch gates.
- `C7`/`C8`: recommendations and non-approval are correctly framed as research, not adoption.
- No repository link target is broken; the report's external-trial claims are outside this tree and were not re-run.

## Proposed disposition

- `drift_type`: internal evidence/status contradiction (C2-C4); label precision (C5).
- `design_disposition`: update-label
- `repair_target`: doc
- `owner_decision`: no
- Next action: reconcile the method statement with the deployment section (state that Docker was initially unavailable and later made to work, or remove the "read, not deployed" sentence), and qualify the merge-queue row. Keep the point-in-time/non-authority banner and the non-approval limit.
