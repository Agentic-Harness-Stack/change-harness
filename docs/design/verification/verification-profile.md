# Verification Profiles

A profile is the adopter-owned verification contract. It names phases, cadences, risk requirements, and the autonomy ceiling.

- `verify`: fast PR feedback.
- `merge`: candidate-tree / merge-queue verification.
- `daily`: drift, matrix, and trend checks.
- `weekly`: soak, non-functional, supply-chain, and recovery checks.

`ch profile --file <profile.json> --cadence verify --risk R1` plans the phase set and blocks when a required phase is missing from the cadence. `evaluate()` consumes phase results and reports missing/failed phases; it never authorizes merge itself.

Profiles are JSON in this MVP because the repository is dependency-free. YAML loading and an `ch init` command are follow-up work; `ch doctor` exists. Starter mappings are `tests/fixtures/profiles/zeren.example.json` and `tests/fixtures/profiles/doc-harness.example.json`; they do not run inside those repositories.

## Execution

`ch verify-profile --risk R0` runs the selected phases, writes per-phase runtime evidence, and emits a unified report with `passed`, `missing`, `failed`, and `authorizes_merge: false`. Artifact digest binding and merge-queue wiring remain follow-up work.

Every flag has a working default for a bootstrapped consumer, so the intuitive
command runs as written. The full form is still available:

```
python -m change_harness.cli verify-profile --file <profile.json> --cadence verify --risk R1 --workdir . --head <sha> --out verification.json
```

| Flag | Default | Notes |
|---|---|---|
| `--risk` | none (required) | The one input the tool cannot guess: `R0`, `R1`, `R2`, `R3`, or `C0`. |
| `--file` | `profiles/change-harness.json` | The profile `ch bootstrap` writes. |
| `--cadence` | `verify` | The cadence a pull request runs. |
| `--out` | `verification-report.json` | Report path; also where the phrase `out` in the CLI JSON points. |

A usage error prints one complete, copyable command, so a missing flag does not
send the reader back to `--help`:

```
ch verify-profile: error: the following arguments are required: --risk
try: ch verify-profile --file profiles/change-harness.json --cadence verify --risk R0 --out verification-report.json
```

### What the CLI prints on failure

The report file is the durable record. The CLI result carries the same reason
in an `errors` array, so a red run explains itself on stdout instead of only in
the JSON file:

```
{
  "ok": false,
  "out": "verification-report.json",
  "errors": [
    "blocked: risk R1 exceeds autonomy ceiling R0",
    "required phases not run: static, tests"
  ]
}
```

Errors are operator sentences, not internal codes: `blocked: <reason>` for a
plan-level refusal, `required phases not run: <names>`, `phase '<name>' did not
pass (<detail>)` for a command that ran and failed, and `artifact evidence
rejected: <reason>`. A failed report always produces at least one sentence: the
CLI never prints `ok: false` with an empty `errors` list (see the distinction
rule in `AGENTS.md`). A passing run does not carry an `errors` key at all.

## A complete consumer example, with real output

Run on a fresh repository holding only `README.md` and `hello.py`, with no git
remote, using the code in this checkout:

```
$ git init -b main                 # no remote yet
$ ch bootstrap --dry-run
```

`--dry-run` writes nothing and calls nothing, so an absent remote is a warning,
not a refusal. The plan is the same file set a real run writes:

```
{
  "ok": true,
  "dry_run": true,
  "repo": null,
  "repo_source": "unknown",
  "profile": "profiles/change-harness.json",
  "summary": "shadow bootstrap for <repo not set>: 10 create, 0 update, 0 skip, 0 unchanged",
  "warnings": [
    "cannot infer --repo: no git remote; pass --repo owner/name. The plan below is what a run would write; the repo field is left empty in the preview. Add a GitHub remote (git remote add origin https://github.com/owner/name.git) or pass --repo owner/name, then rerun this command without --dry-run."
  ]
}
```

The real run keeps the original fail-closed error, because every generated file
records the repository:

```
$ ch bootstrap
{
  "ok": false,
  "error": "cannot infer --repo: no git remote; pass --repo owner/name"
}
$ echo $?
1
```

Pass the repository and the real run proceeds:

```
$ ch bootstrap --repo acme/tiny
{
  "ok": true,
  "repo": "acme/tiny",
  "profile": "profiles/change-harness.json",
  "summary": "shadow bootstrap for acme/tiny: 10 create, 0 update, 0 skip, 0 unchanged",
  ...
}
```

The generated profile is a skeleton, so the first verification is red and now
says which phase failed:

```
$ ch verify-profile --risk R0
{
  "ok": false,
  "out": "verification-report.json",
  "errors": [
    "phase 'static' did not pass (exit=1 timed_out=False)",
    "phase 'tests' did not pass (exit=1 timed_out=False)"
  ]
}
$ echo $?
1
```

Edit `profiles/change-harness.json` to replace the placeholder commands, then
rerun. The same command, unchanged, now passes:

```
$ ch verify-profile --risk R0
{
  "ok": true,
  "out": "verification-report.json"
}
$ echo $?
0
```

