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

    scripts_dir = Path(sysconfig.get_path("scripts"))
    for candidate in (
        scripts_dir / "ch",
        scripts_dir / "ch.exe",
        scripts_dir / "ch-script.py",
    ):
        if candidate.exists():
            return candidate
    # `shutil.which` also covers the isolated-install layout above. It cannot
    # mask a broken install: the assertion below still requires exit 0 and the
    # real usage banner, so a stale launcher fails rather than skips.
    found = shutil.which("ch")
    return Path(found) if found else None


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
