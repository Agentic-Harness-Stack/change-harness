# ADR 0016: Structural skips are classified out of the zero-skip rule, and the classification is data a PR cannot edit

- **Status:** Rejected by ADR 0040 (2026-12-09); the premise-false correction stands; ADR 0018 adopted the partition invariant.
- **Classification of this change:** R0 (`docs/**`, `**/*.md`). This ADR changes no
  file under `src/`, `scripts/`, `policies/`, or `root/`. The mechanism it
  proposes is *specified* here and implemented by later PRs; those PRs reclassify
  as C0/R3 per ADR 0004 / ADR 0012 and need the matching review.
- **Baseline:** every claim below was measured against `main` at `8c8ff3d`
  (`feat(init): render enforce + upload caller instead of shadow verdict`), synced
  2026-11-29. Line numbers refer to that tree.
- **Related:** ADR 0004 (C0 minimization), ADR 0012 (C0 names gate authority),
  ADR 0013 (the C0 approval path), `scripts/ci/prepare_test_deps.sh`,
  `scripts/trusted_tests.py`, `scripts/trusted_evidence.py`, issue #304 (the
  zero-skip rule) and #295 (the `--deps-dir` path).

## The question

The zero-skip rule (issue #304) says: a trusted test run that reports **any**
skip is not evidence of a green tree, so `change-harness/verdict` fails. The
rule was introduced for a good reason — a skip asserts nothing, and #295's
PyNaCl story shows how 27 silently skipped tests looked like `failed: 0`.

But two skips now fire on **every** PR, independent of what the PR changed:

1. `tests/test_cli_help_exit.py::HelpExitCodeTests::test_installed_launcher_help_exits_zero`
2. `tests/test_tooling_baseline.py::ToolingBaselineTests::test_enforced_scope_is_lint_clean`

The gate therefore reports "this PR's tests were unevaluable" for trees whose
tests were in fact fully evaluated except for two cases the environment can
never have satisfied. A required status check that fails on every PR is not a
check; it is a wall, and the pressure it creates is to weaken the rule instead
of fixing the two cases. This ADR decides how to keep the rule and unblock the
queue without opening a "just classify it" back door.

## Context

### Fact 1 — the launcher skip is structurally unavoidable under `--target`

`test_installed_launcher_help_exits_zero` (`tests/test_cli_help_exit.py:46-61`)
asks `sysconfig.get_path("scripts")` for `ch`, `ch.exe`, or `ch-script.py`, and
`skipTest`s when none exists. `installed_script()` (line 48) uses the bare
call, so the resolved directory is `sysconfig.get_path("scripts")` evaluated
against the running interpreter's `sys.prefix`.

The trusted and verdict workflows install dependencies with
`scripts/ci/prepare_test_deps.sh`, which is deliberately **`--target`-based**:

```text
uv export --locked --no-emit-project --extra test -o test-deps.txt
uv pip install --target "$DEPS_DIR" -r test-deps.txt
```

`--target` is not an accident. The script's own header (lines 14-18) records
why: the hosted runner user does not own `/usr/local/lib/python*/dist-packages`,
so `--system` fails closed with `EACCES` no matter which interpreter
`setup-python` provides, and `--target` does not trip PEP 668. `trusted_tests.py`
(`_validate_deps_dir`, ~line 155) then hands that directory to a child that runs
`-S`, so the prefix — not the interpreter's site — is the only dependency
source. That isolation is the point.

Two measured facts turn that into a guaranteed skip:

- `pip install --target <dir> -e .` against a clean venv leaves the script
  directory without `ch` (only `dist-info`). `pip install .` (non-editable)
  produces `ch.exe` / `ch-script.py`. Measured, and consistent with pip's
  documented behaviour: an editable `--target` install has no importable
  `scripts` layout to resolve the entry point against.
- Even the non-editable case does not help, because the console script is
  written under `$DEPS_DIR/bin` while `sysconfig.get_path("scripts")` resolves
  to the interpreter's own `Scripts`/`bin`. `DEPS_DIR` is not a prefix
  (`sys.prefix` is unchanged), so the lookup can never find the file the
  installer wrote.

**Consequence: in the CI environment, this skip fires for every tree, including
`main` itself.** It carries exactly zero information about the PR.

### Fact 2 — the ruff skip is a real environment defect, not a structural one

`test_enforced_scope_is_lint_clean` (`tests/test_tooling_baseline.py:57`) is
`@unittest.skipUnless(shutil.which("ruff"), ...)`. `ruff` is declared in the
`test` extra (`pyproject.toml:46`), and `tests/test_test_extras.py` asserts
that declaration. So the *declaration* is correct, and a clean developer venv
where ruff's console script is on `PATH` runs this test for real.

It nonetheless still skipped on #414's CI. The mechanism is the same prefix
split: `uv pip install --target` writes `ruff`'s console script to
`$DEPS_DIR/bin`, and `shutil.which("ruff")` searches `PATH`. `trusted_tests.py`
builds the child environment from `_ENV_ALLOWLIST`, which has no `PATH`-append
hook for `$DEPS_DIR/bin`, and no step does `echo "$DEPS_DIR/bin" >> $GITHUB_PATH`.
Evidence that this is the axis and not "the extra is missing":
`scripts/ci/prepare_test_deps.sh:79-98` already fails closed when an extra declares
nothing, and `.github/workflows/evidence.yml:44-63` — the one job that *does*
build a real venv and does `echo "$venv/bin" >> GITHUB_PATH` — records that the
console script "has to be on `PATH`. The venv's `bin` is not on `PATH` by
default."

So: `ruff` is installed, its module is importable from `--deps-dir`, and its
console script exists — just not where `shutil.which` looks. **This skip is a
configuration bug with a one-line fix, and the rule is right to flag it.**

### Fact 3 — one counter, two meanings

`scripts/trusted_tests.py:886-895` collapses both cases into
`counts["skipped"]`, and `scripts/trusted_evidence.py:632-674` rejects
`skipped_ids` as one list. That is precisely the failure mode the repo's
2026-11-26 "one value must not carry two meanings" rule forbids: "the
environment can never satisfy this" and "the environment should have satisfied
this and did not" are assigned the same number, and the gate behaves as if they
were the same defect. The launcher skip should never be able to block a merge;
the ruff skip should block until the environment is fixed. Today neither
distinction exists.

### Fact 4 — the gate already trusts an authenticated, PR-proof channel

Two pieces already in `main` make an unforgeable classification possible
without inventing anything:

- **The trusted test set is computed from the PR tree.** `_recompute_gates_lock`
  and the manifest build (`scripts/trusted_tests.py`, `_refresh_gates_lock`
  ~line 172, `build_manifest`) run in the trusted step.
- **The `-S` child plus `--deps-dir` is the trusted execution context**, and the
  evidence file it produces is signed and consumed three jobs later.

The classification below rides on those, not on a new authority surface.

## Decision

1. **The zero-skip rule keeps its strength and gets one predicate.** A skip
   blocks the run unless **all** of the following hold:
   - the skipped ID is in the policy's `structural_skips` list (below);
   - the skip reason recorded by `unittest` is **exactly** the policy's
     `expected_reason` for that ID;
   - the test's `skip` site is the policy's `skip_site` (the enclosing test
     method, which for a dynamic `skipTest` is method-level), and the literal
     tokens the policy names (`skip_call` = `self.skipTest`) are present in that
     skip site in the **head** tree as harvested by the trusted step.
   An unclassified skip blocks exactly as before.

2. **Structural skips are declared in data the PR cannot edit: the
   base-tree policy.** The list lives in `policies/change-harness.policy.json`
   under `structural_skips`. `policies/**` is C0, so editing the list is a C0
   change with root approval (ADR 0004, ADR 0012). Crucially the trusted step
   loads that policy **from the base commit's tree**, the same tree
   `subject_evidence.py` pins as `base_sha`, for a reason the repo already
   exercises: a PR that edits `policies/**` is refused at `verify_documents`
   because that class of change is C0. A structural skip declared in a PR's
   copy of the policy is therefore never consulted.

3. **Classification is by test identity, not by directory or test-file ownership.**
   The PR-defined half of a trusted run (who may author the test) is unchanged;
   the classification list is *base-authorized config*, not PR-defined code. A
   PR that changes what an already-classified test asserts is caught by the
   digest of its skip site and by the existing manifest drift rule: the bypass
   cannot survive a test-body edit.

4. **Skips are counted and reported per class.** The trusted evidence keeps one
   `skipped` number but adds two disjoint counts that must sum to it:
   `structural_skipped_ids` (every one matched the policy) and
   `blocking_skipped_ids` (everything else). The run is green only when
   `blocking_skipped_ids` is empty **and** every `skipped` ID appears in exactly
   one of the two lists. The evidence consumer rejects a bundle where the
   partition does not cover `skipped_ids` (this is the "one value, two meanings"
   invariant applied to skips themselves).

5. **The classification is limited to skips that cannot be judged on this
   environment, and it is bounded in size.** The policy names one expected
   reason per entry, so a test that starts skipping for a *different* reason on
   a different machine is not swept up. New entries are C0-reviewed one at a
   time; there is no wildcard, no glob, and no directory-level entry.

The ruff skip is **not** classified. It is fixed in the environment, not here.

## Consequences

Positive:

- `change-harness/verdict` becomes evaluable again: a PR whose only surprises
  are the two documented cases can go green, and anything else still blocks.
- The launcher case stops being a permanent lie in the evidence bundle
  ("1 skipped" that says nothing about the PR) and becomes a documented,
  reviewable fact.
- The ruff defect gets fixed where it belongs — the `--deps-dir` install stops
  hiding a console script — and the fix is then permanent because the test is
  not classified and will fail to skip next time.
- The skip count regains the "one value, one meaning" property inside the gate.

Negative:

- The new list is a config surface that must be kept honest. It is small and
  C0-gated, but it is still a place a reviewer has to look. See the safety
  argument below — the safety is not free; it is the digest and the manifest
  rule.
- Adds a second rejection path (base-tree policy lookup) to a trusted step that
  is already complex. A missing or malformed policy must fail closed with an
  explicit reason, not silently treat the list as empty.
- A developer running the suite locally still sees the launcher test run and
  pass (their venv has `ch`). CI and local disagree about *which* tests exist,
  so evidence bundles and local runs stay different — which is already true of
  `--deps-dir`.

Migration cost:

- **`policies/change-harness.policy.json`** — new `structural_skips` key and
  schema version. C0 change, root approval required.
- **`scripts/trusted_evidence.py`** — the `validate_test_evidence` skip block
  gains the two-ID partition check; `tests/test_trusted_evidence.py` needs the
  matching positive/negative cases (a policy-bearing run that passes, a
  partition mismatch that fails, an unclassified skip that still fails).
- **`scripts/trusted_tests.py`** — compute `structural_skipped_ids` /
  `blocking_skipped_ids` after `parse_skipped_ids`, loading the base tree's
  policy; hard-fail if a classified ID's reason does not match.
- **`scripts/ci_evidence.py`** — its `counts["skipped"] == 0` rule reads the
  same partition, not the raw skip count.
- **`spec/`** — the evidence schema grows three fields. No consumer behavior
  changes for bundles that carry no structural skips.
- **A workflow change is required for the launcher fix** — see A below. Either
  the `package` job in `ci.yml` grows a witness (cheap) or the enforcement path
  switches to a venv (expensive). A holding that classification is exactly the
  classification approach.

## Alternatives rejected

**A — build a real venv in the trusted runner (`python -m venv` + `pip install
-e ".[test]"`) instead of `--target`.**
Tempting: the launcher would really exist and the test would really pass. It
also reopens the one wound `--target` was chosen to close: writing into the
runner's own site-packages is not what a venv is *called*, but the venv still
needs a writable, disposable prefix in `$RUNNER_TEMP`, and moving to `pip
install -e` changes the `-S` child's dependency source (it needs the venv site,
not `--deps-dir`), so `trusted_tests.py`'s dependency validation, the hardened
interpreter (`-S`), and the `--deps-dir` contract all move at once. That is a
much larger trust-boundary change than this defect warrants, and it would happen
inside a "fix the skipping" PR — exactly the kind of incidental boundary
movement ADR 0004 tries to keep out. **Rejected as disproportionate.** More to
the point: it does not solve Fact 2 (ruff on `PATH`) and it would keep the
launcher test *in the trusted set*, where it depends on the runner having a
working installer layout — a weaker guarantee than fixing the test under a test
that is allowed to own its own environment.

