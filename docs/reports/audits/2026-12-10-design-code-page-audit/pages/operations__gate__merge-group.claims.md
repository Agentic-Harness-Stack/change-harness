# Page audit: docs/operations/gate/merge-group.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (operational gate description plus enforcement gap)
Audit state: claims-extracted
Doc reader: batch3-doc-2 (Doc Reader)
Code verifier: pending

## Scope notes

- The page is short and fully normative/current: it describes the merge-group workflow and says the workflow is not itself a merge permit.
- C09 is an enforcement instruction (target operational step), not a claim that the ruleset already requires the check.
- No code-agreement judgment is made in this file; Status and Evidence are left for the Code Verifier.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "The workflow `.github/workflows/change-harness-merge-group.yml` runs on the GitHub `merge_group` event." (L3-L4) | path/trigger | current | candidate: `.github/workflows/change-harness-merge-group.yml`; `merge_group` trigger | pending | Exact workflow path and event. |
| C02 | "It checks out the trusted queue base (never the candidate), fetches the synthetic candidate commit as data, and runs `scripts/merge_group_check.py` from the base tree:" (L4-L6) | behavior/order | current | candidate: workflow checkout step; `scripts/merge_group_check.py`; candidate fetch | pending | Base-tree execution and candidate-as-data. |
| C03 | "Parse `merge_group.head_ref` (`gh-readonly-queue/<base>/pr-<n>`) and require `base_ref` to match the queue base." (L8-L9) | field/validation | current | candidate: `scripts/merge_group_check.py` event parsing | pending | Exact ref shape and base-ref equality. |
| C04 | "Fetch `refs/pull/<n>/head`." (L10) | behavior/path | current | candidate: merge-group checker fetch step | pending | Pull ref form. |
| C05 | "Rebuild the expected clean merge tree with a three-way `git read-tree -m` of the merge base, the queue base, and the PR head." (L11-L12) | command/behavior | current | candidate: merge-group checker tree reconstruction | pending | Three-way read-tree and three named inputs. |
| C06 | "Compare that tree with `head_sha^{tree}`." (L13) | behavior/field | current | candidate: merge-group checker tree comparison | pending | Comparison target is the tree object of `head_sha`. |
| C07 | "A conflict, malformed event, stale/mismatched ref, or tree mismatch fails the job." (L15) | behavior/failure | current | candidate: merge-group checker failure paths | pending | Four failure classes. |
| C08 | "The job never merges and has only `contents: read`." (L16) | permissions/authority | current | candidate: workflow permissions block; merge path | pending | Read-only contents permission and no merge. |
| C09 | "To enforce it, add the `exact-tree` job's check to the repository merge-queue ruleset as a required check." (L18-L19) | enforcement/target | target (operational step) | candidate: merge-queue ruleset (live); `exact-tree` job | pending | The page does not claim this is already configured. |
| C10 | "The workflow is a gate outcome, not a merge permit; the separate merge/ledger path still has to authorize the write." (L19-L20) | authority | current | candidate: workflow outcome; permit/ledger merge path | pending | Workflow cannot substitute for permit/ledger authority. |

## Findings

- C01-C08 are direct workflow/checker contracts; C09 is the only target instruction.
- C03 and C06 contain exact ref/tree syntax suitable for direct comparison.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: C09's required-check enforcement is stated as an operator step, not as existing state.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to compare C01-C10 against the merge-group workflow, `scripts/merge_group_check.py`, and the live merge-queue ruleset.
