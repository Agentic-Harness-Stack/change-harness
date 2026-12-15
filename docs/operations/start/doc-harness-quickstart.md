# doc-harness quickstart: R0 docs shadow to enforce

Status: active (2026-12-09). Scope: the shortest supported path to run Change
Harness against `Agentic-Harness-Stack/doc-harness` at the **R0 docs** ceiling.
It reaches shadow first and then enforce. R1-R3 stay closed.

This quickstart uses five stages after one setup block. It performs no manual
GitHub ruleset, required-check, or environment editing: `consumer-apply` owns
those writes and `doctor` verifies them.

Every command below was run against a throwaway copy of this flow on
2026-12-09 with `change-harness` at `8d77898` and Python 3.12 on Windows. Where a
command needs state or credentials that a fresh tree does not have yet (a token
with ruleset access, filled and signed root documents), the step has a
**Requires** line and shows the exact refusal it produces without them.

## What this path assumes

> **Precondition: a clean consumer tree with no `root/`.** This path runs on a
> repository that has *not* yet bootstrapped or deployed a root of trust: a fresh
> repository, a fresh branch, or a tree with no `root/` directory. The
> `change-harness` repository itself is a *deployment instance* (it carries
> `root/self-hosted.json` and the full root layout), not a consumer tree; do
> **not** run this quickstart on it. Bootstrap on such a tree exits 1 with
> `--layout lightweight contradicts the root already on disk` and `ch onboard`
> exits 2 with `REFUSED: root/self-hosted.json`. Point `Set-Location` below at the
> consumer clone, not at the change-harness checkout.

- An audited Change Harness checkout. Set `CH` to that directory and check out
  the commit you intend to trust. The generated workflows are pinned to it.
- Python 3.12 (the commands below say `python`; use `python3` on Linux/macOS).
- A `doc-harness` clone on a branch. Work on a branch and open a pull request.
  Never push generated files to `main`.
- One consumer config for bootstrap and `consumer-apply` (this file is
  `change-harness.yaml` by default). Do not keep a second bootstrap config.
- A root layout: this quickstart uses the **lightweight** layout
  (`root/lightweight-policy.json`). The full layout (`root/gates.lock` +
  `root/trust-policy.json`) is the other option; pick one and keep it.
- The R0 docs profile in [profiles/doc-harness.json](../../../profiles/doc-harness.json):
  `static`, `docs`, `lint`, `link`, `build` at R0, plus `tests` for R1. It has no
  benchmark phase, so a normal PR does not run the doc-harness benchmark.

## Minimal human inputs

Change Harness owns the gate, risk classification, permits, and evidence. A
deployment supplies only its root/App identity and the admission secret names.
Choose one root option before bootstrap:

| Input | Blocked: `root: reference` | Supported: `root: own` |
|---|---|---|
| Root of trust | **Blocked in the reference repo:** there is no active root key (ADR 0037/0042), so reusing the factory root cannot sign. Do not reuse the factory or `Agentic-Harness-Stack` root; run the consumer root ceremony with an offline/external signer. | Run the [consumer root runbook](consumer-root.md) and create your own Apps. Bootstrap records `--root create --app create`. |
| App consent | A repository owner installs/authorizes the consumer-owned Apps once. This is the only App step. | The root principal installs the Apps it created. This is the only App step. |
| Admission secrets | The operator places the ten `CHANGE_HARNESS_*` secret **names** in the `admission` environment, using the consumer deployment's own values. Secrets never enter the repository, `change-harness.yaml`, logs, or agent context. | The operator generates new values for the same ten names and places them in `admission`. |
| Author | Optional. Omit `--author` to use the pull-request principal. Set `--author kilo` when Kilo is the author. | Same. |
| Reviewers | Optional for shadow and R0. Enforcement needs at least one independent reviewer seat; R1 and above need the configured quorum. Keep `reviewers: []` for the first shadow run. | Same. |

The ten names and their verification rules are in [doctor.md](doctor.md). No
repository-scoped copy of those names may remain.

## Setup block

Run these from the target repository root (the `doc-harness` clone). The setup
block is once per shell:

```powershell
$CH = "C:\src\change-harness"   # audited checkout at the pinned SHA
Set-Location C:\src\doc-harness
$env:PYTHONPATH = "$CH/src"
# consumer-apply (step 2) and the remote doctor layer in step 4 read
# this. Step 1's bootstrap never calls GitHub and does not need it.
# Scopes: Administration (repository rulesets) write, Environments write,
# Administration read, Actions read, Secrets read.
$env:GITHUB_TOKEN = "<operator token with repo ruleset and environment access>"
```