**B — classify the launcher test out of the trusted set and keep the rule
strict elsewhere.**
This is the *shape* the ADR adopts, so "B rejected" would be false — what was
rejected is **B without the trust argument**: a list keyed by ID in a workflow
file or a test file the PR can edit. That version is a back door. The version
accepted above is B **plus** three locks — base-tree policy (C0), exact-reason
match, skip-site digest — which is what makes it a decision instead of an
escape hatch.

**C — have the product generate `ch` into the deps directory.**
The test would pass, and the product would carry a test-environment special
case forever. Worse, the product's console-script layout is what a *user*
installs; making it depend on an environment variable the harness sets is
letting the gate shape the artifact. **Rejected: the test must not dictate the
product's install layout.**

**D — drop the test entirely (the "delete the test" route).**
Deleting `test_installed_launcher_help_exits_zero` loses the only assertion that
the *installed* entry point works on Windows, which `docs/operations/start/install.md`
treats as the smoke test. Coverage is not a reason to keep a test that cannot
run, but it is a reason to keep the behavior it argues for — so the equivalent
assertion is moved to the `package` job in `ci.yml` (which already builds a
real venv, installs the package, and runs `"$venv/bin/ch" --help`, line 104-111).
That job is a *normal* CI check, not the trusted verdict, so its skip semantics
never touch the zero-skip rule. **This is the replacement, not a rejection — it
is the positive consequence of choosing B.**

