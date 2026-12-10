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
applicable when the server extra is installed. Any other skip is unexpected and
must be fixed or explicitly documented.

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
