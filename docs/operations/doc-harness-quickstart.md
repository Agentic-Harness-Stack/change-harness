# doc-harness quickstart: R0 docs shadow to enforce

Status: active (2026-11-25). Scope: the shortest supported path to run Change
Harness against `Agentic-Harness-Stack/doc-harness` at the **R0 docs** ceiling.
It reaches shadow first and then enforce. R1-R3 stay closed.

This quickstart uses five commands after one setup block. It performs no manual
GitHub ruleset, required-check, or environment editing: `consumer-apply` owns
those writes and `doctor` verifies them.

## What this path assumes

- An audited Change Harness checkout. Set `CH` to that directory and check out
  the commit you intend to trust. The generated workflows must be pinned to it.
- Python 3.11+ and the repository's own `uv` toolchain for the profile phases.
- Work on a branch and open a pull request. Never push generated files to
  `main` directly.
- One `change-harness.yaml` for bootstrap and `consumer-apply`. This is the
  unified consumer config; do not keep a second config file.
- The R0 docs profile in [profiles/doc-harness.json](../../profiles/doc-harness.json):
  `static`, `docs`, `lint`, `link`, `build` at R0, plus `tests` for R1. It has no
  benchmark phase, so a normal PR does not run the doc-harness benchmark.

## Minimal human inputs

Change Harness owns the gate, risk classification, permits, and evidence. A
deployment supplies only its root/App identity and the admission secret names.
Choose one root option before bootstrap:

| Input | Pilot: `root: reference` | Production: `root: own` |
|---|---|---|
| Root of trust | Reuse the existing `Agentic-Harness-Stack` deployment root and its adjudicator/merger Apps, because this repository is part of the same deployment. Bootstrap records `--root existing`. Do **not** copy or run a new ceremony. | Run the [consumer root runbook](consumer-root.md) and create your own Apps. Bootstrap records `--root create --app create`. |
| App consent | A repository owner installs/authorizes the existing Apps once if they are not already installed. This is the only App step. | The root principal installs the Apps it created. This is the only App step. |
| Admission secrets | The operator places the ten `CHANGE_HARNESS_*` secret **names** in the `admission` environment, using the same deployment's values. Secrets never enter the repository, `change-harness.yaml`, logs, or agent context. | The operator generates new values for the same ten names and places them in `admission`. |
| Author | Optional. Omit `--author` to use the pull-request principal. Set `--author kilo` when Kilo is the author. | Same. |
| Reviewers | Optional for shadow and R0. Enforcement needs at least one independent reviewer seat; R1 and above need the configured quorum. Keep `reviewers: []` for the first shadow run. | Same. |

The ten names and their verification rules are in [doctor.md](doctor.md). No
repository-scoped copy of those names may remain.

## Five commands

Run these from the doc-harness repository root. The setup block is once per
shell:

```powershell
$CH = "C:\src\change-harness"   # audited checkout at the pinned SHA
Set-Location C:\src\doc-harness
$env:PYTHONPATH = "$CH/src"
$env:GITHUB_TOKEN = "<operator token with repo ruleset and environment access>"
```

### 1. Bootstrap

Install the R0 profile, then let the bootstrap write the config, thin workflow
callers, ownership candidates, and a CODEOWNERS file only when one is absent:

```powershell
New-Item -ItemType Directory -Force profiles | Out-Null
Copy-Item "$CH/profiles/doc-harness.json" profiles/doc-harness.json
python $CH/scripts/consumer_init.py --mode shadow --autonomy R0 --profile auto --root existing
```

For production (`root: own`), use `--root create --app create` in the last
command. If you want Kilo recorded as the author, add `--author kilo`; otherwise
omit it and the PR principal is used.

Before committing, replace `REPLACE_WITH_PINNED_COMMIT_SHA` in
`.github/workflows/change-harness-pr.yml` and
`.github/workflows/change-harness-verdict.yml` with `$CH`'s HEAD SHA. Commit and
open the pull request. The bootstrap never calls GitHub, creates keys, or uploads
secrets.

### 2. Plan repository rules

`consumer-apply` reads the same `change-harness.yaml`. Plan is read-only and
exits non-zero if the live repository is not in the expected shape:

```powershell
python -m change_harness.cli consumer-apply plan --config change-harness.yaml
```

It plans the `change-harness-gate` ruleset, the required
`change-harness/verdict` check, and the `admission` environment with a custom
`main` branch policy and admin bypass disabled.

### 3. Apply repository rules

```powershell
python -m change_harness.cli consumer-apply apply --config change-harness.yaml
```

