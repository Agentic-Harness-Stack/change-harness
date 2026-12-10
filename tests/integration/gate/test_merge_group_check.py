from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "scripts" / "merge_group_check.py"


def load_module():
    spec = importlib.util.spec_from_file_location("merge_group_check_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
        sys.modules.pop(spec.name, None)
    return module


def git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    merged = os.environ.copy()
    merged.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})
    if env:
        merged.update(env)
    completed = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False, env=merged
    )
    if completed.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {completed.stderr or completed.stdout}")
    return completed.stdout.strip()


def make_repo(root: Path, conflict: bool = False) -> tuple[Path, str, str, str, str]:
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("base\n", encoding="utf-8")
    git(repo, "add", "a.txt")
    git(repo, "commit", "-qm", "base")
    git(repo, "branch", "main")
    git(repo, "branch", "pr")
    git(repo, "checkout", "-q", "main")
    if conflict:
        (repo / "a.txt").write_text("main\n", encoding="utf-8")
    else:
        (repo / "main.txt").write_text("main\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "main")
    git(repo, "checkout", "-q", "pr")
    if conflict:
        (repo / "a.txt").write_text("pr\n", encoding="utf-8")
    else:
        (repo / "pr.txt").write_text("pr\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "pr")
    base = git(repo, "rev-parse", "main")
    pr_head = git(repo, "rev-parse", "pr")
    common = git(repo, "merge-base", base, pr_head)
    if conflict:
        tree = git(repo, "rev-parse", f"{base}^{{tree}}")
    else:
        index = root / "index"
        env = {"GIT_INDEX_FILE": str(index)}
        git(repo, "read-tree", "-m", common, base, pr_head, env=env)
        tree = git(repo, "write-tree", env=env)
    return repo, base, pr_head, tree, common


def event(base: str, head: str, pr: int = 7) -> dict:
    return {
        "repository": {"full_name": "example/repo"},
        "merge_group": {
            "head_ref": f"refs/heads/gh-readonly-queue/main/pr-{pr}",
            "base_ref": "refs/heads/main",
            "base_sha": base,
            "head_sha": head,
        },
    }


class ParseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_parse_valid_event(self) -> None:
        sha = "a" * 40
        group = self.module.parse_event(event(sha, "b" * 40))
        self.assertEqual(group.pr, 7)
        self.assertEqual(group.base_branch, "main")

    def test_reject_non_queue_ref(self) -> None:
        document = event("a" * 40, "b" * 40)
        document["merge_group"]["head_ref"] = "refs/heads/feature"
        with self.assertRaises(self.module.MergeGroupError):
            self.module.parse_event(document)

    def test_reject_mismatched_base_ref(self) -> None:
        document = event("a" * 40, "b" * 40)
        document["merge_group"]["base_ref"] = "refs/heads/other"
        with self.assertRaises(self.module.MergeGroupError):
            self.module.parse_event(document)


class CheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_matching_tree_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, base, pr_head, tree, _ = make_repo(root)
            head = git(repo, "commit-tree", tree, "-p", base, "-p", pr_head, "-m", "merge")
            result = self.module.check(event(base, head), repo, pr_head)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.expected_tree_sha, result.observed_tree_sha)

    def test_mismatched_tree_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, base, pr_head, _, _ = make_repo(root)
            base_tree = git(repo, "rev-parse", f"{base}^{{tree}}")
            head = git(repo, "commit-tree", base_tree, "-p", base, "-p", pr_head, "-m", "merge")
            result = self.module.check(event(base, head), repo, pr_head)
        self.assertFalse(result.ok)
        self.assertIn("does not match", result.reason)

    def test_conflict_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, base, pr_head, tree, _ = make_repo(root, conflict=True)
            head = git(repo, "commit-tree", tree, "-p", base, "-p", pr_head, "-m", "merge")
            result = self.module.check(event(base, head), repo, pr_head)
        self.assertFalse(result.ok)
        self.assertIn("not clean", result.reason)


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_cli_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, base, pr_head, tree, _ = make_repo(root)
            head = git(repo, "commit-tree", tree, "-p", base, "-p", pr_head, "-m", "merge")
            event_path = root / "event.json"
            event_path.write_text(json.dumps(event(base, head)), encoding="utf-8")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = self.module.main(
                    ["--event", str(event_path), "--repo-dir", str(repo), "--pr-head", pr_head, "--json"]
                )
            report = json.loads(stdout.getvalue())
        self.assertEqual(code, 0)
        self.assertTrue(report["ok"])


if __name__ == "__main__":
    unittest.main()
