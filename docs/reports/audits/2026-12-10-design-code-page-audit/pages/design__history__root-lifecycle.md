# Structural audit: docs/design/history/root-lifecycle.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical (root-lifecycle design snapshot)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; status-line claim checked against the root
establishment code at base; ADR 0028/0029/0033/0040 statuses cross-checked.

Labeling: **mixed**. The banner (L3) is explicit: "Historical/design snapshot.
It predates ADR 0040 and the final-state root model (ADR 0042/0044)." But the
status line (L6) adds a current-code claim, and the body still argues the
opposite current state. The page needs a label/snapshot reconciliation.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Historical/design snapshot. It predates ADR 0040 and the final-state root model (ADR 0042/0044)." (L3) | lifecycle/status | historical | ADR 0040 Accepted/current; 0042/0044 target; page date 2026-12-05 and baseline `8868809`. | verified | Banner is explicit. |
| C02 | "Status: historical design. Current code implements compromised epoch advance; ADR 0040 keeps the recovery/establishment path deferred." (L6) | status/code | current | At base, `src/change_harness/root/root_establishment.py:1393-1416` requires a `kind: compromised` change to advance the epoch; ADR 0028/0029 are Deferred by ADR 0040. | verified | The current-code half is true at base. |
| C03 | 误判一: "`kind: compromised` 已被接受，但什么都没做 ... 没有 epoch bump ... 与 `lost-key` 走完全相同的 RECOVERY 分支" (L29-51). | code/status | current body claim | Contradicted by the base code, which refuses a compromised recovery unless the epoch advances; contradicted by the page's own L6. | **contradicted (stale body)** | This is the main internal conflict. |
| C04 | 误判三: clearing `gates.lock` is not revocation; it opens a genesis backdoor; revocation must make C0 fail, not make the root disappear (L71-79). | security/design | historical analysis | Design reasoning retained; no current authority claim. | historical | Still decision-value rationale. |
| C05 | State table S0-S6, with S6 "已撤销" requiring `root/revocations.json` + epoch advance (L83-91). | model/design | historical | State model is the page's proposal; current code has the epoch check for compromised recovery but the page's other S-states remain design. | historical | Do not read as a complete implemented state machine. |
| C06 | S4→S3 and S5→S6: keyless rebuild authorization and "current no path" for compromised; "当前无路径，且比'无路径'更糟" (L246-271). | status/gap | current body claim | S5→S6 is now at least partially addressed by the compromised-epoch requirement; keyless recovery remains deferred by ADR 0040. | **partly contradicted** | The "compromised equals plain rotation" claim is stale. |
| C07 | External record state `believed-unused-since-last-signature` is outside S0-S6; it is an external attestation, not a tree state (L322-344). | design/scope | historical | ADR 0033 is Deferred/shipped; the page correctly says this state is not part of its diagram. | historical | Decision value retained. |
| C08 | Implementation order; step 3 (fix compromised) should precede step 4; line `:341-352` deletion guard (L346-374). | plan/reference | historical | Step 3's core behavior now exists in code; ADR 0029 L368-374 records that the `:341-352` line reference drifted although the guard exists. | stale reference | Line numbers are baseline-relative. |

## Structural findings

- **Internal contradiction.** The status line says current code implements
  compromised epoch advance, while 误判一 and the S5→S6 section say compromised
  is accepted as a plain rotation with no epoch bump. The code at base supports
  the status line, not the body.
- **Recommendation:** mark the body as frozen at the 2026-12-05 baseline and add
  a superseding note at 误判一/S5→S6: the later code requires an epoch advance
  for `kind: compromised`, so the gap described there is no longer current.
  Keep the historical analysis and implementation order as decision history.
- The page's line references are baseline-relative and have drifted. The module
  is now canonical at `src/change_harness/root/root_establishment.py`; the flat
  `src/change_harness/root_establishment.py` is a compatibility shim. ADR 0029
  already records the specific `:341-352` drift.
- No broken Markdown links; the referenced history/admission design pages exist.

## Dependencies

- ADR 0028 and ADR 0029 exist and are Deferred; ADR 0033 is Deferred/shipped.
- `docs/design/history/root-establishment.md` and
  `docs/design/admission/c0-standing-grants.md` exist.
- Code line references are historical; the current code path and epoch behavior
  differ from the body snapshot.

## Disposition

**update-label.** Add an explicit "body frozen at 2026-12-05; status line
records the later compromised-epoch implementation" note and reconcile 误判一
and S5→S6. Do not archive: the state-machine rationale and the external-record
critique retain decision value.

## Repair applied 2026-12-11T02:26Z

historical body frozen, path/status labels corrected.
