# ADR 0027: The evidence tree takes the head's pinned files and the head's lock

> **Current-state note (2026-12-11):** the live workflow still copies non-pinned head `src/` into the base overlay; only the pin set is trusted. This is an implementation gap, not a completed pin invariant.

Status: Accepted by ADR 0040 (2026-12-09); shipped #558.

## Context

`evidence.yml` runs the suite on a tree it assembles itself: a worktree at the pull
request's base commit, with `src/` replaced by the pull request's `src/`. The intent
is sound - test files under judgement must not come from the author - but the
assembled tree is *internally inconsistent* the moment the pull request touches a
pinned file.

`root/gates.lock` pins `gate_scripts_digest` and `gate_workflows_digest` over whole
file sets (`scripts/**`, the gate files, `.github/workflows/**`). Two tests in the
base tree recompute those digests from the tree they run in:

- `tests/test_live_pins.py::test_current_repository_has_no_drift`
- `tests/test_check_trust_policy.py::test_unmodified_copy_passes`

They were correct when every change was a `src/` change. Once a change also edits a
pinned file - which is exactly what "re-rate the enforcement core" does - the
audited tree holds the **head** pinned files (the head checkout is where the job
runs) but the **base** `root/gates.lock`. Neither pin can pass: the lock declares the
base digests while the files are the head's, and the change under review *is* "the
pinned set differs". An honest, correctly re-pinned change can therefore never be
evidence-green.

Measured, not assumed: PR #553 at `7b7f5ca` (run 47153639385) failed
`test_unmodified_copy_passes`, `test_unmodified_tracked_copy_passes`,
`test_current_repository_has_no_drift` and `test_expected_digests_are_full_sha256_values`
for `gate_scripts_digest` (declared `sha256:5cb4e011...`, base lock; expected
`sha256:cf0df9bf...`, the head's real digest).

The deciding fact, measured on this repository: on PR #553's merge tree
(`9ee8150`) `tools/live_pins.py` reports `ok: true`, `check_trust_policy.py`
(`--policy root/trust-policy.json`) exits 0, and both pin tests pass. On the
CI-assembled tree it reports `ok: false` with `gate_scripts_digest` drift. **The
change is correct; the tree that judges it is not.**

## Decision

The audited tree takes the head's copies of every pinned file and the head's
`root/gates.lock`. Every other file under judgement stays on the base tree: `tests/`,
and `src/` except the pinned verifier (`src/change_harness/verification/verify.py`).

The file list is not hardcoded. It is read from `tools/live_pins.py
--list-inputs --json`, so a file added to `GATE_SCRIPT_FILES` or
`GATE_WORKFLOW_FILES` is copied by construction. A workflow that hardcoded the list
would drift from the gate the first time the gate grew - the same class of defect
this ADR is about.

## Why this does not widen what the evidence trusts

- **Test files stay base.** The author still cannot weaken the suite by editing
  `tests/`.
- **`src/` follows the pins, not the author's whole tree.** Every file under
  `src/change_harness/` that is listed in the pin set (25 today, `verification.py`
  and `verify_profile.py` among them) comes from the head, because it is part of
  `gate_scripts_digest` and a head that edits one without re-pinning must fail
  here. `src/` files outside the pin set stay base. So the guard is
  "everything pinned is the head's, everything else is the base's" - not "only
  the verifier is the head's".
- **A head that edits a gate file without re-pinning still fails.** Negative
  control, run by executing this workflow step verbatim (w64devkit `sh`) against base
  `92aba10`: with the step's copy in place, `tools/live_pins.py --root .` returns
  `"ok": true` and `tests.test_live_pins` + `tests.test_check_trust_policy` are
  `Ran 45 tests ... OK`. Replacing `gate_scripts_digest` in the audited tree's
  `root/gates.lock` with the base pin (`sha256:5cb4e011...`) while `scripts/` is the
  head's gives `"ok": false` and `FAILED (failures=6)`: `test_live_pins`
  (`test_current_repository_has_no_drift`, `test_expected_digests_are_full_sha256_values`)
  and `test_check_trust_policy` (`test_modified_gate_critical_file_changes_gate_pin`,
  `test_modified_r2_allowlisted_file_does_not_change_gate_pin`, `test_unmodified_copy_passes`,
  `test_unmodified_tracked_copy_passes`). The un-re-pinned head is caught; the
  correctly re-pinned head passes.
- **The lock is not self-certifying.** The head's lock is what the head *declares*;
  the digests are recomputed from the head's files, so a lock that disagrees with its
  own tree fails. Nothing here lets a head choose a passing digest.

## Consequences

- `evidence.yml` gains one loop and copies at most 91 pinned files (83 + 8 today).
  The loop refuses an empty list (`test -s`) so a silent no-op cannot pass as a copy,
  and prints the count it copied. That guard is not decoration: the first version of
  this step omitted `< "$RUNNER_TEMP/pins.txt"`, copied nothing, and still exited 0.
- `root/gates.lock` must be re-pinned for `gate_workflows_digest` in the same change,
  because this change edits `evidence.yml`, which is a pinned workflow. The pin was
  recomputed with `tools/live_pins.py` (`--root .`, `ok: true`), not chosen.
- PR #553 becomes mergeable; the "A or B" question from the night board is answered
  as **A (the audited tree follows head's gate code), with the test surface still
  held to base.**
- Any future PR that edits a pinned file and re-pins correctly passes; one that
  forgets to re-pin fails loudly at the pin tests instead of at a mystery failure in
  a test that looks unrelated to the change.
