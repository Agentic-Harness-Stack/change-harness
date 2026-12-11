# Page audit: docs/reviews/README.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed governance/active-findings registry (stale snapshot under an "Active" label)
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: whether the "Active" label is accurate, whether the listed
findings still summarize current practice, and whether the page invents or
preserves resolved status.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "状态：Active；仅保留后续必须修改的走查意见" and "最后确认：2026-11-24 ... Snapshot warning: this registry predates ADR 0040-0044 and the current ruleset; revalidate before relying on any open finding." (L3-4) | status/lifecycle | current + snapshot warning | The page calls itself the active registry while saying it predates ADR 0040-0044 and the current ruleset. The two labels conflict; the last confirmation date is 2026-11-24. | partial | "Active" is too strong for a registry whose own warning says revalidate. |
| C02 | "Active finding count at HEAD: 9 (D-02, D-06, D-07, D-08, D-12, D-13, D-15, D-19, D-20)" (L6) | count/status | current | The "HEAD" is the 2026-11-24 snapshot (`6e233d6` + `4f582de`), not the audit base. The count is not a current-HEAD count. | contradicted as current | Needs an as-of date or a revalidated count. |
| C03 | D-06: "没有 GitHub `merge_group` 队列" (L24) | status | current | `.github/workflows/change-harness-merge-group.yml` exists and runs on `merge_group`; `docs/operations/gate/merge-group.md:1-20` documents the exact-tree workflow and says the required check still must be added. A queue itself may still be unconfigured, but the "no merge_group work" reading is stale. | partial | The workflow exists; the required-check/queue enforcement remains the open part. Do not read D-06 as "nothing exists". |
| C04 | D-12: "src 平铺、scripts 混合 ... tests 平铺、packaging（无 install path/Dockerfile） ... src/scripts/tests 分层仍待执行" (L27) | status | current | `src/change_harness/` has domain packages and flat shims; `tests/` has contract/workflows/e2e/integration/unit; `deploy/{control-plane,signer}/Dockerfile` exist; wheel/clean-install CI exists. | contradicted (substantially stale) | A P2 finding that predates the landed layout/package work; revalidate or close. |
| C05 | D-13: local root/App/merger/evidence/permit keys share the local agent's Windows Administrator user (L28) | status/security | current | This is a deployment-specific claim; the audit did not inspect a Windows host. ADR 0006 still says the local agent and operator share a user. | not-verified (environment-specific) | Keep as an owner/operator finding until rechecked on the actual host. |
| C06 | D-20: docs claim credential/trust-domain independence but `Attestation`/`SeatBinding` lack those fields (L31) | status | current | `src/change_harness/verification/attestation.py` still has no `credential`/`trust_domain` fields (grep); ADR 0009 remains Proposed/partial. | verified | Still plausible; revalidate the exact doc list before repairing. |
| C07 | "当前 gate 仍必须表述为 R0-only preview + executable primitives; ... R1 仍 blocked" (L71-73) | status | current | `docs/operations/r1/r1-readiness.md:5,19` says R1 live is blocked and the production registry is missing; `root/seat-registry.json` is absent. | verified | Current boundary is accurate. |
| C08 | Historical snapshots live in `archive/`; third-party critique linked (L33-37) | dependency | current | `docs/reviews/archive/README.md` exists and labels the archive historical; the critique file exists. | verified | No broken link. |

## Findings

- The page is a governance index, not a historical archive, but its "Active" label
  is contradicted by its own snapshot warning and 2026-11-24 confirmation date. The
  count of nine is not a count at the audit base.
- `D-06` overstates the absence: the merge-group exact-tree workflow exists; the
  unresolved part is the required-check/merge-queue configuration. The finding
  should be narrowed or revalidated.
- `D-12` is substantially stale: the package/test layout, wheel CI, and service
  container files now exist. Keeping it as an active P2 without revalidation
  misstates current engineering status.
- `D-20` and the R0-only/R1-blocked boundary remain plausible and should be
  rechecked, not assumed resolved.
- `ests/` in D-12 is a broken evidence path and should be `tests/`.

## Proposed disposition

- `drift_type`: `stale-active-governance-registry`
- `design_disposition`: `update-label`
- `repair_target`: doc
- `owner_decision`: yes (closing D-06/D-12 and revalidating D-13/D-20 are
  owner/reviewer decisions; the audit only identifies the stale labels)
- Next action: retitle the page as a snapshot or add an explicit "last revalidated"
  date; narrow D-06 to the missing required-check/queue configuration; close or
  rewrite D-12 against the landed layout/packaging; fix `ests/`; recheck D-13 and
  D-20 before carrying them forward.
