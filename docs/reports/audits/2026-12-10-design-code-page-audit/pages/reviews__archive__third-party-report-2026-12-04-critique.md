# Page audit: docs/reviews/archive/third-party-report-2026-12-04-critique.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical archived critique
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: archive/historical labeling, whether fixed or withdrawn findings
are presented as current, and whether the page invents status. It is an archived
critique, so implementation parity is not required.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Historical third-party critique retained for the record; revalidate claims against the current HEAD." (L3) | status/lifecycle | historical | `docs/reviews/archive/README.md` lists the file under "Historical Review Archive" and says it is not active findings. | verified | Correct archive label. |
| C02 | Baseline initial `8868809`; critique `16e1de0`; later `049aeba` (#590-#597) (L6-9) | timing | historical | These are dated commits at the critique's time; the audit did not re-walk the whole sequence. | not-verified (historical) | Snapshot baseline, not current HEAD. |
| C03 | "F1 重复 `pins:` 键 ... #572 已修" (L14) | status | historical/fixed | `root/gates.lock:34` has one `pins:` key; however the file contains unresolved conflict markers at L35-42, so it is not valid YAML. | partial | The duplicate-key finding is fixed, but the lock is still not parseable. |
| C04 | "gates.lock 未签名锚 ... `check_trust_policy.py` 无验签" (L15) | security/status | historical, still open | `root/gates.lock` has digest pins but no signature field; `scripts/check_trust_policy.py` checks digests, not a signature. | verified (still open) | The owner-decision/security finding remains; not a mislabel. |
| C05 | "F2 nonce 未实现 ... threshold 2-of-3 ... revoked key_id 未比对" (L16-25) | status | historical/current at critique date | `root_approval.py` has no nonce-consumption/replay check and no `threshold` handling; revoked `root_key_id` is checked at `src/change_harness/verification/root_approval.py:470-499`, so that sub-finding is no longer current. | partial | Nonce/threshold remain; revoked-key comparison was later fixed. |
| C06 | "F3.3 C0 审批读错事件字段 ... `enforce.yml:630`" and "F6 TTL parity ... 已实施" (L26-56) | status | historical/fixed | The critique records the fix; current `change-harness-enforce.yml` uses `workflow_run.pull_requests[0]` in the relevant paths; `tests/contract/architecture/test_cross_language_parity.py` exists under the later test layout. | verified as historical record | Fixed findings are described as fixed; not current claims. |
| C07 | "F5 C0 floor ... 结论越界，已撤回" (L34, L57-63) | status | historical/withdrawn | The page explicitly records the withdrawal and the owner-decision boundary; ADR 0014 remains Proposed. | verified | No invented status; the withdrawal is transparent. |
| C08 | Global constraint: any change to pinned files must recompute `root/gates.lock` with `live_pins` (L68-75) | control/constraint | historical/current | `tools/live_pins.py` exists; `root/gates.lock` is pinned and invalid YAML at base, which makes the constraint even more relevant. | verified | The constraint remains valid; the invalid lock is a separate P0. |

## Findings

- The page is correctly archived and self-labels as historical. It records which
  findings were fixed, which were withdrawn, and which remain owner decisions.
- `C03`: the duplicate `pins:` finding is fixed, but the lock still contains
  conflict markers and is invalid YAML. The page's "fixed" claim is about the
  duplicate key, not parseability; the current P0 is separate.
- `C05`: the revoked-key comparison was later fixed (`root_approval.py:470-499`),
  so the critique's "revoked key_id 未比对" is historical, not current.
- `C06`/`C07`: fixed/withdrawn findings are explicitly labeled; no status
  invention.
- No broken markdown links.

## Proposed disposition

- `drift_type`: `archived-critique-with-fixed-items`
- `design_disposition`: `keep-labeled`
- `repair_target`: none
- `owner_decision`: no
- Next action: none for the archive. Do not promote its unresolved owner-decision
  items into current findings without a new review; use the active registry for
  current status.