There are two equivalent entry points into the same `change_harness` package
(`$CH/src` is the package root):

- `python $CH/scripts/consumer_init.py ...` runs the bootstrap script directly.
- `python -m change_harness.cli <command> ...` runs the `ch` CLI, which every
  other step below uses.

Step 1 uses the first because it is the bootstrap's long-standing entry point;
steps 2-5 use the second because `ch` is what the rest of the docs name. Both
were run.

### 1. Bootstrap

Install the R0 profile, then let the bootstrap write the consumer config, thin
workflow callers, ownership candidates, and a CODEOWNERS file only when one is
absent:

```powershell
New-Item -ItemType Directory -Force profiles | Out-Null
Copy-Item "$CH/profiles/doc-harness.json" profiles/doc-harness.json
python $CH/scripts/consumer_init.py --mode shadow --autonomy R0 --layout lightweight --profile profiles/doc-harness.json --root create --app create --dry-run
```

`--dry-run` prints the plan and writes nothing; drop it to write the files.
Three flags matter on a first run:

- `--layout lightweight`. On a tree with no `root/` and no `layout:` key, an
  omitted `--layout` means lightweight and succeeds. Keep the flag anyway: on a
  tree that already carries a full-layout `root/` (as the change-harness
  repository itself does) bootstrap refuses it. The refusal depends on whether
  you *passed* the flag — these are two different messages from two different
  code paths, not two ways of saying the same thing:

  1. **`--layout` passed explicitly, `root/` is full.** The flag is checked
     against the tree on disk first, so this is always the contradiction
     message, whether or not `change-harness.yaml` records a `layout:` key.
     Exit 1:
     `--layout lightweight contradicts the root already on disk: root/ carries trust-policy.json, gates.lock, the full layout.`
  2. **`--layout` omitted, `root/` is full, `change-harness.yaml` has no
     `layout:` key.** Nothing was requested, so there is nothing to contradict;
     bootstrap will not invent the key on a tree it does not own and tells you
     to add it yourself. Exit 1:
     `root/ already carries the full layout (trust-policy.json, gates.lock) but change-harness.yaml has no layout: key.`

  This second message is the one a *flagless* re-run on the change-harness
  repository itself produces. Seeing either message means you are not on a
  clean consumer tree (see the precondition above), and no later step can fix
  it for you. A tree bootstrapped via this block does record
  `layout: lightweight` in `change-harness.yaml`, so the second run of the same
  command agrees with it.
- `--profile profiles/doc-harness.json`. `--profile auto` is a valid value, but
  it picks the profile path itself and then has three outcomes:

  1. **No profile file yet.** It writes a skeleton whose commands are
     `REPLACE_WITH_STATIC_COMMAND` / `REPLACE_WITH_TEST_COMMAND` placeholders
     (plan entry `"action": "create"`), and those placeholders fail
     verification in step 5.
  2. **A usable profile already exists** — parseable JSON with the expected
     schema, every phase carrying a real command, and no `REPLACE_WITH_` text.
     It leaves the file alone (plan entry `"action": "unchanged"`, reason
     `existing verification profile preserved`) and prints
     `existing verification profile used as-is: profiles/change-harness.json`,
     so whatever that file already contains is what step 5 runs.
  3. **A profile exists but is unusable** — placeholder commands, wrong schema,
     or unparseable. It is neither rewritten nor vouched for: the plan reports
     `"action": "skip"` with reason
     `existing file differs; use --force to overwrite`, and there is no
     `used as-is` warning. The file keeps whatever it already contained, so a
     placeholder profile stays a placeholder until you edit it or re-run with
     `--force` (which replaces it with the generated skeleton).

  Naming the copied doc-harness profile makes the file the profile phase
  validates the file you actually run.
- `--root create --app create` for a consumer-owned root. `--root existing` is
  only for a deployment that already completed its root ceremony and has root
  authority on disk; there is no shared factory root (ADR 0037/0040). The
  resolved values appear in the plan under `"resolved"`.

The plan is JSON that starts `{"ok": true, "dry_run": true, ...}` and lists
`"files"` plus `"next_steps"`. To record Kilo as the author, add `--author
kilo`; otherwise omit it and the PR principal is used.

