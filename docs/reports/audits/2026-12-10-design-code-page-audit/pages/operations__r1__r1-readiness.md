# Page audit: docs/operations/r1/r1-readiness.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current readiness snapshot (R1 blocked; not enforcement)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the linked readiness report and the named scripts/workflows/profiles at base.
- Checked the R0/R1 and #672 statuses against ADR 0037/0040 and the ADR index.
- Did not rerun the R1 e2e, OPA, merge-queue, or admission tests.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "## 2026-12-08 update ... Full readiness evidence: [`docs/reports/audits/2026-12-08-overnight-readiness.md`]" (L3-L9) | lifecycle/status | current dated snapshot | The page is explicitly a dated update; the linked report exists at base. | verified | The dated section is the page's effective status banner; there is no separate top-level banner. |
| C2 | "R0 docs gate: ready. ... R1 live gate: blocked. ... doc-harness trial: **blocked until R1 is live**; R0 shadow is engineering smoke, not a trial." (L13-L20) | status | current | ADR 0037/0040 keep the reference deployment R0-only and the ruleset lacks the verdict/root-approval check; r1-readiness does not claim R1 enforcement. | verified | Explicitly not an R1-live claim. |
| C3 | "R1 quorum is reviewer-only. ... The R1 policy minimum is **one registered reviewer** plus main-controlled admission tests and verification; ... R2 remains two independent reviewers." (L22) | authority/policy | current policy | The reviewer-only independence model is in ADR 0009 (Proposed) and the role-contract design; the page states the R1 policy minimum, not that the live gate passed. | verified | ADR 0009 is Proposed; the page is a policy/readiness statement, not an admission result. |
| C4 | "Root-signed seat registry — not created; e2e with ephemeral keys passes" and "Per-agent cosign keys/attestations — not created ... R1 remains blocked" (L32-L33) | status | current gap | Only `root/seat-registry.example.json` and `root/seat-roster.example.json` are tracked; no live root-signed registry or per-agent keys are present. | verified | The blocker is explicitly stated. |
| C5 | "Required CI checks — live ruleset `main protection` requires only `test`, `test-311` ... and `ledger-integrity`; `change-harness/verdict`/root-approval is **not** required ... #672 was closed without applying the control." (L42) | status/governance | current | ADR 0037/0040 and `docs/program-status.md` record the same live ruleset and #672 closure; the merge-group audit also found no merge-queue ruleset. | verified | This is a current gap, not a claim of enforcement. |
| C6 | "Packaging — CI installs the package into a clean venv ... and requires `import change_harness` to resolve inside `site-packages` rather than the checkout" (L43) | implementation/status | current | `.github/workflows/ci.yml` has the `service-authority` packaging/install job and sdist/wheel build; this audit did not rerun the venv install. | verified | Implementation evidence is outside the structural scope. |
| C7 | Acceptance criteria: R1 positive canary with one registered reviewer; missing registry/unsigned/wrong-tree/duplicate seat/test deletion fail closed; no repo-scoped privileged secrets; `check_trust_policy` passes (L63-L70) | target/acceptance | target | The criteria are future acceptance gates; R1 is blocked, so they are not presented as met. | not-applicable | Correct target criteria. |
| C8 | Common-failure rows for `verdict` failure, stale tree, admission hashes, revocations, gate pins, hidden tests, ledger, permits, and trusted-test time budget (L88-L97) | operational/label | current runbook | These are error-message explanations, not status claims; they match the gate vocabulary used elsewhere. | verified | No dependency broken. |

## Findings

- `C1`: the page has no single top-level "Status: ..." line, but its `2026-12-08 update` section and `Current state` heading make the snapshot date and the blocked R1 state explicit. If a uniform banner is required, add "Status: readiness snapshot as of 2026-12-08; not current enforcement"; the content itself is not misleading.
- `C2`/`C4`/`C5`: the page consistently separates R0 readiness from R1 live enforcement. The missing root-signed registry, per-agent keys, and required verdict/root-approval check are stated as blockers, not hidden.
- `C3`: the reviewer-only quorum statement is a policy/contract claim; ADR 0009 remains Proposed, which the page does not disguise as an implemented gate result.
- `C6`: packaging is a current implementation claim corroborated by the CI job; it is not a live-enforcement claim.
- `C7`: acceptance criteria are future/target and are not presented as met.
- Dependencies: the linked `2026-12-08-overnight-readiness.md`, `scripts/ops/r1/r1_e2e.py`, `scripts/merge_group_check.py`, `change-harness-merge-group.yml`, `tools/verify_sigstore_bundle.py`, `scripts/ops/opa_bundle.py`, `scripts/check_admission_inputs.py`, and both profiles exist at base. No broken dependency was found.

## Proposed disposition

- `drift_type`: none (readiness snapshot; no status contradiction found).
- `design_disposition`: keep-labeled
- `repair_target`: none
- `owner_decision`: no
- Next action: none. Optionally add an explicit as-of/not-enforcement banner for consistency with other operational pages; do not promote R1 to live.
