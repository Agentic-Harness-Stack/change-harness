"""``_scripts_dir`` must find ``scripts/`` in a checkout *and* after install.

``pip install`` (non-editable) puts the package under ``site-packages`` and the
shipped ``scripts/`` + ``root/`` templates under ``<sysconfig data>/share/
change-harness``. Both ``onboard._scripts_dir`` and ``cli._scripts_dir`` used to
try only ``parents[2]/scripts``, which resolves to ``<prefix>/Lib/scripts`` once
installed -- a directory that does not exist -- so ``ch onboard --apply`` was
blocked for every pip-installed user. CI only ever runs from a checkout, where
``parents[2]`` happens to be right, so the installed branch is driven here by
patching ``sysconfig.get_path`` at a temp prefix (the same technique
``test_root_policy`` uses for ``find_schema``).
"""

from __future__ import annotations

import importlib
import os
import sysconfig
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness import cli
from change_harness.cli import onboard

CLI_MAIN = importlib.import_module("change_harness.cli.main")


class _FakeInstall:
    """A temp prefix holding an installed ``share/change-harness`` tree."""

    def __init__(self, tmp: str) -> None:
        self.prefix = Path(tmp)
        self.share = self.prefix / "share" / "change-harness"

    def install_script(self, name: str) -> Path:
        path = self.share / "scripts" / f"{name}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# fake shipped script\n", encoding="utf-8")
        return path

    def fake_module_file(self, module_name: str, *, package: str | None = None) -> str:
        # A ``site-packages``-shaped location with no ``scripts/`` sibling, so
        # ``parents[2]/scripts`` is ``<prefix>/Lib/scripts`` and does not exist.
        fake_module = self.prefix / "Lib" / "site-packages" / "change_harness"
        if package is not None:
            fake_module = fake_module / package
        fake_module.mkdir(parents=True, exist_ok=True)
        path = fake_module / f"{module_name}.py"
        path.write_text("", encoding="utf-8")
        return str(path)


def _patched_get_path(prefix: Path):
    original = sysconfig.get_path

    def get_path(name, *args, **kwargs):
        if name == "data":
            return str(prefix)
        return original(name, *args, **kwargs)

    return mock.patch.object(sysconfig, "get_path", get_path)


class OnboardScriptsDirTests(unittest.TestCase):
    def test_falls_back_to_the_installed_share_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            install = _FakeInstall(tmp)
            install.install_script("init_consumer_root")
            fake_file = install.fake_module_file("onboard", package="cli")
            env = {k: v for k, v in os.environ.items() if k != "CHANGE_HARNESS_SCRIPTS"}
            with mock.patch.object(onboard, "__file__", fake_file), \
                    mock.patch.dict(os.environ, env, clear=True), \
                    _patched_get_path(install.prefix):
                self.assertEqual(onboard._scripts_dir(), install.share / "scripts")

    def test_error_names_every_path_it_tried(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            install = _FakeInstall(tmp)  # no scripts written
            fake_file = install.fake_module_file("onboard", package="cli")
            override = install.prefix / "override"
            with mock.patch.object(onboard, "__file__", fake_file), \
                    mock.patch.dict(os.environ, {"CHANGE_HARNESS_SCRIPTS": str(override)}), \
                    _patched_get_path(install.prefix):
                with self.assertRaises(onboard.OnboardError) as raised:
                    onboard._scripts_dir()
                message = str(raised.exception)
                self.assertIn(str(override), message)
                self.assertIn(str(install.prefix / "Lib" / "scripts"), message)
                self.assertIn(str(install.share / "scripts"), message)


class CliScriptsDirTests(unittest.TestCase):
    def test_falls_back_to_the_installed_share_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            install = _FakeInstall(tmp)
            install.install_script("doctor")
            fake_file = install.fake_module_file("main", package="cli")
            env = {k: v for k, v in os.environ.items() if k != "CHANGE_HARNESS_SCRIPTS"}
            with mock.patch.object(CLI_MAIN, "__file__", fake_file), \
                    mock.patch.dict(os.environ, env, clear=True), \
                    _patched_get_path(install.prefix):
                self.assertEqual(cli._scripts_dir("doctor"), install.share / "scripts")

    def test_error_names_every_path_it_tried(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            install = _FakeInstall(tmp)
            fake_file = install.fake_module_file("main", package="cli")
            override = install.prefix / "override"
            with mock.patch.object(CLI_MAIN, "__file__", fake_file), \
                    mock.patch.dict(os.environ, {"CHANGE_HARNESS_SCRIPTS": str(override)}), \
                    _patched_get_path(install.prefix):
                with self.assertRaises(FileNotFoundError) as raised:
                    cli._scripts_dir("doctor")
                message = str(raised.exception)
                self.assertIn(str(override), message)
                self.assertIn(str(install.prefix / "Lib" / "scripts"), message)
                self.assertIn(str(install.share / "scripts"), message)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
