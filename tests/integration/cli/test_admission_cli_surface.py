from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import subprocess
import sys
import unittest
from pathlib import Path

from change_harness.admission_cli import build_parser


REPO = repo_root()


class AdmissionCliSurfaceTests(unittest.TestCase):
    def test_parser_exposes_only_admission_commands(self) -> None:
        parser = build_parser()
        choices = next(
            action.choices
            for action in parser._actions
            if hasattr(action, "choices") and action.choices
        )
        self.assertEqual(set(choices), {"verify", "consume"})

    def test_module_help_runs(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "change_harness.admission_cli", "--help"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
            env={"PYTHONPATH": str(REPO / "src"), "PATH": "/usr/bin:/bin"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("{verify,consume}", result.stdout)
