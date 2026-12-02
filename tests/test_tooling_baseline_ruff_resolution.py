"""The lint-clean guard must see a tool that only exists in the deps directory.

The trusted-test child is deliberately denied a wider ``PATH``; the runner puts
installed tools in an isolated directory instead. While the guard asked
``shutil.which`` alone, it skipped on every CI run, and the verdict's zero-skip
rule turned that skip into "no PR can ever be admitted". These tests pin the
three cases: on ``PATH``, only in the extras, nowhere at all.
"""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import test_tooling_baseline as subject  # noqa: E402


class ResolveToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bin = Path(self.tmp.name) / "bin"
        self.bin.mkdir()
        self._saved = {k: os.environ.get(k) for k in ("PATH", "CH_DEPS_PATH_EXTRA")}

    def tearDown(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _fake_tool(self) -> Path:
        # An .exe-suffixed file on Windows and a chmod +x one elsewhere: the
        # resolver answers "is this a runnable file for this platform?", and
        # shutil.which applies PATHEXT on POSIX=False only.
        if os.name == "nt":
            tool = self.bin / "r86-fake-tool.exe"
            tool.write_bytes(b"MZ")
        else:
            tool = self.bin / "r86-fake-tool"
            tool.write_text("#!/bin/sh\n", encoding="utf-8")
            tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
        self._tool = tool
        return tool

    def test_found_on_path(self) -> None:
        tool = self._fake_tool()
        os.environ["PATH"] = str(self.bin)
        os.environ.pop("CH_DEPS_PATH_EXTRA", None)
        found = subject.resolve_tool(tool.stem)
        self.assertIsNotNone(found)
        self.assertTrue(Path(found).samefile(tool))

    def test_found_only_in_the_deps_extra(self) -> None:
        tool = self._fake_tool()
        # The runner shape: deps directory named, executables never on PATH.
        os.environ["PATH"] = str(Path(self.tmp.name) / "empty")
        os.environ["CH_DEPS_PATH_EXTRA"] = os.pathsep.join(
            [str(Path(self.tmp.name) / "absent"), str(self.bin)]
        )
        found = subject.resolve_tool(tool.stem)
        self.assertIsNotNone(found)
        self.assertTrue(Path(found).samefile(tool))

    def test_ruff_is_reachable_in_this_repository(self) -> None:
        # The real name, not a stand-in: if ruff is installed at all here, the
        # resolution used by the guard must find it.
        found = subject.resolve_tool("ruff")
        self.assertIsNotNone(found, "ruff not found on PATH or CH_DEPS_PATH_EXTRA")
        self.assertTrue(Path(found).is_file())

    def test_absent_everywhere_resolves_to_none(self) -> None:
        os.environ["PATH"] = str(Path(self.tmp.name) / "empty")
        os.environ["CH_DEPS_PATH_EXTRA"] = str(Path(self.tmp.name) / "absent")
        self.assertIsNone(subject.resolve_tool("r86-definitely-not-installed"))


if __name__ == "__main__":
    unittest.main()
