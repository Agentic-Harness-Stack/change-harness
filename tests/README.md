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
