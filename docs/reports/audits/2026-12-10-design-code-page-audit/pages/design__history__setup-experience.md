# Page audit: docs/design/history/setup-experience.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical/duplicate design snapshot (current setup is Local UI/quickstart)
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: historical/duplicate labeling, the "still valid security
boundary" claim, the status of `ch setup`, API/path proposals, and links to the
current Local UI.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Historical/duplicate design snapshot. Current v0.1 setup is in the Local UI / quickstart; not enforcement." (L3) | status/lifecycle | historical | `docs/design/adoption/local-ui.md:1-15` says the v1 Local UI is implemented and documents the four-state setup surface. | verified | Explicit banner; no current-enforcement claim. |
| C02 | "这里描述的 `ch setup` 向导并未落地；当前 `ch reviewer setup` 是 reviewer plan 命令" (L6) | status/command | current | No top-level `ch setup` command is registered; the `setup` parser is nested under the reviewer command and requires `--plan` (`src/change_harness/cli/main.py:1922-1946,2085-2088`). | verified | Correctly distinguishes the reviewer plan command from the historical wizard. |
| C03 | "本文的接入安全边界与凭据矩阵仍有效；线性 12 步和单仓库假设已被 Local console 的四阶段接入取代。" (L10-12) | status/scope | mixed (historical design + still-valid boundary) | The current Local UI keeps secrets out of the browser and uses a four-state/four-phase setup (`docs/design/adoption/local-ui.md:1-15,63-120`); the old 12-step wizard is absent. | partial | The security boundary remains valid; the credential inventory has moved to the current setup/trust surfaces. |
| C04 | "现在的 `ch ui` 是后台观察界面，不是接入向导" (L17) | current-state characterization | current | The v1 Local UI has setup, evidence, and protection views, not merely a background observer (`docs/design/adoption/local-ui.md:7-15,63-120`). | contradicted as current | Stale present-tense claim; should be dated to the pre-v1 design. |
| C05 | 12-step table "0 Discover ... 11 Done" (L74-91) and `ch setup` command UX (L101-110) | plan/command | historical/target | The command shape is not registered; the Local UI page describes a four-phase setup instead (`local-ui.md:63-65,152`). | not-applicable (superseded design) | Correctly introduced as the historical design; do not read as current CLI. |
| C06 | Proposed endpoints `/api/v1/setup/plan`, `/api/v1/credentials`, `/api/v1/setup/handoffs` (L302-304) | API | target design | These routes are not implemented; current Local UI server routes are `/api/v1/workspace`, `/api/v1/repos/{id}/setup`, `/api/v1/repos/{id}/trust`, etc. (`src/change_harness/local_ui/server.py:198-300`; local-ui.md:111-123). | contradicted as current | Historical API proposal, not current endpoints. |
| C07 | P0 changes name `ui/server.py` (L373) | path | target plan | `src/change_harness/ui/server.py` does not exist; the current server is `src/change_harness/local_ui/server.py`. | contradicted (stale path) | Broken inline path in the historical implementation plan. |
| C08 | Link to Local console and `local_ui/assets/` (L6-11) | dependency | historical | `docs/design/adoption/local-ui.md` and `src/change_harness/local_ui/assets/` exist. | verified | No broken markdown link. |

## Findings

- The page is honestly labeled historical/duplicate and correctly says the
  `ch setup` wizard did not land. The current `ch reviewer setup` is a reviewer
  plan command, not a general setup wizard.
- `C04` and `C06` are stale present-tense/current-API claims from the pre-v1
  design. They should be marked as pre-v1 or moved under a historical heading.
- `C07` is a stale path: the implementation note names `ui/server.py`, but the
  current code is `local_ui/server.py`.
- The security boundary and credential matrix claim is broadly consistent with the
  current Local UI, but the page should not be read as the current setup
  procedure.
- No broken markdown links.

## Proposed disposition

- `drift_type`: `historical-duplicate-with-stale-paths`
- `design_disposition`: `update-label`
- `repair_target`: doc
- `owner_decision`: no
- Next action: mark section 0 and the P0 API/path list as pre-v1 historical
  proposals; correct `ui/server.py` to `local_ui/server.py`; keep the historical
  security rationale and the link to the Local UI baseline.

## Repair applied 2026-12-11T02:26Z

historical body frozen, path/status labels corrected.
