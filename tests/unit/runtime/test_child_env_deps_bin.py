"""The child names its dependency bin directory, and nothing else widens.

Two needs were being confused: importing a module (``PYTHONPATH`` is enough) and
executing an installed tool (the child must know where the executable is). A test
that asserts the second by inspecting ``PATH`` cannot tell a correct implementation
from one that hands the child the whole parent environment, so assert the named
variable and the boundary together.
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
    spec = importlib.util.spec_from_file_location("trusted_tests_deps_bin", SCRIPT)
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


class ChildEnvDepsBinTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.deps = Path(self.tmp.name) / "deps"
        (self.deps / "bin").mkdir(parents=True)
        (self.deps / "Scripts").mkdir(parents=True)

    def test_deps_dir_is_named_for_the_child(self) -> None:
        env = subject._child_env([Path("src")], self.deps)
        self.assertEqual(env["CH_DEPS_BIN"], str(self.deps / "bin"))
        self.assertEqual(env["CH_DEPS_SCRIPTS"], str(self.deps / "Scripts"))

    def test_without_deps_dir_the_variable_is_absent(self) -> None:
        env = subject._child_env([Path("src")])
        self.assertNotIn("CH_DEPS_BIN", env)
        self.assertNotIn("CH_DEPS_SCRIPTS", env)
        self.assertNotIn("CH_DEPS_PATH_EXTRA", env)

    def test_deps_dirs_are_exported_as_an_extra_search_list(self) -> None:
        env = subject._child_env([Path("src")], self.deps)
        entries = env["CH_DEPS_PATH_EXTRA"].split(os.pathsep)
        self.assertEqual(
            entries, [str(self.deps / "bin"), str(self.deps / "Scripts")]
        )

    def test_the_extra_search_list_stays_out_of_path(self) -> None:
        env = subject._child_env([Path("src")], self.deps)
        for entry in env["CH_DEPS_PATH_EXTRA"].split(os.pathsep):
            self.assertNotIn(entry, env["PATH"].split(os.pathsep))

    def test_naming_the_directory_does_not_widen_path(self) -> None:
        before = os.environ.get("PATH", "")
        env = subject._child_env([Path("src")], self.deps)
        self.assertEqual(env["PATH"], before)
        self.assertNotIn(str(self.deps), env["PATH"])

    def test_deps_dir_is_still_not_inherited_as_an_environment_variable(self) -> None:
        os.environ["DEPS_DIR"] = str(self.deps)
        try:
            env = subject._child_env([Path("src")], self.deps)
        finally:
            del os.environ["DEPS_DIR"]
        self.assertNotIn("DEPS_DIR", env)

    def test_an_installed_tool_resolves_to_an_absolute_path(self) -> None:
        tool = self.deps / "Scripts" / "fake-tool.py"
        tool.write_text("print('ran')\n", encoding="utf-8")
        env = subject._child_env([Path("src")], self.deps)
        resolved = Path(env["CH_DEPS_SCRIPTS"]) / "fake-tool.py"
        self.assertTrue(resolved.is_file())

    def test_secrets_are_still_excluded(self) -> None:
        os.environ["GH_TOKEN"] = "should-not-leak"
        try:
            env = subject._child_env([Path("src")], self.deps)
        finally:
            del os.environ["GH_TOKEN"]
        self.assertNotIn("GH_TOKEN", env)


if __name__ == "__main__":
    unittest.main()