`R1` is above this consumer's `R0` ceiling and is refused before any phase runs.
The reason is on stdout:

```
$ ch verify-profile --risk R1
{
  "ok": false,
  "out": "verification-report.json",
  "errors": [
    "blocked: risk R1 exceeds autonomy ceiling R0",
    "required phases not run: static, tests"
  ]
}
$ echo $?
1
```

## Artifacts

`verify-profile --artifact <path>` records a deterministic artifact manifest and `artifact_digest` in the verification report. The digest is over name/kind/path/digest/size and head binding; missing or duplicate artifacts fail closed.

## R1 tests-only boundary

For the self-hosted Change Harness profile, `R1` is tests-only: the `tests`
phase is the only merge authority for the *merge decision*. Optionality never
excuses a failure: a phase that the cadence selected and that ran and failed
always lands in `failed` and always fails the report, whether or not the risk
requires it. Optionality only means "this risk does not require the phase to
run"; a selected-but-not-run optional phase is recorded in `optional_not_run`
and stays advisory. The legacy `optional_failed` field remains in the report
schema but is always empty — failed phases are reported only in `failed`.
`R0` keeps its docs phase, while `R2` and `R3` require the stronger
`static`/`docs`/`tests` set and remain ceiling-blocked.

Static analysis and docs are separate CI/R0 checks for an R1 change. They are
intentionally not part of the R1 merge authority, so a *missing* static/docs
phase cannot block an otherwise passing tests-only R1 report. A static/docs
phase that actually runs under an R1 verification and fails is a real failure
and does fail the report; if that is not what you want, remove the phase from
the cadence instead of relying on optionality to swallow it.

## Phases another job supplies: `externally_satisfied`

A verification report only proves the phases *it* ran. When a required phase is
produced by a separate pinned CI job rather than by the report, `verified` would
come out `passed: false` on every PR with `missing phase result: <name>` —
forever, and independently of the change. `externally_satisfied` names those
phases so a missing result is excused.

```json
{
  "schema": "change-harness/verification-profile/v0.1",
  "project": "change-harness",
  "phases": {
    "static": {"command": "python3 -m compileall -q src", "timeout": 300},
    "docs":   {"command": "make validate", "timeout": 300},
    "tests":  {"command": "make test", "timeout": 900}
  },
  "cadences": {"verify": ["static", "docs", "tests"], "merge": ["static", "docs", "tests"]},
  "risks": {"R0": ["static", "docs"], "R1": ["tests"]},
  "externally_satisfied": ["docs"],
  "autonomy_ceiling": "R3"
}
```

*(Abbreviated: the real profile also defines `daily`/`weekly` cadences and the `R2`/`R3` risk classes. The `externally_satisfied`, `autonomy_ceiling`, phase commands and `R0`/`R1` values above are exact.)*

Here `docs` is declared because `verdict.yml` never runs `make validate` (grep: 0 occurrences); the
`ci / test` job's `Schema tests` step (`ci.yml:58`, `discover -s tests -v`) is what actually executes
the `tests.test_schemas` module. The report then lists `docs` under `externally_satisfied` instead of
`missing`.

### What the declaration does and does not do

**It excuses a missing result, and only a missing result.** A phase that is
declared here and *does* arrive with a failed result still lands in `failed`
and still fails the report. The declaration never lifts `blocked`: it does not
raise `autonomy_ceiling` and it does not make a `C0` change mergeable.

**A risk cannot be emptied by it.** If *every* phase a risk requires is
declared external, the profile refuses to load — otherwise `evaluate` would
compute an empty authority set and report `passed: true` with no evidence:

```
ValueError: risk R0 requires only externally_satisfied phases ['docs', 'static']: nothing would be verified
```