Apply is additive and idempotent. It creates only the ruleset and environment
that Change Harness owns, never edits an unrelated ruleset, and refuses to
remove existing environment protection. Do not create or edit these rules by
hand; if apply refuses, fix the reported conflict and rerun.

### 4. Doctor

```powershell
python $CH/scripts/doctor.py --repo Agentic-Harness-Stack/doc-harness --environment admission --profile profiles/doc-harness.json --token-env GITHUB_TOKEN
```

Doctor is read-only. It checks the R0/R1 profile, the root-instance distinction,
the `admission` environment, the custom `main` deployment policy, the required
secret names, and that no repository-level copies remain. Proceed only on
`PASS`; its JSON output is the deterministic record.

### 5. Shadow, then enforce

Run the advisory shadow over every open pull request:

```powershell
python $CH/scripts/shadow_github.py --repo Agentic-Harness-Stack/doc-harness --policy $CH/examples/adopters/doc-harness/ownership.example.json --all-open
```

The report must classify ordinary documentation as R0 and the doc-harness truth
documents as C0: `GOVERNANCE.md`, `AGENTS.md`, `docs/process/**`,
`packages/doc-harness-contracts/**`, and `schema/**`. The overlay deliberately
does not include `PROJECT-PANORAMA`, `PROJECT-MAP`, `root/**`, workflows,
lockfiles, or another project's truth documents.

When the report is stable and an independent reviewer seat is ready, promote to
R0 enforcement:

```powershell
python $CH/scripts/consumer_init.py --mode enforce --autonomy R0 --reviewers <independent-seat> --root existing --profile auto --force
```

Commit that change and open the pull request. The required check becomes
blocking after the PR lands. Keep the deployment autonomy at R0: raise it only
through a reviewed policy change, never by editing the example file or a workflow
input.

## What R0 enforcement means

- Ordinary documentation changes can auto-merge through the gate after the
  required verdict, evidence verification, and permit consumption.
- Changes to the five truth-document areas are C0 and still require the root
  path; enforcement does not give an agent authority over them.
- R1 source/test changes need `tests`, a signed seat registry, independent
  attestations, and quorum evidence. The shipped profile defines R1 as
  tests-only; static/docs remain separate CI/R0 checks and are not R1 merge
  authority. The deployment autonomy stays R0, so R1 remains blocked until a
  reviewed policy change raises it.
- Benchmark, soak, and other heavy phases are not in `verify` or `merge` here.
  Add one only when your merge cadence explicitly requires it, and keep it off
  the privileged verifier.

## Running the profile locally before you open a pull request

`ch bootstrap` writes `profiles/change-harness.json`, and `ch verify-profile`
runs it without GitHub, a token, or a workflow. Every flag except `--risk` has a
default matching that generated file, so the command a reader guesses works:

```powershell
ch verify-profile --risk R0
```

Run it in the consumer repository root. The first run on a fresh bootstrap is
red on purpose: the generated profile still holds placeholder commands. Fix
`phases.static.command` and `phases.tests.command` in the profile, then run the
same command again:

```
$ ch verify-profile --risk R0
{
  "ok": true,
  "out": "verification-report.json"
}
```

A failing run names the cause on stdout, so you do not have to open the report
to find out what happened:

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
```

If you omit `--risk`, the usage error prints one complete command you can copy.
The full flag table, the meaning of each `errors` sentence, and a worked example
on a minimal consumer repository are in
[the verification profile design](../design/verification-profile.md#a-complete-consumer-example-with-real-output).

## Failure handling

| Symptom | Action |
|---|---|
| `consumer-apply plan` reports an App installation check | Finish the one App install/consent step for the chosen root option, then rerun plan. |
| `doctor` fails `branch-policy` | Do not edit the live policy by hand. Make `admission` use exactly one custom `main` branch policy and rerun apply. |
| `doctor` fails `repository-secrets` | The operator must remove the repository-level copies of the ten names; environment names are the only allowed copies. |
| `doctor` fails `profile` | Confirm `profiles/doc-harness.json` is the file from this checkout and still has the R0/R1 phases and `R1` includes `tests`. |
| Shadow shows an unexpected C0 path | Fix the ownership overlay or the path list; do not lower a universal C0 rule. |
| Enforce refuses for missing reviewers | Enforcement needs one independent seat. Add `--reviewers` and rerun; shadow/R0 does not require it. |

## Related

- [Consumer root onboarding](consumer-root.md)
- [Environment and R1 readiness doctor](doctor.md)
- [Workflow boundary guard](workflow-boundaries.md)
- [doc-harness adopter example](../../examples/adopters/doc-harness/README.md)
- [Verification profile](../../profiles/doc-harness.json)
- [ADR 0007: the root of trust belongs to each deployment](../adr/0007-root-is-per-deployment.md)