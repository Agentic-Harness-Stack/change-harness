"""Round 88: a deps dir the runner named must not read as "tool is not installed".

The trusted-test runner deliberately keeps the deps directory off ``PATH`` and
names it in ``CH_DEPS_BIN``. The lint guard used to ask only ``shutil.which``,
so on every CI run it skipped in exactly the environment the rule exists to
police. These tests pin the resolution order so the hole cannot reopen.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_tooling_baseline import resolve_tool


class ResolvesFromDepsDirWithoutPathTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.deps_bin = Path(self._tmp.name) / "bin"
        self.deps_bin.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _drop_a_tool(self) -> Path:
        # Any file at the expected name is enough: resolution is about paths,
        # not about running the tool here.
        name = "ruff.exe" if sys.platform == "win32" else "ruff"
        tool = self.deps_bin / name
        tool.write_bytes(b"")
        return tool

    def test_found_in_deps_dir_when_path_has_nothing(self) -> None:
        tool = self._drop_a_tool()
        with mock.patch.object(shutil, "which", return_value=None), mock.patch.dict(
            os.environ, {"CH_DEPS_BIN": str(self.deps_bin)}, clear=False
        ):
            self.assertEqual(resolve_tool("ruff"), str(tool))

    def test_path_wins_when_it_has_the_tool(self) -> None:
        self._drop_a_tool()
        with mock.patch.object(
            shutil, "which", return_value=r"C:\elsewhere\ruff.exe"
        ), mock.patch.dict(
            os.environ, {"CH_DEPS_BIN": str(self.deps_bin)}, clear=False
        ):
            self.assertEqual(resolve_tool("ruff"), r"C:\elsewhere\ruff.exe")

    def test_no_deps_dir_still_reports_missing(self) -> None:
        with mock.patch.object(shutil, "which", return_value=None), mock.patch.dict(
            os.environ, {}, clear=False
        ):
            os.environ.pop("CH_DEPS_BIN", None)
            self.assertIsNone(resolve_tool("ruff"))

    def test_deps_dir_without_the_tool_reports_missing(self) -> None:
        with mock.patch.object(shutil, "which", return_value=None), mock.patch.dict(
            os.environ, {"CH_DEPS_BIN": str(self.deps_bin)}, clear=False
        ):
            self.assertIsNone(resolve_tool("ruff"))

    def test_the_guard_is_not_skipped_when_only_the_deps_dir_has_ruff(self) -> None:
        """Behaviour, not source text: the decorated function must be live.

        ``skipUnless`` is evaluated once when the module is imported, so the
        honest check is the imported function's own skip marker in a child
        process shaped like the runner. Reading the source would still pass
        after the decorator was changed back to a bare ``shutil.which``.
        """

        self._drop_a_tool()
        repo = Path(__file__).resolve().parents[1]
        probe = (
            "import tests.test_tooling_baseline as m\n"
            "f = m.ToolingBaselineTests.test_enforced_scope_is_lint_clean\n"
            "print('SKIP', getattr(f, '__unittest_skip__', None))\n"
        )
        env = {
            key: value
            for key, value in os.environ.items()
            if key.upper() in {"SYSTEMROOT", "TEMP", "TMP", "USERPROFILE", "HOME"}
        }
        env["PATH"] = r"C:\Windows\system32;C:\Windows"
        env["PYTHONPATH"] = os.pathsep.join([str(repo / "src"), str(repo)])
        env["CH_DEPS_BIN"] = str(self.deps_bin)
        completed = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=str(repo),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertIn("SKIP None", completed.stdout, completed.stdout + completed.stderr)


if __name__ == "__main__":
    unittest.main()
