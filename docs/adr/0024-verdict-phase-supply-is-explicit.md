# ADR 0024 — A phase the gate cannot run must be declared externally satisfied; the verdict never executes it

- Status: Proposed
- Date: 2026-12-04
- Supersedes: none
- Related: ADR 0005 (human-minimal operating policy), ADR 0016 (structural skips), ADR 0022 (do not gate the ruler), issue ticket `2026-12-04-r96-p0-verdict-phase-supply`, PR #554 / #553 / #552 / #516
- Baseline: every code claim below was measured against `origin/main` at `92aba10` (`fix(profile): emit parseable raw CI evidence`), synced 2026-12-04 01:45, `HEAD..origin/main = 0`. Line numbers name that tree explicitly. `profiles/change-harness.json` at that tree is the **pre-`999ed6d`** version (`"autonomy_ceiling": "R2"`, no `risks.C0`); `999ed6d` is on no branch reachable from this baseline.
- Scope of this change: `docs/**` only — measured, `classify(["docs/adr/0024-verdict-phase-supply-is-explicit.md"], ...)` → `risk: R0`; with `docs/adr/README.md` in the same change it **rises to R3**, because `r3` lists the bare `README.md` at `policies/change-harness.policy.json:9` and the R3 glob matches it anywhere, including `docs/adr/README.md`. So the ADR body is R0 but the one-line index update is R3. The implementing PR should land the ADR alone at R0 and add the index entry in the same R3 PR as the code, rather than pay two reviews for one doc. Under `policies/change-harness.policy.json` the files this ADR *proposes to change* land at R3 (`spec/**` line 17, `root/**` lines 12-16) and R2 (`src/change_harness/verification.py` line 81, `verification_report.py` line 82, `Makefile` line 37, `profiles/**` line 46, `scripts/**` line 50, `.github/**` line 33). None of them is C0 (`"c0": []`, line 7), so the implementing PR is R2/R3 — not a root-approval change.

## The question

`verdict.yml` builds the merge-authority report from one phase (`tests`) while the profile tells `evaluate()` that R0/R2/R3 need two or three. The result is that **no R2/R3 change and no R0 change can ever pass the gate**, structurally, regardless of its content. This ADR fixes the supply gap and decides, once, what a phase the gate *cannot* execute is allowed to mean.

## Fact 1 — the gap is real and is a supply mismatch, not a rules bug

`src/change_harness/verification.py:163-180` (`plan()`) computes `required` straight from the profile:

```python
required = profile.risks[risk]                       # :172
```

`profiles/change-harness.json` (92aba10) declares `R0:["docs"]`, `R2:["static","docs","tests"]`, `R3:["static","docs","tests"]`. `evaluate()` (`verification.py:206-232`) then records every required phase with no result in `missing` and sets `passed = not missing and not failed and not blocked` (`:231`).

`verdict.yml:290-299` builds the report with `--trusted-tests` only. There is no `--phase-result static=…` or `--phase-result docs=…` anywhere in the workflow:

```
Select-String .github/workflows/verdict.yml -Pattern "--phase-result"
(no output)
```

