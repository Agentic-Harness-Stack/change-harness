from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from change_harness.local_ui.repo_source import (
    RepoSourceError,
    materialize_repo_source,
    parse_repo_source,
)


class RepoSourceTests(unittest.TestCase):
    def test_https_github_url_clones_under_state_repos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = parse_repo_source(
                "https://github.com/ralf003/PPTForge.git", clone_root=Path(tmp)
            )
            self.assertEqual(source.kind, "hosted")
            self.assertEqual(source.full_name, "ralf003/PPTForge")
            self.assertEqual(source.host, "github.com")
            self.assertEqual(
                source.clone_path,
                Path(tmp) / "github.com" / "ralf003" / "PPTForge",
            )

    def test_scp_and_self_hosted_gitlab_urls(self) -> None:
        source = parse_repo_source("git@gitlab.example.com:team/sub/repo.git")
        self.assertEqual(source.kind, "hosted")
        self.assertEqual(source.full_name, "team/sub/repo")
        self.assertEqual(source.host, "gitlab.example.com")
        source = parse_repo_source("https://gitlab.example.com/team/repo")
        self.assertEqual(source.full_name, "team/repo")

    def test_local_absolute_path_is_not_cloned(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            source = parse_repo_source(str(root))
            self.assertEqual(source.kind, "local")
            self.assertEqual(source.local_path, root.resolve())
            self.assertIsNone(source.remote_url)

    def test_invalid_sources_fail_closed(self) -> None:
        for value in (
            "",
            "not a url or path",
            "file:///tmp/repo",
            "https://github.com/owner/repo?x=1",
            "https://user:secret@github.com/owner/repo",
            "https://github.com/onlyowner",
            "https://github.com/owner/../repo",
        ):
            with self.subTest(value=value), self.assertRaises(RepoSourceError):
                parse_repo_source(value)

    def test_clone_uses_git_without_shell_and_verifies_checkout(self) -> None:
        calls: list[list[str]] = []

        def runner(args, *, cwd=None, timeout=0):
            calls.append(list(args))
            destination = Path(args[-1])
            (destination / ".git").mkdir(parents=True)
            return subprocess.CompletedProcess(args, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            source = parse_repo_source(
                "https://github.com/ralf003/PPTForge", clone_root=Path(tmp)
            )
            path = materialize_repo_source(source, runner=runner)
            self.assertEqual(path, source.clone_path)
            self.assertEqual(calls, [["clone", "--", source.remote_url, str(path)]])

    def test_clone_failure_is_reported_without_echoing_credentials(self) -> None:
        def runner(args, *, cwd=None, timeout=0):
            return subprocess.CompletedProcess(args, 128, "", "remote: denied")

        with tempfile.TemporaryDirectory() as tmp:
            source = parse_repo_source(
                "https://github.com/ralf003/PPTForge", clone_root=Path(tmp)
            )
            with self.assertRaises(RepoSourceError) as caught:
                materialize_repo_source(source, runner=runner)
            self.assertEqual(caught.exception.code, "ui.workspace.clone_failed")
            self.assertIn("denied", str(caught.exception))

    def test_missing_local_path_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing"
            source = parse_repo_source(str(missing))
            with self.assertRaises(RepoSourceError) as caught:
                materialize_repo_source(source)
            self.assertEqual(caught.exception.code, "ui.workspace.path_missing")


if __name__ == "__main__":
    unittest.main()
