# Page audit: docs/design/permits/merger-identity.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (current merger identity and direct-merge path plus reviewed target landing authority)
Audit state: claims-extracted
Doc reader: Doc Reader (batch1-doc-2)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "slug: change-harness-merger<br>app_id: 5875157<br>client_id: Iv23libUsT5Lt077ibZO<br>installation_id: 184683283" (5-10) | config/identity | current | GitHub App registration; deployment config | pending | Exact IDs and slug. |
| C2 | "actions: read<br>checks: read<br>contents: write<br>metadata: read<br>pull_requests: write" (14-20) | permissions | current | merger App permissions | pending | |
| C3 | "It cannot create check-runs." (22) | permissions/behavior | current | merger App permission set | pending | |
| C4 | "The adjudicator (`change-harness-bot`) keeps `contents: read` and `checks: write`, so neither identity can both issue a verdict and merge." (22-23) | permissions/authority | current | adjudicator App permissions | pending | Separation-of-duty claim. |
| C5 | "`CHANGE_HARNESS_MERGER_APP_ID`<br>`CHANGE_HARNESS_MERGER_INSTALLATION_ID`<br>`CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY`" (26-28) | config/secret names | current | Actions secrets; deployment config | pending | |
| C6 | "The private key is stored only in Actions secrets and the offline key directory; never in the repository or agent context." (30) | security/storage | current | Actions secrets; offline key directory | pending | |
| C7 | "a verify report with `verdict: PASS`;" (36) | merge precondition | current | `gate/github/merge_pr.mjs` | pending | Precondition 1. |
| C8 | "`consumption.consumed: true`;" (37) | merge precondition | current | `gate/github/merge_pr.mjs` | pending | Precondition 2. |
| C9 | "report head equal to the current PR head;" (38) | merge precondition | current | `gate/github/merge_pr.mjs` | pending | Precondition 3. |
| C10 | "a successful `change-harness/verdict` check produced by the configured adjudicator App (`CHANGE_HARNESS_ADJUDICATOR_APP_ID`);" (39-40) | merge precondition/authority | current | `gate/github/merge_pr.mjs`; adjudicator App ID | pending | Precondition 4. |
| C11 | "for non-R0 permits, a pre-merge predicted-tree check whose base is the current main, whose head is the authorized head, and whose predicted and authorized trees equal `result_tree_sha`; a missing, malformed, stale, or mismatched check refuses before `CONSUMED`;" (41-44) | merge precondition/timing | current | `gate/github/merge_pr.mjs`; `result_tree_sha`; predicted-tree check | pending | Precondition 5; refusal must occur before `CONSUMED`. |
| C12 | "merge with the expected head SHA." (45) | merge behavior | current | `gate/github/merge_pr.mjs` | pending | Precondition 6. |
| C13 | "R0 permits keep the legacy direct path (items 1-4 and 6)." (47) | behavior | current | `gate/github/merge_pr.mjs` | pending | |
| C14 | "It does not create checks, edit rulesets, or bypass the required check." (49) | behavior/authority | current | merger App permissions; merge path | pending | |
| C15 | "The verify report is signed with the evidence key and verified before merge." (53) | security/timing | current | evidence verification before merge | pending | |
| C16 | "A ledger receipt is not yet attached to the report." (54) | current gap | current | verification report; ledger | pending | |
| C17 | "The merger performs a direct squash merge with the expected head; repository auto-merge and merge queue are target and currently refused." (55) | behavior/capability | current | `gate/github/merge_pr.mjs` | pending | Contains a target statement inside a current section. |
| C18 | "`LocalLedger` is per-run, while the gate/merge path uses the shared `ledger` branch (known gap)." (55) | behavior/state | current | `LocalLedger`; shared `ledger` branch | pending | |
| C19 | "The candidate-tree check is not atomic with the merge API call and there is no auto-revert." (56-57) | limitation/timing | current | merge path; GitHub API | pending | |
| C20 | "Without a native GitHub merge queue, a base move between the check and the merge, and a post-merge mismatch, remain residual risks. This is not a full merge queue." (57-59) | limitation | current | merge path | pending | |
| C21 | "The merger is the consumer of a permit, not the authorizer." (63) | authority/design | current | merger role | pending | |
| C22 | "The reviewed target changes the object from \"PR head\" to a landing object:" (63-64), followed by the field tuple `(repo, base_sha, base_tree, head_sha, head_tree, candidate_tree, diff_digest, changed_paths, policy_digest, evidence_collection_digest, verifier_provenance_digest, review_attestation_digests, root_manifest_digest, epoch, checkpoint_seq, epoch, nonce, issued_at, expires_at)` (66-72) | schema/authority | target | reviewed landing object; permit schema | pending | Target; `epoch` appears twice in the tuple. |
| C23 | "A provider-neutral `LandingPort` supplies the candidate tree from the merge queue/train/submit; a base advance invalidates pending permits and requires re-verification/re-permit." (74-76) | target behavior/authority | target | `LandingPort`; permit invalidation | pending | |
| C24 | "`CONSUMED` is a lease `(permit_id, slot, attempt)`; crash recovery reconciles the ledger with the forge. A process crash must not permanently consume a permit without an `ABANDONED`/`FAILED` outcome." (77-79) | target behavior/recovery | target | lease model; ledger/forge reconciliation | pending | |
| C25 | "The merger records the landed commit/tree in a `LandingReceipt` (or ledger event); a mismatch enters `INCIDENT`/`REVERT_PENDING`. Revert is a new admitted change or root break-glass, not a silent history rewrite." (80-82) | target behavior/authority | target | `LandingReceipt`; `INCIDENT`/`REVERT_PENDING` states | pending | |
| C26 | "Batch landings authorize the batch candidate tree; per-PR permits cannot authorize a batch, and a batch failure invalidates all members." (83-84) | target authority | target | batch landing permits | pending | |
| C27 | "The current direct-merge path and residual limits above remain true until the LandingPort and ledger lease are wired. Do not call the current check an \"exact-tree queue binding\"." (86-88) | current status/terminology | current | merge path; reviewed target | pending | Guard against over-claiming current tree binding. |

## Scope notes

- Current vs target: lines 1-59 describe the current merger identity, permissions, secrets, preconditions, and residual limits. Lines 61-88 are explicitly the "Reviewed target: landing authority (ADR 0045)" and are not current behavior.
- Ambiguity: line 55 mixes the current direct-merge behavior with a target statement about repository auto-merge and merge queue being refused.
- Ambiguity: the target landing-object tuple at lines 66-72 lists `epoch` twice; the Code Verifier should treat the field list as documented, not infer the intended schema.
- No code-agreement judgments made; Status is left as pending for the Code Verifier.
