"""Pin the PATH wiring: an isolated install's scripts must be visible to the child.

Before this change the trusted test subprocess inherited the runner's PATH unchanged,
so a tool installed into `$DEPS_DIR/bin` was invisible and any test probing for it
with `shutil.which` skipped - which the zero-skip rule reports as a failure.

These tests call the real function and assert on the environment it returns.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "trusted_tests.py"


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

    def test_posix_script_dir_is_prepended(self) -> None:
        deps = self.root / "ch-deps"
        (deps / "bin").mkdir(parents=True)
        env = subject._child_env([self.root / "src"], deps)
        first = env["PATH"].split(os.pathsep)[0]
        self.assertEqual(Path(first), deps / "bin")

    def test_windows_script_dir_is_prepended(self) -> None:
        deps = self.root / "ch-deps"
        (deps / "Scripts").mkdir(parents=True)
        env = subject._child_env([self.root / "src"], deps)
        parts = [Path(p) for p in env["PATH"].split(os.pathsep) if p]
        self.assertIn(deps / "Scripts", parts)

    def test_no_deps_dir_leaves_path_alone(self) -> None:
        env = subject._child_env([self.root / "src"])
        inherited = {
            k: v for k, v in os.environ.items() if k.upper() in subject._ENV_ALLOWLIST
        }.get("PATH", "")
        self.assertEqual(env.get("PATH", ""), inherited)

    def test_a_missing_script_dir_is_not_invented(self) -> None:
        deps = self.root / "ch-deps"
        deps.mkdir()
        env = subject._child_env([self.root / "src"], deps)
        for part in env.get("PATH", "").split(os.pathsep):
            if part:
                self.assertNotEqual(Path(part), deps / "bin")

    def test_only_the_script_dir_is_added(self) -> None:
        """The deps root itself must not be exposed - only bin/ or Scripts/."""
        deps = self.root / "ch-deps"
        (deps / "bin").mkdir(parents=True)
        env = subject._child_env([self.root / "src"], deps)
        self.assertNotIn(str(deps), env["PATH"].split(os.pathsep))


if __name__ == "__main__":
    unittest.main()
