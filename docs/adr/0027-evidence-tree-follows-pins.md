# ADR 0027: The evidence tree takes the head's pinned files and the head's lock

Status: proposed (2026-12-04).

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
assembled tree holds the **base** `scripts/` against the **base** lock while the
measured change is "the pinned set differs". The pair is self-consistent, so
`live_pins` reports the base digest... but the base lock is then compared with the
base files and passes, and the head's intent is never tested. The result observed on
PR #553 (run 47153639385) was the opposite failure mode: six failures reported from
the base tree whose `scripts/` had already been merged with head semantics in the
base lock expectation, so an honest, correctly re-pinned change could not be
evidence-green at all.

The deciding fact, measured on this repository: on PR #553's merge tree
(`9ee8150`) `tools/live_pins.py` reports `ok: true`, `check_trust_policy.py`
(`--policy root/trust-policy.json`) exits 0, and both pin tests pass. On the
CI-assembled tree it reports `ok: false` with `gate_scripts_digest` drift. **The
change is correct; the tree that judges it is not.**

## Decision

The assembled tree takes the head's copies of every pinned file and the head's
`root/gates.lock`. Every other file under judgement stays on the base tree: `tests/`,
and `src/` except the pinned verifier (`src/change_harness/verify.py`).

The file list is not hardcoded. It is read from `tools/live_pins.py
--list-inputs --json`, so a file added to `GATE_SCRIPT_FILES` or
`GATE_WORKFLOW_FILES` is copied by construction. A workflow that hardcoded the list
would drift from the gate the first time the gate grew - the same class of defect
this ADR is about.

## Why this does not widen what the evidence trusts

- **Test files stay base.** The author still cannot weaken the suite by editing
  `tests/`.
- **`src/` stays base except the verifier**, which is already pinned and covered by
  `verifier_digest`.
- **A head that edits a gate file without re-pinning now fails here.** Negative
  control, run locally on the assembled tree: replace `gate_scripts_digest` with the
  base pin while `scripts/` is the head's, and `live_pins` returns `ok: false`,
  `check_trust_policy` exits 1, and six tests fail. Before this ADR the same tree
  passed, because the base `scripts/` matched the base lock. So the change makes
  evidence **stricter** on the bypass that matters, not looser.
- **The lock is not self-certifying.** The head's lock is what the head *declares*;
  the digests are recomputed from the head's files, so a lock that disagrees with its
  own tree fails. Nothing here lets a head choose a passing digest.

## Consequences

- `evidence.yml` gains one loop (~15 lines) and copies at most 91 files.
- `root/gates.lock` must be re-pinned for `gate_workflows_digest` in the same change,
  because this change edits `evidence.yml`, which is a pinned workflow. The pin was
  recomputed with `tools/live_pins.py`, not chosen.
- PR #553 becomes mergeable; the "A or B" question from the night board is answered
  as **A (the audited tree follows head's gate code), with the test surface still
  held to base.**
- Any future PR that edits a pinned file and re-pins correctly passes; one that
  forgets to re-pin fails loudly at the pin tests instead of at a mystery failure in
  a test that looks unrelated to the change.
