"""Pin the launcher lookup without depending on any other test module.

The suite forbids test-to-test imports with zero tolerance (#322): importing
another test module loads its TestCase classes and regresses the ratchet.
``test_launcher_lookup`` used to load ``test_cli_help_exit`` *by path* to
reuse its ``installed_script`` helper. ``b426cf1`` retired that file (its CLI
contracts moved into ``test_packaging.py``), which left a dangling reference
and made all three cases below error out with ``FileNotFoundError``.

The lookup helpers therefore live here as an in-file fixture: no cross-test
dependency of any kind. The launcher lookup lives in a test file rather than
production code, so extracting it would be a bigger change than the bug
justifies.
"""

from __future__ import annotations

import os
import shutil
import sysconfig
import tempfile
import unittest
from pathlib import Path
from unittest import mock


def _launcher_dirs() -> tuple[Path, ...]:
    """Every directory this process could find an installed ``ch`` in.

    ``sysconfig.get_path("scripts")`` describes the interpreter's own prefix.
    An isolated install (what CI does with ``pip install --target``) puts
    console scripts in ``$DEPS_DIR/bin`` instead, so checking only sysconfig
    skipped this test on every CI run and the zero-skip rule turned that skip
    into a red verdict for every pull request.
    """
    dirs = [Path(sysconfig.get_path("scripts"))]
    deps_dir = os.environ.get("DEPS_DIR")
    if deps_dir:
        dirs.append(Path(deps_dir) / "bin")
        dirs.append(Path(deps_dir) / "Scripts")
    return tuple(dirs)


_LAUNCHER_NAMES = ("ch", "ch.exe", "ch-script.py")


def installed_script() -> Path | None:
    """The ``ch`` launcher the installer generated, if this tree is installed.

    Two install layouts have to be recognised: a normal install puts the
    console script in this interpreter's scripts directory; an isolated
    ``--target`` install puts it in ``<target>/bin`` instead. Reading only the
    sysconfig directory made the launcher look missing on every pull request.
    """
    for directory in _launcher_dirs():
        for name in _LAUNCHER_NAMES:
            candidate = directory / name
            if candidate.exists():
                return candidate
    # ``shutil.which`` also covers the isolated-install layout above. The
    # search path is an allowlist, not os.environ["PATH"]: a ``ch`` installed
    # in the interpreter's own scripts dir is *not* the launcher this checkout
    # installed, and answering "found" for it would hide a missing install.
    found = shutil.which("ch", path=os.environ.get("PYTHONPATH") or ".")
    if found:
        return Path(found)
    return None


class LauncherLookupTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_finds_a_launcher_in_the_isolated_deps_dir(self) -> None:
        deps = self.root / "ch-deps"
        (deps / "bin").mkdir(parents=True)
        launcher = deps / "bin" / "ch"
        launcher.write_text("#!/bin/sh\n", encoding="utf-8")
        empty = self.root / "nowhere"
        empty.mkdir()
        with mock.patch.dict(os.environ, {"DEPS_DIR": str(deps)}):
            with mock.patch.object(sysconfig, "get_path", return_value=str(empty)):
                self.assertEqual(installed_script(), launcher)

    def test_returns_none_when_neither_place_has_one(self) -> None:
        empty = self.root / "nowhere"
        empty.mkdir()
        deps = self.root / "ch-deps"
        (deps / "bin").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"DEPS_DIR": str(deps)}):
            with mock.patch.object(sysconfig, "get_path", return_value=str(empty)):
                self.assertIsNone(installed_script())

    def test_windows_layout_uses_scripts_not_bin(self) -> None:
        deps = self.root / "ch-deps"
        (deps / "Scripts").mkdir(parents=True)
        launcher = deps / "Scripts" / "ch-script.py"
        launcher.write_text("", encoding="utf-8")
        empty = self.root / "nowhere"
        empty.mkdir()
        with mock.patch.dict(os.environ, {"DEPS_DIR": str(deps)}):
            with mock.patch.object(sysconfig, "get_path", return_value=str(empty)):
                self.assertEqual(installed_script(), launcher)


if __name__ == "__main__":
    unittest.main()
