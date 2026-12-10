from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "scripts" / "subject_evidence.py"
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from subject_evidence import (  # noqa: E402
    SubjectEvidenceError,
    build_subject_evidence,
    parse_name_status,
    resolve_commit,
    resolve_baseline,
)


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-c", "core.autocrlf=false", "-C", str(root), *args],
        check=check,
        capture_output=True,
    )


def make_repo(root: Path) -> tuple[str, str]:
    git(root, "init", "-q")
    git(root, "config", "user.name", "Subject Test")
    git(root, "config", "user.email", "subject@example.test")
    git(root, "config", "commit.gpgsign", "false")
    docs = root / "docs"
    docs.mkdir()
    (docs / "plain.txt").write_text("base\n", encoding="utf-8")
    (docs / "remove.txt").write_text("remove me\n", encoding="utf-8")
    (docs / "old name.txt").write_text("rename me\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    base = git(root, "rev-parse", "HEAD").stdout.decode().strip()

    (docs / "plain.txt").write_text("changed\n", encoding="utf-8")
    (docs / "remove.txt").unlink()
    git(root, "mv", "docs/old name.txt", "docs/new name.txt")
    (docs / "with space and \u00fcnicode.txt").write_text("added\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "change")
    head = git(root, "rev-parse", "HEAD").stdout.decode().strip()
    return base, head


def run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def write_and_commit(root: Path, message: str, files: dict[str, str]) -> str:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD").stdout.decode().strip()


def stale_base_repo(root: Path) -> dict[str, str]:
    """Build the shape of verdict run 45961609699.

    Mirrors the real #341/#342 history, where the two commits are *siblings*:

      ``root``  -- common ancestor (bd6379d in the real failure)
      ``base``  -- another PR already merged into main (#341, added 3 files)
      ``head``  -- the audited PR (#342), branched from ``root``, adds 1 file

    The PR's recorded ``base.sha`` is ``base``, which is NOT an ancestor of
    ``head``. ``merge-base(base, head)`` is therefore ``root``: a two-dot
    ``base..head`` counts both commits' files (4) while GitHub reports
    ``base...head`` = 1. This is the exact reported shape (11 vs 4).
    """

    git(root, "init", "-q")
    git(root, "config", "user.name", "Subject Test")
    git(root, "config", "user.email", "subject@example.test")
    git(root, "config", "commit.gpgsign", "false")
    git(root, "symbolic-ref", "HEAD", "refs/heads/main")
    root_commit = write_and_commit(root, "common ancestor", {"src/base.py": "base\n"})
    # The audited PR is opened from the common ancestor.
    git(root, "checkout", "-q", "-b", "feature", root_commit)
    head = write_and_commit(root, "PR change", {"src/pr.py": "pr\n"})
    # Meanwhile another PR lands on main: the audited PR's recorded base.sha.
    git(root, "checkout", "-q", "main")
    base = write_and_commit(
        root,
        "another PR merged into main after this PR opened",
        {"src/other1.py": "1\n", "src/other2.py": "2\n", "src/other3.py": "3\n"},
    )
    return {"root": root_commit, "base": base, "head": head}


class SubjectEvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root_dir = Path(self._tmp.name)
        self.base, self.head = make_repo(self.root_dir)

    def test_resolve_commit_rejects_missing_objects(self) -> None:
        with self.assertRaises(SubjectEvidenceError):
            resolve_commit(self.root_dir, "f" * 40)

    def test_subject_evidence_binds_base_head_tree_and_patch(self) -> None:
        evidence = build_subject_evidence(self.root_dir, self.base, self.head)

        tree = git(self.root_dir, "rev-parse", f"{self.head}^{{tree}}").stdout.decode().strip()
        patch = git(
            self.root_dir,
            "diff",
            "--binary",
            "--no-ext-diff",
            self.base,
            self.head,
        ).stdout
        self.assertEqual(evidence["base_sha"], self.base)
        self.assertEqual(evidence["head_sha"], self.head)
        self.assertEqual(evidence["tree_sha"], tree)
        self.assertEqual(
            evidence["patch_digest"],
            "sha256:" + hashlib.sha256(patch).hexdigest(),
        )
        self.assertEqual(evidence["schema"], "change-harness/subject-evidence/v0.1")
        self.assertIn("command", evidence)

    def test_files_use_nul_safe_paths_and_rename_metadata(self) -> None:
        evidence = build_subject_evidence(self.root_dir, self.base, self.head)
        entries = {entry["path"]: entry for entry in evidence["files"]}

        self.assertEqual(entries["docs/plain.txt"]["status"], "M")
        self.assertEqual(entries["docs/with space and \u00fcnicode.txt"]["status"], "A")
        self.assertEqual(entries["docs/remove.txt"]["status"], "D")
        rename = entries["docs/new name.txt"]
        self.assertEqual(rename["status"], "R100")
        self.assertEqual(rename["previous_filename"], "docs/old name.txt")

    def test_parse_name_status_is_nul_safe(self) -> None:
        payload = (
            b"M\0docs/plain.txt\0"
            b"R100\0docs/old name.txt\0docs/new name.txt\0"
            b"A\0docs/with space and \xc3\xbcnicode.txt\0"
        )

        self.assertEqual(
            parse_name_status(payload),
            [
                {"path": "docs/plain.txt", "status": "M"},
                {
                    "path": "docs/new name.txt",
                    "status": "R100",
                    "previous_filename": "docs/old name.txt",
                },
                {"path": "docs/with space and \u00fcnicode.txt", "status": "A"},
            ],
        )

    def test_output_is_deterministic_across_runs(self) -> None:
        first = self.root_dir / "first.json"
        second = self.root_dir / "second.json"

        one = run_cli(
            "--repo",
            str(self.root_dir),
            "--base",
            self.base,
            "--head",
            self.head,
            "--out",
            str(first),
            cwd=self.root_dir,
        )
        two = run_cli(
            "--repo",
            str(self.root_dir),
            "--base",
            self.base,
            "--head",
            self.head,
            "--out",
            str(second),
            cwd=self.root_dir,
        )

        self.assertEqual(one.returncode, 0, one.stdout + one.stderr)
        self.assertEqual(two.returncode, 0, two.stdout + two.stderr)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertNotIn(b"\r\n", first.read_bytes())

    def test_wrong_head_fails_without_writing_output(self) -> None:
        out = self.root_dir / "subject.json"

        result = run_cli(
            "--repo",
            str(self.root_dir),
            "--base",
            self.base,
            "--head",
            "f" * 40,
            "--out",
            str(out),
            cwd=self.root_dir,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(out.exists())

    def test_missing_base_fails_without_writing_output(self) -> None:
        out = self.root_dir / "subject.json"

        result = run_cli(
            "--repo",
            str(self.root_dir),
            "--base",
            "e" * 40,
            "--head",
            self.head,
            "--out",
            str(out),
            cwd=self.root_dir,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(out.exists())

    def test_computing_subject_evidence_does_not_checkout_head(self) -> None:
        before = git(self.root_dir, "rev-parse", "HEAD").stdout
        status_before = git(self.root_dir, "status", "--porcelain").stdout

        build_subject_evidence(self.root_dir, self.base, self.head)

        self.assertEqual(git(self.root_dir, "rev-parse", "HEAD").stdout, before)
        self.assertEqual(git(self.root_dir, "status", "--porcelain").stdout, status_before)

    def test_output_contains_no_secret_material(self) -> None:
        evidence = build_subject_evidence(self.root_dir, self.base, self.head)

        def keys(value: object) -> list[str]:
            if isinstance(value, dict):
                found: list[str] = []
                for key, item in value.items():
                    found.append(str(key))
                    found.extend(keys(item))
                return found
            if isinstance(value, list):
                found = []
                for item in value:
                    found.extend(keys(item))
                return found
            return []

        self.assertFalse(
            any(
                marker in key.lower()
                for key in keys(evidence)
                for marker in ("secret", "token", "password", "credential")
            )
        )


class MergeBaseBaselineTests(unittest.TestCase):
    """Regression for verdict run 45961609699 (`logical 11 vs API 4`).

    ``root`` is the common ancestor, ``base`` is the PR's recorded ``base.sha``
    (another PR's merge on main), ``head`` is the audited PR branched from
    ``root``. ``base`` is a *sibling* of ``head``, so a two-dot diff counts both
    PRs' files while ``base...head`` (what GitHub reports) counts only this
    PR's.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root_dir = Path(self._tmp.name)
        self.shas = stale_base_repo(self.root_dir)
        self.common = self.shas["root"]
        self.base = self.shas["base"]
        self.head = self.shas["head"]

    def _count(self, base: str, head: str) -> int:
        raw = git(self.root_dir, "diff", "--name-status", base, head).stdout
        return len([line for line in raw.decode().splitlines() if line.strip()])

    def test_fixture_reproduces_the_stale_base_over_count(self) -> None:
        self.assertEqual(self._count(self.common, self.base), 3)
        self.assertEqual(self._count(self.common, self.head), 1)
        # Two-dot against the stale base counts both PRs: 4, not 1.
        self.assertEqual(self._count(self.base, self.head), 4)
        self.assertEqual(
            git(self.root_dir, "merge-base", self.base, self.head).stdout.decode().strip(),
            self.common,
        )

    def test_merge_base_baseline_matches_the_api_count(self) -> None:
        evidence = build_subject_evidence(
            self.root_dir, self.base, self.head, baseline="merge-base"
        )

        self.assertEqual(evidence["baseline"], "merge-base")
        self.assertEqual(evidence["base_input_sha"], self.base)
        self.assertEqual(evidence["base_sha"], self.common)
        self.assertEqual(evidence["head_sha"], self.head)
        self.assertEqual([entry["path"] for entry in evidence["files"]], ["src/pr.py"])
        self.assertEqual(len(evidence["files"]), self._count(self.base, self.head) - 3)

    def test_merge_base_baseline_ignores_the_other_pr(self) -> None:
        evidence = build_subject_evidence(
            self.root_dir, self.base, self.head, baseline="merge-base"
        )

        self.assertEqual(
            evidence["patch_digest"],
            "sha256:"
            + hashlib.sha256(
                git(self.root_dir, "diff", "--binary", self.common, self.head).stdout
            ).hexdigest(),
        )
        paths = [entry["path"] for entry in evidence["files"]]
        self.assertNotIn("src/other1.py", paths)

    def test_resolve_baseline_selects_commit_and_rejects_bad_modes(self) -> None:
        self.assertEqual(
            resolve_baseline(self.root_dir, self.base, self.head, "given"), self.base
        )
        self.assertEqual(
            resolve_baseline(self.root_dir, self.base, self.head, "merge-base"),
            self.common,
        )
        with self.assertRaises(SubjectEvidenceError):
            resolve_baseline(self.root_dir, self.base, self.head, "base")

    def test_merge_base_baseline_fails_closed_without_a_merge_base(self) -> None:
        """Disjoint histories have no merge-base; never fall back to the base."""

        git(self.root_dir, "checkout", "-q", "--orphan", "island")
        island = write_and_commit(self.root_dir, "island root", {"docs/island.txt": "i\n"})
        out = self.root_dir / "subject.json"

        with self.assertRaises(SubjectEvidenceError):
            build_subject_evidence(
                self.root_dir, island, self.head, baseline="merge-base"
            )
        result = run_cli(
            "--repo",
            str(self.root_dir),
            "--base",
            island,
            "--head",
            self.head,
            "--baseline",
            "merge-base",
            "--out",
            str(out),
            cwd=self.root_dir,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(out.exists())

    def test_cli_counts_only_the_pr_files(self) -> None:
        out = self.root_dir / "subject.json"

        result = run_cli(
            "--repo",
            str(self.root_dir),
            "--base",
            self.base,
            "--head",
            self.head,
            "--baseline",
            "merge-base",
            "--out",
            str(out),
            cwd=self.root_dir,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        evidence = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(len(evidence["files"]), 1)
        self.assertEqual(evidence["files"][0]["path"], "src/pr.py")

    def test_cli_default_baseline_is_unchanged(self) -> None:
        """Omitting --baseline must not change any existing caller's output."""

        default_out = self.root_dir / "default.json"
        given_out = self.root_dir / "given.json"
        common = (
            "--repo",
            str(self.root_dir),
            "--base",
            self.base,
            "--head",
            self.head,
            "--out",
        )

        first = run_cli(*common, str(default_out), cwd=self.root_dir)
        second = run_cli(*common, str(given_out), "--baseline", "given", cwd=self.root_dir)

        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(default_out.read_bytes(), given_out.read_bytes())
        self.assertEqual(
            json.loads(default_out.read_text(encoding="utf-8"))["base_sha"], self.base
        )
        self.assertEqual(
            len(json.loads(default_out.read_text(encoding="utf-8"))["files"]), 4
        )


if __name__ == "__main__":
    unittest.main()