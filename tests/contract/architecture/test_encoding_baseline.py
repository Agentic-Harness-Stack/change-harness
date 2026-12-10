"""Behaviour of the repository-wide encoding baseline guard (issue #319).

These tests drive tools/check_encoding.py through its CLI rather than importing
it, so no sys.path/importlib bootstrap is needed and the real exit codes and
JSON contract are covered end to end.
"""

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
SCRIPT = REPO / "tools" / "check_encoding.py"
UTF8_BOM = b"\xef\xbb\xbf"
UTF16_LE_BOM = b"\xff\xfe"


def run_guard(root: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), *extra],
        capture_output=True,
        text=True,
        cwd=REPO,
        check=False,
    )


class EncodingBaselineTests(unittest.TestCase):
    def test_clean_tree_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "module.py").write_text("x = 1\n", encoding="utf-8")
            (root / "notes.md").write_text("# title\n", encoding="utf-8")
            (root / "nested").mkdir()
            (root / "nested" / "values.yml").write_text("k: v\n", encoding="utf-8")
            completed = run_guard(root, "--json")
            self.assertEqual(completed.returncode, 0, completed.stderr)
            report = json.loads(completed.stdout)
            self.assertTrue(report["ok"])
            self.assertEqual(report["unexpected"], [])
            self.assertEqual(report["scanned"], 3)

    def test_unlisted_utf8_bom_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "module.py").write_bytes(UTF8_BOM + b"x = 1\n")
            completed = run_guard(root, "--json")
            self.assertEqual(completed.returncode, 1)
            report = json.loads(completed.stdout)
            self.assertFalse(report["ok"])
            self.assertEqual(
                [item["path"] for item in report["unexpected"]], ["module.py"]
            )
            self.assertEqual(report["unexpected"][0]["bom"], "utf-8-bom")

    def test_utf16_bom_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data.txt").write_bytes(UTF16_LE_BOM + b"x\x00")
            completed = run_guard(root, "--json")
            self.assertEqual(completed.returncode, 1)
            report = json.loads(completed.stdout)
            self.assertEqual(report["unexpected"][0]["bom"], "utf-16-le-bom")

    def test_utf32_bom_is_distinguished(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data.txt").write_bytes(b"\xff\xfe\x00\x00" + b"x\x00\x00\x00")
            completed = run_guard(root, "--json")
            self.assertEqual(completed.returncode, 1)
            report = json.loads(completed.stdout)
            self.assertEqual(report["unexpected"][0]["bom"], "utf-32-le-bom")

    def test_binary_files_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "blob.bin").write_bytes(b"\x00\x01\x02\x00\xff")
            completed = run_guard(root, "--json")
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(json.loads(completed.stdout)["unexpected"], [])

    def test_declared_exception_is_tolerated(self) -> None:
        # Read the current exception set dynamically: another agent may
        # legitimately remove an entry after fixing that file, and this test
        # must not hardcode a path that would then break.
        probe = run_guard(REPO, "--json")
        exceptions = json.loads(probe.stdout)["exceptions"]
        if not exceptions:
            self.skipTest("no declared BOM exceptions remain")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / exceptions[0]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(UTF8_BOM + b"# placeholder\n")
            completed = run_guard(root, "--json")
            self.assertEqual(completed.returncode, 0, completed.stderr)
            report = json.loads(completed.stdout)
            self.assertEqual(report["unexpected"], [])
            self.assertIn(
                exceptions[0], [item["path"] for item in report["acknowledged"]]
            )

    def test_repository_baseline_passes(self) -> None:
        completed = run_guard(REPO, "--json")
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertTrue(json.loads(completed.stdout)["ok"])

    def test_guard_artefacts_are_bom_free(self) -> None:
        for relative in (
            "tools/check_encoding.py",
            "tests/contract/architecture/test_encoding_baseline.py",
            ".editorconfig",
            ".gitattributes",
        ):
            with self.subTest(relative=relative):
                path = REPO / relative
                self.assertTrue(path.is_file(), f"missing {relative}")
                self.assertFalse(
                    path.read_bytes().startswith(UTF8_BOM),
                    f"{relative} must not carry a BOM",
                )

    def test_bad_root_is_an_argument_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "absent"
            completed = run_guard(missing, "--json")
            self.assertEqual(completed.returncode, 2)


if __name__ == "__main__":
    unittest.main()
