# ADR 0024-rev-1 — `static` is not "already produced by the same job"; the verdict never ran it

- Status: Proposed (revision of ADR 0024; amends D2, D3, D6, adds D8.1–D8.6, D9, D10, D11; closes Open item 1)
- Date: 2026-12-04 (04:37 first draft; 04:56 adds D8.6 R0 exception + ruleset evidence + line-number corrections)
- Supersedes: none — this file **amends** `0024-verdict-phase-supply-is-explicit.md` in place per D8; ADR 0024 is not withdrawn.
- Related: ADR 0024 (D2/D3), ADR 0005 (human-minimal operating policy), ADR 0002 (agent-native authority: "opening R1-R3 requires … independent test evidence"), ADR 0016 (structural skips), ADR 0022 (do not gate the ruler), issue ticket `2026-12-04-r96-p0-verdict-phase-supply`, PR #553 / #554 / #555 / #556
- Baseline: measured against `92aba10` (2026-12-04 04:48 `git fetch origin --prune`, `HEAD..origin/main = 0`). The first draft at 04:37 had a stale-network caveat; it is now re-synced. Every quoted line number is listed in the "Verification log" section at the end, with how it was obtained. **Line numbers were corrected at 04:56: the report step is `verdict.yml:256-257`, R0's exit is `:776-777`, the permit case is `:528-553`.** These supersede the values quoted in the 04:50 board entry (253-254 / 776 / 527-551), which were off by two for the report step.
- Scope: `docs/**` only (this file). The changes it argues for land in `profiles/**`, `.github/**`, `spec/**`, `src/change_harness/verification.py` — R2/R3 per `policies/change-harness.policy.json`.

## The question

ADR 0024's **D2** says:

> `static` is not externally satisfied — it must remain in authority, because the `compileall` in the same job already produces it.

That sentence is wrong, and the wrongness is what still keeps `change-harness/verdict` red on #553/#554/#555/#556 after the obvious reading of 0024. This revision fixes the premise, then decides the supply for `static`.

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

So 0024 already chose **Option B** and already put `static` in the delegated set. The ticket's premise — "D2 says `static` must not be declared external *because compileall in the same job produced it*" — describes a version of D2 that is not on disk. The likely source of the confusion is that `verdict.yml:288` and `docs/design/verification-profile.md` "R1 tests-only boundary" both contain the phrase *"Static and docs remain separate CI/R0 checks"*, which reads like "produced elsewhere" while omitting the word *required*.

**Therefore the disagreement is not A-vs-B.** It is a single, narrower question, stated in Fact 1.

## Fact 1 — the real defect: a claim with no verifier

Every remaining hole is the same shape. The gate does not verify the *coverage claim* that makes `externally_satisfied` sound:

1. **Who checks that `ci / test` is a required check?** Nobody. `ci.yml:4` (`on: pull_request`), the workflow triggers, the file's digest in `root/gates.lock` — none of them is branch protection. Open item 1 in ADR 0024 says exactly this: **"if it is not required, the `docs`/`static` delegation is unsound and must revert to Option A."** The delegation is sound only if the premise holds, and the premise lives outside the tree.
2. **Who checks that the step still runs the phase command?** Nobody. `profiles/change-harness.json` `static.command` is `python3 -m compileall -q src`; `ci.yml:30` runs the same string today. Nothing ties them together. Someone may edit `ci.yml` to `compileall -q src/change_harness` (scope shrinks) or drop the step (coverage gone) in an R2 change to `.github/**`, and the profile's `static: external` claim silently becomes false while the verdict goes green. ADR 0024 D3 caveat 2 admits this for the *widen* direction ("nobody should later widen `static` and assume CI follows") but not for the *narrow* direction, which is the dangerous one: narrowing CI makes the gate *look* greener.
3. **`docs` never got its explicit step.** ADR 0024 D3 caveat 1 and Open item 6 are still `待验证`; the `docs` entry is an unbacked claim until `ci.yml` runs `tests.test_schemas` by name.

