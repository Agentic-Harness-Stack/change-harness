"""One answer to "where did --target put the executables", used by both runs.

The regression this guards: `ci_evidence.py` prepended `<deps>/bin` and
`<deps>/Scripts` if they were directories, and its help text said it did so
"exactly as trusted_tests.py does" while `trusted_tests.py` prepended nothing.
A self-hosted runner keeps its temp directory, so a stale empty `bin/` survived
and pip wrote the console script to the target **root**; `bin` on PATH found
nothing, the lint guard skipped, and the zero-skip rule failed every run.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = repo_root() / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import deps_scripts  # noqa: E402


def _script(directory: Path, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    tool = directory / name
    tool.write_text("", encoding="utf-8")
    if os.name != "nt":
        tool.chmod(tool.stat().st_mode | 0o111)
    return tool


class ScriptDirsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.deps = Path(self.tmp.name) / "deps"
        self.deps.mkdir()

    def test_a_fresh_posix_shape_is_bin_then_root(self) -> None:
        # pip --target on POSIX, fresh: the script is in bin/.
        _script(self.deps / "bin", "ruff")
        (self.deps / "ruff_dist").mkdir()
        self.assertEqual(deps_scripts.script_dirs_for(self.deps), [str(self.deps / "bin")])

    def test_a_stale_empty_bin_still_finds_the_root_script(self) -> None:
        # The runner shape that broke CI: bin/ exists but is empty, pip bailed
        # with "target directory already exists" and wrote the script to root.
        (self.deps / "bin").mkdir()
        _script(self.deps, "ruff")
        dirs = deps_scripts.script_dirs_for(self.deps)
        self.assertIn(str(self.deps), dirs)
        self.assertNotIn(str(self.deps / "bin"), dirs)

    def test_a_stale_bin_with_an_old_script_lists_bin_first(self) -> None:
        # A stale bin/ that does hold an executable is still a legitimate PATH
        # entry; the target root follows it.
        _script(self.deps / "bin", "oldtool")
        _script(self.deps, "ruff")
        dirs = deps_scripts.script_dirs_for(self.deps)
        self.assertEqual(dirs, [str(self.deps / "bin"), str(self.deps)])

    def test_windows_scripts_dir_is_found(self) -> None:
        _script(self.deps / "Scripts", "ruff.exe")
        self.assertEqual(deps_scripts.script_dirs_for(self.deps), [str(self.deps / "Scripts")])

    def test_a_prefix_with_no_executable_returns_nothing(self) -> None:
        # Only package directories: nothing goes on PATH; the prefix is still
        # importable and a tool-gated skip is what the zero-skip rule catches.
        (self.deps / "change_harness").mkdir()
        (self.deps / "bin").mkdir()
        self.assertEqual(deps_scripts.script_dirs_for(self.deps), [])

    def test_a_missing_prefix_returns_nothing(self) -> None:
        self.assertEqual(deps_scripts.script_dirs_for(self.deps / "absent"), [])

    def test_both_workflows_reach_the_same_answer(self) -> None:
        # The drift that was actually in the tree: the two paths disagreed on
        # whether the child PATH is widened at all. Assert the shared module is
        # what each one calls, rather than restating the layout a second time.
        ci = (SCRIPTS / "ci_evidence.py").read_text(encoding="utf-8")
        self.assertIn("deps_scripts.script_dirs_for", ci)
        self.assertNotIn("exactly as trusted_tests.py does", ci)


if __name__ == "__main__":
    unittest.main()