The bootstrap never calls GitHub, creates keys, or uploads secrets. Commit the
generated files and open the pull request. The generated callers pin `uses:` to
`$CH`'s HEAD; there is no placeholder to replace by hand (the bootstrap used to
ask for `REPLACE_WITH_PINNED_COMMIT_SHA`; it no longer writes one). Confirm with:

```powershell
Select-String -Path .github/workflows/change-harness-pr.yml -Pattern 'uses:'
```

### 2. Plan repository rules

`ch onboard` only applies to a repository that *adopted* change-harness. Do not
run it on the change-harness repository itself or on any tree that carries
`root/self-hosted.json`: it exits 2 with
`REFUSED: root/self-hosted.json ... kind='self-hosting': this is a deployment instance, not a consumer tree`.
On the consumer tree, the bootstrap writes the consumer config but not `root/`;
before the rules plan, scaffold the root templates (`apps.yaml`,
`authority.yaml`, `trustees.yaml`, and the layout's policy document) and let
`ch onboard` audit the placeholders:

```powershell
python -m change_harness.cli onboard --repo . --apply
```

Plan-only is `python -m change_harness.cli onboard --repo .`; it starts
`ch onboard (plan) for ...`. On a fresh tree the apply ends with `placeholders:
planned - 22 placeholder(s)` and `policy-bundle: planned - policy document has
no sidecar bundle; sign it offline with ch root sign`. Fill every listed
`REPLACE_WITH_*` before deploying; the readiness check in step 4 fails on them
by design.

**Requires:** root authority. The `root/lightweight-policy.json` you fill must be
signed with the root key that belongs to this deployment, which only the root
principal holds:

```powershell
python -m change_harness.cli root sign --document root/lightweight-policy.json --key <offline key> --key-id <id>
```

`ch root sign` is interactive and refuses non-terminal stdin; that is a control,
not a bug. The remaining steps do not need the signature.

`consumer-apply` reads the same `change-harness.yaml`. Plan is read-only:

```powershell
python -m change_harness.cli consumer-apply plan --config change-harness.yaml
```

`plan` is the default mode (`ch consumer-apply --config ...` is the same call).
It refuses with a named cause when an input is missing, and exits 2:

```text
consumer-apply: error: configuration not found: change-harness.yaml          (run outside the consumer root)
consumer-apply: error: missing GitHub token: set environment variable GITHUB_TOKEN   (run without the token)
```

`change-harness.yaml` must record the adjudicator App non-secret identity in
`app.app_id` (copy it from `root/apps.yaml`; the merger App ID is wrong). With
that present it plans the `change-harness-gate` ruleset, the required
`change-harness/verdict` check bound to that App through the ruleset
`integration_id`, and the `admission` environment with a custom `main` branch
policy and admin bypass disabled. A context-only verdict rule, a rule bound to
another App, or a config without `app.app_id` is reported as drift or blocked,
not as compliant. Exit 0 means the live repository already matches; exit 1 means
there is drift to apply in step 3.

**Requires:** a token with `Administration: repository rulesets` write and
`Environments: write` on the target repository.

### 3. Apply repository rules

```powershell
python -m change_harness.cli consumer-apply apply --config change-harness.yaml
```

Apply is additive and idempotent. It creates only the ruleset and environment
that Change Harness owns, never edits an unrelated ruleset, and refuses to
remove existing environment protection. Do not create or edit these rules by
hand; if apply refuses, fix the reported conflict and rerun.

**Requires:** the same token as step 2.

### 4. Doctor

```powershell
python -m change_harness.cli doctor --repo . --environment admission --token-env GITHUB_TOKEN
```

Doctor is read-only. `--repo .` inspects the current checkout; an `owner/name`
argument is accepted only from inside a checkout (run anywhere else it exits 2
with `no repository root found in the current directory or any parent`). The
profile defaults to the consumer config's `profile:` value, so no `--profile`
flag is needed; add `--profile <path>` only to check a different file.

Local checks always run; the remote layer needs the token. On a tree that just
came out of step 2's scaffold, the output is:

```text
PASS profile: profile loads and defines build/docs/link/lint/static/tests phases, verify/merge cadences, and R0/R1 risks
PASS root-instance: no self-hosted marker; treating this tree as a consumer deployment
WARN template-identity: no root/*.example.* templates found to check while root/ carries trustees.yaml, apps.yaml, authority.yaml, lightweight-policy.json
FAIL live-root-identity: live root still has unfilled scaffold placeholders (fill or remove them before deploying): ...
PASS repository: repository is Agentic-Harness-Stack/doc-harness
RESULT: FAIL (pass=3 warn=1 fail=1)
LAYERS: local=FAIL remote=SKIP
NOTE: remote checks were not run (no token); they did not pass. Set a read-only token and re-run to check the environment.
```

That `FAIL` is the step 2 placeholders, not a broken install. Proceed only on
`RESULT: PASS` with `LAYERS: local=PASS remote=PASS`. `remote=SKIP` is not a
pass. `--json` prints the same checks as the deterministic record.

**Requires:** finished root documents (step 2) for `live-root-identity`, and a
read-only token (`Administration: read`, `Actions: read`, `Secrets: read`) for
the remote layer.

### 5. Shadow, then enforce

Before opening the pull request that escalates, check the profile runs offline:

```powershell
python -m change_harness.cli verify-profile --risk R0 --file profiles/doc-harness.json --out verification-report.json
```

`--file` is required here: `verify-profile` defaults to
`profiles/change-harness.json`, which only exists if the bootstrap wrote a
skeleton (run without `--file` on a tree that copied only the doc-harness
profile, it exits 2 with
`[Errno 2] No such file or directory: 'profiles\\change-harness.json'`).
Against the copied doc-harness profile it runs the full `verify` cadence
(`build`, `docs`, `link`, `lint`, `static`, `tests`) in the current directory;
R0 requires the five non-test phases, while optional `tests` still executes and
can fail the report:

```text
$ python -m change_harness.cli verify-profile --risk R0 --file profiles/doc-harness.json --out verification-report.json
{
  "ok": false,
  "out": "verification-report.json",
  "errors": [
    "phase 'build' did not pass (exit=2 timed_out=False)",
    "phase 'docs' did not pass (exit=2 timed_out=False)",
    "phase 'link' did not pass (exit=2 timed_out=False)",
    "phase 'static' did not pass (exit=2 timed_out=False)",
    "phase 'tests' did not pass (exit=5 timed_out=False)"
  ]
}
```

That red run is correct: the phases are `uv run ...` and expect the full
`doc-harness` toolchain (`uv`, `ruff`, `mypy`, `lint-imports`, the packages).
Run it from the `doc-harness` root after `uv sync`; on a matching tree the same
command exits 0 and starts `{"ok": true, "out": "verification-report.json"}`. A
tree whose profile still records `autonomy_ceiling: R0` refuses R1:

```text
{
  "ok": false,
  "out": "verification-report.json",
  "errors": [
    "blocked: risk R1 exceeds autonomy ceiling R0",
    "required phases not run: static, tests"
  ]
}
```

A skeleton profile whose commands are still `REPLACE_WITH_*` executes nothing
and names each replacement (`phase 'static' has an unfilled placeholder command
...`). This only happens when `--profile auto` *wrote* a skeleton (a tree that
had no `profiles/change-harness.json`); a tree that already had that file kept
its own commands (see the `--profile auto` note in step 1).

The shadow over open pull requests needs GitHub:

```powershell
python $CH/scripts/shadow_github.py --repo Agentic-Harness-Stack/doc-harness --policy $CH/examples/adopters/doc-harness/ownership.example.json --all-open
```

Without `GITHUB_TOKEN` it exits 1 with `GITHUB_TOKEN is required`.
With one it reports each open pull request's predicted risk and evidence gaps.
The report must classify ordinary documentation as R0 and the doc-harness truth
documents as C0: `GOVERNANCE.md`, `AGENTS.md`, `docs/process/**`,
`packages/doc-harness-contracts/**`, and `schema/**`. The overlay deliberately
does not include `PROJECT-PANORAMA`, `PROJECT-MAP`, `root/**`, workflows,
lockfiles, or another project's truth documents.

**Requires:** `GITHUB_TOKEN` (`Pull requests: read`) for the shadow.

When the report is stable and an independent reviewer seat is ready, promote to
R0 enforcement:

```powershell
python $CH/scripts/consumer_init.py --mode enforce --autonomy R0 --layout lightweight --reviewers <independent-seat> --root existing --profile profiles/doc-harness.json --force
```

`--layout` repeats the value from step 1 so the tree's `layout:` key still
agrees; `--layout lightweight` on a lightweight tree is accepted. Commit that
change and open the pull request. The required check becomes blocking after the
PR lands. Keep the deployment autonomy at R0: raise it only through a reviewed
policy change, never by editing the example file or a workflow input.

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

## Pinning workflow callers later

The bootstrap already pins `uses:` to `$CH`'s HEAD. To move the two callers to a
new audited ref, use the reviewed pin-line record instead of a hand edit:

```powershell
python -m change_harness.cli pin apply --root . --record establishments/<slug>.pin.json --actor <github-login> --audited-ref <sha> --dry-run
```

`--dry-run` prints the refusal or the intended writes and changes nothing. This
step is not part of the first bootstrap.

## Failure handling

| Symptom | Action |
|---|---|
| `consumer_init.py` exits 1 with `--layout lightweight contradicts the root already on disk` | You are not on a clean consumer tree: the tree already carries a full-layout `root/` (e.g. the change-harness repository itself, or a tree bootstrapped with `--layout full`). Bootstrap on a tree with no `root/` (a fresh clone/branch), or delete `root/` on a tree you have not deployed, then rerun. |
| `consumer_init.py` exits 1 with `root/ already carries ... but change-harness.yaml has no layout: key` (only when `--layout` is omitted) | Add the matching `layout: lightweight` (or `full`) line to `change-harness.yaml` by hand, or delete `root/` on a tree you have not deployed, then rerun. |
| `onboard` exits 2 with `REFUSED: root/self-hosted.json ... kind='self-hosting'` | The tree is a deployment instance (change-harness itself), not a consumer tree. Run `ch onboard` on the adopted consumer repository instead; there is nothing to onboard on the harness repository. |
| `onboard` lists many `REPLACE_WITH_*` | Fill each one in `root/`; the list is the audit, not an error. Sign `root/lightweight-policy.json` with the deployment root key offline. |
| `consumer-apply plan` reports an App installation check | Finish the one App install/consent step for the chosen root option, then rerun plan. |
| `consumer-apply plan` reports `app.app_id` missing or blocked | Copy the adjudicator (not merger) `app_id` from `root/apps.yaml` into `change-harness.yaml`, then rerun plan. The verdict check is not considered App-bound without it. |
| `consumer-apply ...` exits 2 with `configuration not found` | Run it from the consumer root, or pass `--config <path>`. |
| `consumer-apply ...` exits 2 with `missing GitHub token` | Set `GITHUB_TOKEN` in the same shell (setup block). |
| `doctor` exits 2 with `no repository root found` | Run it inside the consumer checkout and pass `--repo .`. |
| `doctor` fails `branch-policy` | Do not edit the live policy by hand. Make `admission` use exactly one custom `main` branch policy and rerun apply. |
| `doctor` fails `repository-secrets` | The operator must remove the repository-level copies of the ten names; environment names are the only allowed copies. |
| `doctor` fails `live-root-identity` | Fill or remove the placeholders `root/` still carries (step 2). |
| `doctor` fails `profile` | Confirm the consumer config names the profile you copied and it still has the R0/R1 phases with `tests` in `R1`. |
| `verify-profile` says `No such file or directory: 'profiles\\change-harness.json'` | Pass `--file profiles/doc-harness.json`; the default path only exists when the bootstrap wrote a skeleton. |
| `shadow_github.py` exits 1 with `GITHUB_TOKEN is required` | Export the token in the same shell. |
| Shadow shows an unexpected C0 path | Fix the ownership overlay or the path list; do not lower a universal C0 rule. |
| Enforce refuses for missing reviewers | Enforcement needs one independent seat. Add `--reviewers` and rerun; shadow/R0 does not require it. |

## Running the profile locally before you open a pull request

`ch verify-profile --risk R0 --file profiles/doc-harness.json` is the offline
command from step 5, and `ch verify-profile --risk R0` is the same run against
the default `profiles/change-harness.json` that the bootstrap writes when it is
given `--profile auto`. Both print JSON on stdout: `"ok": true` with
`"out": "verification-report.json"` when every required phase passes, and
`"errors": [` naming each failed phase or blocked risk otherwise, including
`blocked: risk R1 exceeds autonomy ceiling R0`. The full flag table, the meaning
of each `errors` sentence, and a worked example on a minimal consumer repository
are in
[the verification profile design](../../design/verification/verification-profile.md#a-complete-consumer-example-with-real-output).

## Related

- [Consumer root onboarding](consumer-root.md)
- [Environment and R1 readiness doctor](doctor.md)
- [Workflow boundary guard](../gate/workflow-boundaries.md)
- [doc-harness adopter example](../../../examples/adopters/doc-harness/README.md)
- [Verification profile](../../../profiles/doc-harness.json)
- [ADR 0007: the root of trust belongs to each deployment](../../adr/0007-root-is-per-deployment.md)