The verified state of the four facts in the ticket (all re-measured on `92aba10`):

| Claim | Verdict | Evidence |
|---|---|---|
| Four jobs checkout `ref: main` | confirmed | `verdict.yml:89,143,340,724` |
| No `--phase-result` anywhere | confirmed | `Select-String "phase-result"` → 0 hit |
| No `compileall` anywhere in `verdict.yml` | confirmed | `Select-String "compileall"` → 0 hit |
| `compileall` does run, but in `ci.yml` | confirmed | `ci.yml:29-30` step `Compile` |
| `docs` is covered by a real run | **partially** | `ci.yml:46` is `discover -s tests`, not the phase command; ADR 0024 still lists it as `待验证` — do not upgrade to "confirmed" without the explicit step |
| `ci / test` is a required check | **confirmed 2026-12-04** | ruleset `main protection`: required = `test` / `test-311` / `ledger-integrity` (measured outside the tree) |

That row decides B's soundness, and it is exactly the row that cannot be read from a repository clone — it was answered from the repository ruleset on 2026-12-04 (`test` / `test-311` / `ledger-integrity`). The tree can still show a 404 for `branches/main/protection`; that does not contradict the ruleset, it just means the protection comes from a ruleset rather than legacy branch protection.

## Decision

### D8 — answer to the ticket's A/B/C: **B, hardened** — not plain B

Plain B is "profile says `externally_satisfied: ["static","docs"]`, schema maxItems 1→2, done." That is *already* what ADR 0024 proposed, and it is unsound on its own for the reason in Fact 1: it delegates coverage to a job whose required-ness and command no consumer verifies. I take B, and I add the four things that turn the claim from an assertion into something a machine re-checks.

#### D8.1 `static` stays delegated; it does not join authority

`static` = `python3 -m compileall -q src`. It is a pure syntax/bytecode compile; it is already run on the PR tree by `ci.yml:30`; running it again inside the verdict would prove nothing new about the subject. Keeping it out of authority costs the gate nothing — **provided D8.2–D8.4 hold**, which is the difference from plain B.

#### D8.2 `externally_satisfied` is a mapping, not a bare list (supersedes D2's shape)

```json
"externally_satisfied": {
  "static": {"job": "ci / test", "step": "Compile"},
  "docs":   {"job": "ci / test", "step": "Schema tests (explicit)"}
}
```

- The reviewer approving the `profiles/**` R2 change is no longer approving a bare word; they are approving a *pointer to a named job and step*. The pointer is machine-checkable (D8.3) and human-auditable in one line.
- Schema: `spec/v0.1/verification-profile.schema.json` declares an object whose values have `required: ["job","step"]` and `additionalProperties: false`. This replaces D7's array form. `tests/test_schemas.py` gains valid/invalid cases; the old array form is refused by the loader (fail closed, not migrate-and-guess), so no half-shape profile can load.
- Semantics are otherwise unchanged: `authority = required − externally_satisfied.keys()`; `tests` can never be delegated; `evaluate()`/`validate_report` subtract the same set; `profile_digest` includes it.

#### D8.3 A tree-level invariant so narrowing CI cannot silently green the verdict

New test, in the same file as the existing layout/boundary tests (`tests/test_trusted_evidence.py` next to `VerdictWorkflowBoundaryTests`):

> For each `(phase, {job, step})` in the shipped profile's `externally_satisfied`: parse `.github/workflows/ci.yml`, find the named job and step, and assert the step's `run:` **contains the profile's `phases[phase].command` verbatim** (modulo the `PYTHONPATH=src ` prefix).

Consequences that matter:

