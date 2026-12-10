# Tests

`tests/` contains PR-editable unit, contract, integration, and workflow tests.
It is R1 (test-only) by policy. The main-controlled admission tests (historically
called the hidden oracle) are **not** here; they live in `gate/admission-tests/`
and are copied by the verdict workflow from `main`.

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
it without an error. `test_discovery_manifest.py` derives the expected IDs from
the source tree and fails if discovery finds fewer, so a move cannot silently
shrink the suite; update `discovery-manifest.json` only for an intentional
removal. Use `tests.paths.repo_root()` instead of `Path(__file__).parents[N]`
for repository paths so a test keeps working one directory deeper.

## Service tests

The control-plane service tests live in `services/control-plane/tests` and are
run by the hosted `service-authority` CI job, which installs
`-e . -e "services/control-plane[server]"`. That tree has its own
`discovery-manifest.json` and `test_discovery.py` count guard. Only
`test_control_plane_hosts.py` (core adapters),
`test_control_plane_import_boundary.py` stay in this flat tree;
`tests/package/test_control_plane_packaging.py` lives in the package tier;
`test_discovery_manifest.py` fails if any other
`test_control_plane_*` file reappears here.
