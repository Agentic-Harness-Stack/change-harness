from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
sys.path.insert(0, str(REPO / "scripts"))

import merge_tree_check  # noqa: E402


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def supported() -> bool:
    version = subprocess.run(
        ["git", "--version"], capture_output=True, text=True, check=False
    ).stdout
    parts = version.split()
    if len(parts) < 3:
        return False
    major, minor = parts[2].split(".")[:2]
    return (int(major), int(minor)) >= (2, 38)


@unittest.skipUnless(supported(), "git merge-tree --write-tree needs git >= 2.38")
class MergeTreeCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test")
        (self.repo / "base.txt").write_text("base\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-b", "feature")
        (self.repo / "feature.txt").write_text("feature\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "feature")
        self.head = git(self.repo, "rev-parse", "HEAD")
        self.head_tree = git(self.repo, "rev-parse", "feature^{tree}")
        git(self.repo, "checkout", "main")
        self.permit = Path(self._tmp.name) / "permit.json"

    def write_permit(self, head: str, tree: str) -> None:
        self.permit.write_text(
            json.dumps({"head_sha": head, "result_tree_sha": tree}),
            encoding="utf-8",
        )

    def test_matching_tree_passes(self) -> None:
        self.write_permit(self.head, self.head_tree)
        result = merge_tree_check.check(
            permit=self.permit,
            base=self.base,
            runner=lambda argv, **kwargs: subprocess.run(
                argv, cwd=self.repo, **kwargs
            ),
        )
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["predicted_tree"], self.head_tree)
        self.assertEqual(result["authorized_tree"], self.head_tree)
        self.assertEqual(result["base"], self.base)
        self.assertEqual(result["head"], self.head)

    def test_main_moving_changes_the_predicted_tree(self) -> None:
        (self.repo / "other.txt").write_text("other\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "other")
        main_head = git(self.repo, "rev-parse", "HEAD")
        self.write_permit(self.head, self.head_tree)
        result = merge_tree_check.check(
            permit=self.permit,
            base=main_head,
            runner=lambda argv, **kwargs: subprocess.run(
                argv, cwd=self.repo, **kwargs
            ),
        )
        self.assertFalse(result["ok"])
        self.assertNotEqual(result["predicted_tree"], self.head_tree)
        self.assertEqual(result["authorized_tree"], self.head_tree)
        self.assertNotEqual(result["predicted_tree"], result["authorized_tree"])

    def test_conflict_is_an_error(self) -> None:
        git(self.repo, "checkout", "feature")
        (self.repo / "base.txt").write_text("feature side\n", encoding="utf-8")
        git(self.repo, "commit", "-am", "feature edits base")
        head = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "main")
        (self.repo / "base.txt").write_text("main side\n", encoding="utf-8")
        git(self.repo, "commit", "-am", "main edits base")
        self.write_permit(head, self.head_tree)
        with self.assertRaises(merge_tree_check.MergeTreeError):
            merge_tree_check.check(
                permit=self.permit,
                base=git(self.repo, "rev-parse", "HEAD"),
                runner=lambda argv, **kwargs: subprocess.run(
                    argv, cwd=self.repo, **kwargs
                ),
            )

    def test_permit_requires_object_ids(self) -> None:
        self.permit.write_text(json.dumps({"head_sha": "nope"}), encoding="utf-8")
        with self.assertRaises(merge_tree_check.MergeTreeError):
            merge_tree_check.check(permit=self.permit, base=self.base)

    def test_missing_head_without_fetch_is_an_error(self) -> None:
        self.write_permit("1" * 40, self.head_tree)
        with self.assertRaises(merge_tree_check.MergeTreeError):
            merge_tree_check.check(
                permit=self.permit,
                base=self.base,
                runner=lambda argv, **kwargs: subprocess.run(
                    argv, cwd=self.repo, **kwargs
                ),
            )

    def test_missing_base_without_fetch_is_an_error(self) -> None:
        self.write_permit(self.head, self.head_tree)
        with self.assertRaises(merge_tree_check.MergeTreeError):
            merge_tree_check.check(
                permit=self.permit,
                base="1" * 40,
                runner=lambda argv, **kwargs: subprocess.run(
                    argv, cwd=self.repo, **kwargs
                ),
            )

    def test_cli_returns_one_on_mismatch(self) -> None:
        (self.repo / "other.txt").write_text("other\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "other")
        self.write_permit(self.head, self.head_tree)
        result = subprocess.run(
            [
                sys.executable,
                str(REPO / "scripts" / "merge_tree_check.py"),
                "--permit",
                str(self.permit),
                "--base",
                git(self.repo, "rev-parse", "HEAD"),
            ],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("re-run verification", result.stderr)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["ok"], payload)
        self.assertEqual(payload["authorized_tree"], self.head_tree)
        self.assertNotEqual(payload["predicted_tree"], payload["authorized_tree"])


if __name__ == "__main__":
    unittest.main()