- `ci.yml:30` currently contains exactly `python3 -m compileall -q src`. The test passes today with no change to `ci.yml` for `static`.
- Narrowing `ci.yml:30` to `compileall -q src/change_harness` makes that test fail **in the same PR that narrows it** — the reviewer sees a red suite on the change that would have loosened coverage, instead of discovering it months later.
- `docs` still needs the explicit step (ADR 0024 D3 caveat 1): `ci.yml:46` runs `unittest discover -s tests`, which is not `make validate`/`unittest tests.test_schemas`. The implementing PR adds `PYTHONPATH=src python3 -m unittest tests.test_schemas -v` and renames the step to what it runs. This is unchanged from 0024 and is the only part of `docs` that is still unpaid.
- The test lives in `tests/**`, which is trusted-test material; a change to it is a change to the gate's own evidence and lands at R2 with the profile change.

#### D8.4 The "required" premise: answered from the ruleset (measured), and still not read by the gate

ADR 0024 left "is `ci / test` required?" as an open item that approving reviewers had to remember. **It is now answered yes, measured outside the tree.** The repository ruleset `main protection` lists `required_status_checks = test / test-311 / ledger-integrity` (r100, 2026-12-04). So the delegation premise D8.1 rests on is true. Open item 1 is closed. Two things that follow:

- **`evidence` and `shadow` are not required.** Only `test`, `test-311`, `ledger-integrity`. That is a fact about the repository, not about the profile; do not let any future text imply a broader required set.
- **The gate still does not read branch protection.** The measurement settles *whether the premise is true today*; it does not make the gate depend on it. D8.4's design choice stands.

Two ways to make the coverage claim self-checking, and the decision here is the second:

- **Rejected: the gate reads branch protection via API.** ADR 0022's reasoning applies — a gate fetching its own preconditions at run time is a trust hop on an API response and an installation with `administration: read`, and it fails open on 404 (which is what we measured from a clone). It also makes the verdict's answer depend on settings nobody diffs.
- **Chosen: the requirement is a repository property that every merge already satisfies, so make the `verdict` check's own green depend on the CI conclusion without reading it.** Concretely: the `verdict` check is the *only* merge authority (D1), and `merge_pr.mjs` already refuses to merge a non-success verdict. Making `ci / test` a required check is then a **belt**, not the belt. The necessary guarantee is: **the verdict job refuses to publish a green verdict for a SHA whose `ci` run on that same SHA has not concluded `success`.** That is a `checks` read on the subject SHA — data the verdict already fetches for `verify :: Resolve PR authorization` (`verdict.yml:362`), so no new permission and no new trust hop. It is the "cross-workflow binding" Objection C in 0024 raised; here it is used only as a **fail-closed prerequisite for publishing**, not as a phase result, so it does not import subject code and does not create an authority the profile would need to mirror.
  - If the `checks` read is unavailable/fails → the verdict is **not published** (fail closed). That is the correct behavior for a missing precondition.
  - This makes the branch-protection setting **redundant at merge time**. We then do not need to verify it in the ruleset for the verdict to be sound; we need only the repository setting that `verdict` is required, which is already how these PRs get stuck. **Open item 1 of ADR 0024 is closed by measurement (above) AND by construction (this paragraph).** The residual risk — someone drops `test` from the ruleset or deletes the `ci` workflow from `main` — is covered by D8.3's invariant (the profile would be pointing at a job that does not exist → test red) and by `root/gates.lock` digesting `ci.yml`.

This is the one place where this revision meaningfully *adds* behavior relative to ADR 0024, and it is what makes plain-B acceptable. Without it, B is "trust a setting you cannot see."

#### D8.5 R0 and the "verify-only" trigger — the four stuck PRs cannot reach the gate at all

Independent of `static`, and worth recording because it is why #553–#556 are *green-then-red* rather than *red*:

