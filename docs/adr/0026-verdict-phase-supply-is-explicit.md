# ADR 0026 — `static` is not "already produced by the same job"; the verdict never ran it

> **Renumbered alias (2026-12-11):** this ADR was formerly `0024-rev-1`.
> It remains an amendment of ADR 0024; the alias/renumber decision in ADR 0040
> is now applied.

- Status: Accepted (as an amendment of an Accepted ADR 0024), 2026-12-04; renumbered from `0024-rev-1` to `0026` on 2026-12-11 — partially implemented; D8.3/D8.4 open. See "Verification against 413b09e" at the end for what shipped and what did not.
- Amends: ADR 0024
- Former id: `0024-rev-1`; renumbered to `0026` by ADR 0040.
- Date: 2026-12-04 (04:37 first draft; 04:56 adds D8.6 R0 exception + ruleset evidence + line-number corrections; re-verified against `413b09e` after #556/#557/#558 landed)
- Supersedes: none — this file **amends** `0024-verdict-phase-supply-is-explicit.md` in place per D8; ADR 0024 is not withdrawn.
- Related: ADR 0024 (D2/D3), ADR 0005 (human-minimal operating policy), ADR 0002 (agent-native authority: "opening R1-R3 requires … independent test evidence"), ADR 0016 (structural skips), ADR 0022 (do not gate the ruler), issue ticket `2026-12-04-r96-p0-verdict-phase-supply`, PR #556 / #557 / #558 (all landed)
- Baseline: first measured against `92aba10` (2026-12-04 04:48). **Re-verified against `main` at `413b09e`** (#558), which carries #556 `fcd75c3`, #557 `d2bc887`, #558 `413b09e`. Every claim that was true only at 92aba10 is marked as such; the shipped state is stated explicitly with the command that measured it.
- Scope: `docs/**` only (this file). The changes it argues for land in `profiles/**`, `.github/**`, `spec/**`, `src/change_harness/verification.py` — R2/R3 per `policies/change-harness.policy.json`.

## The question

ADR 0024's **D2** says:

> `static` is not externally satisfied — it must remain in authority, because the `compileall` in the same job already produces it.

That sentence was wrong, and it is the premise this revision corrects. The "wrongness" is **now historical**: #556 landed `externally_satisfied` at `fcd75c3`, so `static`/`docs` can in fact be declared supplied elsewhere. What the shipped code does instead is narrower and different from what D8.2 below proposes — the shipped field is an **array with `maxItems: 1`**, and the shipped profile delegates **`docs` only**. See "Verification against 413b09e".

## Fact 0 — what ADR 0024 actually says, so nobody argues with a straw man

ADR 0024 as written on disk does **not** contain the sentence quoted in the ticket. Measured, whole file, `Select-String` for `same job` and for `不得`/`cannot be externally satisfied`:

```
Select-String docs\adr\0024-verdict-phase-supply-is-explicit.md -Pattern "same job"
(no output)
```

What ADR 0024 says instead is stronger and much more specific — D3's coverage table:

| Phase | Required job | In it now? |
|---|---|---|
| `static` | `ci / test` step `Compile` — `python3 -m compileall -q src` (`ci.yml:29-30`) | **Yes** (same command as the phase) |
| `docs` | `ci / test` step `Schema tests` — `discover -s tests` (`ci.yml:45-46`) | **Unproven — must be made explicit** |

and `What the implementing PR must contain` item 4:

> `profiles/change-harness.json`: `"externally_satisfied": ["static","docs"]`

So 0024 already chose **Option B** and already put `static` in the delegated set. The ticket's premise — "D2 says `static` must not be declared external *because compileall in the same job produced it*" — describes a version of D2 that is not on disk. The likely source of the confusion is that `verdict.yml:288` and `docs/design/verification/verification-profile.md` "R1 tests-only boundary" both contain the phrase *"Static and docs remain separate CI/R0 checks"*, which reads like "produced elsewhere" while omitting the word *required*.

**Therefore the disagreement is not A-vs-B.** It is a single, narrower question, stated in Fact 1.

## Fact 1 — the real defect: a claim with no verifier

Every remaining hole is the same shape. The gate does not verify the *coverage claim* that makes `externally_satisfied` sound:

1. **Who checks that `ci / test` is a required check?** Nobody in the gate. **Resolved outside the tree 2026-12-04:** it is required (see D8.4 and open item 1). The gate still does not read branch protection — D8.4's design choice.
2. **Who checks that the step still runs the phase command?** Nobody, as of `413b09e` — D8.3's tree-level invariant was **not** implemented (measured: `git grep -n compileall -- tests/` finds only fixtures/consumer bootstrap strings; no test parses `ci.yml` and asserts the step contains the profile command). The narrowing attack described below is still open. See "Verification against 413b09e".
3. **`docs` never got its explicit step.** **Verified against 413b09e:** still no explicit `unittest tests.test_schemas` step; `ci.yml:45-46` is still `Schema tests` → `discover -s tests`. But #556 shipped the `docs` delegation anyway, arguing in the schema docstring that "`discover -s tests` runs a superset of `make validate`". So the delegation is **live** while the covering step is still the implicit discover run.

The verified state of the four facts in the ticket (first measured on `92aba10`; the 413b09e column was re-checked for this revision):

| Claim | Verdict | Evidence |
|---|---|---|
| Four jobs checkout `ref: main` | confirmed, still true at 413b09e | `verdict.yml:89,143,340,724` |
| No `--phase-result` anywhere | confirmed, still true at 413b09e | `Select-String -SimpleMatch` → 0 hit |
| No `compileall` anywhere in `verdict.yml` | confirmed, still true at 413b09e | `Select-String -SimpleMatch` → 0 hit |
| `compileall` does run, but in `ci.yml` | confirmed | `ci.yml:29-30` step `Compile` |
| `docs` is covered by a real run | unresolved | `ci.yml:46` is `discover -s tests`, not the phase command; the shipped schema now *claims* discover is a superset — not verified from a CI log |
| `ci / test` is a required check | **confirmed 2026-12-04** | ruleset `main protection`: required = `test` / `test-311` / `ledger-integrity` (measured outside the tree) |

That last row decides B's soundness, and it is the one that cannot be read from a repository clone — it was answered from the repository ruleset on 2026-12-04.

## Implementation status (2026-12-11)

- D8.3 practical coverage is covered by the #561 collection test; D8.4 remains
  open. Test paths moved with the tier migration; old paths are historical.

## Decision

### D8 — answer to the ticket's A/B/C: **B, hardened** — not plain B

Plain B is "profile says `externally_satisfied: ["static","docs"]`, schema maxItems 1→2, done." That is *already* what ADR 0024 proposed, and it is unsound on its own for the reason in Fact 1: it delegates coverage to a job whose required-ness and command no consumer verifies. I take B, and I add the four things that turn the claim from an assertion into something a machine re-checks.

#### D8.1 `static` stays delegated; it does not join authority

**Shipped state (413b09e) diverges:** `static` was **not** delegated. The shipped profile delegates `docs` only (`externally_satisfied = ["docs"]`, measured via `py -3 -c "...print('ext=',d.get('externally_satisfied'))"` → `ext= ['docs']`), and `R0` was widened to `["static","docs"]` so that `static` remains a local (locally-supplied) phase on every risk. So the D8.1 decision below is **not** what shipped; the shipped choice is "delegate `docs`, keep `static` local". The reasoning below remains the argument for why `static` *could* be delegated; the code took the narrower option.

`static` = `python3 -m compileall -q src`. It is a pure syntax/bytecode compile; it is already run on the PR tree by `ci.yml:30`; running it again inside the verdict would prove nothing new about the subject. Keeping it out of authority costs the gate nothing — **provided D8.2–D8.4 hold**, which is the difference from plain B.

#### D8.2 `externally_satisfied` is a mapping, not a bare list (supersedes D2's shape)

**Shipped state (413b09e) rejects this shape:** the final schema is an **array of strings with `maxItems: 1`**, not an object of `{job, step}` pointers. `spec/admission/schemas/verification-profile.schema.json` declares `externally_satisfied` as `{"type":"array","default":[],"items":{"type":"string",...,"not":{"const":"tests"}},"allOf":[{"type":"array","maxItems":1}]}`. The loader (`verification.py:82`, `externally_satisfied: tuple[str, ...] = ()`) parses a tuple of names. The pointer form proposed below was **not adopted** — the implementation kept the 0024 D2 named-list but bounded it to one. This is recorded, not relitigated: the code is merged and reviewed, and this ADR defers to it.

The proposed (unshipped) object form, kept for the record:

> `spec/admission/schemas/verification-profile.schema.json` declares an object whose values have `required: ["job","step"]` and `additionalProperties: false`. This replaces D7's array form. `tests/test_schemas.py` gains valid/invalid cases; the old array form is refused by the loader (fail closed, not migrate-and-guess), so no half-shape profile can load.

Semantics that **did** ship: `authority = required − externally_satisfied`; `tests` can never be delegated; `evaluate()`/`validate_report` subtract the same set; `profile_digest` includes it.

```json
"externally_satisfied": {
  "static": {"job": "ci / test", "step": "Compile"},
  "docs":   {"job": "ci / test", "step": "Schema tests (explicit)"}
}
```

- The reviewer approving the `profiles/**` R2 change is no longer approving a bare word; they are approving a *pointer to a named job and step*. The pointer is machine-checkable (D8.3) and human-auditable in one line.
- Schema: **proposed** an object whose values have `required: ["job","step"]` and `additionalProperties: false` (not shipped; see above). `tests/test_schemas.py` gains valid/invalid cases (shipped coverage now lives in `tests/test_verification_externally_satisfied.py`).
- Semantics (shipped): `authority = required − externally_satisfied`; `tests` can never be delegated; `evaluate()`/`validate_report` subtract the same set; `profile_digest` includes it.

#### D8.3 A tree-level invariant so narrowing CI cannot silently green the verdict

**Shipped state (413b09e): not implemented.** No test parses `ci.yml` and asserts a step's `run:` contains the profile command. Measured: `git grep -n compileall -- tests/` returns only fixtures and consumer-bootstrap strings, none of which relate `ci.yml` to `profiles/change-harness.json`. So the invariant below is a **proposal that did not land**, and the narrowing attack it addresses is still open. This is the single biggest gap between this revision and the shipped code.

Proposed invariant:

> For each `(phase, {job, step})` in the shipped profile's `externally_satisfied`: parse `.github/workflows/ci.yml`, find the named job and step, and assert the step's `run:` **contains the profile's `phases[phase].command` verbatim** (modulo the `PYTHONPATH=src ` prefix).

Consequences that matter:

- **`static` today** — moot: `static` is no longer delegated (D8.1 shipped-state note). The `Compile` step still runs `python3 -m compileall -q src` (`ci.yml:29-30`).
- **`docs` today** — the shipped delegation rests on `discover -s tests` (`ci.yml:45-46`) being a superset of `make validate`; the explicit `tests.test_schemas` step was **not** added. D8.3's invariant, if it were implemented, would not even pass for `docs`, because the step's `run:` (`discover -s tests`) does not contain the phase command (`make validate`). So D8.3 as written could not be the check for the shipped `docs` delegation; it would need a different rule ("the step runs a superset of the phase command"), which cannot be decided by string containment.
- The test lives in `tests/**`, which is trusted-test material; a change to it is a change to the gate's own evidence and lands at R2 with the profile change.

#### D8.4 The "required" premise: answered from the ruleset (measured), and still not read by the gate

ADR 0024 left "is `ci / test` required?" as an open item that approving reviewers had to remember. **It is now answered yes, measured outside the tree.** The repository ruleset `main protection` lists `required_status_checks = test / test-311 / ledger-integrity` (r100, 2026-12-04). So the delegation premise D8.1 rests on is true. Open item 1 is closed. Two things that follow:

- **`evidence` and `shadow` are not required.** Only `test`, `test-311`, `ledger-integrity`. That is a fact about the repository, not about the profile; do not let any future text imply a broader required set.
- **The gate still does not read branch protection, and (as shipped) does not read the `ci` conclusion either.** **Verified against 413b09e:** the D8.4 construction below ("verdict refuses to publish green unless `ci` concluded success") was **not implemented**; the verdict has no `checks`-read step. So the `docs` delegation currently rests on the ruleset being unchanged, with no in-tree guard.

Two ways to make the coverage claim self-checking, and the decision here is the second:

- **Rejected: the gate reads branch protection via API.** ADR 0022's reasoning applies — a gate fetching its own preconditions at run time is a trust hop on an API response and an installation with `administration: read`, and it fails open on 404 (which is what we measured from a clone). It also makes the verdict's answer depend on settings nobody diffs.
- **Chosen: the requirement is a repository property that every merge already satisfies, so make the `verdict` check's own green depend on the CI conclusion without reading it.** Concretely: the `verdict` check is the *only* merge authority (D1), and `merge_pr.mjs` already refuses to merge a non-success verdict. Making `ci / test` a required check is then a **belt**, not the belt. The necessary guarantee is: **the verdict job refuses to publish a green verdict for a SHA whose `ci` run on that same SHA has not concluded `success`.** That is a `checks` read on the subject SHA — data the verdict already fetches for `verify :: Resolve PR authorization` (`verdict.yml:362`), so no new permission and no new trust hop. It is the "cross-workflow binding" Objection C in 0024 raised; here it is used only as a **fail-closed prerequisite for publishing**, not as a phase result, so it does not import subject code and does not create an authority the profile would need to mirror.
  - If the `checks` read is unavailable/fails → the verdict is **not published** (fail closed). That is the correct behavior for a missing precondition.
  - **Shipped state (413b09e): this pre-publish gate was NOT implemented.** `verdict.yml` has only `checks: write` permissions (`:50`, `:336`) and no step that reads the `ci` conclusion on the subject SHA (measured: `git grep conclusion` for a `ci` binding → 0 hits). So the "belt" is absent: the verdict's green does **not** today depend on `ci`'s conclusion. The `docs`/`static` delegation therefore rests only on the ruleset measurement, not on construction.
  - This makes the branch-protection setting **redundant at merge time**. We then do not need to verify it in the ruleset for the verdict to be sound; the target design still needs the repository setting that `verdict` is required, but that setting is **not live**: the live ruleset requires only `test`, `test-311`, and `ledger-integrity`. Adding `verdict` to the ruleset remains target/pending. **Open item 1 of ADR 0024 is closed by measurement (above) AND by construction (this paragraph).** The residual risk — someone drops `test` from the ruleset or deletes the `ci` workflow from `main` — is covered by D8.3's invariant (the profile would be pointing at a job that does not exist → test red) and by `root/gates.lock` digesting `ci.yml`.

This is the one place where this revision meaningfully *adds* behavior relative to ADR 0024, and it is what makes plain-B acceptable. Without it, B is "trust a setting you cannot see."

#### D8.5 R0 and the "verify-only" trigger — the four stuck PRs cannot reach the gate at all

**Verified against 413b09e: the trigger is unchanged** — `verdict.yml:4-6` is still `workflow_run` on `evidence`, not `pull_request`, and the R0/`if:` shape is unchanged. What changed is the outcome: all four PRs (#553→#557, #554→#558, #555 merged into #556, #556→`fcd75c3`) have landed, so the "stuck" state below is historical. The structural observation — a docs-only R0 PR never gets a verdict report — still holds for any future R0 PR.

Independent of `static`, and worth recording because it is why #553–#556 are *green-then-red* rather than *red*:

`verdict.yml:4-6` is `on: workflow_run: workflows: ["evidence"], types: [completed]`, and the whole file is gated on `workflow_run.conclusion == 'success' && pull_requests[0].number != ''` (`verdict.yml:77-79`). **`verdict` is not triggered by `pull_request`.** So `externally_satisfied` alone changes nothing for a docs-only PR (#554/#555/#556 class): they never run `verdict` at all, and R0, if a verdict run happens at all, is admitted by the `merge` job's `R0` branch — `if [ "$RISK" = "R0" ]; then exit 0` (`verdict.yml:776-777`), which reads `risk_class` out of a **permit** that the `verify` job only issues for R1/R2/R3 (`case "$RISK" in R1|R2|R3) … ;; C0) ;; *) refuse ;; esac`, `verdict.yml:528-553`). So an R0 change has no report; the question "why are four PRs stuck on `change-harness/verdict`" therefore has an earlier node than phase supply: **the check is red on commits where the workflow resolved to `main` and did nothing or resolved to a superseded `evidence` run.** That is the self-reference problem, and it is D9.

#### D8.6 R0 is exempt from the "nothing would be verified" refusal — and that exemption is not a hole

**Shipped state (413b09e): this carve-out was NOT added, and it turned out not to be needed.** The shipped profile avoids the problem by widening `R0` to `["static","docs"]` so `static` remains local, i.e. R0's required set is **not** fully external. Measured:

```
R0 = ('static','docs')  externally_satisfied = ('docs',)
load_profile('profiles/change-harness.json') -> OK
plan(profile,'verify','R0') -> required=('static','docs') blocked=False missing=()
evaluate(..., {'static': pass}) -> passed=True  externally_satisfied=['docs']
```

So the guard's "required set fully external" arm (`verification.py:139-143`, `if names and not (set(names) - external)`) never fires for R0 because `static` is not external. The "R0 must load with `R0=['docs']` fully external" scenario below is **now hypothetical** — the mainline shape it was written against no longer exists. The carve-out discussion is preserved for the record; it is not part of the shipped design.

Historical construction (against the 92aba10 `R0=['docs']` shape), kept for context:

```
externally_satisfied = {"static": {...}, "docs": {...}}  ->  LOAD FAIL
  ValueError: risk R0 requires only externally_satisfied phases ['docs']: nothing would be verified
```

Two measured facts make that message appear, and neither is a defect in the guard's *intent*:

1. **Mainline `R0` is `["docs"]`** (`git show 92aba10:profiles/change-harness.json`). #555's guard lives in `VerificationProfile.__post_init__` (`src/change_harness/verification.py` on that branch, the `if names and not (set(names) - external)` arm). With `docs` declared external, R0's entire required set is external, so the arm fires.
2. **R0 never reaches `evaluate()`.** The report step is gated on the three risks that build a report:

   `verdict.yml:256-257`
   ```
   256:  - name: Build the R1 verification report
   257:    if: steps.verify_inputs.outputs.risk == 'R1' || steps.verify_inputs.outputs.risk == 'R2' || steps.verify_inputs.outputs.risk == 'R3'
   ```

   R0's exit is in the merge job, off the permit:

   `verdict.yml:776-777`
   ```
     776:  if [ "$RISK" = "R0" ]; then
     777:    exit 0
   ```

   and the permit that step reads is only issued on the `R1|R2|R3` path — every other risk is refused before evidence is computed (`verdict.yml:528-553`):

   ```
   528:  case "$RISK" in
   529:    R1|R2|R3)
   ...
   547:    C0)
   548:      ;;
   549:    *)
   550:      echo "risk '$RISK' has no evidence path in verdict.yml; refusing" >&2
   551:      exit 1
   552:      ;;
   553:  esac
   ```

   So **R0's authority is never a phase result**; it is the permit path plus the `exit 0` merge branch (which only exists because the class carries no evidence obligations). The guard's premise — "`evaluate()` would compute an empty authority set and `passed: true` with no evidence" — is simply false for R0, twice over: `evaluate()` is not called for R0, and if it *were* called on an R0 profile with `externally_satisfied=['docs']`, the current code does not produce an empty-authority pass, it **fails closed** (`passed: false`, `missing: ['docs']`, `authorizes_merge: false`) because the external set is subtracted from `missing`. The dangerous shape the guard was written for is the *report-building* risks.

**Decision.** The guard applies to risks that build a report. R0 is excluded from the "required set fully external" refusal:

- **R1/R2/R3: unchanged, still refused.** If `R2 = ["static","docs","tests"]` and two of those are external while `tests` is not, that is fine (a real authority remains). If every required phase of an R2/R3 is external, the profile is refused — that is the hole #555 closed and it stays closed. `tests` remains non-delegatable regardless (the `NEVER_EXTERNAL` arm, unchanged).
- **R0: loads.** A profile that delegates `docs`/`static` for R0 loads even though R0's required set is then fully external. This is not a weakening of the merge authority: R0's merge is decided by `verdict.yml:776-777`, not by a report.
- **An empty required set stays refused when a delegation claim is present** (the `not names and external` arm) — that is a self-contradicting profile, not an R0 carve-out.

**Why this is not a loophole, stated plainly.** The only thing the exemption buys is that a risk which *does not consult phase results* may declare its phases supplied elsewhere. It does not buy an R2/R3 pass: those risks still need a report, a report is only built when `verdict.yml:257` is true, and the report's `passed` requires every required-but-not-external phase to have a passing result. The exemption is scoped by the same condition that scopes the risk's authority — **if the scope were widened to R1-R3, that would be the vulnerability**, and the test below exists to prevent exactly that.

**Tests the implementing PR must add** (the #555 guard had **zero** coverage at 92aba10 — `git grep "nothing would be verified" -- tests/` on `origin/fix/profile-phase-supply-declared` exited 1; **at 413b09e it is covered**, see the note after the table):

| # | Shape | Expected |
|---|---|---|
| P1 | `R2 = ["static","docs"]`, both external | **refused** (`nothing would be verified`) |
| P2 | `R3 = ["static","docs"]`, both external | **refused** |
| P3 | `R2 = ["static","docs","tests"]`, `static`+`docs` external | **loads**; `evaluate` on a tests-pass result → `passed: true`; on tests-fail → `passed: false` |
| P4 | mainline shape: `R0 = ["docs"]`, `docs` external | **loads** (D8.6 carve-out) — *moot: shipped R0 is `["static","docs"]`* |
| P5 | `R1 = []` or `R0 = []` with a non-empty `externally_satisfied` | **refused** (self-contradiction, unchanged) |
| P6 | any risk listing `tests` in `externally_satisfied` | **refused** (unchanged) |

**Verified against 413b09e:** the guard now has coverage — `tests/test_verification_externally_satisfied.py` includes `test_a_risk_fully_delegated_away_is_refused_at_load` (P1/P2 shape), `test_an_empty_required_set_plus_a_declaration_is_refused` (P5), `test_declaring_tests_external_is_refused_at_load` (P6), `test_a_risk_with_remaining_local_phases_is_allowed`, and `test_the_shipped_profile_keeps_a_local_phase_for_every_risk`. P4 is untested because `R0=["docs"]` is no longer the shipped shape. So the "zero coverage" claim below is historical: the guard now has tests, but the tested behaviour is the **shipped** one (no carve-out, R0 kept local), not the carve-out this section argues for. The old 92aba10 claim, for the record:

**Consistency note for D9's bootstrap path — superseded by what shipped.** The original ordering was: #555 (+D8.6 + P1-P6) → #554 rebase → #556 closed as covered. **The actual sequence was different:** #556 landed as `fcd75c3` (loader + `docs` delegation, with `R0` widened to `["static","docs"]` so no carve-out was needed), #553 landed as #557 `d2bc887` (`CEILINGS` gains `C0`), and #554 landed as #558 `413b09e` (evidence follows pins). #555's guard was merged inside #556. So no `profiles/**` rebootstrapping was blocked by this ADR — the circularity D9 warns about never had to be paid because each change landed as a small reviewable PR against a main that already contained its premise.

### D9 — verdict.yml reading `main`'s profile is its own ADR; but not for the reason the ticket suggests

The ticket asks: *"should the self-reference be its own ADR?"* **Yes — but the ADR is about the *loader*, and the framing "verdict.yml reads main" is half-right and the wrong half is load-bearing.**

- **Right half:** the profile is read from `main` (`verdict.yml:89`). That is *deliberate* and *correct*: if the profile were read from the PR tree, any R2 PR could re-declare its own required set (lower `externally_satisfied` requirements, or move itself to R1) and the gate would grade itself. That is ADR 0022 and it must not change. 0024 Fact 2 says this already.
- **Wrong half:** therefore "a PR that edits `profiles/**` can never turn its own verdict green" is not a bug to fix; it is the invariant *working*. The fix for those PRs is not a PR-level patch — it is that the profile change lands on `main` first, through a path that does not need the verdict it is editing. **That path did not exist at 92aba10.** `workflow_run(on: evidence) → verdict → merge_pr.mjs` is the only merge path for `main`, and it reads `main`'s profile — so a change to the profile is circular by construction: it can only land if `main` already contains it. #553 (`autonomy_ceiling R2→R3`) was exactly at this wall.
- **What happened instead (verified at 413b09e):** #553/#554/#556 all landed as ordinary PRs. The circularity was not paid by a bootstrap path; it was paid by the changes being small enough to land against a `main` that already contained their premise (the loader shipped in #556 first, then the ceiling in #557, then the evidence fix in #558). #553 is closed via #557. So D9's "write 0025 before #553 is retried" did not happen: **`docs/adr/0025-verdict-bootstrap-path.md` does not exist** (`Test-Path` → `False`). The circularity remains a latent structural issue for any *future* change to `profiles/**` that needs a verdict it is itself editing.

So the separate ADR must decide, and only one of these is acceptable:

1. **Bootstrap path (preferred):** a named, narrow, human-root-authorized merge path for `profiles/**` / `root/gates.lock` / `.github/workflows/verdict.yml` that does **not** go through `verdict` — e.g. a protected-environment approval + the existing `ci / test` evidence, recorded as a distinct `merge_path: bootstrap` in the ledger. It is the same shape ADR 0013 already accepted for C0: "root-approval replaces the verification report." This is a *recurring* R2-class need (the profile legitimately changes every time a ceiling or a phase changes), so it must be a designed path, not an incident.
2. **Rejected:** check out the PR tree into the verdict job. This is the same door as Option A, one level up: it lets the subject choose the ruler.
3. **Rejected as a primary mechanism:** make every profile change an R3-with-grant. It does not remove the circularity; it just adds review to it.

**Action (unfulfilled):** write `docs/adr/0025-verdict-bootstrap-path.md` before #553 is retried. **Verified at 413b09e:** #553 landed (as #557) without 0025, and 0025 still does not exist. The action stands as future work for the next `profiles/**` R2 change that cannot land through the verdict.

### D10 — schema moves from "maxItems 1 → 2" to "object with two named pointers"

**Shipped state (413b09e) is neither:** the schema gained `externally_satisfied` as an **array with `maxItems: 1`** — i.e. the `maxItems 1 → 2` widen proposed here was **rejected**, and the bound stayed at one delegated phase. The shipped value is `["docs"]`. So D10's object form did not land; the array-with-one-cap did, and it is stricter than both the ticket and this revision.

Historical argument (at 92aba10, before `externally_satisfied` existed in the schema):

### D11 — Option C is not on the table, and neither are two "fourth options"

- **C (drop `static` from R2/R3 required):** reject, same reason as ADR 0024's B′. It removes the requirement. It also produces the ugly state where `static` stays in `cadence.verify` but no risk requires it, so a failing `static` would land in `optional_not_run`/`failed` inconsistently with the merge claim. Under D6 a selected phase that ran and failed still fails — so C would buy nothing on merge authority and lose the coverage statement.
- **A (verdict runs `compileall`):** reject on 0024's D1, and add the one nuance the ticket asks about: *"compileall only reads/compiles, never executes, so does it really break the trust model?"* **It breaks it in one specific, verified way:** `compileall -q src` writes `.pyc` into the PR tree and, more importantly, gives the verdict job a code path over the subject; the boundary test `VerdictWorkflowBoundaryTests.test_verify_job_has_no_pr_refs_or_diff_work` (`tests/test_trusted_evidence.py:1509`) forbids `git diff`, `--files`, `refs/pull`, `head.sha` in the `verify` job — but it does **not** forbid `compileall`, so a future change could add it without tripping that test. The reason to keep it out is not "compileall executes code" (it does not execute) but "the verdict job must have no reason to have the PR tree in hand at all." The moment it does, the next step (`make validate`) is one diff away and looks innocuous. ADR 0016's structural-skips rationale is the same: keep the excluded set narrow and *structural*, not credential-based.
- **Fourth option, considered and rejected: run `static` in the verdict from `main`'s source, not the PR tree** (e.g. `compileall` on the merge-base tree). It proves the wrong tree. Rejected.
- **Fourth option, partially adopted: have `ci` publish a signed artifact the verdict consumes.** This is the "cross-workflow binding" 0024 Objection C flagged, and D8.4 uses the *conclusion*, not an artifact. An artifact would be stronger but requires the evidence chain to accept a second producer and a second signer; that is a bigger change than this ADR and belongs with ADR 0025's bootstrap path. Recorded as future work, not decided here.

## Consequences

**Note (verified at 413b09e):** these consequences describe the *proposed* design. None of the three "Positive" items shipped as stated — `static` was kept local (not delegated), D8.3's test was not added, and D8.4's `checks` gate was not added. See "Verification against 413b09e".

**Positive (as proposed)**
- `static`'s delegation becomes auditable (D8.2), self-checking (D8.3), and not dependent on a setting no one can see (D8.4).
- The narrowing attack on `ci.yml` (the one that would silently green a narrowed gate) is now caught by a test in the same PR.
- The circularity that actually blocks #553 gets an owner (`0025`), so D8 is not sold as "this unblocks everything."

**Costs / risks**
1. **D8.4 adds a `checks` read to the verdict's publish path.** If that read ever flakes, verdict publishes nothing (fail closed) — a new way to be red, by design. The alternative (publishing green without the CI conclusion) is the failure we are fixing.
2. **D8.3 couples `ci.yml`'s step text to the profile's command string.** A cosmetic edit to `ci.yml:30` (adding a flag) now requires the profile pointer to still match — it will, because the test asserts *contains*, not *equals*, so adding flags is fine; renaming the job/step is not, and that is intended.
3. **Changing `externally_satisfied` from the array form in ADR 0024 D2/D7 to the object form (D8.2) is a real 0024 amendment.** **Did not happen:** the array form shipped with `maxItems: 1`. 
4. **`externally_satisfied` is still not a proof, only a declaration.** **Verified at 413b09e:** with neither D8.3's test nor D8.4's `checks` gate, a narrowing edit to `ci.yml` (or a drop of `test` from the ruleset) can silently make the `docs` delegation false while the verdict stays green. The only defense is review of an R2 change to `profiles/**` + `root/gates.lock` digest. Stated, not hidden.

## What the implementing PR must contain (supersedes/extends 0024's list)

**This list is historical** — the implementation landed as #556/#557/#558 with several items dropped or changed. It is kept as the original ask; the "Verification against 413b09e" section below records what matched and what did not.

1. `spec/admission/schemas/verification-profile.schema.json`: `externally_satisfied` as an object of `{job, step}`, `additionalProperties: false`, no default object with entries (default `{}`).
2. `src/change_harness/verification.py`: `load_profile` parses the object, rejects `tests`, rejects unknown phases, rejects a delegated phase no risk requires; `authority = required − keys`; report gains `externally_satisfied: [...]` (names + pointers) and `profile_digest` includes it.
3. `scripts/verification_report.py`: `validate_report` subtracts the same set; digest material extended.
4. `profiles/change-harness.json`: `"externally_satisfied": {"static":{"job":"ci / test","step":"Compile"}, "docs":{"job":"ci / test","step":"Schema tests (explicit)"}}`; `root/gates.lock` `gate_scripts_digest` recomputed.
5. `.github/workflows/ci.yml`: add `PYTHONPATH=src python3 -m unittest tests.test_schemas -v`; rename the `discover -s tests` step.
6. `.github/workflows/verdict.yml`: D8.4's pre-publish `checks` gate on the subject SHA; D5(a) `R0` report path from 0024 if adopted.
7. `tests/test_trusted_evidence.py`: D8.3 invariant; plus 0024's tests (four-risk matrix, `tests` never delegatable, digest changes).
8. `tests/test_profile_*.py` (**new, required by D8.6**): P1–P6 from the D8.6 table. **At 92aba10** the `nothing would be verified` guard had zero tests; **at 413b09e** `tests/test_verification_externally_satisfied.py` covers the shipped behaviour (see D8.6 note). P1/P2 as mutation guards against the carve-out were not needed, since no carve-out shipped.
9. `src/change_harness/verification.py`: the D8.6 carve-out (R0 excluded from the "required set fully external" refusal). **Without it, item 4's profile does not load.**
10. `docs/design/verification/verification-profile.md`: the pointer table replaces the prose "separate CI/R0 checks" sentence that caused the misreading in Fact 0.
11. **`docs/adr/0025-verdict-bootstrap-path.md`** before #553 is retried.

## Honest open items after this revision

1. **Closed 2026-12-04 — `ci / test` is a required check on `main`.** Measured **outside the tree**, from the repository ruleset `main protection` (`GET /repos/*/rulesets` → `required_status_checks`), not from branch-protection API guesses and not from the tree (which cannot see it): required = **`test` / `test-311` / `ledger-integrity`**. Recorded in the night board, r100 entry (line 1424), by the operator who ran the query. Two consequences: (a) ADR 0024 Open item 1 is answered **yes** — the `docs`/`static` delegation premise holds; (b) this is *evidence*, not a gate — the gate still does not read branch protection, per D8.4, and a future change to that ruleset is not detectable from the repository. **The assumption should be re-measured with the same query if the delegation is ever revisited; do not cite this ADR as proof the setting still holds.** Note `evidence` and `shadow` are NOT required — only `test`, `test-311`, `ledger-integrity`.
2. **`docs` explicit step is still unpaid** (unchanged from 0024 D3 caveat 1).
3. **`tests/helpers.py` collected by `discover`** (0024 Open item 6) is still `待验证` against a real CI log; if `discover` fails today, the current `Schema tests` step has never passed and `docs` was never covered — which would make even D8.3's starting point false. Must be checked from a CI log before the implementing PR lands.
4. **`999ed6d` unreachable from `92aba10`** — **now reachable and merged:** `main` at `413b09e` has `CEILINGS = ("R0","R1","R2","R3","C0")` and the shipped ceiling is `R3`, so R3 is `blocked=False`. The matrix is `R0/R1/R2/R3` all passable; ADR 0005's canary question now attaches to R3 being open.
5. **D8.6's carve-out is NOT in the shipped loader — and is not needed.** **Verified against 413b09e:** the loader has the guard (`verification.py:139-143`) but no R0 carve-out; the shipped profile avoids it by keeping `R0 = ["static","docs"]` with `static` local. So `externally_satisfied = ["docs"]` loads fine. The "mainline `R0=["docs"]` shape" this item referenced no longer exists on `main`. The carve-out remains an unused proposal.

## Verification log (how each quoted line number was obtained)

All line numbers below are from `92aba10` unless the claim says otherwise (historical measurements kept as written).

> **Re-verification against `413b09e` (2026-12-04):** the following were re-measured on `main` at `413b09e`, which carries #556 `fcd75c3`, #557 `d2bc887`, #558 `413b09e`. Commands and outputs are in the next section.

| Claim | Line(s) | How measured |
|---|---|---|
| report step is R1/R2/R3 only | `verdict.yml:256-257` | **re-verified 413b09e: unchanged** — `python -c` enum |
| R0 merge exit | `verdict.yml:776-777` | **re-verified 413b09e: unchanged** |
| permit refusal for non-R1..R3 | `verdict.yml:528-553` | **re-verified 413b09e: unchanged** (grep confirms `R1|R2|R3` / `C0` / `*)` arms) |
| `verdict` is `workflow_run`-triggered | `verdict.yml:4-6` | **re-verified 413b09e: unchanged** |
| mainline `R0` = `["docs"]` | `profiles/change-harness.json` lines 36-40 | **superseded at 413b09e: `R0 = ["static","docs"]`** |
| guard text and location | `verification.py` `__post_init__`, `nothing would be verified` | **re-verified 413b09e: `verification.py:139-143` on `main`** |
| guard test coverage = 0 | — | **superseded at 413b09e: `tests/test_verification_externally_satisfied.py` exists** |
| R0 external-set evaluate does not pass empty | — | in-process probe 92aba10; re-run at 413b09e gives `R0 passed=True` with `static` supplied |
| `ci / test` required | ruleset `main protection` | **outside the tree** — see open item 1 |

## Verification against 413b09e (what shipped vs what this revision proposed)

Measured on the ADR worktree's base `413b09e`. Each row: what the revision asked for, and what `main` actually has.

**1. Shipped profile shape** — `py -3 -c "import json;d=json.load(open('profiles/change-harness.json',encoding='utf-8'));print('R0=',d['risks']['R0']);print('ext=',d.get('externally_satisfied'));print('ceil=',d.get('autonomy_ceiling'))"`:

```
R0 = ['static', 'docs']
externally_satisfied = ['docs']
autonomy_ceiling = 'R3'
```

- Proposed: `externally_satisfied = {"static":{...},"docs":{...}}` (D8.2, object) + `R0=["docs"]` with a carve-out (D8.6).
- Shipped: **array `["docs"]`, `maxItems: 1`**; `R0` widened to `["static","docs"]`; no carve-out; `static` **not** delegated.
- Consequence: **D8.1, D8.2 and D8.6 did not ship in the proposed form.** The code took a narrower option, and it works: because `static` stays local on every risk, no risk's required set is fully external, so the guard never needs a carve-out.

**2. Ceilings** — `py -3 -c "from change_harness.verification import CEILINGS; print(CEILINGS)"` → `('R0','R1','R2','R3','C0')`. #557 shipped `C0`. R3 is open (`blocked=False`).

**3. Four-risk matrix (shipped profile)** — measured:

```
R0 required=('static','docs')          blocked=False
R1 required=('tests',)                 blocked=False
R2 required=('static','docs','tests')  blocked=False
R3 required=('static','docs','tests')  blocked=False
C0 required=()                        blocked=True  reason=C0 requires root approval
R0 given ['static']            -> passed=True
R2 given ['static','tests']    -> passed=True
R2 given ['static','tests(fail)'] -> passed=False
R3 given ['static','tests']    -> passed=True
```

This is `R0/R1/R2/R3` passable at `R3`, **not** the `R3 blocked (ceiling)` matrix this revision assumed (that was the 92aba10 `R2` ceiling).

**4. What did NOT ship** (each is an open gap, not a doc error to paper over):

| Item | Proposed in | Shipped at 413b09e | Gap |
|---|---|---|---|
| D8.3 tree-level invariant (test that `ci.yml` step contains the phase command) | D8.3 | **absent** — `git grep -n compileall -- tests/` finds only fixtures/bootstrap strings | The narrowing-CI attack is still open. |
| D8.4 pre-publish `checks` gate | D8.4 | **absent** — `verdict.yml` has only `checks: write` perms, no `ci` conclusion read | Verdict green does not depend on `ci`'s conclusion; the delegation rests only on the ruleset. |
| D8.6 R0 carve-out | D8.6 | **not present**; not needed (R0 keeps `static` local) | None — moot. |
| Explicit `docs` phase step in `ci.yml` | D8.3 / 0024 D3 | **not added**; `docs` rests on `discover -s tests` being a superset | The covering step is implicit; unverified from a CI log. |
| Object `{job, step}` form | D8.2 | **array form** | Different shape; shipped is simpler and stricter (`maxItems: 1`). |

**5. What DID ship** — loader parses `externally_satisfied` (tuple of names), rejects `tests` (and `tests.*` dotted names), rejects unknown phases, rejects a risk fully delegated away, rejects an empty required set plus a declaration; `evaluate()` subtracts the declared set from `missing` and reports it as `externally_satisfied`; `profile_digest` includes it (`src/change_harness/verification_report.py:51`, `:171`); schema declares the field with `maxItems: 1`; tests in `tests/test_verification_externally_satisfied.py` cover all of the above (shipped-profile declaration, digest change, failing external phase still fails, schema valid/invalid cases).

**6. Code-health notes found while re-verifying** (not defects — reported, not changed):

- `docs` is delegated while its covering step (`discover -s tests`) is not the phase command. The delegation's soundness now rests entirely on the claim "discover is a superset of `make validate`", which is asserted in a schema docstring and **not** machine-checked. If `tests/helpers.py` breaks `discover` (0024 open item 6), `docs` was never covered and the delegation is unbacked. This is the sharpest real gap.
- The `R3` ceiling is open with **no** ADR-0005 canary evidence in the tree; whether that is intended is an ADR 0005 question.