Reproduced locally (`python -I`, `sys.path` → this tree's `src/`):

```
R0 | selected=('static','docs','tests') required=('docs',)                     | missing=['docs']          | passed=False blocked=False
R1 | selected=('static','docs','tests') required=('tests',)                    | missing=[]               | passed=True  blocked=False
R2 | selected=('static','docs','tests') required=('static','docs','tests')     | missing=['docs','static'] | passed=False blocked=False
R3 | selected=('static','docs','tests') required=('static','docs','tests')     | missing=['docs','static'] | passed=False blocked=True  reason=risk R3 exceeds autonomy ceiling R2
C0 | selected=('static','docs','tests') required=()                            | missing=[]               | passed=False blocked=True  reason=C0 requires root approval
```

And the gate's own verifier refuses the same report for the same reason (`src/change_harness/verification_report.py:162-166`):

```python
for name in planned.required:
    entry = phase_results.get(name)
    if not isinstance(entry, Mapping):
        errors.append(f"verification report is missing phase result: {name}")
```

The production check-run text (`a76f0e4`, `7b7f5ca`) is this line verbatim: `verification report is missing phase result: static` / `docs`. So both the builder and the verifier agree that the supply set is smaller than the required set. Fixing only one half leaves the other red.

Row R1 is the only one that works, and that is not luck: `ce51686` (`feat(verification): make r1 admission tests-only`) set `R1:["tests"]` and simultaneously rewrote `verdict.yml` to feed exactly one phase. The workflow was then correct **for R1 only**. When `eb95e0d` (2026-12-01) raised the ceiling `R1 -> R2`, the mismatch became reachable; nothing tied the two numbers together, so nothing failed at the time.

## Fact 2 — the reason a PR "fixing #554" does not help

`verdict.yml:324-345` — every job after `inspect`, including `test`, checks out `ref: main`:

```yaml
- uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
  with:
    ref: main
```

`profiles/change-harness.json` and `scripts/verification_report.py` are therefore read **from main**, not from the PR. A PR that raises its own profile's risk set changes nothing for its own verdict. `check_trust_policy.py:116` lists `profiles/change-harness.json` under `GATE_SCRIPTS`, so a profile edit also has to move `root/gates.lock`'s `gate_scripts_digest` — a main-side, separately-reviewed change. This is why the fix is a gate change with an ADR, not a PR-level patch.

Checked and **not** a problem, recorded so nobody re-opens it: `verdict.yml:269-273` passes `--deps-dir "${DEPS_DIR:-}"`; `scripts/trusted_tests.py:1095-1102` (the `--deps-dir` argument) and `:156-157` (`CH_DEPS_BIN`) consume it; `scripts/prepare_test_deps.sh:82,90-96` writes `DEPS_DIR` to `$GITHUB_ENV`. The three ends agree, so a verdict run does not fail on the dependency hook once it gets past the report step.

## Decision

### D1 — the verdict never executes a phase from the PR tree

`verdict.yml` must not run `python3 -m compileall -q src` / `make validate` against the audited checkout, and must not gain a code path that does.

The judgment in the ticket is correct and every part of it is verifiable:

| Guard | Where | What it proves |
|---|---|---|
| Report builder is passive | `scripts/verification_report.py:1-9` docstring: "the command is intentionally passive: it never executes a profile phase and never imports or executes pull-request code" | The current design has already decided the verdict does not run phases. |
| Phase commands come from a main-pinned file | `profiles/change-harness.json` is listed under `GATE_SCRIPTS` in `check_trust_policy.py:116`, and that list is what `root/gates.lock:35 gate_scripts_digest` pins | Even *if* the gate ran the phase command, the command string is main's — but the *tree it runs over is the PR's*, so `compileall src` and `make validate` would compile and import PR code. `make validate` = `pip install -e ".[test]"` + `unittest tests.test_schemas` (`Makefile:38-40`), i.e. it *installs and imports the subject*; running that inside the verdict would put subject code execution on the same runner that immediately afterwards materializes `CHANGE_HARNESS_*` keys (`verdict.yml:488-497`, `Materialize verifier secrets`). That separation is exactly the trust boundary Option A would blur. |
| R3/C0 ceiling | `verification.py:170-178` | A change that touches `.github/**` or `profiles/**` is R2 (`policies/change-harness.policy.json:33,46`); under Option A such a PR would *select which commands decide its own merge* as soon as it lands in a cadence. That is the "PR edits its own gate" door ADR 0022 closes for required checks. |

**Option A ("按 profile 供给") is rejected.** Not because it is hard, but because it moves phase execution *into* the verdict, which is the one process whose answer must not depend on executing the subject. A gate that runs the subject to decide the subject is no longer a gate; it is a rehearsal.

### D2 — the profile declares which required phases are satisfied elsewhere; the verdict trusts only `tests`

New field, top-level in the profile:

```json
"externally_satisfied": ["static", "docs"]
```

Semantics, all fail-closed:

1. `evaluate()` computes `authority = set(plan.required) - set(profile.externally_satisfied)`. A phase in `authority` with no result is `missing` (unchanged); a phase in `required − authority` is neither `missing` nor `failed` — it is reported in a new `externally_satisfied` list on the report so a reviewer can see what was delegated. The **report shape** gains one field; the *authority set* shrinks, never grows past what `tests` already proves.
2. `tests` can never be in `externally_satisfied`. **Two assertions, both hard errors in `load_profile` (i.e. `profiles/change-harness.json` cannot even load, so no job silently proceeds):**
   - `"tests" in externally_satisfied → ValueError("tests cannot be externally satisfied; it is derived from trusted evidence")`
   - `externally_satisfied ⊄ phases → ValueError` (same class as the existing unknown-phase check at `verification.py:60-69`), plus `externally_satisfied ∩ required-of-any-risk == ∅ is NOT required` — delegating a phase that no risk requires is a no-op and should be rejected too, so a typo cannot look like a policy.
   A third assertion lives in `tests/` and is the one the ticket asks for explicitly: a unit test that loads the shipped profile and asserts `"tests" not in externally_satisfied` **and** that every key of `externally_satisfied` is covered by an existing main-tree job. The runtime assertion is in `load_profile`; the "covered by a job" half cannot be checked from Python and is enforced by the assertion in D3.
3. `verification_report.py:162-166` (`--verify`) must iterate `authority`, not `planned.required`, or a report that legitimately omits `static`/`docs` is rejected at verification time. The same subtraction is applied in both places from one helper; a test asserts the two agree on the shipped profile.
4. `profile_digest` (`verification_report.py:24-48`) must include `externally_satisfied` in `material`. Today it hashes `phases`, `cadences`, `risks`, `capability`, `autonomy_ceiling`; a profile that newly declares a phase external must change the digest, otherwise an old report signed under the stricter profile would verify against the looser one. This is not optional.

### D3 — who may write `externally_satisfied`, and what makes the claim true

`profiles/change-harness.json` is gate-critical (in `GATE_SCRIPTS`, `check_trust_policy.py:116`), pinned by `root/gates.lock:35` (`gate_scripts_digest`), and re-read only from `main` (`verdict.yml:324-345`). Therefore:

- **The setter is whoever can land a change on `main` to a root-pinned file**: an R2 change to `profiles/**` (or R3 for `spec/**`, see Fact 1) plus a `root/gates.lock` digest update, i.e. a change that needs the two signed reviewers an R2 change requires. **Not** the author of a PR, not the verdict job, not a workflow expression. The list is data, not code, and it is data inside the one file the gate already refuses to read from the PR.
- **The claim is "a main-tree required check proves this phase".** This ADR therefore *also* decides what that check is, because the profile field alone would be an unbacked claim:

| Phase | Required job (a required status check on `main`) | In it now? |
|---|---|---|
| `static` | `ci / test` step `Compile` — `python3 -m compileall -q src` (`.github/workflows/ci.yml:29-30`) | **Yes** (same command as the phase). |
| `docs` | `ci / test` step `Schema tests` — `PYTHONPATH=src python3 -m unittest discover -s tests -v` (`ci.yml:45-46`) | **Unproven — the step must be made explicit.** See caveat 1. |

Two caveats that keep this honest, both stated rather than papered over:

1. **Do not assume the `discover` step covers `test_schemas`; make it explicit.** The `docs` phase is `make validate` = `python3 -m unittest tests.test_schemas -v` (`Makefile:38-40`). The `Schema tests` step runs `discover -s tests`, which *should* include `tests/test_schemas.py`, but two facts prevent me from claiming it as observed evidence:
   - `unittest.discover` uses `pattern="test*.py"`, so it also collects `tests/helpers.py`. Measured on this tree: `build_manifest("tests")` → `files: 152`, `ids: 2882`, and `helpers` is among them as `helpers.test_evidence` (`helpers.py:211` is a module-level helper function that merely starts with `test_`). Whether the subprocess then reports it as an `unexpected_id` (and fails closed via `map_trusted_tests`, `verification_report.py:133-141`) was **not** established here; the discovery attempt itself could not be run under `python -I` (cwd is dropped from `sys.path`). **待验证.**
   - The step name says `Schema tests` while the command says `discover -s tests`: if the discover run does fail on `helpers.py`, this step has never actually passed and `docs` was never covered at all.
   The implementing PR must therefore satisfy `docs` with something a reader can see in `ci.yml` — an explicit `PYTHONPATH=src python3 -m unittest tests.test_schemas -v` step (the phase command, run against the PR head) — and then rename the existing step to what it runs. "The full suite also ran somewhere" is not the claim; "this named step runs the phase command and is required" is.
2. `static` in the profile is `compileall src`; `ci.yml:30` runs exactly that. It does **not** run `ruff`/`mypy` (`Makefile:51-61`), so `static` does not mean "lint clean". Nobody should later widen the profile's `static` command and assume CI follows — it would not, and that is a new ADR, not an edit to this field.

The **required** status matters: a job that runs the same command but is not required is not evidence. `.github/workflows/ci.yml:4` — `on: pull_request` — and `:5-6` (`push: branches: [main]`) are the only triggers, so the same workflow also runs on `main` after merge; the PR-time run is the one that observes the subject. Its "required" status lives in the GitHub branch-protection ruleset, not in the tree; the ADR cannot prove it from here and does not claim to (see "Open items" §1).

### D4 — C0 is untouched

`verification.py:166-170` returns before the risks lookup:

```python
if risk == "C0":
    return Plan(cadence, risk, selected, (), (), True, "C0 requires root approval")
```

`required=()`, `blocked=True`, no `externally_satisfied` read. Measured: `C0 | required=() passed=False blocked=True`. `verdict.yml:546-548` (`case "$RISK"` → `C0)`) and `:775-787` (`Bind the verification report to the permit`: `R0` exits 0, `C0` exits 0 before any report is required) also do not consult the profile's risk set. **D2 changes nothing on the C0 path**, and any implementation that moves the C0 early return (e.g. to "look up risks first") is out of scope for this ADR.

### D5 — R0 is the same decision, one level deeper

Measured: `R0 | required=('docs',) missing=['docs'] passed=False`. But R0 is not only missing a phase result — **`verdict.yml:257`/`:317`/`:428`/`:690` build, upload, download and sign the verification report only when `risk ∈ {R1,R2,R3}`**:

```yaml
if: steps.verify_inputs.outputs.risk == 'R1' || steps.verify_inputs.outputs.risk == 'R2' || steps.verify_inputs.outputs.risk == 'R3'
```

So an R0 PR gets no `verification.json` at all. `verdict.yml:775-787` then handles `R0` with `exit 0` in the merge job, which is correct *only if* the R0 evidence path is the `ci / test` job (D3's table). **Decision: yes, same decision, and R0's `docs` is the exact same coverage claim as R2's `docs`.** The implementing PR must either (a) extend the `if:` to include `R0` and let the report build with `externally_satisfied` covering `docs`, or (b) keep the current shape and make the R0 admission depend on the required `ci / test` job rather than on an absent report. Both are consistent with D2/D3; the ADR prefers **(a)**, because it removes the special case in the workflow instead of adding a second one. This ADR does **not** decide that the R0 *merge* may proceed on CI alone — see ADR 0005 and Open items §2.

Concretely: with `externally_satisfied:["static","docs"]`, the expected outcome is `R0 passed=True`, `R1 passed=True`, `R2 passed=True`, `R3 passed=False blocked=True` **while the ceiling is R2** — exactly the matrix the ticket measured, now reached by subtracting the externally satisfied set instead of by adding fake phase results to the workflow.

### D6 — failures still fail closed

Removing a phase from the *authority* set does not remove it from the *observed* set. Per `verification.py:213-228`, a phase that is `selected` and *did* run and failed is still pushed to `failed`; only "required but not supplied" moves to advisory. Measured: with all phases supplied and `tests` failing, `R1/R2/R3 all passed=False`. Under D2 the same holds — `tests` is always in authority, so a red trusted suite is red on every risk. The delegated phases are covered by `ci / test` (D3), which is a **required** check; if it fails, the PR cannot merge even if `change-harness/verdict` is green. That layering — verdict green because it does not own static/docs, merge impossible because CI does — is the intended shape and the reason D3's second caveat ("required, not just present") is load-bearing.

### D7 — schema impact

`spec/v0.1/verification-profile.schema.json` has `"additionalProperties": false` at the root (line 9). Any profile carrying `externally_satisfied` fails every consumer's `assert_valid` (and #554/#553-era profile copies would too) until the schema declares it:

```json
"externally_satisfied": {
  "type": "array",
  "default": [],
  "items": {"type": "string", "minLength": 1}
}
```

`spec/**` is R3 (`policies/change-harness.policy.json:17`), so the schema change and the `verification.py` change must land **together in one R3 PR**. Landing the code first and the schema second would make every consumer profile with the field fail to parse *and* every profile without it parse fine, i.e. a silent split; a `spec`-only change is inert. `tests/test_schemas.py:443-503` already asserts valid/invalid documents for this schema and must gain the positive case (`externally_satisfied: ["docs"]` valid; `externally_satisfied: ["tests"]` rejected by the loader, not the JSON schema — the schema cannot express "not tests" cleanly as a `const`-free array, so the *loader* owns that rule; see D2.2). The report schema (`change-harness/verification-report/v0.1`) gains `externally_satisfied: []` — additive, defaulted, so old reports without it still load.

## ADR 0005's "R2/R3 remain closed until proven in a live canary"

ADR 0005:45 says: *"R2/R3 remain closed until their prerequisites are proven in a live canary."* The present state is that R2 is **open** (`autonomy_ceiling: "R2"`, `profiles/change-harness.json`) and an R3 PR exists (#553) even though R3 was, at this baseline, still ceiling-blocked (`R3 blocked=True reason=risk R3 exceeds autonomy ceiling R2`).

**Decision: D2 is not a substitute for the canary, and cannot be offered as one.** They answer different questions:

- The canary asks: *does the R2 admission path (two signed reviewers + hidden tests + runtime evidence) survive contact with real concurrent PRs?*
- D2 asks: *when the verdict refuses to run `static`/`docs`, does a main-tree required check prove them?*

An `externally_satisfied` field that made R2 merge-able for the first time would be a *dogfooding* canary at best — one repository, one author pattern, four queued PRs. That is weaker than what ADR 0005 meant. So: **D2 makes the gate *correct* for R2-type changes at the existing R2 ceiling; it does not license raising the ceiling and it does not count as the canary.** If anyone proposes to read "R2 changes now merge" as "R2 admitted", it must still clear ADR 0005 separately, and #553's action was to raise the ceiling `R2 -> R3` (`999ed6d`, commit message: `autonomy_ceiling R2 -> R3`) — which is exactly the class of change ADR 0022 warns about ("do not gate the ruler", i.e. do not let a PR loosen the constraint that judges it). This ADR does **not** re-litigate `999ed6d`; it only records that at `92aba10` the ceiling is R2, that `999ed6d` is unreachable from this baseline, and that if it lands, this ADR's D2 still holds unchanged (R3 `required` is the same triple; the subtraction is the same).

## Consequences

**Positive.**
- R0/R2 stop being structurally impossible. The four queued PRs (#554/#553/#552/#516) get the same three-line verdict regression replaced by a real answer.
- The trust boundary is explicit: the verdict never runs subject code; the profile *says* which phases a main-tree required job owns.
- `profile_digest` now changes when the delegation set changes, so a signed report cannot outlive the profile that produced it.

**Costs / risks.**
1. **The delegation set is a policy decision, and it is one word wide.** A reviewer approving `profiles/**` is approving a claim about a CI job elsewhere in the tree. The ADR's mitigation is the coverage table in D3 and the "required, not just present" caveat; it is not a proof. This is the same trade ADR 0016 accepted for `external_tests` — data that a PR cannot edit says which tests the gate does not judge.
2. **Field name.** `externally_satisfied` is chosen to mirror `external_tests` (`spec/v0.1/verification-profile.schema.json:26-40`, `docs/design/verification-profile.md:195-260`). A name that sounds like "excluded from verification" would invite exactly the misuse D2.2 forbids; this one names *where* the phase is satisfied, not *whether* it matters.
3. **`docs` has no *visible* covering step today.** The `Schema tests` step runs `discover -s tests`, which is not the phase command and may not even run (`tests/helpers.py` is collected by `test*.py`). Until the implementing PR adds an explicit `unittest tests.test_schemas` step, `externally_satisfied: ["docs"]` would be an unbacked claim. This is the one cost that cannot be paid in the profile file; it must be paid in `ci.yml`.

## Alternatives considered and rejected

- **A. Supply every required phase from `verdict.yml` by running the profile command against the PR tree.** Rejected in D1: executes subject code in the gate; blurs no-key/key holders; opens "PR selects its own gate" for R2 changes to `.github/**`/`profiles/**`.
- **B′. Make R2/R3's required set `["tests"]` in the profile.** Rejected: it *is* `ce51686`'s R1 shortcut applied to R2/R3 by hand. It removes the requirement instead of paying for it, and `docs/design/verification-profile.md:178-182` says the stronger set is deliberate. D2 keeps the requirement and moves only the *evidence source*.
- **C. Have the verdict job assert `ci` is green and cite that check-run as the phase result.** Rejected as the primary mechanism: the verdict would then read a check status produced by a *different* workflow on the same SHA, which is a trust hop the ticket already flags ("同一条 SHA、同一个 job 结果可被引用 — 这个证据我还没拿到"). D3's required-check layering gets the same guarantee with no extra cross-workflow binding, because GitHub itself refuses the merge.
- **D. Leave `docs` to `make validate` inside `verdict.yml` only.** Rejected for the same reason as A, narrower.

## What the implementing PR must contain (verification)

1. `verification.py`: `externally_satisfied` parsed in `load_profile` (D2.2 two ValueErrors), `authority` computed in `plan()` or a helper, `evaluate()` uses it, report gains `externally_satisfied: [...]`.
2. `verification_report.py`: `validate_report` iterates the same authority helper (`:162-166`); `profile_digest` (`:24-48`) includes the new field.
3. `spec/v0.1/verification-profile.schema.json`: `externally_satisfied` declared (D7), and the report schema gains the additive field.
4. `profiles/change-harness.json`: `"externally_satisfied": ["static","docs"]`; **`root/gates.lock` `gate_scripts_digest` recomputed** (`check_trust_policy.py:116`).
5. `ci.yml`: add a step that runs the `docs` phase command itself — `PYTHONPATH=src python3 -m unittest tests.test_schemas -v` — and rename the existing `Schema tests` step to what it actually runs. The `externally_satisfied` entry for `docs` is only true once that step exists and is required (D3 caveat 1).
6. Tests: shipped-profile assertion `"tests" not in externally_satisfied`; `externally_satisfied ⊆ phases`; unknown phase rejected; digest changes when the field changes; four-risk matrix exactly `R0 True / R1 True / R2 True / R3 blocked (ceiling)`; imported failing `--phase-result` still imports a non-authorizing report (`authorizes_merge: False`).
7. `docs/design/verification-profile.md`: the `externally_satisfied` section, with the D3 coverage table.

## Open items (honestly unresolved at this baseline)

1. **Is `ci / test` a *required* check on `main`?** Not provable from the tree. `ci.yml:4` proves it runs on `pull_request`; the ruleset that makes it required is settings, not code. D3 depends on it; if it is not required, the `docs`/`static` delegation is unsound and must revert to Option A. **Verify in the ruleset before approving the PR.**
2. **Does ADR 0005's canary gate R0's merge path?** D5(a) makes R0 depend on `ci / test` for `docs`; whether an R0 change may auto-merge on that alone is ADR 0005's question, not this one.
3. **`verdict.yml` `if:` triplication** — `:257`, `:317`, `:428`, `:690` repeat the same three-risk test; D5(a) adds `R0` to all four. The implementing PR should replace them with one `needs.test.outputs.has_report` output so the set is defined once.
4. **`999ed6d` (R3 ceiling + `CEILINGS` gains C0)** is not reachable from `92aba10`. This ADR is written against R2; if `999ed6d` lands first, D2's matrix becomes `R0 True / R1 True / R2 True / R3 True`, which is *more* red-to-green movement than ADR 0005 permits without its canary. Re-read ADR 0005 §"R2/R3 remain closed" before merging either.
5. **`actions/checkout` is pinned identically at four sites** (`verdict.yml:87`, `:141`, `:338`, `:722`) — the same `ref: main` in each job. That is what makes Fact 2 true everywhere; if any future job checks out the PR head, the profile stops being main-owned for that job and D3's reasoning must be re-done.
6. **Does `discover -s tests` actually run?** `tests/helpers.py` is collected by `unittest`'s default `test*.py` pattern (measured: `build_manifest("tests")` → `files: 152`, ids include `helpers.test_evidence`; `helpers.py:211`). If the discover run turns that into a collected module, either the trusted gate rejects it as `unexpected_ids` or `ci / test`'s `Schema tests` step has been failing. **Neither was measured here** (`python -I` drops cwd from `sys.path`, so a local `discover` could not be run). 待验证. Whoever implements D3 will hit this in `ci.yml` first and should record the answer.
