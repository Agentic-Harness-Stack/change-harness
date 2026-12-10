"""Pin the property that was broken: the child must be able to name the install.

Two things must hold for a test that probes the isolated install to work:

1. `DEPS_DIR` survives into the child environment (this is the fix);
2. nothing secret comes with it (the allowlist still excludes tokens).

Both are asserted against the real `_child_env`, not by reading the constant.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = repo_root() / "scripts" / "trusted_tests.py"


def _load():
    scripts = str(SCRIPT.parent)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    spec = importlib.util.spec_from_file_location("trusted_tests_under_test2", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


subject = _load()


class ChildEnvAllowlistTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_deps_dir_reaches_the_child_through_pythonpath(self) -> None:
        """The deps prefix is handed over as an import path, not through os.environ."""
        deps = self.root / "ch-deps"
        (deps / "bin").mkdir(parents=True)
        with unittest.mock.patch.dict(os.environ, {"DEPS_DIR": str(deps)}):
            env = subject._child_env([self.root / "src", deps])
        self.assertIn(str(deps), env["PYTHONPATH"].split(os.pathsep))
        self.assertNotIn("DEPS_DIR", env)

    def test_a_token_is_still_excluded(self) -> None:
        """Widening the allowlist must not widen it to credentials."""
        with unittest.mock.patch.dict(
            os.environ,
            {"GH_TOKEN": "secret", "GITHUB_TOKEN": "secret", "DEPS_DIR": str(self.root)},
        ):
            env = subject._child_env([self.root / "src"])
        self.assertNotIn("GH_TOKEN", env)
        self.assertNotIn("GITHUB_TOKEN", env)

    def test_an_arbitrary_variable_is_still_excluded(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"SOME_RANDOM_VAR": "x"}):
            env = subject._child_env([self.root / "src"])
        self.assertNotIn("SOME_RANDOM_VAR", env)


import unittest.mock  # noqa: E402  (used above via unittest.mock)

if __name__ == "__main__":
    unittest.main()
