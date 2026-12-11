# Page audit: docs/design/history/lightweight-enforce.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical design snapshot (with a landed-path note)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the named implementation paths `change-harness-enforce.yml` and `check_lightweight_trust.py` at base.
- Checked the ADR 0040 constraint cited in the header.
- Did not re-test the reusable workflow or the lightweight trust validator.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Historical/design snapshot. Not current enforcement; see ADR 0040 and the gate scripts." (L3) | lifecycle/status | historical | Header is explicit; ADR 0040 is the current v0.1 authority and the reference repo remains a no-root preview. | verified | Strong non-enforcement banner. |
| C2 | "状态：历史设计；后续已在 `change-harness-enforce.yml` / `check_lightweight_trust.py` 落地，但仍受 ADR 0040 约束。" (L6) | lifecycle/status | historical + landed | `.github/workflows/change-harness-enforce.yml` and `scripts/check_lightweight_trust.py` exist at base; ADR 0040 Q2/Q3 keeps the reference repo on the no-root/current-layout path. | verified | "Landed" is corroborated; it is not a claim of live R0 auto-merge. |
| C3 | Confirmed facts about reusable PR/verdict workflows and the missing mergeable reusable workflow (L34-L42) | history/status | historical | These are dated 2026-11-26 facts; the page marks the section as "基于代码事实" and the banner limits it to a design snapshot. The named `change-harness-pr.yml` and verdict path exist at base. | verified | Historical gap statement, not current enforcement. |
| C4 | "新增 `change-harness-enforce.yml` (`on: workflow_call`)，承载完整 inspect → test → verify → merge 链路。" (L76-L78) | design/decision | historical target | The workflow file exists at base; this page does not claim the live ruleset requires it or that the reference repo uses it. | verified | Implementation exists; authority remains governed by ADR 0040. |
| C5 | The lightweight policy schema `change-harness/lightweight-policy/v0.1` and `root/lightweight-policy.json` (L98-L109) | schema/design | target | `root/lightweight-policy.example.json` exists, but no signed live `root/lightweight-policy.json` is tracked; ADR 0040 says the reference repo has no active root. | not-applicable | Correct design target; the example is not a live artifact. |
| C6 | "以下为推断，需在 canary 真实运行确认，未确认前不视为成立" (L181) | evidence label | historical | The risk list is explicitly marked as inference requiring canary confirmation, not as verified behavior. | verified | Good disclosure of unverified assumptions. |
| C7 | Implementation order and task mapping #32-#34 (L188-L194) | history/plan | historical | The page is a 2026-11-26 design note; the task IDs are historical work references, not current status claims. | not-applicable | Retains decision value as a design/implementation map. |

## Findings

- `C1`/`C2`: the page has both an English historical banner and a Chinese status line. The Chinese line says the design landed in named files and remains constrained by ADR 0040; both parts are consistent with the tree and with the current no-root preview.
- `C4`/`C5`: the reusable enforce workflow and lightweight validator exist, but the page does not claim the ruleset requires them or that a live consumer root exists. `root/lightweight-policy.json` is only an example in this repository.
- `C6`: the risk section explicitly labels its claims as unconfirmed inference; this is the right treatment for a historical design that mentions untested canary behavior.
- No Markdown links are present to break. The named workflow/script dependencies exist.
- The "mechanism vs identity" design and the D1-D7 decisions retain value; they are not obsolete current guidance because the banner and ADR 0040 scope them.

## Proposed disposition

- `drift_type`: none.
- `design_disposition`: keep-labeled
- `repair_target`: none
- `owner_decision`: no
- Next action: none. Do not promote this page to a current enforcement description; the live authority remains ADR 0040 and the gate scripts.
