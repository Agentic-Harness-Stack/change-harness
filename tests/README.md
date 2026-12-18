# Tests

`tests/` is the PR-editable test tree. It is R1 (test-only) by policy. The
main-controlled admission tests (historically called the hidden oracle) are
**not** here; they live in `gate/admission-tests/` and are copied by the verdict
workflow from `main`.

## Tiers

| Tier | Purpose |
|---|---|
| `tests/unit/` | pure logic; fake clocks/transports; no repo scan, subprocess, or network |
| `tests/contract/` | static architecture, docs, pins, policy, schema, CI and test-infrastructure contracts |
| `tests/integration/` | temp repos, git, CLI subprocess, packaging and cross-module flows |
| `tests/e2e/` | end-to-end admission and runtime flows |
| `tests/workflows/` | workflow/action contract tests (documented subject-specific exception) |
| `tests/package/` | packaging/build contract tests (documented subject-specific exception) |
| `tests/ui/` | Playwright prototype + production console specs; requires Node/Playwright deps |
| `tests/formal/` | bounded formal landing model; not a live implementation proof |
| `tests/fixtures/` | shared fixture data |
| `services/control-plane/tests/` | service-local tests with their own discovery manifest |

The flat `tests/test_*.py` count is **0**. `tests/contract/test_test_tree_policy.py`
enforces that it cannot grow again. A new subdirectory needs `__init__.py` or
`unittest discover` silently skips it; `test_test_discovery.py` guards that.

Use `tests.paths.repo_root()` instead of `Path(__file__).parents[N]` for
repository paths, and `TESTS_ROOT` for fixtures/helpers, so a test keeps working
one directory deeper. Update `discovery-manifest.json` only for an intentional
count change; `test_discovery_manifest.py` fails if discovery finds fewer tests.

## Commands

Visible root suite:

```bash
PYTHONPATH=src:scripts python3 -m unittest discover -s tests
```

Tier suites:

```bash
PYTHONPATH=src:scripts:tests python3 -m unittest discover -s tests/unit
PYTHONPATH=src:scripts:tests python3 -m unittest discover -s tests/contract
PYTHONPATH=src:scripts:tests python3 -m unittest discover -s tests/integration
PYTHONPATH=src:scripts:tests python3 -m unittest discover -s tests/e2e
PYTHONPATH=src:scripts:tests python3 -m unittest discover -s tests/workflows
```

UI browser specs:

```bash
npm --prefix tests/ui ci
npm --prefix tests/ui run test:production
```

Service-local suite (install the package extras first):

```bash
python3 -m unittest discover \
  -s services/control-plane/tests -t services/control-plane/tests
```

Node gate tests live with the gate they test:

```bash
npm --prefix gate/github test
```

Hidden admission oracle:

```bash
PYTHONPATH=src:scripts python3 -m unittest discover -s gate/admission-tests
```

Release validation runs all four suites: root, service-local, Node and hidden.

## Expected skips

Root suite: three tests require real root/cosign material and one requires an
establishments/ directory; service suite: one FastAPI-absence test is not
applicable when the server extra is installed. Optional tooling skips (ruff/mypy
absent) depend on the installed test extras. Any other skip is unexpected and
must be fixed or explicitly documented.

The release-matrix `local` profile (root=4, service=1) and `ci` profile (root=4,
service=0) are checkout profiles. The manual `v02-acceptance.yml` workflow uses
the named `acceptance` profile (`root=14,service=2`); keep that profile, the
workflow, and this document in sync when optional/material skips change.

## Service tests

All control-plane service tests live under `services/control-plane/tests` and
are not discovered by the root suite. That tree has its own
`discovery-manifest.json` and `test_discovery.py` count guard.
`tests/package/test_control_plane_packaging.py` covers the package/image
boundary. `test_discovery_manifest.py` fails if a `test_control_plane_*` file
reappears in the root or tier trees instead of the service package.

`test_repository_layout.py` guards the `gate/` versus `tests/` boundary; do not
weaken it to make a move pass.