## Safety argument: what stops classification from hollowing out the suite?

The question that makes or breaks this ADR: whatever is classified must still be
provably *something*, or "classify it" becomes "silence it." Four mechanisms,
each independently sufficient to stop the obvious attacks, and together
sufficient to stop the non-obvious one:

1. **The list is C0 and is read from the base tree.** A PR cannot add,
   weaken, or reason-edit an entry: `policies/**` is C0, so a PR touching it is
   refused outright at `verify_documents`; and the trusted step reads the
   **base** commit's policy by `base_sha`, so a PR's copy is not even loaded.
   The only way to classify something is a root-approved policy change — the
   same ceremony as any other C0 change (ADR 0013). A single such change is
   reviewable; a slow drip of them is visible in the ledger.

2. **Exact-reason match plus a pinned skip site.** Classifying a test by ID is
   not enough: the test must skip *for the declared reason* — the policy records
   the expected `unittest` reason string and the skip site. A test that starts
   being skipped by `skipUnless` in a different place, or for a different
   message, is a *different fact* and blocks. This defeats "classify it, then
   change its `skipUnless` predicate to always-false": the predicate edit changes
   the skip site and the reason, and the entry no longer matches.

3. **The manifest still demands the test exists in the head tree, and the
   digest of the skip site is pinned.** `build_manifest` (from the PR tree) plus
   the evidence's expected/actual ID comparison means a classified test cannot be
   deleted (missing ID) or replaced with a `pass` stub: the skip site digest in
   the base policy and the head tree's skip site must agree, so the body that
   contains the skip is frozen. A classified test is therefore *pinned code*: it
   exists, and it is the code the root approved.

