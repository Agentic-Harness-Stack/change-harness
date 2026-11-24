from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "subject_evidence.py"
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from subject_evidence import (  # noqa: E402
    SubjectEvidenceError,
    build_subject_evidence,
    parse_name_status,
    resolve_commit,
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


class SubjectEvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.base, self.head = make_repo(self.root)

    def test_resolve_commit_rejects_missing_objects(self) -> None:
        with self.assertRaises(SubjectEvidenceError):
            resolve_commit(self.root, "f" * 40)

    def test_subject_evidence_binds_base_head_tree_and_patch(self) -> None:
        evidence = build_subject_evidence(self.root, self.base, self.head)

        tree = git(self.root, "rev-parse", f"{self.head}^{{tree}}").stdout.decode().strip()
        patch = git(
            self.root,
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
        evidence = build_subject_evidence(self.root, self.base, self.head)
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
        first = self.root / "first.json"
        second = self.root / "second.json"

        one = run_cli(
            "--repo",
            str(self.root),
            "--base",
            self.base,
            "--head",
            self.head,
            "--out",
            str(first),
            cwd=self.root,
        )
        two = run_cli(
            "--repo",
            str(self.root),
            "--base",
            self.base,
            "--head",
            self.head,
            "--out",
            str(second),
            cwd=self.root,
        )

        self.assertEqual(one.returncode, 0, one.stdout + one.stderr)
        self.assertEqual(two.returncode, 0, two.stdout + two.stderr)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertNotIn(b"\r\n", first.read_bytes())

    def test_wrong_head_fails_without_writing_output(self) -> None:
        out = self.root / "subject.json"

        result = run_cli(
            "--repo",
            str(self.root),
            "--base",
            self.base,
            "--head",
            "f" * 40,
            "--out",
            str(out),
            cwd=self.root,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(out.exists())

    def test_missing_base_fails_without_writing_output(self) -> None:
        out = self.root / "subject.json"

        result = run_cli(
            "--repo",
            str(self.root),
            "--base",
            "e" * 40,
            "--head",
            self.head,
            "--out",
            str(out),
            cwd=self.root,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(out.exists())

    def test_computing_subject_evidence_does_not_checkout_head(self) -> None:
        before = git(self.root, "rev-parse", "HEAD").stdout
        status_before = git(self.root, "status", "--porcelain").stdout

        build_subject_evidence(self.root, self.base, self.head)

        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout, before)
        self.assertEqual(git(self.root, "status", "--porcelain").stdout, status_before)

    def test_output_contains_no_secret_material(self) -> None:
        evidence = build_subject_evidence(self.root, self.base, self.head)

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


if __name__ == "__main__":
    unittest.main()