`verdict.yml:4-6` is `on: workflow_run: workflows: ["evidence"], types: [completed]`, and the whole file is gated on `workflow_run.conclusion == 'success' && pull_requests[0].number != ''` (`verdict.yml:77-79`). **`verdict` is not triggered by `pull_request`.** So `externally_satisfied` alone changes nothing for a docs-only PR (#554/#555/#556 class): they never run `verdict` at all, and R0, if a verdict run happens at all, is admitted by the `merge` job's `R0` branch — `if [ "$RISK" = "R0" ]; then exit 0` (`verdict.yml:776-777`), which reads `risk_class` out of a **permit** that the `verify` job only issues for R1/R2/R3 (`case "$RISK" in R1|R2|R3) … ;; C0) ;; *) refuse ;; esac`, `verdict.yml:528-553`). So an R0 change has no report; the question "why are four PRs stuck on `change-harness/verdict`" therefore has an earlier node than phase supply: **the check is red on commits where the workflow resolved to `main` and did nothing or resolved to a superseded `evidence` run.** That is the self-reference problem, and it is D9.

#### D8.6 R0 is exempt from the "nothing would be verified" refusal — and that exemption is not a hole

D8.1–D8.4 assume the hardened profile **loads**. It does not, as written. Reproduced on `origin/fix/profile-phase-supply-declared` (`954c3b5`), constructing the D8.2 object form plus `static`/`docs` delegated against the mainline risk sets:

```
externally_satisfied = {"static": {...}, "docs": {...}}  ->  LOAD FAIL
  ValueError: risk R0 requires only externally_satisfied phases ['docs']: nothing would be verified
```

Two measured facts make that message appear, and neither is a defect in the guard's *intent*:

1. **Mainline `R0` is `["docs"]`** (`git show 92aba10:profiles/change-harness.json`). §555's guard lives in `VerificationProfile.__post_init__` (`src/change_harness/verification.py` on that branch, the `if names and not (set(names) - external)` arm). With `docs` declared external, R0's entire required set is external, so the arm fires.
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

- **R1/R2/R3: unchanged, still refused.** If `R2 = ["static","docs","tests"]` and two of those are external while `tests` is not, that is fine (a real authority remains). If every required phase of an R2/R3 is external, the profile is refused — that is the hole §555 closed and it stays closed. `tests` remains non-delegatable regardless (the `NEVER_EXTERNAL` arm, unchanged).
- **R0: loads.** A profile that delegates `docs`/`static` for R0 loads even though R0's required set is then fully external. This is not a weakening of the merge authority: R0's merge is decided by `verdict.yml:776-777`, not by a report.
- **An empty required set stays refused when a delegation claim is present** (the `not names and external` arm) — that is a self-contradicting profile, not an R0 carve-out.

**Why this is not a loophole, stated plainly.** The only thing the exemption buys is that a risk which *does not consult phase results* may declare its phases supplied elsewhere. It does not buy an R2/R3 pass: those risks still need a report, a report is only built when `verdict.yml:257` is true, and the report's `passed` requires every required-but-not-external phase to have a passing result. The exemption is scoped by the same condition that scopes the risk's authority — **if the scope were widened to R1-R3, that would be the vulnerability**, and the test below exists to prevent exactly that.

**Tests the implementing PR must add** (`tests/test_profile_*.py`, next to the existing profile-loading cases; the §555 guard currently has **zero** coverage — `git grep "nothing would be verified" -- tests/` on `origin/fix/profile-phase-supply-declared` exits 1):

| # | Shape | Expected |
|---|---|---|
| P1 | `R2 = ["static","docs"]`, both external | **refused** (`nothing would be verified`) |
| P2 | `R3 = ["static","docs"]`, both external | **refused** |
| P3 | `R2 = ["static","docs","tests"]`, `static`+`docs` external | **loads**; `evaluate` on a tests-pass result → `passed: true`; on tests-fail → `passed: false` |
| P4 | mainline shape: `R0 = ["docs"]`, `docs` external | **loads** (D8.6 carve-out) |
| P5 | `R1 = []` or `R0 = []` with a non-empty `externally_satisfied` | **refused** (self-contradiction, unchanged) |
| P6 | any risk listing `tests` in `externally_satisfied` | **refused** (unchanged) |

P1/P2 are the mutation guards: delete the carve-out condition in the guard and P4 fails; widen the carve-out to all risks and P1 fails. **A test that passes with and without the carve-out is not a test of the carve-out.**

**Consistency note for D9's bootstrap path:** the shuffle above means a `profiles/**` change that adds `static`/`docs` to `externally_satisfied` cannot land until D8.6 is in the loader AND #556's deletion (or #555's rebase) has happened. Ordering: #555 (+D8.6 + P1-P6) → #554 rebase → #556 closed as covered.

### D9 — verdict.yml reading `main`'s profile is its own ADR; but not for the reason the ticket suggests

The ticket asks: *"should the self-reference be its own ADR?"* **Yes — but the ADR is about the *loader*, and the framing "verdict.yml reads main" is half-right and the wrong half is load-bearing.**

- **Right half:** the profile is read from `main` (`verdict.yml:89`). That is *deliberate* and *correct*: if the profile were read from the PR tree, any R2 PR could re-declare its own required set (lower `externally_satisfied` requirements, or move itself to R1) and the gate would grade itself. That is ADR 0022 and it must not change. 0024 Fact 2 says this already.
- **Wrong half:** therefore "a PR that edits `profiles/**` can never turn its own verdict green" is not a bug to fix; it is the invariant *working*. The fix for those PRs is not a PR-level patch — it is that the profile change lands on `main` first, through a path that does not need the verdict it is editing. **That path does not exist today.** `workflow_run(on: evidence) → verdict → merge_pr.mjs` is the only merge path for `main`, and it reads `main`'s profile — so a change to the profile is circular by construction: it can only land if `main` already contains it. #553 (`autonomy_ceiling R2→R3`) is exactly at this wall.

So the separate ADR must decide, and only one of these is acceptable:

1. **Bootstrap path (preferred):** a named, narrow, human-root-authorized merge path for `profiles/**` / `root/gates.lock` / `.github/workflows/verdict.yml` that does **not** go through `verdict` — e.g. a protected-environment approval + the existing `ci / test` evidence, recorded as a distinct `merge_path: bootstrap` in the ledger. It is the same shape ADR 0013 already accepted for C0: "root-approval replaces the verification report." This is a *recurring* R2-class need (the profile legitimately changes every time a ceiling or a phase changes), so it must be a designed path, not an incident.
2. **Rejected:** check out the PR tree into the verdict job. This is the same door as Option A, one level up: it lets the subject choose the ruler.
3. **Rejected as a primary mechanism:** make every profile change an R3-with-grant. It does not remove the circularity; it just adds review to it.

**Action:** write `docs/adr/0025-verdict-bootstrap-path.md` before #553 is retried. It is the only open item that can unblock #553 even if D8.1–D8.4 are perfect.

### D10 — schema moves from "maxItems 1 → 2" to "object with two named pointers"

The ticket's formulation "schema maxItems from 1 to 2" presumes an array of at most one. That was never in the schema — `spec/v0.1/verification-profile.schema.json` has no `externally_satisfied` at all (measured: `Select-String` → 0 hit) and no `maxItems`; the only `$ref: "#/$defs/phaseList"` is `minItems: 1` with no maximum. So there is no `maxItems` to relax: **the schema has to gain the field (ADR 0024 D7), which was never landed**, which is why #554's profile cannot load. The correct shape is D8.2's object, and its bound is not a `maxItems` — it is the loader rule that a phase cannot be delegated unless some risk requires it.

### D11 — Option C is not on the table, and neither are two "fourth options"

- **C (drop `static` from R2/R3 required):** reject, same reason as ADR 0024's B′. It removes the requirement. It also produces the ugly state where `static` stays in `cadence.verify` but no risk requires it, so a failing `static` would land in `optional_not_run`/`failed` inconsistently with the merge claim. Under D6 a selected phase that ran and failed still fails — so C would buy nothing on merge authority and lose the coverage statement.
- **A (verdict runs `compileall`):** reject on 0024's D1, and add the one nuance the ticket asks about: *"compileall only reads/compiles, never executes, so does it really break the trust model?"* **It breaks it in one specific, verified way:** `compileall -q src` writes `.pyc` into the PR tree and, more importantly, gives the verdict job a code path over the subject; the boundary test `VerdictWorkflowBoundaryTests.test_verify_job_has_no_pr_refs_or_diff_work` (`tests/test_trusted_evidence.py:1509`) forbids `git diff`, `--files`, `refs/pull`, `head.sha` in the `verify` job — but it does **not** forbid `compileall`, so a future change could add it without tripping that test. The reason to keep it out is not "compileall executes code" (it does not execute) but "the verdict job must have no reason to have the PR tree in hand at all." The moment it does, the next step (`make validate`) is one diff away and looks innocuous. ADR 0016's structural-skips rationale is the same: keep the excluded set narrow and *structural*, not credential-based.
- **Fourth option, considered and rejected: run `static` in the verdict from `main`'s source, not the PR tree** (e.g. `compileall` on the merge-base tree). It proves the wrong tree. Rejected.
- **Fourth option, partially adopted: have `ci` publish a signed artifact the verdict consumes.** This is the "cross-workflow binding" 0024 Objection C flagged, and D8.4 uses the *conclusion*, not an artifact. An artifact would be stronger but requires the evidence chain to accept a second producer and a second signer; that is a bigger change than this ADR and belongs with ADR 0025's bootstrap path. Recorded as future work, not decided here.

## Consequences

**Positive**
- `static`'s delegation becomes auditable (D8.2), self-checking (D8.3), and not dependent on a setting no one can see (D8.4).
- The narrowing attack on `ci.yml` (the one that would silently green a narrowed gate) is now caught by a test in the same PR.
- The circularity that actually blocks #553 gets an owner (`0025`), so D8 is not sold as "this unblocks everything."

**Costs / risks**
1. **D8.4 adds a `checks` read to the verdict's publish path.** If that read ever flakes, verdict publishes nothing (fail closed) — a new way to be red, by design. The alternative (publishing green without the CI conclusion) is the failure we are fixing.
2. **D8.3 couples `ci.yml`'s step text to the profile's command string.** A cosmetic edit to `ci.yml:30` (adding a flag) now requires the profile pointer to still match — it will, because the test asserts *contains*, not *equals*, so adding flags is fine; renaming the job/step is not, and that is intended.
3. **Changing `externally_satisfied` from the array form in ADR 0024 D2/D7 to the object form (D8.2) is a real 0024 amendment.** If any branch already implemented the array, it must be rebased; fail-closed loader means a mismatched profile does not load, so the failure is loud.
4. **`externally_satisfied` still is not a proof, only a pointer.** If someone edits *both* `ci.yml:30` and the profile pointer to a narrower command in one R2 PR, D8.3 passes. The defense there is review of an R2 change to `profiles/**` + `root/gates.lock` digest, which is the same defense 0024 D3 already relies on. Stated, not hidden.

## What the implementing PR must contain (supersedes/extends 0024's list)

1. `spec/v0.1/verification-profile.schema.json`: `externally_satisfied` as an object of `{job, step}`, `additionalProperties: false`, no default object with entries (default `{}`).
2. `src/change_harness/verification.py`: `load_profile` parses the object, rejects `tests`, rejects unknown phases, rejects a delegated phase no risk requires; `authority = required − keys`; report gains `externally_satisfied: [...]` (names + pointers) and `profile_digest` includes it.
3. `scripts/verification_report.py`: `validate_report` subtracts the same set; digest material extended.
4. `profiles/change-harness.json`: `"externally_satisfied": {"static":{"job":"ci / test","step":"Compile"}, "docs":{"job":"ci / test","step":"Schema tests (explicit)"}}`; `root/gates.lock` `gate_scripts_digest` recomputed.
5. `.github/workflows/ci.yml`: add `PYTHONPATH=src python3 -m unittest tests.test_schemas -v`; rename the `discover -s tests` step.
6. `.github/workflows/verdict.yml`: D8.4's pre-publish `checks` gate on the subject SHA; D5(a) `R0` report path from 0024 if adopted.
7. `tests/test_trusted_evidence.py`: D8.3 invariant; plus 0024's tests (four-risk matrix, `tests` never delegatable, digest changes).
8. `tests/test_profile_*.py` (**new, required by D8.6**): P1–P6 from the D8.6 table. The `nothing would be verified` guard currently has zero tests; P1/P2 are mutation guards against widening the R0 carve-out.
9. `src/change_harness/verification.py`: the D8.6 carve-out (R0 excluded from the "required set fully external" refusal). **Without it, item 4's profile does not load.**
10. `docs/design/verification-profile.md`: the pointer table replaces the prose "separate CI/R0 checks" sentence that caused the misreading in Fact 0.
11. **`docs/adr/0025-verdict-bootstrap-path.md`** before #553 is retried.

## Honest open items after this revision

1. **Closed 2026-12-04 — `ci / test` is a required check on `main`.** Measured **outside the tree**, from the repository ruleset `main protection` (`GET /repos/*/rulesets` → `required_status_checks`), not from branch-protection API guesses and not from the tree (which cannot see it): required = **`test` / `test-311` / `ledger-integrity`**. Recorded in the night board, r100 entry (line 1424), by the operator who ran the query. Two consequences: (a) ADR 0024 Open item 1 is answered **yes** — the `docs`/`static` delegation premise holds; (b) this is *evidence*, not a gate — the gate still does not read branch protection, per D8.4, and a future change to that ruleset is not detectable from the repository. **The assumption should be re-measured with the same query if the delegation is ever revisited; do not cite this ADR as proof the setting still holds.** Note `evidence` and `shadow` are NOT required — only `test`, `test-311`, `ledger-integrity`.
2. **`docs` explicit step is still unpaid** (unchanged from 0024 D3 caveat 1).
3. **`tests/helpers.py` collected by `discover`** (0024 Open item 6) is still `待验证` against a real CI log; if `discover` fails today, the current `Schema tests` step has never passed and `docs` was never covered — which would make even D8.3's starting point false. Must be checked from a CI log before the implementing PR lands.
4. **`999ed6d` unreachable from `92aba10`** — unchanged; if it lands, matrix goes R3 → True, which still needs ADR 0005's canary.
5. **D8.6's carve-out is required by §555's guard but is NOT yet in the shipped loader.** Until it lands, `externally_satisfied` containing `docs` makes the profile unloadable for the mainline `R0=["docs"]` shape. The ADR argues for it; the code is PR #555's follow-up.

## Verification log (how each quoted line number was obtained)

All line numbers below are from `92aba10` (`origin/main`, 2026-12-04 04:48 sync, `HEAD..origin/main = 0`):

| Claim | Line(s) | How measured |
|---|---|---|
| report step is R1/R2/R3 only | `verdict.yml:256-257` | `python -c` enum of file lines (0-based `enumerate`), printed 256 and 257 verbatim |
| R0 merge exit | `verdict.yml:776-777` | same |
| permit refusal for non-R1..R3 | `verdict.yml:528-553` | same |
| `verdict` is `workflow_run`-triggered | `verdict.yml:4-6` | same |
| mainline `R0` = `["docs"]` | `profiles/change-harness.json` lines 36-40 | `git show 92aba10:...` |
| guard text and location | `verification.py` on `origin/fix/profile-phase-supply-declared`, `__post_init__`, `nothing would be verified` | `git grep -n` |
| guard test coverage = 0 | — | `git grep -n "nothing would be verified" origin/fix/profile-phase-supply-declared -- tests/` → exit 1 |
| R0 external-set evaluate does not pass empty | — | in-process probe: `evaluate` with `externally_satisfied=('docs',)` on a patched loader → `passed: false, missing: ['docs'], authorizes_merge: false` |
| `ci / test` required | ruleset `main protection` | **outside the tree** — see open item 1 |
