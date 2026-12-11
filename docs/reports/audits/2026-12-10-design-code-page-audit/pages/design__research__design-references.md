# Page audit: docs/design/research/design-references.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: research/reference snapshot (external patterns; v1 shell implemented separately)
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: reference-snapshot labeling, the current-v1 versus target-shell
claims, internal links, and whether external product references are presented as
current enforcement.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Reference snapshot. External project facts may be stale; not a current-enforcement claim." (L3) | status/lifecycle | research | Banner is explicit; the page is under `docs/design/research/`. | verified | Correct label for external research. |
| C02 | "v1 实际采用顶部栏 + 单列 + 抽屉" and "v1 产品界面采用'顶部栏 + 单列 + 按需抽屉'，不使用常驻三栏" (L6, L11-13) | status | current (v1) | `docs/design/adoption/local-ui.md:7-15` documents the top bar, single column, and on-demand drawer; `src/change_harness/local_ui/assets/` exists. | verified | Correctly distinguishes v1 from the reference target. |
| C03 | "因此目标 shell 固定为" the three-column navigation/work/inspector shell (L20-32) | target | target/reference | The v1 implementation is explicitly not three-column; the page's own L11-13 says the shell follows Local UI. No ADR adopts a three-column shell as current. | partial (target vs implemented) | The "fixed target" wording conflicts with the v1 actual shell; should be labeled as a reference pattern, not a fixed product target. |
| C04 | Page mapping: Admissions/Setup/Trust three-column, Repo Home two-column, Portfolio/Add repo single/two-column (L37-38, L144-157) | target/layout | target | No such current route/shell exists in `local_ui`; the v1 Local UI is single-column with drawer. | not-applicable (reference target) | Historical design projection, not current UI. |
| C05 | Reference table of Linear/Sentry/GitHub/Vercel/Backstage/Argo CD/Stripe/PagerDuty/VS Code patterns (L43-53) | research/count | research | Nine named references and their pattern-level lessons; external facts were not re-verified for this structural audit. | not-verified (external) | Banner correctly says external facts may be stale. |
| C06 | "参考是 pattern-level ... 不是像素级仿制" (L9) | scope | research | The page uses pattern-level borrow/avoid columns, not a visual spec. | verified | Consistent with the reference-snapshot label. |
| C07 | Links to Console IA and Local console (L7, L13) | dependency | research | `docs/design/history/console-ia.md` and `docs/design/adoption/local-ui.md` exist and label themselves historical/current respectively. | verified | No broken local link. |

## Findings

- The reference banner and the v1 caveat are explicit, but `C03` calls the
  three-column shell the "fixed target" while the implemented v1 is a top bar plus
  single column plus drawer. The page's own L11-13 admits the divergence. A reader
  can treat section 0 as the current product target; it should be marked as a
  reference-pattern target, not a fixed implementation commitment.
- `C04` mappings are design projections, not current routes. They are not broken
  dependencies, but they need the same historical/reference label.
- External references were not re-crawled; the banner already disclaims their
  freshness.
- No broken internal links.

## Proposed disposition

- `drift_type`: `research-target-vs-implemented-shell`
- `design_disposition`: `update-label`
- `repair_target`: doc
- `owner_decision`: no
- Next action: change "目标 shell 固定为" to "参考模式/候选 shell" and state that
  the v1 Local UI single-column shell is the implemented baseline; keep the
  pattern-level reference table.

## Repair applied 2026-12-11T02:20Z

reference-pattern target label and v1 shell baseline added.
