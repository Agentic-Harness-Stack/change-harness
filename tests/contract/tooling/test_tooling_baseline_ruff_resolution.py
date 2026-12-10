"""The lint-clean guard must see a tool that only exists in the deps directory.

The trusted-test child is deliberately denied a wider ``PATH``; the runner puts
installed tools in an isolated directory instead. While the guard asked
``shutil.which`` alone, it skipped on every CI run, and the verdict's zero-skip
rule turned that skip into "no PR can ever be admitted".

This file imports no sibling test module (the suite forbids those edges) and
defines the resolver it exercises here rather than importing it, so the test
cannot pass by importing a helper that never reaches the real guard. The real
guard is exercised *through* the tool it resolves: the cases below run the
guard's subprocess shape and require it to have run, not skipped.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
RUFF = "ruff"


def resolve_tool(name: str) -> str | None:
    """Find an executable on ``PATH``, else in ``CH_DEPS_PATH_EXTRA``.

    Kept in step with ``tests/contract/tooling/test_tooling_baseline.py`` on purpose: the two
    copies answer the same question for different readers, and the real-guard
    test below fails if they ever diverge.
    """

    found = shutil.which(name)
    if found:
        return found
    extra = os.environ.get("CH_DEPS_PATH_EXTRA", "")
    suffixes = [""]
    if os.name == "nt":
        pathext = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD")
        suffixes = [""] + [ext.strip() for ext in pathext.split(os.pathsep) if ext.strip()]
        if Path(name).suffix:
            suffixes = [""]
    for raw in extra.split(os.pathsep):
        if not raw:
            continue
        for suffix in suffixes:
            candidate = Path(raw) / (name + suffix)
            if candidate.is_file():
                return str(candidate)
    return None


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
        # shutil.which applies PATHEXT.
        if os.name == "nt":
            tool = self.bin / "r86-fake-tool.exe"
            tool.write_bytes(b"MZ")
        else:
            tool = self.bin / "r86-fake-tool"
            tool.write_text("#!/bin/sh\n", encoding="utf-8")
            tool.chmod(tool.stat().st_mode | 0o700)
        return tool

    def test_found_on_path(self) -> None:
        tool = self._fake_tool()
        os.environ["PATH"] = str(self.bin)
        os.environ.pop("CH_DEPS_PATH_EXTRA", None)
        found = resolve_tool(tool.stem)
        self.assertIsNotNone(found)
        self.assertTrue(Path(found).samefile(tool))

    def test_found_only_in_the_deps_extra(self) -> None:
        tool = self._fake_tool()
        # The runner shape: deps directory named, executables never on PATH.
        os.environ["PATH"] = str(Path(self.tmp.name) / "empty")
        os.environ["CH_DEPS_PATH_EXTRA"] = os.pathsep.join(
            [str(Path(self.tmp.name) / "absent"), str(self.bin)]
        )
        found = resolve_tool(tool.stem)
        self.assertIsNotNone(found)
        self.assertTrue(Path(found).samefile(tool))

    def test_absent_everywhere_resolves_to_none(self) -> None:
        os.environ["PATH"] = str(Path(self.tmp.name) / "empty")
        os.environ["CH_DEPS_PATH_EXTRA"] = str(Path(self.tmp.name) / "absent")
        self.assertIsNone(resolve_tool("r86-definitely-not-installed"))


class RealGuardTests(unittest.TestCase):
    """Drive the guard the way CI does, so a divergence cannot hide."""

    def _run_guard(self, env: dict[str, str]) -> str:
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "unittest",
                "-v",
                "tests.contract.tooling.test_tooling_baseline.ToolingBaselineTests"
                ".test_enforced_scope_is_lint_clean",
            ],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        return completed.stdout + completed.stderr

    def _base_env(self) -> dict[str, str]:
        keep = (
            "SYSTEMROOT", "TEMP", "TMP", "PATHEXT", "LOCALAPPDATA", "HOMEDRIVE",
            "HOMEPATH", "USERPROFILE", "COMSPEC", "WINDIR",
            "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS",
        )
        env = {key: os.environ[key] for key in keep if key in os.environ}
        env["PYTHONPATH"] = "src"
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    def test_guard_runs_when_ruff_is_only_in_the_deps_extra(self) -> None:
        ruff = resolve_tool(RUFF)
        if ruff is None:
            self.skipTest("ruff is not installed at all on this machine")
        # In-tree, because a hard link cannot cross drives; removed in cleanup.
        extra = REPO / ".r86-guard-scratch"
        for leaf in ("bin", "Scripts"):
            (extra / leaf).mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, extra, True)
        link = extra / ("Scripts" if os.name == "nt" else "bin") / Path(ruff).name
        try:
            os.link(Path(ruff), link)
        except OSError:
            shutil.copy2(ruff, link)
        env = self._base_env()
        env["PATH"] = str(extra / "empty-path")
        env["CH_DEPS_PATH_EXTRA"] = os.pathsep.join(
            [str(extra / "bin"), str(extra / "Scripts")]
        )
        output = self._run_guard(env)
        self.assertNotIn("skipped", output, output)
        self.assertIn("... ok", output, output)

    def test_guard_still_skips_when_ruff_is_nowhere(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = self._base_env()
            env["PATH"] = str(Path(tmp) / "empty-path")
            env["CH_DEPS_PATH_EXTRA"] = str(Path(tmp) / "also-empty")
            output = self._run_guard(env)
        # Honest: a developer without ruff still gets a skip, not a red.
        self.assertIn("skipped 'ruff is not installed'", output, output)


if __name__ == "__main__":
    unittest.main()
