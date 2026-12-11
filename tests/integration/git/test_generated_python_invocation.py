"""The printed command must name an interpreter the consumer's machine has.

The bug this pins: every generated command said `python`, which is right on Windows
and absent on a clean Linux install. Five tests passed on Windows and failed on
Linux with `/bin/sh: python: command not found` (exit 127), so the consumer path
looked green while it did not work there.

A test that only runs on the machine it was written on cannot catch that, so these
control `shutil.which` instead of depending on the host.

Loaded as a submodule of `scripts` rather than by file path: `consumer_init.py`
declares dataclasses, and dataclasses resolve `sys.modules[cls.__module__]`, which
is absent for a module built by hand from a spec. Registering it under a real
package name keeps the module importable the same way the CLI imports it.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = repo_root()
SCRIPTS = HERE / "scripts"


def _load():
    package = "consumer_init_under_test"
    if package not in sys.modules:
        pkg = types.ModuleType(package)
        pkg.__path__ = [str(SCRIPTS)]
        sys.modules[package] = pkg
    name = f"{package}.consumer_init"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / "consumer_init.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


subject = _load()


def _which(available: dict[str, str | None]):
    return lambda name: available.get(name)


class PythonInvocationTests(unittest.TestCase):
    def test_posix_layout_with_only_python3(self) -> None:
        with mock.patch.object(
            subject.shutil, "which",
            _which({"python3": "/usr/bin/python3", "python": None}),
        ):
            self.assertEqual(subject._python_invocation(), "python3")

    def test_windows_layout_with_only_python(self) -> None:
        with mock.patch.object(
            subject.shutil, "which",
            _which({"python3": None, "python": "C:/Python312/python.exe"}),
        ):
            self.assertEqual(subject._python_invocation(), "python")

    def test_both_present_prefers_python3(self) -> None:
        with mock.patch.object(
            subject.shutil, "which",
            _which({"python3": "/usr/bin/python3", "python": "/usr/bin/python"}),
        ):
            self.assertEqual(subject._python_invocation(), "python3")

    def test_the_windows_store_stub_is_not_used(self) -> None:
        stub = "C:/Users/x/AppData/Local/Microsoft/WindowsApps/python.exe"
        with mock.patch.object(
            subject.shutil, "which", _which({"python3": None, "python": stub})
        ):
            self.assertEqual(subject._python_invocation(), "python")

    def test_nothing_found_falls_back_to_python(self) -> None:
        with mock.patch.object(subject.shutil, "which", _which({})):
            self.assertEqual(subject._python_invocation(), "python")

    def test_no_generated_command_hardcodes_the_interpreter_name(self) -> None:
        text = (SCRIPTS / "consumer_init.py").read_text(encoding="utf-8")
        offenders = [
            line.strip()
            for line in text.splitlines()
            if '"python -m ' in line or "'python -m " in line
        ]
        self.assertEqual(offenders, [], f"hardcoded interpreter in: {offenders}")


if __name__ == "__main__":
    unittest.main()