4. **The two-ID partition is checked in the evidence consumer, not the
   producer.** The producer (`trusted_tests.py`) *reports* what it saw; the
   consumer (`trusted_evidence.py:validate_test_evidence`) *requires* that every
   skipped ID be in exactly one class and that the blocking class be empty. A
   producer that mislabels a blocking skip as structural — a bug, a stale policy,
   or a malicious workflow patch — fails at the consumer, which runs in a job the
   PR's code cannot reach. This is the "one value, two meanings" rule turned into
   an enforced partition.

The residual risk, stated plainly: **a C0-approved entry that names a test whose
skip the root misunderstands still lets that test off the hook permanently.**
No mechanism inside the gate can catch that; only the review of the C0 policy
change can. That risk is bounded by the size of the list (one entry here) and by
the fact that every entry names a *reason* — a reviewer approving an entry is
approving a sentence like "this test skips because the environment structurally
cannot provide an installed launcher," which is checkable.

Additionally, the fixed piece of the story (ruff) is deliberately **not**
classified: it is fixed in the environment. That separation is the test of
whether this ADR is being applied honestly. If a future skip is fixable, it must
be fixed, not classified; only a skip that is *structurally* unfixable under
this architecture (a property of `--target` plus `-S` plus `$RUNNER_TEMP`, not
of this PR) qualifies for the list.


