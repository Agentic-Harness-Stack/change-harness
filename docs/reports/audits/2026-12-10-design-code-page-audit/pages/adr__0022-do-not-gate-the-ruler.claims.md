# Page audit: docs/adr/0022-do-not-gate-the-ruler.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current status correction (accepted; settings never applied; required-check set current; strict-up-to-date target-only)
Audit state: claims-extracted
Doc reader: Kilo (batch2-doc-4, ADR pages)
Code verifier: unassigned

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: accepted (2026-11-30); settings not applied (#672 was closed without applying the control) per ADR 0040 (2026-12-09)." (L3-5) | status/live-control | current | candidate: ADR 0022 status; #672; ADR 0040 | pending | Accepted decision, unapplied settings. |
| C02 | "Required checks stay on. A red check on main remains a stop." (L26) | authority/policy | current | candidate: `main` required checks; red-check policy | pending | No exemption for infrastructure failure. |
| C03 | "A checkout failure is transport, not a verdict. The job re-runs; the change is not modified. Recorded in `docs/operations/gate/ecs-runner.md`." (L30-31) | behavior/path | current | candidate: `docs/operations/gate/ecs-runner.md`; checkout-failure handling | pending | Named runbook; rerun-vs-modify behavior. |
| C04 | "A check that judges a different tree than the one under review must not block the change." (L32-33) | behavior | current | candidate: check selection; PR tree vs main tree | pending | Tree-identity rule. |
| C05 | "`ledger-integrity` now runs the PR's checker as authoritative and main's as comparison (#472), and both exit codes are printed." (L33-34) | behavior | current | candidate: `ledger-integrity` workflow; #472 | pending | PR checker authoritative; main checker comparison; both exit codes printed. |
| C06 | "`strict_required_status_checks_policy` is a throughput decision, not a safety one." (L35-36) | config/policy | current | candidate: ruleset field `strict_required_status_checks_policy` | pending | Named ruleset field; classification as throughput. |
| C07 | "If the ruleset is changed, this is the one worth relaxing." (L38) | policy | current | candidate: ruleset change sequence | pending | Strict flag is the named relaxation candidate. |
| C08 | "`test-311` stays or goes on cost grounds, not on trust grounds." (L39) | policy | current | candidate: `test-311` required check | pending | Cost-based, not trust-based. |
| C09 | "Deletion, non-fast-forward, and required linear history prevent irreversible damage." (L43) | policy | current | candidate: ruleset deletion, non-fast-forward, linear-history rules | pending | Three protections treated as non-relaxable. |
| C10 | "The ruleset on `main` requires `test`, `test-311`, `ledger-integrity`, and a pull request." (L48-49) | live-control/count | current | candidate: live `main` ruleset required checks | pending | Exact four-item set is testable. |
| C11 | "A 2026-12-09 audit measured `strict_required_status_checks_policy=false`, so strict up-to-date branches are a target, not a live requirement." (L49-51) | live-control/config | current | candidate: live `main` ruleset field value | pending | Live false; strict is explicitly target-only. |
| C12 | "Timestamps: **the settings were never changed.**" (L51) | live-control/historical | current | candidate: ruleset change history | pending | Denies the first draft's changed-settings claim. |
| C13 | "Five PATCH attempts returned 404 because the credential in use lacks `admin:org`, and GitHub reports a missing write scope as "Not Found" rather than "Forbidden"." (L52-53) | count/behavior | historical | candidate: ruleset PATCH attempts; credential scope `admin:org` | pending | Five attempts; 404-vs-403 behavior. |
| C14 | "the required checks described as "dropped" in the first draft of this document are in force. The strict-up-to-date claim was not: the audit above corrects it." (L55-56) | status correction | current | candidate: required checks; strict flag | pending | Corrects both first-draft errors in opposite directions. |
| C15 | "An owner with ruleset write access may apply the settings; nothing in this ADR binds a future operator." (L60-61) | authority | current | candidate: ruleset write permission; future operator | pending | Owner may apply; ADR does not bind. |

## Scope notes

- ADR status: accepted 2026-11-30, but the settings change proposed by the ADR was never applied; #672 was closed without applying the control, per ADR 0040 (2026-12-09). The status block at L3-5 and "Status of the change" at L46-L61 control the page's meaning.
- Current vs target: C10-C15 are current or historical live-control/status-correction claims dated 2026-12-09. C11 records `strict_required_status_checks_policy=false` as the live state and explicitly makes strict up-to-date branches a target, not current. C02-C09 are decision/policy rules.
- Historical narrative at L15-L20 (billing failure, checkout slowdown, 22 rejected ledger events, four red PRs, ten queued jobs) is excluded as non-repeatable incident evidence; C05 captures the behavior change (#472) that the narrative grounds.
- Multi-line quotes are joined with spaces; quoted strings preserve the page's own quotation marks.
- No code-agreement judgment is made here; Status and Evidence are pending for the Code Verifier.

## Findings

- `C10` is the central live-control claim: the exact required-check set is `test`, `test-311`, `ledger-integrity`, plus a pull request. It is dated 2026-12-09 and must be re-queried, not assumed.
- `C11` separates live from target: strict up-to-date is measured false and is target-only, so any doc claiming strict enforcement now is wrong.
- `C12`/`C13` explain why the first draft was wrong: settings were never changed, and five PATCHes returned 404 for missing `admin:org`.
- `C05` is a current behavior claim about `ledger-integrity` (PR checker authoritative, main checker comparison, both exit codes printed) and is independently testable in the workflow.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: strict up-to-date branches are explicitly target, not live.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: yes (ruleset/#672 remains owner-only)
- Next action: Code Verifier to query the live `main` ruleset for the required-check set and `strict_required_status_checks_policy`, and inspect the `ledger-integrity` workflow for #472 behavior and exit-code printing.
