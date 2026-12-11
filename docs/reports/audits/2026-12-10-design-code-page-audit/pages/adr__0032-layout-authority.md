# Page audit: docs/adr/0032-layout-authority.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: deferred design (consumer-root layout; not repository-layout authority)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the status against `docs/adr/README.md`, `docs/adr/status.json`, and ADR 0040 Q3.
- Resolved the baseline commit `2320b02` and the cited paths/line anchors.
- Did not evaluate whether the proposed `--layout` behavior was implemented.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: Deferred by ADR 0040 (2026-12-09); consumer-root layout only, not a repo-layout decision." (L3) | lifecycle/status | historical/deferred | `docs/adr/status.json` has 0032 `Deferred` with note "Consumer-root layout, not repo layout; deferred by ADR 0040; partial #638"; ADR 0040 Q3 says ADR 0032 is a consumer-root layout decision, not repository-layout authority. | verified | Explicitly not a current repository-layout rule. |
| C2 | "Baseline: ... `main` = `2320b0253243853cf0568f42770eb6373e878151`" (L7) | baseline | historical | `2320b02` resolves to a commit dated 2026-12-07; the cited `scripts/consumer_init.py` and `scripts/init_consumer_root.py` anchors were checked there. | verified | Baseline is explicit and reproducible. |
| C3 | "`scripts/init_consumer_root.py:687-690`" and "`scripts/consumer_init.py:1953`" (L19-L45) | path/line | historical | At `2320b02`, `scripts/init_consumer_root.py` has the `--mode {full,lightweight}` block near :687-690 and `scripts/consumer_init.py` has the `scaffold_mode_flag` line near :1953. | verified | Line anchors match the baseline. |
| C4 | "`docs/operations/start/consumer-root.md:79-80` states the split as if it were a rule" (L85-L90) | path/evidence | historical | At `2320b02`, `docs/operations/start/consumer-root.md` does not exist; the quoted sentence is in `docs/operations/consumer-root.md:79-80` at that commit. The `start/` path exists only at the audit base. | contradicted (broken baseline citation) | The quoted content is right; the path is wrong for the stated baseline. |
| C5 | "`docs/operations/start/consumer-root.md:192-196` must be rewritten too." (L147-L152) | path/evidence | historical | At `2320b02`, the "Lightweight layout" paragraph is in `docs/operations/consumer-root.md:192`; the `start/` path is absent. | contradicted (broken baseline citation) | Same path error as C4. |
| C6 | "Every line cited above is checked on the baseline commit `2320b02`; the file `docs/operations/start/consumer-root.md` and `src/change_harness/onboard.py` are read as they stand on that commit." (L203-L207) | verification claim | historical | `src/change_harness/onboard.py` exists at `2320b02` and its `POLICY_DOCUMENTS`/comment match; the `docs/operations/start/consumer-root.md` path does not exist at that commit. | contradicted | The verification statement is false for one of the two named files. |
| C7 | "`ch bootstrap` gains a `--layout` option and writes `layout:` into `change-harness.yaml`" (L153-L157) | target/design | target | ADR is Deferred; `status.json` implementation is `partial` (#638); no current claim that the proposed layout key is authoritative. | not-applicable | Correctly deferred target; not implemented as an authority claim. |

## Findings

- `C1`: the deferred status is explicit and consistent with ADR 0040 and the ADR index. The page retains decision value as the consumer-root layout analysis.
- `C4`-`C6`: the page's baseline verification is partly broken. The document was `docs/operations/consumer-root.md` at `2320b02`; `docs/operations/start/consumer-root.md` is the later reorganized path. The quoted lines and the `onboard.py` anchor are still recoverable from the old path, so the design argument is intact, but "every line ... checked" is not literally true.
- `C7`: the `--layout` decision is a deferred target and is labeled as such. It must not be read as current repository-layout authority; ADR 0040 Q3 says the flat tree remains current.
- Dependencies: ADR 0014, ADR 0023, and ADR 0007 exist; `scripts/consumer_init.py`, `scripts/init_consumer_root.py`, and `src/change_harness/onboard.py` exist at the audit base and at the baseline. No link target is missing; the broken item is the baseline path citation.

## Proposed disposition

- `drift_type`: doc-status/citation drift (baseline path moved after the ADR baseline).
- `design_disposition`: update-label
- `repair_target`: doc
- `owner_decision`: no
- Next action: when the page is touched, replace the baseline citations with `docs/operations/consumer-root.md:79-80` and `:192-196` (qualified as the 2026-12-07 path), or state that the current `start/` path is a later move. Keep the deferred status; do not implement the layout authority from this page.

## Repair applied 2026-12-11T02:40Z

historical baseline path note and moved-path citations corrected.
