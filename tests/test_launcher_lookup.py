"""Stop importing a test module: the suite forbids it, with no allowlist.

`test_launcher_lookup` imported `test_cli_help_exit` to reuse `installed_script`.
The contract test is explicit: zero tolerance, because importing another test module
loads its TestCase classes and regresses #322. So exercise the lookup through the
module the same way the rest of the suite does - load the file by path - which
gets the function without importing the tests.

The launcher lookup lives in a test file rather than production code, so the
alternative (extract it) would be a bigger change than the bug justifies.
"""

from __future__ import annotations

import importlib.util
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys_path = None


def _load_by_path(name: str):
    """Load a sibling test file without importing it as a module."""
    spec = importlib.util.spec_from_file_location("_loaded_" + name, HERE / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = os.sys.dont_write_bytecode
    os.sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        os.sys.dont_write_bytecode = previous
    return module


class LauncherLookupTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.subject = _load_by_path("test_cli_help_exit")

    def test_finds_a_launcher_in_the_isolated_deps_dir(self) -> None:
        deps = self.root / "ch-deps"
        (deps / "bin").mkdir(parents=True)
        launcher = deps / "bin" / "ch"
        launcher.write_text("#!/bin/sh\n", encoding="utf-8")
        empty = self.root / "nowhere"
        empty.mkdir()
        with mock.patch.dict(os.environ, {"DEPS_DIR": str(deps)}):
            with mock.patch.object(self.subject.sysconfig, "get_path", return_value=str(empty)):
                self.assertEqual(self.subject.installed_script(), launcher)

    def test_returns_none_when_neither_place_has_one(self) -> None:
        empty = self.root / "nowhere"
        empty.mkdir()
        deps = self.root / "ch-deps"
        (deps / "bin").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"DEPS_DIR": str(deps)}):
            with mock.patch.object(self.subject.sysconfig, "get_path", return_value=str(empty)):
                self.assertIsNone(self.subject.installed_script())

    def test_windows_layout_uses_scripts_not_bin(self) -> None:
        deps = self.root / "ch-deps"
        (deps / "Scripts").mkdir(parents=True)
        launcher = deps / "Scripts" / "ch-script.py"
        launcher.write_text("", encoding="utf-8")
        empty = self.root / "nowhere"
        empty.mkdir()
        with mock.patch.dict(os.environ, {"DEPS_DIR": str(deps)}):
            with mock.patch.object(self.subject.sysconfig, "get_path", return_value=str(empty)):
                self.assertEqual(self.subject.installed_script(), launcher)


if __name__ == "__main__":
    unittest.main()
