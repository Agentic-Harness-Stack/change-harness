# Page audit: docs/reviews/archive/0001-findings.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical review archive
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the historical banner against ADR 0040/0041-0044.
- Checked the named schema/design/dependency paths at base.
- Did not evaluate whether each 2026-11-22 P0 fix was implemented.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Historical review snapshot. Findings reflect an earlier HEAD; current authority is ADR 0040 (v0.1) and ADR 0041-0044 (target)." (L3) | lifecycle/authority | historical | Header is explicit; ADR 0040 is Current and ADR 0041-0044 are Accepted targets in the ADR index. | verified | Strong non-current-guidance banner. |
| C2 | "Date: 2026-11-22 ... Status: findings accepted into design; GitHub repo creation is pending the P0 fixes below" (L6-L8) | status/date | historical | The report is in `docs/reviews/archive/`; the repository exists at base, so "pending" is true only as of the 2026-11-22 snapshot. The Date line supplies the as-of context. | verified | Present-tense status line is stale if read alone; the archive banner and date control it. |
| C3 | Verdict list of P0 gaps: embedded root without approval, PR-editable verdict check, unsigned schema-valid bundles, unprotected ledger, `contents: write`, auto-revert, Markdown pins table, cost model (L12-L23) | history/findings | historical | This is the recorded review snapshot; the current ADR 0022/0013/0020 records qualify or supersede parts. | verified | Retains decision value; not current status. |
| C4 | "Add `spec/admission/schemas/root-approval.schema.json`" and the DSSE `root_approval` shape (L27-L41) | dependency/proposal | historical | The schema exists at base; `docs/design/authority/c0-and-root.md` exists. | verified | Design dependency exists. |
| C5 | "Daily drift detection compares the live ruleset/App installation to `root/forge.lock`; drift bumps epoch and invalidates permits." (L64) | proposed control/path | historical proposal | `root/forge.lock` is not present at base. The sentence is under a residual-risk mitigation for the 2026-11-22 design, not a claim that the control is live. | not-applicable | Proposed target artifact is absent; not presented as current enforcement. |
| C6 | Acceptance criteria: 20/20 negative fixtures DENY, 0/50 C0 auto-merge, exactly 1 of N consumptions, signatures/tree bindings, p95 <= 120s, etc. (L203-L213) | target/acceptance | target | These are future acceptance criteria, not current results. | not-applicable | Correct target labeling. |
| C7 | "Remaining residual risks: Solo 1-of-1 root ... Embedded root shares a repo ... GitHub App merge credentials can push ... LLM reviewer judgment ... Red mode is explicitly not production-safe." (L215-L221) | risk/label | historical | The risks are still recognizable in the current authority record (no-root preview, #672 gap, red-mode caution). | verified | Historical risk register; not current enforcement. |
| C8 | Dependencies named: `upstream/pins.yaml`, `upstream/compatibility.json`, `root/authority.yaml`, `spec/admission/schemas/root-approval.schema.json` (L20, L29, L59, L173, L197) | dependency | historical | All four exist at base. `root/forge.lock` (C5) does not. | verified | Only the proposed `forge.lock` artifact is absent. |

## Findings

- `C1`/`C2`: the archive banner is explicit, and the Date line anchors the stale "GitHub repo creation is pending" status to 2026-11-22. If the page is edited, date that Status line explicitly; as archived, it is not current guidance.
- `C3`-`C7`: the findings, root-approval artifact, acceptance criteria, and residual-risk register retain decision value. They are historical proposals/checks, not claims that the current tree satisfies them.
- `C5`: `root/forge.lock` is a proposed artifact, not a tracked file. This is correctly a target/absent control; it should not be read as a live drift-detection mechanism.
- `C8`: all named existing dependencies are present. No Markdown link or live path is broken.
- No target claim is presented as implemented. The page is correctly archived.

## Proposed disposition

- `drift_type`: none (historical archive; stale present-tense status line only).
- `design_disposition`: keep-labeled
- `repair_target`: none
- `owner_decision`: no
- Next action: none required. If touched, change "Status" to "Historical status (2026-11-22)" and keep the findings as an archive.
