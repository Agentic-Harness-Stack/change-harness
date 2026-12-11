# Page audit: docs/adr/0010-managed-root-and-reviewer-connectors.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical (withdrawn decision record)
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: status/lifecycle banner, target/current labeling, linked ADRs and
design pages, and whether the withdrawn decision is presented as current
enforcement. Implementation parity is not required for a withdrawn ADR.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Withdrawn by ADR 0040 (2026-12-09); managed root/keychain is not a v0.1 product." (L3) | status/authority | historical (withdrawn) | `docs/adr/status.json:115-121` has `status: Withdrawn`, `implementation: none`; `docs/adr/README.md:40` matches; ADR 0040 Q2 lists 0010 among deferred/withdrawn ADRs (`docs/adr/0040-v0-1-authority-decisions.md:51-64`). | verified | Explicit lifecycle label; no current-enforcement claim. |
| C02 | "默认 managed：自动探测 OS keychain ... TPM 是增强，不是必需" (L21) | design/authority | historical | The same page is withdrawn; ADR 0040 and ADR 0042 §3 reject managed root/keychain as the v0.1 or final-state boundary (`docs/adr/0042-final-state-authority-and-rollout.md:55-58`). | verified as historical; not current | Body is written in decision voice; the L3 status is the governing label. |
| C03 | "同用户 OS keychain 是便利封装，不是对本地 agent 的安全边界" (L22-26) | security principle | historical, still echoed by current policy | ADR 0006 says local agent and operator share a user and a path is not a secret boundary; ADR 0042 requires offline root or external signer. | verified | The principle survives the withdrawal; the managed-default part does not. |
| C04 | "root 只用于 onboarding、seat registry/trust policy、revocation/freeze、C0-critical；不进入 per-PR ... 路径" (L28) | authority/scope | historical | ADR 0040/0042 keep root for policy/grants/approvals, not per-PR evidence; the current R1 ceremony is an offline root ceremony. | verified | Consistent with the current root boundary. |
| C05 | Default connector modes B/C; mode A not default; GitHub token/App key is not a content-signing key (L32-38) | design/authority | target design in a withdrawn ADR | `docs/design/admission/r1-live-admission.md:1-22` still labels reviewer connectors as target design; R1 remains blocked until a verified content signer exists (`docs/operations/r1/r1-readiness.md:5,33`). | not-applicable (target; no implementation claim) | R1 connector work is target, not evidence that ADR 0010 is current. |
| C06 | "R1 = 1 registered reviewer + hidden/verification ... R2 ... 2 ... R3 2 + root grant" (L43-45) | semantics | historical/target | The current R1 page repeats the one-reviewer plus hidden/verification bar (`docs/design/admission/r1-live-admission.md:16-22`); R2/R3 remain target. | verified | Semantics are consistent with the current R1 target; not evidence of live R1. |
| C07 | Linked pages/ADRs: 0005, 0006, 0007, 0009, provisioning, r1-live-admission (L5) | dependency | historical | All six targets exist at base; both design pages explicitly label managed custody as withdrawn or target, not current. | verified | No broken dependency. |

## Findings

- `C01`, `C02`: The page is correctly and prominently withdrawn. The decision text
  remains in present tense, but the status line plus the ADR index govern; a reader
  should not treat the managed-keychain default as current policy. No relabeling is
  needed for correctness.
- `C03`, `C04`: The security principle (same-user keychain is not a boundary) and
  the root scope survived the withdrawal and are echoed by ADR 0006/0042. The page
  retains historical decision value without being current guidance.
- `C05`: The reviewer-connector and content-signing discussion is target material,
  not an implemented v0.1 claim. The R1 page still says managed custody is not the
  boundary and R1 is blocked.
- `C07`: No broken links or missing ADR dependencies. The linked provisioning and
  R1 pages label their own target status.

## Proposed disposition

- `drift_type`: `historical-withdrawn` (no sync drift)
- `design_disposition`: `keep-labeled`
- `repair_target`: none
- `owner_decision`: no
- Next action: none. Continue treating the L3 status and ADR index as the
  authoritative labels; do not reuse the page's managed-root decision as current
  guidance.
