# Contributing

Change Harness is in v0.1 public preview. Start with [README.md](README.md) and [docs/operations/start/install.md](docs/operations/start/install.md); read `docs/rfc/0001-change-harness.md` and `docs/reviews/archive/0001-findings.md` before proposing changes.

## Rules

- C0 paths (`root/**`, gate code, workflows, policy, schemas, agent permissions) require the root principal.
- Do not add secrets, private keys, or real PII.
- Keep upstream integrations behind adapters; do not fork upstream projects.
- Add negative tests for authorization, replay, stale head, stacked PR, and test-change evidence.
- Use DCO sign-off.

## Commit messages

Use this subject and body shape:

```text
<type>(<scope>): <imperative summary>

Why:
- problem, risk, or owner decision; link the issue/ADR when one exists

What:
- behavior or artifact that changed; boundaries and explicit non-goals

Authority/Risk:
- risk class (R0-R3 or C0) and why it applies
- for C0, pin, root, policy, or workflow changes: approver and approval evidence
- compatibility, security, migration, or rollout impact

Validation:
- exact commands or CI runs, including negative cases and fail-closed evidence
- docs-only changes: link/layout checks and `git diff --check`

Base/Stack:
- base SHA or branch; parent PR and merge order for stacked changes

Refs:
- issue, ADR, PR, or external evidence
```

`<type>` is one of `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, or
`security`; `<scope>` is the area touched (for example `gate`, `policy`,
`verify`, or `docs`). Keep the subject imperative and under ~72 characters. A
one-line commit is acceptable only for typo-only or formatting-only changes.

Rules:

- One logical change per commit. Do not mix docs-only edits with C0, pin, root,
  or policy changes, and do not bundle unrelated refactors.
- Say whether documentation describes **current** behavior or a **target**
  state. A target-only change must not read as if it has shipped.
- Record multi-agent work in trailers, for example `Co-authored-by:` and
  `Agent:`, so provenance survives squash and cherry-pick.
- Never add secrets, private keys, tokens, or real PII to commits, PRs, or logs.
- Use DCO sign-off (`git commit -s`).

## Pull requests

Fill in the PR template: **Why**, **What changed**, **Authority/Risk**,
**Validation**, **Rollback**, and **Follow-ups**. Include the risk class
(R0-R3/C0), any pin/root/policy impact and owner approval for C0, the base SHA,
parent PRs for stacked changes, and exact validation (tests, negative cases,
gitleaks, `git diff --check`). Link the governing issue/ADR; do not use a
description that only lists files changed.

There is no commitlint dependency. This convention is enforced by review.

## Running the tests

Use the same command CI uses. The package is a src-layout without an installed
entry point, so a bare `pytest` or `python -m unittest` will fail to import
`change_harness` and report failures that are not real.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

On Windows (PowerShell):

```powershell
$env:PYTHONPATH="<repo>\src"; py -3 -m unittest discover -s tests -v
```

Two traps worth naming, because each has already cost someone an hour:

- **`pytest` gives false failures here.** It is not what CI runs, and without
  `PYTHONPATH=src` the package does not import at all. A wall of failures under
  pytest says nothing about the code.
- **PowerShell reports exit code 1 for a passing run.** `unittest` writes its
  progress dots to stderr, which PowerShell surfaces as a
  `NativeCommandError`. Read the `Ran N tests ... OK` line, not the exit code.

Before concluding that a change broke something, confirm the module imported from
the tree you meant to test:

```bash
python -c "import change_harness; print(change_harness.__file__)"
```

A path outside the repository means the test result is about some other code.

## License

Apache-2.0.
