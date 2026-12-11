# Page audit: docs/design/history/signature-choice.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical design decision (required verdict remains target)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the historical/target banner and the closing current-state claim against ADR 0037/0040 and the ADR index.
- Did not verify cosign, the signature stack, or the G2 implementation.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Historical design decision. The required-verdict claim below is target, not live; see the caveat in the body and ADR 0040." (L3) | lifecycle/status | historical | Header is explicit; ADR 0040 is `Current` v0.1 authority and #672 was closed without the required verdict/root-approval control. | verified | Correct non-enforcement banner. |
| C2 | "G2 cannot produce a truthful `success` conclusion until evidence signatures are verified." (L6) | design constraint | historical | The page is a historical decision note; the statement is a design precondition, not a claim that G2 currently returns success. | not-applicable | Retains decision value; not current enforcement. |
| C3 | "Adopt **A**: Sigstore/cosign with the root public key, in-toto Statement + DSSE envelope, and a pinned cosign version." (L31) | design/decision | historical | This is the recorded recommendation. The current implementation/authority status is governed by ADR 0003/0036/0040 and is not asserted by this page beyond the caveat. | not-applicable | Historical recommendation, correctly scoped by the banner. |
| C4 | "Approve A as the v0.1 signature stack (C0 decision) ... Keep `signatures_verified: false` and `action_required` until the live verifier is wired." (L35-L39) | target/action | target | This is an unblock checklist, not a claim that the live verifier is wired. The page says the required verdict is target. | not-applicable | Correctly labeled target actions. |
| C5 | "G2 is implemented; required verdict is **target**. The live ruleset does not require `change-harness/verdict`/root approval; #672 was closed without applying the control." (L43-L45) | current/status | current-at-page-end | ADR 0037 and ADR 0040 record no active root and #672 closed without the control; `docs/operations/r1/r1-readiness.md` and launch gates repeat that the verdict/root-approval check is not required. | verified | Current-state claim is still consistent with the base. |
| C6 | "see ... ADR 0040" (L3) | dependency | historical | `docs/adr/0040-v0-1-authority-decisions.md` exists and is the current v0.1 authority. | verified | Plain-text reference, not a broken link. |

## Findings

- `C1`/`C5`: the page separates the historical design from the current-state claim. "G2 is implemented" is not presented as "the required verdict is live"; the required verdict is explicitly target.
- `C2`-`C4`: the signature-stack options and the unblock checklist are historical decision material. They retain value as the record of why cosign/in-toto/DSSE was chosen.
- `C6`: ADR 0040 exists; the page has no Markdown links to break.
- No target claim is presented as implemented. No broken dependency was found.

## Proposed disposition

- `drift_type`: none.
- `design_disposition`: keep-labeled
- `repair_target`: none
- `owner_decision`: no
- Next action: none. Do not treat the historical "Adopt A" recommendation as a current enforcement claim; the live ruleset gap remains tracked by ADR 0037/0040.
