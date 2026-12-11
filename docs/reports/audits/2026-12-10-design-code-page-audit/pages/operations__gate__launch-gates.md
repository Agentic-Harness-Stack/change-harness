# Page audit: docs/operations/gate/launch-gates.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current launch-decision checklist (not an enforcement claim)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Parsed `root/gates.lock` at base and ran the documented trust-policy command (read-only).
- Checked the README, program-status, and test paths named by the page.
- Checked commit `bdb7d18` named in G-27.
- Did not re-run the launch gates or live ruleset checks.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status values: `verified` · `partial` · `in progress` · `open` · `blocked`. Owner is a role, not a person. Current implementation narrative stays in program status; this page owns the launch decision." (L8-L10) | lifecycle/authority | current | The page defines its own status vocabulary and links `docs/program-status.md`; it does not claim enforcement. | verified | Correct governance framing. |
| C2 | "**G-01** ... `root/gates.lock` parses; `check_trust_policy.py` returns `ok: true` ... partial — 2026-12-09: lock parses and trust check is `ok: true`; `ch doctor` fail-closed test still open" (L27) | status/evidence | current | At base, `root/gates.lock` contains conflict markers at lines 35/38/41 and `yaml.safe_load` raises a ScannerError. `check_trust_policy.py` does return `ok: true` because its pins are line-based. The audit index records the invalid YAML as the P0 finding. | contradicted | "lock parses" and "fixed" are false at base; the trust-check result alone is true. |
| C3 | "**Baseline note (2026-12-09):** `root/gates.lock` conflict markers and the stale `gate-scripts` pin were fixed by the gate owner; the trust check now returns `ok: true`." (L111-L115) | history/status | current | The conflict markers are still present at base 2026-12-10 and the file is not valid YAML; the P0 audit finding says the same. | contradicted | The "fixed" statement is not true at the audit base. |
| C4 | Verification command: "`PYTHONPATH=src python -m unittest tests.test_readme_contract -v`" (L101) | command/path | current | `tests/test_readme_contract.py` does not exist at base; the contract test is `tests/contract/docs/test_readme_contract.py`. G-27 names the correct path, so the page contradicts itself. | not-found | Stale command; replace with the domain test module. |
| C5 | "**G-26** ... in progress — `docs/consistency-sweep`" (L67) | status/label | current | `docs/consistency-sweep` exists as a Git branch, not as a doc path. The branch exists, but the page does not say it is a branch. | verified | Ambiguous label; no broken repo path. |
| C6 | "**G-27** ... `tests/contract/docs/test_readme_contract.py` green ... verified — merged in #702 (bdb7d18)" (L68) | status/commit | current | Commit `bdb7d18` exists (`docs(readme): add launch gates, target-state framing, and README contract test (#702)`); the named test file exists at base. | verified | Commit and gate path are correct. |
| C7 | "**G-12** ... partial — R0 verified; C0 unexercised" (L42) | status | current | ADR 0013/0040 and r1-readiness say the C0 path is accepted but unexercised in the reference repo; the live ruleset lacks the verdict/root-approval check. | verified | Current status is consistent with the authority record. |
| C8 | "At launch, every **P0** gate must be `verified`. Every **P1** gate must be `verified` or explicitly removed ... Any README claim without a verified gate is removed or moved to a roadmap note before the repository opens." (L17-L20, L117-L124) | launch rule | target/current governance | The page's own statuses show many P0 gates open/partial, so it does not claim the repository is open. | verified | Correct launch condition; not a live-enforcement claim. |

## Findings

- `C2`/`C3` are material status errors. `root/gates.lock` has committed conflict markers at the audit base and is invalid YAML; `check_trust_policy.py` returns `ok: true` only because the pin check is line-based. The audit index already records this as the P0 finding. G-01's combined gate is therefore not met, and the "fixed" baseline note is false at this base.
- `C4` is a broken verification command. The page's own G-27 points at `tests/contract/docs/test_readme_contract.py`; the command block uses the removed `tests.test_readme_contract`.
- `C5`: `docs/consistency-sweep` is a branch name, not a page path. The branch exists; the label should say so to avoid a missing-path reading.
- `C6`/`C7` are verified: the #702 commit and correct test path exist; the R0/C0 status matches ADR 0013/0040 and r1-readiness.
- `C1`/`C8`: the page is a launch-decision checklist with its own status vocabulary and does not present open gates as enforcement. Its lifecycle is current, not historical; the defect is the G-01 status, not the page's role.
- No Markdown link is broken; `README.md`, `README.zh-CN.md`, and `docs/program-status.md` exist.

## Proposed disposition

- `drift_type`: sync-drift/status-label drift (C2-C4); ambiguous branch label (C5).
- `design_disposition`: update-label
- `repair_target`: both (doc status/command; implementation fix for the P0 `root/gates.lock` YAML/conflict markers)
- `owner_decision`: yes (launch owner must reconcile G-01 and the P0 lock finding before any launch decision)
- Next action: correct G-01 to `open` or `partial` with "lock does not parse; trust check line-based `ok: true`; `ch doctor` fail-closed test open"; remove the false "fixed" baseline note; replace the unittest command with `tests.contract.docs.test_readme_contract`; label `docs/consistency-sweep` as a branch; do not declare launch readiness.

## Repair applied 2026-12-11T02:10Z

README-contract test path and branch label corrected.
