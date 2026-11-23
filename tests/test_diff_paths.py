from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "diff_paths.py"


class DiffPathsTests(unittest.TestCase):
    def test_nul_delimited_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "paths.z"
            target = Path(tmp) / "paths.json"
            source.write_bytes(b"src/caf\xc3\xa9.py\0docs/new\nline.md\0")
            subprocess.run([sys.executable, str(SCRIPT), str(source), str(target)], check=True)
            self.assertEqual(
                json.loads(target.read_text(encoding="utf-8")),
                [{"filename": "src/caf\u00e9.py"}, {"filename": "docs/new\nline.md"}],
            )

    def test_non_utf8_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "paths.z"
            target = Path(tmp) / "paths.json"
            source.write_bytes(b"src/\xff.py\0")
            with self.assertRaises(subprocess.CalledProcessError):
                subprocess.run([sys.executable, str(SCRIPT), str(source), str(target)], check=True)


if __name__ == "__main__":
    unittest.main()
