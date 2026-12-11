"""Pin the child environment contract for the trusted test subprocess.

Dependencies now reach the suite as explicit import paths (`--deps-dir` becomes
an entry of `_child_env`'s PYTHONPATH argument); the environment itself stays a
minimal allowlist and this module never prepends PATH entries. These tests call
the real function and assert on the environment it returns.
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

HERE = repo_root()
SCRIPT = HERE / "scripts" / "trusted_tests.py"


def _load():
    # The script imports its sibling `trusted_evidence` by name, which is how the
    # package installs it; make scripts/ importable before executing the file.
    scripts = str(SCRIPT.parent)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    spec = importlib.util.spec_from_file_location("trusted_tests_under_test", SCRIPT)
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


class ChildEnvPathTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_pythonpath_entries_keep_their_order(self) -> None:
        deps = self.root / "ch-deps"
        deps.mkdir()
        env = subject._child_env([self.root / "src", deps])
        self.assertEqual(
            env["PYTHONPATH"].split(os.pathsep),
            [str(self.root / "src"), str(deps)],
        )

    def test_inherited_path_is_left_alone(self) -> None:
        env = subject._child_env([self.root / "src"])
        inherited = {
            key: value for key, value in os.environ.items()
            if key.upper() in subject._ENV_ALLOWLIST
        }.get("PATH", "")
        self.assertEqual(env.get("PATH", ""), inherited)

    def test_no_path_entry_is_invented_for_deps(self) -> None:
        deps = self.root / "ch-deps"
        (deps / "bin").mkdir(parents=True)
        env = subject._child_env([self.root / "src", deps])
        parts = [Path(part) for part in env.get("PATH", "").split(os.pathsep) if part]
        self.assertNotIn(deps / "bin", parts)


if __name__ == "__main__":
    unittest.main()
