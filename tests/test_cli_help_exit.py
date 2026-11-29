"""``ch --help`` and ``ch --version`` exit 0, as POSIX conventions require.

The fresh-user report recorded ``ch --help`` at exit -1 on Windows. That -1 is
not a process status: it is what Windows PowerShell 5.1 reports for a process
that wrote to a pipe while the console host was closing it, which is why
``ch --help | Select-Object -First 1`` shows -1 while the same command run
bare, through ``cmd /c``, into a file redirect, through ``Tee-Object`` or
through ``subprocess`` returns 0. A launcher that dutifully returns -1 for a
broken pipe cannot be built: ``%ERRORLEVEL%`` has no -1 value.

What CI can hold onto is the real process status, so these tests assert it
from ``subprocess`` -- the interface every shell, ``cmd.exe`` and CI runner
agrees on. ``docs/operations/install.md`` treats ``ch --help`` as the smoke
test, so a regression here breaks installation everywhere at once.

The second half pins the other direction: an argparse usage error must stay a
non-zero exit (2), never be folded into the help path.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import sysconfig
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def run_module(*args: str) -> subprocess.CompletedProcess[str]:
    """Run ``python -m change_harness.cli`` and capture both streams."""

    return subprocess.run(
        [sys.executable, "-m", "change_harness.cli", *args],
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )


def _launcher_dirs() -> tuple[Path, ...]:
    """Every directory this process could find an installed ``ch`` in.

    `sysconfig.get_path("scripts")` describes the interpreter's own prefix. An
    isolated install - which is what CI does with `pip install --target`, and what
    `prepare_test_deps.sh` sets up - puts console scripts in `$DEPS_DIR/bin`
    instead, so checking only sysconfig skipped this test on every CI run and the
    zero-skip rule turned that skip into a red verdict for every pull request.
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

    Two install layouts have to be recognised. A normal install (and every
    documented one) puts the console script in this interpreter's scripts
    directory. An isolated ``--target`` install -- what the trusted-test runner
    does so it never writes into the runner image -- puts it in
    ``<target>/bin`` instead and exposes it on ``PATH``. Reading only the
    sysconfig directory made the launcher look missing on every pull request,
    the resulting skip tripped the zero-skip rule, and every PR went red for a
    reason none of its diffs could cause.
    """

    for directory in _launcher_dirs():
        for name in _LAUNCHER_NAMES:
            candidate = directory / name
            if candidate.exists():
                return candidate
    # `shutil.which` also covers the isolated-install layout above. It cannot
    # mask a broken install: the assertion below still requires exit 0 and the
    # real usage banner, so a stale launcher fails rather than skips.
    # The search path is an allowlist, not os.environ["PATH"]: a `ch` installed
    # in the interpreter's own Scripts dir (what `pip install` does on this
    # machine) is *not* the launcher this checkout installed, and answering
    # "found" for it would hide a missing install. PYTHONPATH is the variable
    # the isolated layout puts the target on, and the launcher dirs above read
    # it too. An empty value keeps which()'s documented fallback to the cwd.
    found = shutil.which("ch", path=os.environ.get("PYTHONPATH") or ".")
    if found:
        return Path(found)
    return None


class HelpExitCodeTests(unittest.TestCase):
    def test_help_exits_zero(self) -> None:
        result = run_module("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage: ch", result.stdout)

    def test_version_exits_zero(self) -> None:
        result = run_module("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.strip())

    def test_subcommand_help_exits_zero(self) -> None:
        for command in ("bootstrap", "verify-profile"):
            with self.subTest(command=command):
                result = run_module(command, "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage: ch", result.stdout)

    def test_usage_error_still_exits_two(self) -> None:
        """The help path returning 0 must not swallow real usage errors."""

        result = run_module("--definitely-not-a-flag")
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage: ch", result.stderr)

    def test_usage_error_keeps_the_try_hint(self) -> None:
        """A top-level usage error still points at one complete, runnable command."""

        result = run_module("--definitely-not-a-flag")
        self.assertEqual(result.returncode, 2)
        self.assertIn("try:", result.stderr)
        self.assertIn("ch verify-profile", result.stderr)

    def test_installed_launcher_help_exits_zero(self) -> None:
        script = installed_script()
        if script is None:
            self.skipTest("ch is not installed in this interpreter")
        result = subprocess.run(
            [str(script), "--help"],
            cwd=REPO,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage: ch", result.stdout)


if __name__ == "__main__":
    unittest.main()
