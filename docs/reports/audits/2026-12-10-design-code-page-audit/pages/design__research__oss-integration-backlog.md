# Structural audit: docs/design/research/oss-integration-backlog.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: research (Proposed backlog; snapshot, not current status)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; external-design register compared; read-only
`python3 tools/integration_readiness.py --root .` executed at the working tree;
test-path existence checked.

Labeling: **correct**. The page says "Proposed; task completion status must defer
to the current `integration_readiness` result" (L9) and labels the 2026-12-07
baseline as a snapshot, "not current status" (L10). The 2026-12-10 recheck
explicitly says not to use the early snapshot.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | `external-design-register.md` is the adopt/borrow/reference/defer/reject record; backlog rows are candidates, not approvals; SPIFFE/DID/VC, GUAC, Nix/Bazel, Temporal/Cedar/FROST are deferred/rejected for v0.1 unless the register/ADR says otherwise (L3-6). | status/authority | current | `docs/design/research/external-design-register.md:1-70` has the matching modes and rows (REJECT_NOW/REFERENCE_ONLY/DEFER). | verified | Correctly disclaims approval. |
| C02 | "状态：Proposed；任务完成状态需以当前 integration_readiness 结果为准"; baseline `main c2e5238` is a 2026-12-07 snapshot, not current status (L9-10). | lifecycle/status | snapshot | `git cat-file -t c2e5238` = commit; page repeatedly says current status must be re-run. | verified | No current-status invention. |
| C03 | 2026-12-07 snapshot: 13 P0 candidates, 0 gaps, 0 missing pin/manifest/conformance, 0 mutable actions; P0 closure with specific defers (L22-32). | status/counts | historical snapshot | Page's dated snapshot; the current recheck on 2026-12-10 reports 12 P0 candidates. The count changed, but the page explains snapshot vs current. | historical | Do not use the 13/0 numbers as current. |
| C04 | Definition of Done for any third-party introduction: pin, manifest, conformance, license, trust boundary, evidence binding, fallback/exit, docs/tests (L34-45). | policy/design | proposed | Backlog policy; consistent with the external-design register's "no row grants a runtime dependency" rules. | verified as proposal | Candidates are not approvals. |
| C05 | P0/P1 task tables (registry/workflow truth, SBOM/CVE/VEX, OPA shadow then authority, attestation interop, merge_group, review reliability) with C0 markers (L47-123). | plan/status | proposed | Task plan; no claim that every row is implemented. | verified as plan | Correctly marks OPA authority and reviewer quorum as future. |
| C06 | Progress entries 2026-12-07/08: OSS-005 implemented, zizmor triage, Sigstore modes, CTRF, harden-runner, Scorecard, R1 e2e, P0 gap 4→0 (L173-204). | status/progress | historical | Many named artifacts exist (see dependency check); exact test counts not re-run. | verified (artifacts) / historical (counts) | Progress records are dated and mostly reproducible by artifact presence. |
| C07 | "2026-12-10 复核：`tools/integration_readiness.py --root .` 当前为 12 个 P0 candidate、0 个 P0 inventory gap、无 workflow finding；不要使用本节早期的'未开始'快照。" (L205) | live-check/status | current | Read-only run at working tree: P0 candidates 12, P0 gaps 0, missing none, workflow findings none. | verified | The current readiness claim is accurate. |
| C08 | Non-goals: no vendor source into `src/change_harness`; no third-party check-run/approve/merge authority; no reviewer quorum/OCR required in R0-only; no skipping pin/conformance/license/rollback (L166-171). | boundary/non-claim | current | Consistent with `program-status.md` R0-only and the external-design register. | verified | Correctly limits third-party authority. |

## Structural findings

- The page's status discipline is good: it distinguishes a dated snapshot, a
  proposed backlog, and a live readiness recheck. The 2026-12-10 recheck is
  accurate (12 P0 candidates, 0 gaps, no workflow findings).
- The 13→12 P0 candidate change is not a contradiction; the page explicitly says
  the 2026-12-07 snapshot is not current and tells readers to re-run the tool.
- **Stale evidence pointers:** several progress entries cite test files that
  have moved:
  - `tests/test_upstream_watch.py` → `tests/unit/ops/test_upstream_watch.py`
  - `tests/test_oss_landscape.py` → `tests/unit/ops/test_oss_landscape.py`
  - `tests/test_open_code_review_connector.py` →
    `tests/integration/gate/test_open_code_review_connector.py`
  These are historical progress records, but the paths should be updated if the
  entries are cited as current evidence.
- No broken Markdown links; the external-design register and research index
  exist.

## Dependencies

- `tools/oss_candidates.json`, `tools/integration_readiness.py`,
  `docs/design/research/external-design-register.md`,
  `docs/design/research/upstream-adoption.md`, `integrations/README.md`, and
  ADR 0003 exist.
- The live readiness tool runs read-only and confirms the 2026-12-10 recheck.
- Broken/stale: the three moved test paths above. No broken page/ADR links.

## Disposition

**keep-labeled.** The Proposed/snapshot/current-recheck labeling is correct, and
the live readiness claim is verified. Content repair only: update the moved test
paths in the progress entries if they are cited as current evidence.