**`tests` can never be declared here.** It is the merge authority for the `R1`/`R2`/`R3` risk classes;
a profile that names it is refused at load time with
`phase 'tests' can never be externally satisfied: tests are the merge authority`
(`R0`'s authority is `static`, and a `C0` change has no profile-defined authority at all).
`static` is likewise not declared by the shipped profile, because the required
`ci / test` job already runs `compileall` itself, so a declaration would excuse
a result that already exists.

**Both sides carry a byte lock, on two different lists.** `profiles/change-harness.json` is in
`GATE_SCRIPT_FILES` (pinned by `gate_scripts_digest`, reported under `gate-scripts`), while
`.github/workflows/ci.yml` is in `GATE_WORKFLOW_FILES` (pinned by `gate_workflows_digest`, reported
under `gate-workflows`). Changing either one fails `check_trust_policy.py` until `root/gates.lock` is
recomputed. That is a **byte** lock, not a supply-relationship lock: it stops a silent edit, and it
does *not* by itself prove the covering step still covers the phase — see the open item below.

**Open item (F-A).** The digest pins the *bytes*, not the *relationship*. Neither side proves the
other still covers the phase: narrowing the `discover` step and then recomputing `gates.lock`
(which is a legitimate step, not a bypass) would leave `docs` delegated to a step that no longer runs
`tests.test_schemas`, and nothing would report it. A second, closer drift surface: `docs` and the
supplying step both run the *same* `tests/contract/schemas/test_schemas.py` module, and `tests/` is not in
`GATE_SCRIPT_FILES` — so an edit to that file moves both paths at once, without touching any digest.

That supply check now exists in `tests/contract/ci/test_externally_satisfied_is_supplied.py`: it parses the profile, resolves the supplying command, parses every `unittest discover` step, and requires each to collect `tests.test_schemas`. A narrowed discover is a negative control. The remaining residual is that `tests/contract/schemas/test_schemas.py` itself is not in `GATE_SCRIPT_FILES`.

**How to re-measure (the command is part of the claim).** `discover` ids carry no `tests.` prefix,
so compare by id, not by `set` of differently-prefixed names:

```python
import unittest
l = unittest.defaultTestLoader
def ids(x):
    for t in x:
        if isinstance(t, unittest.TestSuite):
            yield from ids(t)
        else:
            yield t.id()
direct = list(ids(l.loadTestsFromName('tests.test_schemas')))      # 37, ids start with 'tests.'
seen = [i for i in ids(l.discover('tests')) if i.startswith('test_schemas.')]  # 37; substring filtering also catches the supply check's own test name
# discover ids carry NO 'tests.' prefix, so strip it before comparing sets:
strip = lambda s: s[len('tests.'):] if s.startswith('tests.') else s
assert {strip(i) for i in direct} == {strip(i) for i in seen}
```

Both paths collect the same 37 `tests.test_schemas` cases today: `make validate`
runs them directly, and `ci.yml:58` runs them through `discover` (the discover
sweep also collects 38 `test_schemas`-related ids because the new supply check
itself is discovered). Different supply path — "who actually ran it" is decided
by the workflow step, not by the module name.

## Tests that need an external environment

The trusted-tests gate runs the repository's test suites keyless and rejects a
result that skips any case. That is deliberate: a skip is indistinguishable
from a test that would have caught the change. It is also unworkable for a
suite whose integration tests skip themselves when Postgres, a message broker,
an mTLS certificate, or an optional adapter dependency is absent — the gate
would reject every PR for a reason that has nothing to do with the change.

The fix is not to tolerate skips. It is to declare those tests out of the core
gate and hand them to a job that provides the environment:

```json
{
  "schema": "change-harness/verification-profile/v0.1",
  "project": "zeren",
  "phases": {
    "unit": {"command": "make test", "timeout": 600}
  },
  "external_tests": [
    "test_postgres_integration",
    "test_nats_broker",
    "test_auth_tenant.ProductionMTLSTests"
  ],
  "cadences": {"verify": ["unit"], "merge": ["unit"], "daily": ["merge"], "weekly": ["daily"]},
  "risks": {"R0": ["unit"], "R1": ["unit"]},
  "autonomy_ceiling": "R1"
}
```

`ch bootstrap` reads `external_tests` from the profile it preserves and passes
it as `--external-tests` to the generated verdict caller, so the list stays
visible and editable in `.github/workflows/change-harness-verdict.yml`. The
`--external-tests` flag remains available as an override when the profile is
not yours to edit; entries given only on the command line are reported in the
bootstrap warnings so they do not silently disappear on the next run.

An entry names either a module (`test_postgres_integration`) or a single case
id (`test_auth_tenant.ProductionMTLSTests`). Modules are matched by their
`tests/`-relative path with dots; the optional leading `tests.` is accepted.

### Why this does not weaken the gate

`scripts/trusted_tests.py` partitions the collected manifest, and every
invariant fails closed:

- **Only existing tests can be excluded.** Each entry must name a module or
  case id that is present in the manifest the gate derived itself. A typo
  rejects the run (`external_tests name unknown modules/ids: ...`) instead of
  silently shrinking the trusted set.
- **The core set cannot be emptied.** Declaring the whole suite external fails
  with `core test set is empty after applying external_tests`.
- **The core set still demands zero skips.** Everything left after the
  exclusion keeps the original strictness, so a newly skipping core test is
  still a failure.
- **The exclusion is evidence, not silence.** The excluded ids are recorded in
  the trusted-tests report, so a reviewer can see exactly what left the gate.

### What you owe in return

Excluding a test from the gate is a claim that another job proves it. Add or
keep a dedicated workflow job with the real environment (a service container
for Postgres, a broker, the certificates) and make it a required check. If no
such job exists, the test is no longer verified at all — move the test back
into the core set or give it the environment instead.

### Choosing what belongs here

Put a test in `external_tests` when it cannot pass in a bare, keyless runner
and the missing thing is infrastructure, not the change under review:
database or broker round-trips, cross-service mTLS, cloud or hosted-API calls,
optional adapter dependencies that are intentionally not installed. Do not put
tests here to silence a real failure, to work around a flaky unit test, or to
avoid writing the dedicated job — in each of those cases the correct fix is in
the test or the job, and marking it external only moves the problem out of
sight.
