# Page audit: docs/adr/0018-authorized-test-removals.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical/deferred decision record
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: Deferred status, target/current separation, links to the
approval-path ADRs, and whether the design-only mechanism is presented as live.
Implementation parity is not required; this ADR is explicitly deferred.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Deferred by ADR 0040 (2026-12-09); no authorized_removed_ids implementation." (L3) | status | historical (deferred) | `docs/adr/status.json:170-176` has `status: Deferred`, `implementation: none`; `docs/adr/README.md:46` matches; ADR 0040 lists 0018 among amended/deferred decisions (`docs/adr/0040-v0-1-authority-decisions.md:60-63`). | verified | Explicit; no current-enforcement claim. |
| C02 | "`result_tree_sha` below means the candidate/landing tree for a merge-queue landing; the current direct path uses the PR head tree" (L4-6) | terminology | current/target (ADR 0045 target note) | The candidate-tree path exists in `src/change_harness/review/merge_queue.py` and the `merge_group` workflow; the direct path still uses the PR tree; ADR 0045 is target-only. | partial | Correctly qualified as an ADR 0045 target note; not a live admission claim. |
| C03 | "Baseline: measured against `main` at `c15d24b`" (L11-14) | evidence/timing | historical | `git cat-file -e c15d24b^{commit}` succeeds at base; the stated sync condition is historical. | verified | Historical snapshot; line numbers refer to that tree. |
| C04 | "A test removal is permitted if and only if it is authorized by a signed C0 root approval ..." (L82-88) | authority/decision | deferred decision (not current enforcement) | No `authorized_removed_ids` appears in `src/`, `scripts/`, `spec/`, or `tests/` (grep); `root-approval.schema.json` has no `removed_test_ids` field; `trusted_tests.py:1018-1024` still hard-fails removals. | verified (design not implemented) | The Deferred banner is load-bearing; the normative wording is a proposal, not live policy. |
| C05 | "Reference implementation (design only, not a patch to `scripts/`)" and the PR 2/PR 3 landing steps (L248-252, L614-635) | plan | target/deferred | The schema field and array validator branch are absent; `docs/adr/README.md:46` records no implementation. | verified | Correctly labeled design-only; no implementation drift to report. |
| C06 | "Supersedes ADR 0015 (branch ..., never merged)" (L15-19) | relation | historical | `docs/adr/README.md:78` records 0015 as withdrawn/never merged; no ADR 0015 file exists; ADR 0016 is rejected (`docs/adr/README.md:45`). | verified | Historical relation is consistent with the index. |
| C07 | "The index entry is added in PR 2, after the first implementation lands." (L637-645) | index/label | historical note | The current index now lists ADR 0018 as Deferred/none (`docs/adr/README.md:46`), even though no implementation landed. | partial | The note described the original landing sequence; the later corpus-wide status sweep added the entry. Not a false current claim, but the note is no longer a live gate. |
| C08 | Related ADRs 0013/0016 and scripts references (L647-659) | dependency | historical | 0013 and 0016 exist; 0015 is branch-only and documented as such; referenced scripts exist, though line numbers are historical. | verified | No broken file dependency. |

## Findings

- `C01`, `C04`: The page is unambiguously Deferred and the mechanism is not in the
  code or schema. The detailed "Decision" and "Landing steps" sections retain the
  design rationale but must not be read as current enforcement.
- `C02`: The terminology note is correctly scoped to ADR 0045's target. It does not
  claim the landing-object path is live.
- `C07`: The README-omission note is stale as a procedural statement: the index now
  lists the Deferred ADR. It does not create a status conflict because the index
  labels it Deferred.
- No broken markdown links. The ADR 0015 branch is intentionally absent and the
  index records the gap.

## Proposed disposition

- `drift_type`: `deferred-design` (no implementation)
- `design_disposition`: `keep-labeled`
- `repair_target`: none
- `owner_decision`: no
- Next action: none. If the ADR is ever re-opened, first update the status/index
  and treat the schema/array-validator work as a new C0 change; do not read the
  "is permitted" wording as current policy.
