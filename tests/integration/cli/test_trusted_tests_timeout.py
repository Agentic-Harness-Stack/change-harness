from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from trusted_tests import run_trusted_tests


SCRIPT = repo_root() / "scripts" / "trusted_tests.py"


def run_cli(argv: list[str], *, cwd: Path):
    """Invoke the CLI as a subprocess so the exit code is the real one.

    The subprocess runs in a temporary repository, so a relative PYTHONPATH
    inherited from the test runner would resolve against that cwd. Pin the
    checkout's src directory explicitly; otherwise the test only passes when
    change_harness happens to be installed in the interpreter.
    """

    env = dict(os.environ)
    src = SCRIPT.parents[1] / "src"
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(src) if not existing else os.pathsep.join((str(src), existing))
    return subprocess.run(
        [sys.executable, str(SCRIPT), *argv],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=300,
        env=env,
    )


class TimeoutIsNotAFailureTests(unittest.TestCase):
    """A timed-out run must not be recorded as `failed: 1`.

    Before the fix the timeout raised ``subprocess.TimeoutExpired``, which fell
    through to the caller's ``except subprocess.SubprocessError`` and was
    reported as ``failed: 1`` plus a ParseError. An artifact could then not tell
    "the suite timed out" apart from "one test failed" -- two situations that
    need opposite responses. These tests pin the distinct outcome and, critically,
    that ``failed`` is left ``None`` rather than becoming 1.
    """

    def _repo_with_failing_test(self) -> tuple[Path, str]:
        """A repo whose one test fails immediately (no timeout)."""

        tmp = tempfile.mkdtemp(prefix="ch-fail-")
        repo = Path(tmp)
        (repo / "tests").mkdir()
        (repo / "src").mkdir()
        (repo / "tests" / "test_bad.py").write_text(
            "import unittest\n\n"
            "class BadTests(unittest.TestCase):\n"
            "    def test_fails(self) -> None:\n"
            "        self.assertEqual(1, 2)\n",
            encoding="utf-8",
        )
        (repo / "src" / "pkg.py").write_text("VALUE = 1\n", encoding="utf-8")
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t")
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True, env=env)
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one"],
            cwd=repo,
            check=True,
            env=env,
        )
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
        ).stdout.strip()
        return repo, sha

    def _repo_with_test(self) -> tuple[Path, str]:
        tmp = tempfile.mkdtemp(prefix="ch-timeout-")
        repo = Path(tmp)
        (repo / "tests").mkdir()
        (repo / "src").mkdir()
        (repo / "tests" / "test_slow.py").write_text(
            "import time\nimport unittest\n\n"
            "class SlowTests(unittest.TestCase):\n"
            "    def test_sleeps(self) -> None:\n"
            "        time.sleep(60)\n",
            encoding="utf-8",
        )
        (repo / "src" / "pkg.py").write_text("VALUE = 1\n", encoding="utf-8")
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t")
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True, env=env)
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one"],
            cwd=repo,
            check=True,
            env=env,
        )
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
        ).stdout.strip()
        return repo, sha

    def test_timeout_records_distinct_outcome(self) -> None:
        repo, sha = self._repo_with_test()
        real_run = subprocess.run

        def fake_run(argv, *args, **kwargs):
            # Only the test command times out; git worktree/cat-file calls succeed.
            joined = " ".join(argv) if isinstance(argv, (list, tuple)) else str(argv)
            if "unittest" in joined:
                raise subprocess.TimeoutExpired(
                    cmd=argv,
                    timeout=kwargs.get("timeout", 5),
                    output="test_sleeps (test_slow.SlowTests.test_sleeps) ... ",
                )
            return real_run(argv, *args, **kwargs)

        with mock.patch("trusted_tests.subprocess.run", side_effect=fake_run):
            counts, _ = run_trusted_tests(
                sha,
                sha,
                f"{sys.executable} -m unittest discover -s tests",
                repo_root=repo,
                timeout=5,
            )

        self.assertIs(counts.get("timed_out"), True, counts)
        self.assertEqual(counts.get("timeout_seconds"), 5, counts)
        # The whole point: a timeout is NOT one failed test.
        self.assertIsNone(counts.get("failed"), counts)
        self.assertIs(counts.get("summary_seen"), False, counts)
        # The tail names the test that was executing when the clock ran out.
        self.assertIn("test_sleeps", counts.get("output_tail", ""), counts)

    def test_timeout_cli_exits_nonzero(self) -> None:
        """The CLI must not report a timed-out suite as ok.

        The first version of this fix left the dict correct (`failed: None`,
        `timed_out: True`) but the CLI computed `failed = bool(tests["failed"])`,
        so `bool(None)` made a killed suite print ``ok: true`` and exit 0 -- even
        with ``--strict``. Checking the dict alone could never see that; only the
        exit code can. These assertions pin the exit code, not the field.
        """

        repo, sha = self._repo_with_test()
        out = repo / "evidence.json"
        cli = run_cli(
            [
                "--base", sha, "--head", sha, "--out", str(out),
                "--timeout", "5",
                "--test-command", f"{sys.executable} -m unittest discover -s tests",
            ],
            cwd=repo,
        )
        self.assertEqual(cli.returncode, 1, cli.stdout + cli.stderr)
        self.assertIn('"ok": false', cli.stdout, cli.stdout)
        self.assertIn('"timed_out": true', cli.stdout, cli.stdout)

        strict = run_cli(
            [
                "--base", sha, "--head", sha, "--out", str(out),
                "--timeout", "5", "--strict",
                "--test-command", f"{sys.executable} -m unittest discover -s tests",
            ],
            cwd=repo,
        )
        self.assertEqual(strict.returncode, 1, strict.stdout + strict.stderr)

    def test_plain_failure_keeps_strict_contract(self) -> None:
        """Only a timeout is escalated unconditionally; a plain failure is not.

        ``verdict.yml`` calls this CLI *without* ``--strict`` and then reads the
        JSON it writes. Changing the exit code for an ordinary failure would cut
        that report off before it is produced. So the no-timeout contract must
        stay exactly as it was: non-strict plain failure exits 0, strict exits 1.
        """

        repo, sha = self._repo_with_failing_test()
        out = repo / "evidence.json"
        common = [
            "--base", sha, "--head", sha, "--out", str(out),
            "--timeout", "60",
            "--test-command", f"{sys.executable} -m unittest discover -s tests",
        ]

        lax = run_cli(common, cwd=repo)
        self.assertEqual(lax.returncode, 0, lax.stdout + lax.stderr)
        self.assertIn('"ok": false', lax.stdout, lax.stdout)
        self.assertIn('"timed_out": false', lax.stdout, lax.stdout)

        strict = run_cli([*common, "--strict"], cwd=repo)
        self.assertEqual(strict.returncode, 1, strict.stdout + strict.stderr)


if __name__ == "__main__":
    unittest.main()
