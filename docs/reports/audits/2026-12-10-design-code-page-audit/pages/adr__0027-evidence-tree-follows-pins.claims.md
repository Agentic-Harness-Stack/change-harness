# Page audit: docs/adr/0027-evidence-tree-follows-pins.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (accepted/shipped #558 decision; context failures and negative-control measurements are historical)
Audit state: claims-extracted
Doc reader: Kilo (batch2-doc-3)
Code verifier: unassigned

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C1 | "Accepted by ADR 0040 (2026-12-09); shipped #558." (L3) | status | current | `docs/adr/0027-evidence-tree-follows-pins.md`; ADR 0040; PR #558 | — | pending | Verify merge/PR status and ADR 0040 acceptance. |
| C2 | "`evidence.yml` runs the suite on a tree it assembles itself: a worktree at the pull request's base commit, with `src/` replaced by the pull request's `src/`." (L7-9) | behavior/path | historical | `.github/workflows/evidence.yml` | — | pending | Describes pre-decision assembly; the Decision (C9) supersedes it. |
| C3 | "`root/gates.lock` pins `gate_scripts_digest` and `gate_workflows_digest` over whole file sets (`scripts/**`, the gate files, `.github/workflows/**`)." (L13-14) | schema/path | current | `root/gates.lock`; `tools/live_pins.py`; `GATE_SCRIPT_FILES`/`GATE_WORKFLOW_FILES` | — | pending | Check the exact pinned file sets/globs. |
| C4 | "Two tests in the base tree recompute those digests from the tree they run in" (L15) | test behavior | current | `tests/test_live_pins.py`; `tests/test_check_trust_policy.py` | — | pending | — |
| C5 | "`tests/test_live_pins.py::test_current_repository_has_no_drift`" (L17); "`tests/test_check_trust_policy.py::test_unmodified_copy_passes`" (L18) | test path/name | current | Named test files | — | pending | Exact test IDs. |
| C6 | "the audited tree holds the **head** pinned files ... but the **base** `root/gates.lock`" (L22-24) | behavior | historical | `.github/workflows/evidence.yml`; `root/gates.lock` | — | pending | Historical failure mode that motivated the ADR. |
| C7 | "PR #553 at `7b7f5ca` (run 47153639385) failed ... declared `sha256:5cb4e011...`, base lock; expected `sha256:cf0df9bf...`, the head's real digest" (L28-32) | historical evidence | historical | PR #553; CI run 47153639385; `root/gates.lock` | — | pending | Point-in-time run/commit/digest values. |
| C8 | "on PR #553's merge tree (`9ee8150`) `tools/live_pins.py` reports `ok: true`, `check_trust_policy.py` (`--policy root/trust-policy.json`) exits 0, and both pin tests pass. On the CI-assembled tree it reports `ok: false` with `gate_scripts_digest` drift." (L34-38) | historical evidence | historical | `tools/live_pins.py`; `scripts/check_trust_policy.py`; merge commit `9ee8150` | — | pending | Point-in-time measurement; the comparison is the ADR's evidence. |
| C9 | "The audited tree takes the head's copies of every pinned file and the head's `root/gates.lock`." (L42-43) | behavior/decision | current | `.github/workflows/evidence.yml` | — | pending | Core decision. |
| C10 | "Every other file under judgement stays on the base tree: `tests/`, and `src/` except the pinned verifier (`src/change_harness/verification/verify.py`)." (L43-44) | behavior/path | current | `.github/workflows/evidence.yml`; `src/change_harness/verification/verify.py` | — | pending | Conflicts with L56-62: the later text says every pinned `src/change_harness/` file comes from head, not only `verify.py`. Flag for resolution. |
| C11 | "It is read from `tools/live_pins.py --list-inputs --json`" (L46-47) | command/path | current | `tools/live_pins.py`; `.github/workflows/evidence.yml` | — | pending | Check the flag exists and the workflow consumes it. |
| C12 | "a file added to `GATE_SCRIPT_FILES` or `GATE_WORKFLOW_FILES` is copied by construction" (L48-49) | behavior | current | `tools/live_pins.py`; gate pin definitions; `.github/workflows/evidence.yml` | — | pending | — |
| C13 | "Test files stay base. The author still cannot weaken the suite by editing `tests/`." (L54-55) | authority/behavior | current | `.github/workflows/evidence.yml` | — | pending | — |
| C14 | "Every file under `src/change_harness/` that is listed in the pin set (25 today, `verification.py` and `verify_profile.py` among them) comes from the head" (L56-59) | count/path | current | Pin set; `src/change_harness/verification.py`; `src/change_harness/verify_profile.py` | — | pending | Count claim: 25 files. Check whether the pin set still matches. |
| C15 | "`src/` files outside the pin set stay base." (L60-61) | behavior | current | `.github/workflows/evidence.yml`; pin set | — | pending | — |
| C16 | "executing this workflow step verbatim (w64devkit `sh`) against base `92aba10`: with the step's copy in place, `tools/live_pins.py --root .` returns `"ok": true` and ... `Ran 45 tests ... OK`." (L63-67) | test/count | historical | `.github/workflows/evidence.yml`; `tools/live_pins.py`; base `92aba10` | — | pending | Count claim: 45 tests; point-in-time negative control. |
| C17 | "Replacing `gate_scripts_digest` ... with the base pin (`sha256:5cb4e011...`) while `scripts/` is the head's gives `"ok": false` and `FAILED (failures=6)`" (L67-69) | test/count | historical | `root/gates.lock`; `tools/live_pins.py`; pin tests | — | pending | Count claim: 6 failures; point-in-time negative control. |
| C18 | "`test_live_pins` ... and `test_check_trust_policy` ..." (L69-73) | test/name | historical | Six named tests in `tests/test_live_pins.py` and `tests/test_check_trust_policy.py` | — | pending | Six named tests; exact names should be checked against the current suite. |
| C19 | "The lock is not self-certifying. The head's lock is what the head *declares*; the digests are recomputed from the head's files, so a lock that disagrees with its own tree fails. Nothing here lets a head choose a passing digest." (L75-77) | authority/security | current | `tools/live_pins.py`; pin tests; `root/gates.lock` | — | pending | — |
| C20 | "`evidence.yml` gains one loop and copies at most 91 pinned files (83 + 8 today)." (L81) | count/path | current | `.github/workflows/evidence.yml`; pin lists | — | pending | Count claim: 91 = 83 + 8; "today" is baseline-relative. |
| C21 | "The loop refuses an empty list (`test -s`) so a silent no-op cannot pass as a copy, and prints the count it copied." (L82-83) | command/behavior | current | `.github/workflows/evidence.yml` | — | pending | — |
| C22 | "the first version of this step omitted `< "$RUNNER_TEMP/pins.txt"`, copied nothing, and still exited 0." (L83-84) | historical incident | historical | `.github/workflows/evidence.yml` history | — | pending | — |
| C23 | "`root/gates.lock` must be re-pinned for `gate_workflows_digest` in the same change, because this change edits `evidence.yml`, which is a pinned workflow." (L85-87) | behavior/order | current | `root/gates.lock`; `.github/workflows/evidence.yml` | — | pending | Same-change ordering requirement. |
| C24 | "The pin was recomputed with `tools/live_pins.py` (`--root .`, `ok: true`), not chosen." (L87) | behavior | current | `tools/live_pins.py`; `root/gates.lock` | — | pending | — |
| C25 | "PR #553 becomes mergeable; the "A or B" question ... answered as **A ... with the test surface still held to base.**" (L88-90) | status/decision | historical | PR #553; ADR decision | — | pending | Point-in-time mergeability. |
| C26 | "Any future PR that edits a pinned file and re-pins correctly passes; one that forgets to re-pin fails loudly at the pin tests" (L91-93) | target/behavior | target | Pin tests; `.github/workflows/evidence.yml` | — | pending | Prospective behavior claim. |

