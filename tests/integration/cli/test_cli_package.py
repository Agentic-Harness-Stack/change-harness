"""Contract for the ``cli`` package.

The command implementation moved from the flat ``change_harness.cli`` module
into :mod:`change_harness.cli.main`. This test keeps the properties that made
the move safe:

* the canonical implementation lives in the package, and the historical
  ``change_harness.cli`` import path keeps exporting the same ``main`` and
  ``build_parser`` objects (the console-script and ``python -m`` entry points);
* other historical module attributes (for example ``argparse`` and the
  verification helpers the command handlers call) still resolve through the
  shim;
* the resource anchor still finds the checkout ``scripts/`` directory from one
  directory deeper.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = repo_root()
PACKAGE = REPO / "src" / "change_harness"
CLI = PACKAGE / "cli"

CANONICAL = importlib.import_module("change_harness.cli.main")
LEGACY = importlib.import_module("change_harness.cli")


class CliPackageTests(unittest.TestCase):
    def test_canonical_module_lives_in_the_cli_package(self) -> None:
        self.assertEqual(Path(CANONICAL.__file__).resolve().parent, CLI)
        self.assertFalse((PACKAGE / "cli.py").exists())

    def test_historical_import_path_reuses_the_canonical_objects(self) -> None:
        for symbol in ("main", "build_parser"):
            with self.subTest(symbol=symbol):
                self.assertIs(getattr(LEGACY, symbol), getattr(CANONICAL, symbol))

    def test_shim_forwards_other_historical_module_attributes(self) -> None:
        for symbol in ("argparse", "json", "os", "run_profile", "VERIFY_PROFILE_EXAMPLE"):
            with self.subTest(symbol=symbol):
                self.assertIs(getattr(LEGACY, symbol), getattr(CANONICAL, symbol))
        self.assertIn("main", dir(LEGACY))
        self.assertIn("_run_root", dir(LEGACY))

    def test_parser_and_main_stay_the_stable_entrypoint(self) -> None:
        parser = CANONICAL.build_parser()
        self.assertEqual(parser.prog, "ch")
        self.assertIs(LEGACY.main, CANONICAL.main)
        self.assertEqual(CANONICAL.main(["version"]), 0)

    def test_module_entrypoint_runs(self) -> None:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO / "src")
        completed = subprocess.run(
            [sys.executable, "-m", "change_harness.cli", "version"],
            cwd=REPO,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=60,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stdout.strip(), CANONICAL.__version__)

    def test_scripts_directory_still_resolves_from_the_checkout(self) -> None:
        self.assertEqual(LEGACY._scripts_dir("doctor"), REPO / "scripts")


if __name__ == "__main__":
    unittest.main()
