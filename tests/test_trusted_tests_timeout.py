from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from trusted_tests import run_trusted_tests


class TimeoutIsNotAFailureTests(unittest.TestCase):
    """A timed-out run must not be recorded as `failed: 1`.

    Before the fix the timeout raised ``subprocess.TimeoutExpired``, which fell
    through to the caller's ``except subprocess.SubprocessError`` and was
    reported as ``failed: 1`` plus a ParseError. An artifact could then not tell
    "the suite timed out" apart from "one test failed" -- two situations that
    need opposite responses. These tests pin the distinct outcome and, critically,
    that ``failed`` is left ``None`` rather than becoming 1.
    """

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


if __name__ == "__main__":
    unittest.main()
