# consumer-repo fixture

A deliberately minimal consumer repository: no `root/`, no CI workflows and no
change-harness wiring. `tests/test_consumer_smoke.py` stages a copy of this
directory and runs `ch bootstrap`, then `ch doctor`, then `ch verify-profile`
against it, which is the path a real adopter walks.

The module is stored as `hello.py.txt`, not `hello.py`. `test_test_manifest`
collects every `.py` file under `tests/` and rejects a path it cannot turn into
a module name, and `tests/fixtures/consumer-repo/hello.py` is exactly that. The
smoke test renames it back to `hello.py` when staging, so bootstrap detection
still sees a real top-level Python module.

`.github/workflows/.gitkeep` exists only because git does not track empty
directories: the fixture has to look like a fresh repository with no workflows.
