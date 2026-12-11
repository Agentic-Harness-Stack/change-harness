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

SCRIPT = repo_root() / "scripts" / "diff_paths.py"


def run_script(source: Path, target: Path, *flags: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *flags, str(source), str(target)],
        check=True,
        capture_output=True,
    )


class DiffPathsTests(unittest.TestCase):
    def run_case(self, payload: bytes, *flags: str) -> list[dict[str, str]]:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "paths.z"
            target = Path(tmp) / "paths.json"
            source.write_bytes(payload)
            run_script(source, target, *flags)
            return json.loads(target.read_text(encoding="utf-8"))

    def assert_rejected(self, payload: bytes, *flags: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "paths.z"
            target = Path(tmp) / "paths.json"
            source.write_bytes(payload)
            with self.assertRaises(subprocess.CalledProcessError):
                run_script(source, target, *flags)
            self.assertFalse(target.exists())

    def test_nul_delimited_paths(self) -> None:
        self.assertEqual(
            self.run_case(
                b"src/caf\xc3\xa9.py\0"
                b"docs/new\nline.md\0"
                b"nested/dir/tab\tname\r.md\0"
            ),
            [
                {"filename": "src/caf\u00e9.py"},
                {"filename": "docs/new\nline.md"},
                {"filename": "nested/dir/tab\tname\r.md"},
            ],
        )

    def test_non_utf8_is_rejected(self) -> None:
        self.assert_rejected(b"src/\xff.py\0")

    def test_name_status_paths_and_renames(self) -> None:
        self.assertEqual(
            self.run_case(
                b"A\0nested/caf\xc3\xa9.py\0"
                b"M\0docs/new\nline.md\0"
                b"D\0gone\tfile.txt\0"
                b"R100\0old dir/na\xc3\xafve\rname.py\0new dir/caf\xc3\xa9.py\0",
                "--name-status",
            ),
            [
                {"filename": "nested/caf\u00e9.py", "status": "A"},
                {"filename": "docs/new\nline.md", "status": "M"},
                {"filename": "gone\tfile.txt", "status": "D"},
                {
                    "filename": "new dir/caf\u00e9.py",
                    "status": "R100",
                    "previous_filename": "old dir/na\u00efve\rname.py",
                },
            ],
        )

    def test_name_status_copy_reports_previous_filename(self) -> None:
        self.assertEqual(
            self.run_case(b"C075\0src/copy.py\0src/copy 2.py\0", "--name-status"),
            [
                {
                    "filename": "src/copy 2.py",
                    "status": "C075",
                    "previous_filename": "src/copy.py",
                }
            ],
        )

    def test_name_status_truncated_rename_is_rejected(self) -> None:
        self.assert_rejected(b"R100\0old.py\0", "--name-status")

    def test_name_status_missing_path_is_rejected(self) -> None:
        self.assert_rejected(b"M\0", "--name-status")

    def test_name_status_empty_path_is_rejected(self) -> None:
        self.assert_rejected(b"A\0\0", "--name-status")

    def test_name_status_unknown_status_is_rejected(self) -> None:
        self.assert_rejected(b"Q\0path.py\0", "--name-status")

    def test_name_status_non_utf8_path_is_rejected(self) -> None:
        self.assert_rejected(b"R100\0old\xff.py\0new.py\0", "--name-status")


if __name__ == "__main__":
    unittest.main()
