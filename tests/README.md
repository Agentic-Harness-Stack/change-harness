# Tests

`tests/` contains PR-editable unit, contract, end-to-end, and workflow tests.
It is R1 (test-only) by policy. The main-controlled admission tests (historically
called the hidden oracle) are **not** here; they live in `gate/admission-tests/`
and are copied by the verdict workflow from `main`.

Tiers live in subdirectories: `tests/unit/`, `tests/contract/`, `tests/e2e/`,
`tests/workflows/`, `tests/package/`, and `tests/integration/`. The workflow
tier holds the CI, merge-group, Node gate, scorecard, and workflow-security
guards. The package tier holds distribution, native, container, and public
bundle packaging guards; the integration tier holds third-party integration
manifests, readiness, and upstream pin parity.

Run the visible suite:

```bash
PYTHONPATH=src python -m unittest discover -s tests -q
```

Node gate tests live with the gate they test:

```bash
node --test gate/github/tests/merge_pr.test.mjs
```

`tests/fixtures/` holds shared fixture data. `test_repository_layout.py` guards
the `gate/` versus `tests/` boundary; do not weaken it to make a move pass.

## Moving tests into tiers

A new subdirectory needs an `__init__.py` or `unittest discover -s tests` skips
it without an error. `tests/contract/test_discovery_manifest.py` derives the
expected IDs from the source tree and fails if discovery finds fewer, so a move
cannot silently shrink the suite; update `discovery-manifest.json` only for an
intentional removal. The contract tier carries the test-infrastructure guards
(`test_helpers_contract`, `test_test_dependency_coverage`,
`test_test_names_are_readable`); `tests/workflows/` carries the workflow
definition and gate guards; `tests/package/` carries the packaging and bundle
guards; `tests/integration/` carries the integration-manifest and pin-parity
guards. Use `tests.paths.repo_root()` instead of `Path(__file__).parents[N]`
for repository paths so a test keeps working one directory deeper.
