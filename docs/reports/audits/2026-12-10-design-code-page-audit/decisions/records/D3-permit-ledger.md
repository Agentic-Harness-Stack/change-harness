# D3 Permit/ledger — owner decision

Status: **owner-approved (2026-12-11)**.

Decision: staged v0.1 — restore `check_run_id` matching/recording, add
`merge_style`, keep `result_tree_sha` as the PR head tree; defer signed ledger
and candidate-tree claims. No mixing of v0.1 and v0.2 semantics.

Conditions: security/C0 review for live changes; ledger ruleset/signing remain
target. Affected pages: permits/ledger, permits/merger-identity,
operations/gate/permit-and-ledger. Follow-up: implementation plan only.


Implementation: check_run_id recording/matching and merge_style squash merged in #833. Signed ledger and candidate-tree remain target.
