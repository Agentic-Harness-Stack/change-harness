# GitHub base-ref trusted workflow templates

Status: **template + one active copy**. The source stays here; the deliberate
active copy is `.github/workflows/base-ref.yml`. The PPTForge caller remains a
template until a merged harness commit is audited and pinned. GitHub Actions only
executes files under `.github/workflows/`; files in this directory still do
nothing on their own.

## What base-ref means

A pull request can edit its own tests. If CI runs the pull request's tests, a
change can pass by weakening them. Base-ref trusted tests run the tests from
the trusted base commit against the head commit's code:

- `base-ref` is the trusted commit or ref. Its `tests/`, `profiles/`,
  `change-harness.yaml`, `pytest.ini`, `tox.ini`, `setup.cfg`, and
  `conftest.py` are the source of truth when present. Its package metadata is
  also the only source used to install test dependencies.
- `head-sha` is the commit under test. Its code is reached through
  `PYTHONPATH`; its package and build metadata are never installed.
- The workflow checks the base into `base/` and the head into `head/`, overlays
  the trusted base test and configuration paths onto `head/`, installs test
  dependencies from `base/`, re-overlays those paths, and runs `test-command`
  with `head/` as the working directory.

### Build-backend boundary

The head package is never installed. An editable install of the head tree
would execute the pull request's `setup.py` or pyproject build backend before
the trusted tests even start. Instead:

- test dependencies come from base-owned `pyproject.toml` extras (`test`, then
  `dev`) or base-owned `requirements-dev.txt`, `requirements-test.txt`, or
  `requirements.txt`;
- the overlay is applied again after the install, because an installer may
  write into the workspace;
- `head/tests/` and the trusted test configuration are made read-only before
  the test command runs;
- `PYTEST_ADDOPTS` is cleared, and head pytest configuration is neutralized:
  `pytest.ini`, `tox.ini`, and `setup.cfg` are replaced from base, and a head
  `[tool.pytest.ini_options]` table is stripped before the base-owned table is
  appended.

The `test-command` input is a trusted input from the base branch, never a pull
request value. The summary is written as JSON so the command is escaped rather
than interpolated into a shell string.

The head code still executes in this job. The boundary above prevents a pull
request from changing the trusted tests, dependency metadata, or pytest
configuration; it is not a sandbox. The result is advisory unless the runner
itself is isolated.

The result is a summary and an artifact named `base-ref-result`. It is
advisory: this workflow does not create a GitHub App check, a
`change-harness/verdict`, a permit, or a merge decision. A separate
control-plane or verdict path can consume the artifact later; that wiring is
not part of this template.

## Files

| File | Purpose |
| --- | --- |
| `base-ref.yml` | Harness-owned reusable workflow (`on: workflow_call`). Copy it to the harness repository's `.github/workflows/base-ref.yml` only during activation. |
| `pptforge-caller.yml` | Template caller for the PPTForge base branch. Copy it to PPTForge's `.github/workflows/base-ref.yml` after replacing the pin. |

## Pinned SHA

The caller must reference the reusable workflow by a full 40-character commit
SHA, never a branch, tag, or mutable ref:

```yaml
uses: Agentic-Harness-Stack/change-harness/.github/workflows/base-ref.yml@<40-character-audited-sha>
```

The template uses forty zeroes as a placeholder so an accidental copy cannot
silently run against an unaudited revision. Replace it with the audited harness
commit and re-audit on every bump.

## Trust boundary

- The caller runs on `pull_request_target`, so GitHub loads it from the base
  branch. A pull request cannot edit the caller or choose a different reusable
  workflow. Do not switch it to `pull_request`.
- The reusable workflow is read from the pinned harness SHA, so the pull
  request cannot edit the test runner either.
- The head checkout is input data under test, not a source of workflow, tests,
  or configuration.

### Migrating from pull_request to pull_request_target (bootstrap)