## Measured correction (2026-11-29, later the same night): the premise is false, so the classification is not needed

This ADR was written on the claim that two skips are **structurally
unavoidable** — that no change to a pull request could make
`test_installed_launcher_help_exits_zero` or
`test_enforced_scope_is_lint_clean` run. **That claim has since been measured
and is false.** The record is kept rather than deleted, because the argument
below is only wrong in its premise, and the reason it was wrong is itself the
lesson.

### What was measured

`15f02e8` on PR #414 adds one thing: the deps directory's `bin` is prepended to
the trusted child's `PATH` (`scripts/trusted_tests.py`, `_child_env`). The
evidence artifact for that head (run `46175783266`, artifact `15275895970`)
reports:

```text
tests: {collected: 2481, failed: 1, passed: 0, skipped: 0, ran_on_head: true}
```

`skipped: 0`. Before that commit the same workflow reported those two cases by
name:

```text
trusted tests skipped cases: test_cli_help_exit.HelpExitCodeTests.test_installed_launcher_help_exits_zero,
                            test_tooling_baseline.ToolingBaselineTests.test_enforced_scope_is_lint_clean
```

Both cases are gone, and the zero-skip rule is untouched (`ci_evidence.py:203`
still reads `counts["skipped"] == 0`).

### Why the original reasoning was wrong

Fact 1 above says `--target` cannot produce `ch` where
`sysconfig.get_path("scripts")` looks. Two separate errors:

1. **It looked in two directories and concluded "not created."** `pip install
   --target <dir> -e .` does generate the launcher — at `<dir>/bin/ch.exe`, a
   subdirectory. Measured: `pip install --target <deps> -e .` →
   `<deps>/bin/ch.exe` exists. (The earlier note "only
   `change_harness-*.dist-info`" was a listing of the top level, not a search
   of the tree. Verifying that a file is absent requires walking the whole
   tree.)
2. **Fact 2's mechanism was environment wiring, not test design.** `ruff` was
   installed with its console script in `<deps>/bin` all along; nothing put
   that directory on `PATH`, so `shutil.which("ruff")` found nothing. One
   `PATH` entry fixes it.

So neither skip was a statement about the test's *meaning*; both were the
harness failing to make its own dependency directory discoverable. That is a
wiring defect with a one-line fix, not a semantic defect that needs a new
classification channel.

### Decision

1. **The classification mechanism proposed above is not adopted.** `B` stays
   rejected in the sense the "Alternatives" section gives it: it existed to
   handle a case that turned out to be fixable, and a classification channel is
   permanent new gate surface — a base-tree policy list, a reason matcher, a
   skip-site digest — bought to solve a transient problem.
2. **The zero-skip rule is kept unchanged.** No new way for a skip to be
   excused is added.
3. **The fix is the environment**: the deps `bin` is on the trusted child's
   `PATH` (#414), and an empty `--deps-dir` fails closed instead of resolving
   to the working directory (review finding, same PR).
4. **If a structural skip ever does appear**, it must come back as a new ADR
   with a measured demonstration that the environment genuinely cannot satisfy
   it — the standard this ADR's Fact 1 failed to meet.

### Consequences of the correction

- `#415` should land as **this document** — an ADR that records the rejected
  classification and the measured reason — not as a specification for locking
  down a skip list.
- The `test_tooling_baseline` case is fixed by `PATH` alone, so the
  "replacement in the `package` job" argument in `D` is unnecessary for that
  one; the launcher assertion now runs in the trusted set for real.
- The cost of the mistake: one night of design work on a mechanism that was
  never needed. The cost had it shipped: a permanent policy-editable channel
  through which future skips could be excused, defended by four locks and a
  test — all of it protecting a hole that did not exist.
