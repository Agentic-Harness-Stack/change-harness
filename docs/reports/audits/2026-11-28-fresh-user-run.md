# A fresh user actually ran it: what worked, what stopped them

> Historical point-in-time record; not current authority. See ADR 0040/0041-0044.


Status: measured on `main` at `464cba7` (2026-11-28, Asia/Shanghai).
Scope: one person who had never used Change Harness, following only
[`install.md`](../../operations/start/install.md) and
[`consumer-root.md`](../../operations/start/consumer-root.md), on Windows
PowerShell with Python 3.12.14, network through a proxy, no cosign, no GitHub token.
This document records what was actually executed and what actually happened. Every
claim below has the command and its output next to it. Nothing here is a plan.

## Why this report exists

The charter's first criterion is "a brand-new user can get through deployment in one
go". A criterion nobody has tried to satisfy is not satisfied, and a criterion tested
by the people who wrote the code is a weaker test than one run by someone who only has
the docs. This run was done that way: clean virtual environment, clean git repository,
docs only.

## What the user did, in order

### 1. Install into a clean virtual environment

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e "<path to the checkout>[test]"
.venv\Scripts\ch.exe version        # 0.1.0.dev0
.venv\Scripts\ch.exe --help         # exit 0
```

`pip install` exited 0 and pulled `PyNaCl`, `cffi`, `pycparser`, `PyYAML`, `ruff`.
`ch version` printed `0.1.0.dev0`. That part of `install.md` is correct as written.

### 2. `ch bootstrap --dry-run` on a repository with no project files

First attempt was a directory containing only a two-file Python script and no
manifest. The preview was honest about it:

```
"no Python, Node, or Go project detected; review the profile skeleton before enabling enforce"
"no build or test command detected; the profile contains placeholders"
"profile profiles/change-harness.json contains placeholder commands; edit it before enforce"
```

Fail-closed and clearly worded. The user understands what to fix. Good.

### 3. Same run after adding `pyproject.toml`

```
ch bootstrap --repo acme/fresh-app --mode shadow --force
```

Result: `1 create, 5 update, 0 skip, 5 unchanged`, warning count dropped to the single
CODEOWNERS notice, and the generated profile stopped carrying placeholders:

```json
"static": {"command": "python -m compileall -q src", "timeout": 300},
"tests":  {"command": "python -m unittest discover -s tests", "timeout": 900}
```

Detection keys on `pyproject.toml` / `setup.py` / `requirements.txt`. A Python file
tree with no manifest is not detected. That is defensible, but see R-3: the preview
said "no project detected" while a `src/` + `tests/` tree was sitting right there.

### 4. `ch doctor`

```
PASS profile / PASS root-instance / WARN template-identity / PASS live-root-identity / PASS repository
RESULT: WARN (pass=4 warn=1 fail=0)
NOTE: remote checks were not run (no token); they did not pass.
```

The WARN was true — the user had not scaffolded a root yet. The note that skipped
remote checks "did not pass" is the right kind of honesty: SKIP is not PASS.

### 5. `ch verify-profile`, including a deliberately broken test

```
ch verify-profile --risk R0 --out verify-r0.json     # exit 0
```

With a failing test added to `tests/`, `R0` refuses to run at all:

```
"blocked": true, "reason": "risk R1 exceeds autonomy ceiling R0",
"missing": ["static", "tests"], "passed": false
```

The process exit code was 1; `exit` is not a field of
`change-harness/verification-report/v0.1`.

That is correct fail-closed behaviour, and it is the behaviour a fresh user meets by
default, because `ch bootstrap` writes `autonomy_ceiling: "R0"`. The trap is R-2.

### 6. Root scaffold, then `ch doctor` again

```
python scripts/init_consumer_root.py --out .
```

Wrote `root/{apps,authority,trustees}.yaml`, `root/gates.lock`, two `*.example.json`
files. `ch doctor` then reported `RESULT: PASS (pass=5 warn=0 fail=0)`.

### 7. `ch root verify` before any root exists

```
ch root verify --document root/trust-policy.json --public-key root/trustees.public.pem
  verdict: unavailable / detail: public key root\trustees.public.pem is missing / exit 3
ch root verify --document root/trust-policy.json
  verdict: unavailable / detail: cannot read document / exit 3