## Coverage ratchet

```bash
python3 tests/coverage_ratchet.py          # check root + service baselines
python3 tests/coverage_ratchet.py --update # intentional baseline refresh
```

The ratchet measures in-process branch coverage for `src/change_harness` and
`services/control-plane/src/control_plane`; subprocess-only paths are covered by
their integration tests, not by this percentage.

## Known gaps (not testable yet)

The design audit (`docs/design/audit-2026-12-10.md`, retained in the audit
history) lists target/implementation gaps that current code does not implement.
They are intentionally **not** represented as green tests:

| Gap | Status |
|---|---|
| Live governance: verdict/root-approval required checks, no always-bypass | not testable yet; requires ruleset/live owner action |
| Active root key, root-approval nonce replay, forge lock | not testable yet; requires operator/root material |
| Provider-neutral admission fields and R1 root-signed registry | not testable yet; feature not implemented |
| C0 live grant artifact/loader, quorum recomputation, no-test-change enforcement | not testable yet; feature not implemented |
| Unsigned ledger/receipt producer and online transparency admission | not testable yet; target design |
| HA/managed service, live GitHub App/merge queue | out of scope for the v0.1 core test matrix |

When any of these lands, add a tiered test under `tests/unit`, `tests/contract`
or `tests/integration` and remove its row. Do not add a passing test for absent
behavior.

Mutation status: the bounded `local_ui/workspace.py`, `root/c0_approval.py`,
`verification/permit.py`, `policy/roles.py` and `verification/receipt.py`
mutmut audit is reproducible and trusted for those modules. The focused run proves the tests import the generated `mutants/` tree
(`test_mutation_import_provenance`), kills a known UTC mutant, and reports
**2615 killed / 76 survived / 0 no-tests** out of 2691 generated mutants
(workspace: 659/53; C0 approval: 219/8; permit: 550/3; roles: 237/0;
receipt: 950/12). Workspace survivors are
triaged as equivalent or unreachable on the covered paths, C0's eight are
equivalent `Z`-normalization and UTF-8 encoding mutants on Python 3.12, and
permit's three are equivalent missing-risk-class default mutants. Commands,
proof mutants and the full survivor triage are in `tests/mutation/README.md`.
This remains a bounded module audit, not a whole-project mutation score.
Mutation stays an optional extra (`pip install "mutmut>=3.10,<4"`; see the
`mutation` extra) and is never a normal test dependency.

## Release matrix

One command reproduces the four suites and checks the expected skip counts. It
is a release-validation entry point, not part of the PR fast path:

```bash
PYTHONPATH=src:scripts:tests python3 tests/run_release_matrix.py \
  --evidence /tmp/change-harness-matrix.json \
  --log-dir /tmp/change-harness-matrix-logs
```

Select suites with `--suites` (`root`, `service`, `node`, `hidden`; space or
comma separated) or use `--root-only` as shorthand for `--suites root`. The
runner does not install packages.

Expected skips come from a named profile:

| Profile | Root | Service | Use |
|---|---:|---:|---|
| `local` (default) | 4 | 1 | checkout without the service `server` extra |
| `ci` | 4 | 0 | CI with `services/control-plane[server]` installed, so the FastAPI-absence skip does not apply |
| `acceptance` | 14 | 2 | manual hosted `v02-acceptance.yml` profile for optional/material environment skips |

Override individual entries with `--expected-skips`, for example
`--expected-skips root=4,service=0`. Any other skip is a failure.

`--evidence PATH` writes a deterministic JSON document (git SHA, profile,
resolved expected skips, selected suites, counts and command) on both success
and failure. A failed suite also records `check`, `error` and its full
ANSI-free output there. `--log-dir DIR` writes one full `<suite>.log` per suite.
Failures print a single `release-matrix: <suite> (<check>): <reason>` line to
stderr; if no evidence or log was requested, the full output is printed instead.
Console and evidence output never contains ANSI colour codes.
