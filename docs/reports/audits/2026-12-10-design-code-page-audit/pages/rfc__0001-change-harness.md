# Page audit: docs/rfc/0001-change-harness.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical RFC/proposal
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the historical banner against ADR 0040 and ADR 0041-0044.
- Resolved the review-findings and C0/root design links at base.
- Checked the ADR references used in the status/historical note.
- Did not verify the proposed risk classes, seats, cost model, or forge adapters.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Historical RFC/proposal. It is not current enforcement; ADR 0040 is current and ADR 0041-0044 are target." (L3) | lifecycle/authority | historical | Header is explicit; ADR 0040 is `Current`; ADR 0041-0044 are `Accepted (owner direction), Target` in the ADR index. | verified | Strong non-current-guidance banner. |
| C2 | "Status: Draft (review fixes applied)" (L6) | decision state | historical | The page is an archived RFC draft dated 2026-11-22; the banner explicitly says it is not current enforcement. | verified | "Draft" is a historical decision state, not a live implementation status. |
| C3 | "Confirmed decisions" table: one repository, L5, R0-R3 auto-merge, embedded 1-of-1 root, red mode, etc. (L25-L40) | decision/status | historical proposal | These are the original RFC decisions. ADR 0040 now sets R0-only preview, no-root reference, minimal C0, and current layout; ADR 0041-0044 are target. The table is not current authority. | verified | The heading "Confirmed decisions" is historically scoped by the banner; do not read it as current status. |
| C4 | "Receipt — landed result (historical term; see LandingReceipt in ADR 0045)" (L139) | schema/label | historical | The row itself flags the historical term; ADR 0045 exists and is a Proposed target. | verified | Correct historical-term marker. |
| C5 | "Historical note (2026-12-10): the independence model below is superseded in part by ADR 0009 and the current role contract ... This RFC remains historical, not current guidance." (L195-L200) | authority/label | historical | ADR 0009 and the role-contract design exist; the note explicitly corrects the stale independence model. | verified | Good in-page correction; no current-guidance claim. |
| C6 | "Open decisions: None blocking. Defaults: Solo root 1-of-1, embedded. L5 all-risk, experimental red mode ..." (L526-L534) | decision/status | historical | These are the RFC's closing defaults, not current ADR 0040 authority; ADR 0040 and program-status now hold the current decisions. | verified | Historical defaults; the banner prevents current reading. |
| C7 | "Review fixes: docs/reviews/archive/0001-findings.md" and "C0/root design: docs/design/authority/c0-and-root.md" (L10-L11) | dependency | historical | Both linked paths exist at base. | verified | No broken Markdown link. |
| C8 | "GitLab (design only in v0.1)" and "Gerrit (design only in v0.1)" and the design-only section (L29-L32, L373-L388) | scope/target | historical | The RFC's non-goals are consistent with its historical scope; ADR 0040 also keeps GitLab/Gerrit out of current v0.1 implementation. | verified | Not a current capability claim. |

## Findings

- `C1`/`C2`: the historical banner is explicit, and "Draft" is a decision state from 2026-11-22. It is not presented as current enforcement.
- `C3`/`C6`: the "Confirmed decisions" table and closing defaults are the original RFC decisions. They conflict with current ADR 0040 (R0-only preview, no-root reference, current flat layout), but the banner and the later historical note make clear they are not current guidance. If the page is revised, rename the heading to "Original proposed decisions (historical)" and link ADR 0040/0041-0044.
- `C5`: the inserted 2026-12-10 note correctly supersedes the independence model in the body; no stale independence claim is left unflagged.
- `C4`: the `Receipt`/`LandingReceipt` row carries its own historical marker and points to ADR 0045.
- `C7`: the two Markdown links resolve. ADR references in the banner are plain text but point to existing records.
- The RFC retains decision value as the original product/architecture proposal; it is not current enforcement or current target authority.

## Proposed disposition

- `drift_type`: none (historical RFC; current/target boundaries are labeled).
- `design_disposition`: keep-labeled
- `repair_target`: none
- `owner_decision`: no
- Next action: none required. If edited, make "Confirmed decisions" explicitly historical and link the current/target ADRs; do not promote the RFC's defaults to current guidance.