```

Three-valued verdict, `unavailable` distinguished from `mismatch`, exit 3. This is the
"one value may not carry two meanings" rule being followed properly.

## Findings

Severity is assigned with the charter's rule: P0 blocks a criterion, P1 corrodes
credibility, P2 is hygiene.

### R-1 (withdrawn) `ch --help` exit code

An earlier draft of this report recorded `ch --help` exiting `-1` and raised it as a
P1. That measurement did not hold under re-test: invoked directly, and through
`subprocess`, `ch --help` exits **0**, `ch version` exits **0**, and an unknown
subcommand exits **2**. `cli.py` has no `return -1` path. The `-1` was a measurement
artefact on this machine, not a defect. Withdrawn; nothing to fix.

### R-2 (P1) The bootstrap default leaves no zero-edit path to a verification that requires tests

`ch bootstrap` writes `autonomy_ceiling: "R0"` and, when no `docs` phase is detected,
`risks.R0: []`. The ceiling is
the trap, not the empty list: asking for `R1` — the class that actually requires
`static` + `tests` — is refused outright with `risk R1 exceeds autonomy ceiling R0`,
a ceiling the user never chose and was never told about. `R0` itself is not unsafe: it
still selects the cadence's phases, still runs them, and still counts a failure in
`failed` and `passed: false` (measured, and pinned by a regression test). It just
demands no phase be *present*, so a green `R0` report says "nothing that ran,
failed" rather than "the tests passed". What is missing is narrower than "a green
report": a fresh user has no zero-edit path to a report that both runs the tests and
fails without them. `ch verify-profile --risk R0` at step 5 *is* zero-edit and does run
the phases — but it demands none of them, so its green means only that nothing it ran
failed, and a project whose tests never run at all would look the same. The scaffold
should
pick the ceiling from the detected project, or `bootstrap`'s `next_commands` should
include the one command that raises it. Today it includes neither.

### R-3 (P2) "no project detected" fires on a detected-looking tree

`src/` + `tests/` with valid Python and no manifest produced "no Python, Node, or Go
project detected". The message is right about the manifest and misleading about the
tree. Wording only; behaviour (placeholder profile) is correct.

### R-4 (P2) `consumer-root.md` step 6 and `init_consumer_root.py` disagree about `trust-policy.example.json`

The doc says `cp root/trust-policy.example.json root/trust-policy.json`; the scaffolder
did not write `root/trust-policy.example.json` at all in the `full` layout (it wrote
`seat-registry.example.json` and `standing-grants.example.json`; the `lightweight`
layout ships `lightweight-policy.example.json` instead). The doc does warn that no step
creates the policy,
and the file may live only in the change-harness checkout (`root/*.example.*`), but a
fresh user in *their* repository will hit a missing file at step 6. This needs one
sentence: "copy it from the harness checkout".

### R-5 (P2) The `ch root sign` help text points at a PowerShell path from the harness checkout

`ch root --help` describes `sign` as "interactive only; see docs/adr/0007 and
docs/operations/start/consumer-root.md", whose step 8 runs `scripts/ceremony/root_sign_policy.ps1`
from the harness checkout. A consumer who installed the package has neither `docs/` nor
`scripts/`. The workflow is possible but the installed CLI does not say where the
files come from.

## What this means for the four criteria

| Criterion | Status after this run | Basis |
|---|---|---|
| ① Fresh user deploys in one go | **PASS with one P1 caveat** | steps 1–6 executed end to end; R-2 leaves no zero-edit path to a verification that requires tests, only to one whose ceiling refuses the risk that does |
| ② `ch` CLI covers the whole flow | **PARTIAL** | bootstrap / doctor / verify-profile / root verify all exercised; `root sign` and the GitHub App + ceremony steps still require the harness checkout |
| ③ One real project runs | PASS (unchanged) | prior real-repository run; this run reproduces the same path on a fourth tree |
| ④ Docs match reality | **improved, 2 gaps open** | R-4 is a doc/behaviour mismatch; R-2 is a default that the docs do not disclose |

## Recommended next actions, in order

1. R-2: make `bootstrap`'s `next_commands` name the ceiling raise, so a fresh user's
   second command can actually verify something.
2. R-4: one sentence in `consumer-root.md` step 6 about where the template lives.
3. R-3 / R-5: wording, next time the docs are edited.

None of R-2…R-5 requires touching `root/`, `scripts/`, or `.github/`, so a fix can land
without a gate re-pin.
