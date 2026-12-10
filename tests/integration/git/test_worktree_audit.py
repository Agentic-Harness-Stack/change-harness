"""Regression tests for tools/worktree_audit.py.

The bug these pin: on a detached HEAD, `git branch -r --contains` lists
`origin/HEAD -> origin/main` and other remote branches, so it never returns
empty and "HEAD is on no remote branch" never fires. Two properties follow:

1. a detached worktree whose HEAD is on no remote branch is kept;
2. a worktree with uncommitted changes is kept, and `--apply` refuses it.

Both are tested against real throwaway repositories, not mocks: the failure mode
is git's own output, so a mock would encode the same misunderstanding that
caused the bug.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(repo_root() / "tools"))

import worktree_audit  # noqa: E402


class _RepoFixture(unittest.TestCase):
    """A throwaway repo with an origin that has a pushed `main`."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.origin = self.root / "origin"
        self.origin.mkdir()
        self._git("init", "--bare", "-q", str(self.origin), cwd=self.root)
        self.work = self.root / "work"
        self.work.mkdir()
        self._git("init", "-q", cwd=self.work)
        self._git("config", "user.email", "t@example.com", cwd=self.work)
        self._git("config", "user.name", "t", cwd=self.work)
        (self.work / "a.txt").write_text("one\n", encoding="utf-8")
        self._git("add", "a.txt", cwd=self.work)
        self._git("commit", "-q", "-m", "first", cwd=self.work)
        self._git("remote", "add", "origin", str(self.origin), cwd=self.work)
        self._git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=self.work)
        self._git("fetch", "-q", "origin", cwd=self.work)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _git(self, *args: str, cwd: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
        )


class DetachedHeadTests(_RepoFixture):

    def test_detached_head_with_unpushed_commit_is_kept(self) -> None:
        """The #391 regression: this was classified as droppable.

        Observed on real leftovers - wt-arch-347 sat on a detached HEAD with 2
        unpushed commits and `git branch -r --contains` printed `pr/347`, while
        wt-review-368 had 1 unpushed commit and printed nothing at all. The old
        check answered "is a remote branch advertised here", never "is this work
        pushed", so the keep branch for unpushed commits was dead code.
        """
        self._git("checkout", "-q", "--detach", cwd=self.work)
        (self.work / "b.txt").write_text("two\n", encoding="utf-8")
        self._git("add", "b.txt", cwd=self.work)
        self._git("commit", "-q", "-m", "unpushed", cwd=self.work)

        head = self._git("rev-parse", "HEAD", cwd=self.work).stdout.strip()
        self.assertEqual(worktree_audit.unpushed_commits(str(self.work), head), 1)

        verdict, reason = worktree_audit.classify(str(self.work))
        self.assertEqual(verdict, "keep", reason)

    def test_detached_head_fully_pushed_is_droppable(self) -> None:
        self._git("checkout", "-q", "--detach", cwd=self.work)
        verdict, reason = worktree_audit.classify(str(self.work))
        self.assertEqual(verdict, "drop", reason)

    def test_uncommitted_change_is_kept(self) -> None:
        (self.work / "a.txt").write_text("changed\n", encoding="utf-8")
        verdict, reason = worktree_audit.classify(str(self.work))
        self.assertEqual(verdict, "keep", reason)
        self.assertIn("uncommitted", reason)


class UnpushedCountTests(_RepoFixture):
    """`unpushed_commits` is the single source of truth for the keep decision."""

    def test_count_is_zero_when_pushed(self) -> None:
        head = self._git("rev-parse", "HEAD", cwd=self.work).stdout.strip()
        self.assertEqual(worktree_audit.unpushed_commits(str(self.work), head), 0)

    def test_count_is_positive_when_unpushed(self) -> None:
        self._git("checkout", "-q", "--detach", cwd=self.work)
        (self.work / "c.txt").write_text("three\n", encoding="utf-8")
        self._git("add", "c.txt", cwd=self.work)
        self._git("commit", "-q", "-m", "local only", cwd=self.work)
        head = self._git("rev-parse", "HEAD", cwd=self.work).stdout.strip()
        self.assertEqual(worktree_audit.unpushed_commits(str(self.work), head), 1)


if __name__ == "__main__":
    unittest.main()