When an existing consumer replaces a `pull_request` base-ref caller with the
`pull_request_target` template above, GitHub evaluates `pull_request_target`
from the base branch and `pull_request` from the PR merge ref. The migration PR
itself therefore has the new trigger only in the head and the old trigger only
in the base, so neither one may produce the required `base-ref` check.

Supported bootstrap procedure:

1. In the migration PR, temporarily declare **both** triggers in the same
   caller (`on: [pull_request, pull_request_target]`), while calling the pinned
   external reusable workflow. This lets the required check exist for that
   bootstrap PR. Keep the reusable call pinned to the audited harness SHA.
2. Merge that PR after all required checks pass.
3. Open a follow-up PR that removes the temporary `pull_request` trigger,
   leaving only `pull_request_target`. That follow-up PR is evaluated from the
   now-merged base-branch `pull_request_target` caller, so the required check
   continues to report without a deadlock.

Never remove the `pull_request` trigger in the same PR that first introduces
`pull_request_target`; that is the deadlock this procedure avoids. Do not
weaken or temporarily remove the required check from the ruleset.

### No PR workflow trust

Nothing here trusts a pull request workflow. A green result is advisory
evidence; it is not a required check and it cannot merge anything.

### No secrets

The job requests `contents: read` only. It declares and receives no secret
values, no GitHub App credentials, no `id-token: write`, and no check or
attestation write permission. Do not add `secrets: inherit`.

## Network

The trust decision does not depend on network access. The workflow itself only
needs the two checkouts and the pinned actions. The optional dependency step
uses base-owned metadata with `pip` and therefore needs a package index or a
warmed cache; on an egress-restricted runner, preinstall the test dependencies
in the runner image and replace that step in the harness-owned copy. Tests
should not assume network access at runtime.

## PPTForge usage

Keep PPTForge's existing `quality (3.11/3.12/3.13)` matrix; this template adds
a separate base-ref job. The job uses the repository's existing pytest suite
(`python -m pytest`) with test configuration taken from the base overlay.

1. Land `base-ref.yml` in the harness repository's `.github/workflows/` and
   audit that commit.
2. Copy `pptforge-caller.yml` to PPTForge's `.github/workflows/base-ref.yml`.
3. Replace `0000000000000000000000000000000000000000` with the audited full
   harness commit SHA; adjust the harness owner/name only if it moved.
4. Ensure the PPTForge base commit exposes a `test` or `dev` extra, or a
   `requirements-dev.txt`/`requirements-test.txt`/`requirements.txt`, so the
   dependency step has base-owned metadata. Otherwise preinstall dependencies
   in the runner image and replace that step in the harness-owned copy.
5. Treat the result as advisory. Making it a required status is a separate
   ruleset change and is not part of this template.

The caller passes:

```yaml
base-ref: ${{ github.event.pull_request.base.sha }}
head-sha: ${{ github.event.pull_request.head.sha }}
test-command: python -m pytest
```

## Activation is not performed by this directory

Activating a trusted workflow is a separate reviewed change:

- copy `base-ref.yml` into the harness `.github/workflows/` (this changes the
  workflow digest and pins and is C0-critical in this repository);
- publish and audit the pinned harness commit;
- confirm the consumer base commit carries dependency metadata or preinstall
  dependencies in the runner image;
- copy the caller into PPTForge and replace the placeholder SHA;
- decide whether the status is advisory or required in the ruleset.

Until all of those steps happen, the PPTForge caller remains a template and no
protection, check run, or merge behavior changes. The harness active copy
exists, but it is not usable by a consumer until a merged commit is audited and
pinned.

## Optional project CI starter

`templates/hosts/github/project-ci.yml` is an optional, project-owned starter for quality matrices, private-asset leak scanning, advisory render previews, and branch/SHA-scoped `ci-failure` issue automation. It is not generated or applied automatically by `consumer_init` and must never overwrite an existing consumer `ci.yml`. Copy it only when the project wants the starter, replace the placeholder commands, keep every action SHA pinned, and explicitly register any check names you require in the ruleset plan. Failure tickets are scoped by branch and SHA so a green run on one branch cannot close tickets for another branch or unrelated PR.
