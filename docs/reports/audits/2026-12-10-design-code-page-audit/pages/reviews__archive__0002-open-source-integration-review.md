# Structural audit: docs/reviews/archive/0002-open-source-integration-review.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical (archived review snapshot)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; baseline commit and linked paths checked; current
backlog/current status compared for drift.

Labeling: **correct and explicit**. L3 says "Historical review snapshot. Do not
use as current integration scope; see ADR 0040 and the ADR index." The page is
in `docs/reviews/archive/` and carries a dated baseline (`main c2e5238`,
2026-12-07).

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Historical review snapshot. Do not use as current integration scope; see ADR 0040 and the ADR index." (L3) | lifecycle/status | historical | Page is under `docs/reviews/archive/`; ADR 0040/current index exist. | verified | Archive/current boundary is explicit. |
| C02 | Date 2026-12-07; baseline `main c2e5238`; roles architect/OSS engineering; method and snapshot date (L6-11). | evidence/baseline | historical | `git cat-file -t c2e5238` = commit; method is a dated snapshot. | verified | Baseline is real and dated. |
| C03 | Conclusion: design principles are right but OSS integration is insufficient and "声明—注册表—实现" drifts; five immediate P0 fixes; defer TUF/SPIFFE/ledger backends; overall recommendation "R0-only preview + executable primitives" (L17-27). | assessment/status | historical | 2026-12-07 assessment; later backlog records several fixes. | historical | Not current integration scope. |
| C04 | Design-vs-implementation table at baseline: cosign canary; OPA not authority; no SBOM/CVE/license/secret checks; no merge_group; TUF/SPIFFE design only; gh-aw Phase 0 (L38-59). | status/table | historical | Snapshot at c2e5238; several items were later applied (see backlog). | stale by design | Correctly preserved as a historical snapshot, not current status. |
| C05 | Registry facts and defects: 2 pins, OPA/in-toto not-yet-in-gate, 4 mutable actions (fixed 2026-12-07), common `--insecure-ignore-tlog`, no SBOM/CVE, no merge_group, doc drift (L61-78). | status/defects | historical | Baseline snapshot; the page itself marks the mutable-action fix date. | historical | No current-authority claim. |
| C06 | Gaps G1-G10 and P0/P1/P2 adoption matrix/roadmap (L190-355). | plan/design | historical | Design record; many rows later applied according to the backlog. | historical | Retains decision value for why the OSS stack order was chosen. |
| C07 | Four-ring target architecture, ports, data formats, adoption matrix, and reject list (L239-355). | architecture/design | target | Target design record; not a claim that the target is implemented. | historical/target | Correctly framed as a review's target architecture. |
| C08 | "本轮落地" list and "2026-12-07 后续推进" progress entries (L357-375). | progress/status | historical | Dated progress; current backlog has later rechecks. | historical | Do not read as current readiness. |

## Structural findings

- The archive banner is explicit and the page is correctly located in
  `docs/reviews/archive/`. It does not claim current integration scope.
- The page retains decision value: it records the supply-chain gap analysis, the
  four-ring target architecture, the P0/P1/P2 ordering, and the reject list.
- Some referenced code/test paths have moved since the snapshot:
  `src/change_harness/policy.py` is now a package with a compatibility shim;
  `tests/test_oss_landscape.py` moved to `tests/unit/ops/`;
  `tests/test_open_code_review_connector.py` moved to
  `tests/integration/gate/`. These are historical pointers, not current claims.
- The page's present-tense "当前实现" table is snapshot prose; the banner is
  what prevents it from being read as current. No status-label change needed.
- No broken Markdown links.

## Dependencies

- Baseline commit `c2e5238` exists.
- Linked backlog, prior-art, plan, and candidate/tool paths exist where they are
  Markdown links; moved test paths are historical backtick references.
- No broken Markdown links.

## Disposition

**keep-labeled.** The page is already archived and clearly labeled historical.
Keep it for the supply-chain decision record; do not use it as current
integration scope.