## Scope notes

- ADR status: Accepted by ADR 0040 (2026-12-09); shipped #558 (L3). No later amendment is recorded on this page.
- Lifecycle is mixed: C9-C15 and C19-C24 are the accepted/shipped rule; C2 and C6-C8 are the pre-decision failure; C16-C18 are historical negative-control measurements; C25 is a point-in-time PR status; C26 is prospective.
- Internal contradiction to resolve: C10 (L43-44) says only the pinned verifier `src/change_harness/verification/verify.py` comes from head and "every other" `src/` file stays base, while C14 (L56-62) says every `src/change_harness/` file in the pin set (25 files, including `verification.py` and `verify_profile.py`) comes from head and explicitly denies the "only the verifier" reading. The latter is the detailed guard; the Decision paragraph appears imprecise. Record both; do not silently choose.
- Counts to verify: 25 pinned `src` files, 91 total copied files (83 + 8), 45 tests in the negative-control pass, 6 failures in the negative control.
- C7/C8/C16-C18 are historical measurements and should be compared only against the cited commits/runs, not current CI.

## Proposed disposition

- `drift_type`: possible internal-doc ambiguity (C10 vs C14); otherwise unclassified pending code verification
- `design_disposition`: accepted implementation decision
- `repair_target`: doc (if C10 is confirmed imprecise)
- `owner_decision`: no
- Next action: code verifier to check `evidence.yml` copy loop, pin-set counts, test names, and the C10/C14 wording conflict.
