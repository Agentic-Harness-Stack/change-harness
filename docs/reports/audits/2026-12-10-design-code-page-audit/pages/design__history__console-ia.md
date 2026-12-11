# Page audit: docs/design/history/console-ia.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical/design snapshot (superseded by the Local UI shell)
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: whether the historical banner is explicit, whether pre-v1
"current" claims are still presented as current, and whether the linked Local UI
and design-reference pages carry consistent labels.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Historical/design snapshot. Not current enforcement; see the Local UI page for v0.1." (L3) | status/lifecycle | historical | `docs/design/adoption/local-ui.md:1-3` says v1 is implemented and is the baseline; this page repeats the v1 convergence at L6-10. | verified | Banner is explicit. |
| C02 | "v1 产品界面已收敛为'顶部栏 + 单列 + 抽屉' ... 不再按本文的页面组织推进" (L6-10, L23) | status | current (v1) | `docs/design/adoption/local-ui.md:7-15` documents top bar, single column, and on-demand drawer; source `local_ui/assets/` exists. | verified | Correctly labels the successor. |
| C03 | "早期 v0.1 多栏原型（历史）" with workspace registry at `src/change_harness/local_ui/workspace.py` (L14-23) | historical implementation | historical | `src/change_harness/local_ui/workspace.py` exists; `server.py` has workspace endpoints; the page explicitly calls the three-column shell an early v0.1 prototype. | verified (existence); test counts not re-run | Historical implementation snapshot, not current UI. |
| C04 | "当前 `ch ui` 不是'界面设计'，而是把 5 个 API builder 直接做成了 5 个 tab" (L27-40) | current-state characterization | current | The v1 Local UI is a single-column shell with top bar and drawer, not five tabs (`docs/design/adoption/local-ui.md:7-15,24-45`). | contradicted as current | Stale present-tense section; it predates v1. Needs a date/snapshot label. |
| C05 | "54 项 ... 当前实现约 6 项完整、20 项部分、28 项缺失" (L54-56) | count/coverage | current | The count is a pre-v1 assessment; no current coverage table or dating is given. The v1 page documents a four-state protection model, not this 54-item coverage. | contradicted as current / not-verified as history | Material stale metric; read as historical only. |
| C06 | "托管 v1（只读）" and "托管服务只做 read-only index/audit/org posture" (L236-245, L623-627) | target/scope | target | ADR 0041/0042 target a hosted control plane, Managed App, Remote UI, and private GitLab with publisher/merger boundaries, not a read-only index (`docs/adr/0041-final-state-managed-control-plane.md:1-12`; ADR 0042 §2). | partial | The page's v1 hosted scope is narrower than the current final-state target; as a historical IA plan it should say so. |
| C07 | "裁决仍由 policy/verify/permit/ledger 产生；控制台不是 authority；浏览器不持有 root/App/长期 secret" (L11-13) | invariant/authority | historical and current principle | ADR 0042 keeps the gate hermetic and the hosted service outside the trust gate; local-ui says the console does not read tokens or create secrets (`local-ui.md:1-6`). | verified | The invariant remains valid and is consistent with current UI. |
| C08 | Links to Local console, Setup experience, Adoption experience, Provisioning, Design references (L715-723) | dependency | historical | All five linked files exist; Local console says it is the v1 baseline, provisioning/R1 pages label target status. | verified | No broken markdown link. |

## Findings

- The top banner is explicit, but the body still contains present-tense "current"
  claims (C04, C05) that describe the pre-v1 five-tab console and the 54-item
  coverage assessment. Those sections need a snapshot date or "pre-v1" label; a
  reader skimming section 0 can mistake them for the current UI.
- `C06`: the page's "hosted v1 read-only" is a historical IA assumption. The current
  final-state target is a hosted control plane with publisher/merger boundaries,
  not merely a read-only index. The label should point to ADR 0041/0043 rather than
  present the narrower scope as the target.
- `C07` remains a sound invariant and matches the current Local UI security
  boundary; it is the part of the page that retains current decision value.
- No broken links. The successor Local UI page is clearly labeled current.

## Proposed disposition

- `drift_type`: `stale-current-sections-in-historical-snapshot`
- `design_disposition`: `update-label`
- `repair_target`: doc
- `owner_decision`: no
- Next action: mark section 0 and the 54-item coverage table as a pre-v1 snapshot
  dated 2026-12-05 (or move them under the "early prototype" heading), and change
  the hosted-v1 wording to point at ADR 0041/0043 target scope.

## Repair applied 2026-12-11T02:26Z

historical body frozen, path/status labels corrected.
