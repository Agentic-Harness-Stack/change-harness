"""#1354: binary PR assets are represented as metadata, not embedded payloads."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()
SCRIPT = REPO / "scripts" / "reviewer_diff.py"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


class ReviewerBinaryDiffTests(unittest.TestCase):
    def test_binary_assets_are_filtered_into_metadata_markers(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            consumer = root / "consumer"
            consumer.mkdir()
            _git(consumer, "init", "-q")
            _git(consumer, "config", "user.name", "test")
            _git(consumer, "config", "user.email", "test@example.com")
            (consumer / "README.md").write_text("base\n", encoding="utf-8")
            _git(consumer, "add", "-A")
            _git(consumer, "commit", "-q", "-m", "base")
            base = _git(consumer, "rev-parse", "HEAD")

            gallery = consumer / "examples" / "gallery"
            gallery.mkdir(parents=True)
            # Zip container and PNG both contain NUL bytes: git classifies them
            # as binary and the old --binary diff would embed base64 payloads.
            (gallery / "deck.pptx").write_bytes(
                bytes([0x50, 0x4B, 0x03, 0x04]) + bytes(160_000) + b"secret-binary-payload"
            )
            (gallery / "contact-sheet.png").write_bytes(
                bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
                + bytes(40_000)
                + b"png-payload"
            )
            (consumer / "docs.md").write_text("hello gallery\n", encoding="utf-8")
            _git(consumer, "add", "-A")
            _git(consumer, "commit", "-q", "-m", "assets")
            head = _git(consumer, "rev-parse", "HEAD")

            output = root / "change.diff"
            completed = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--repo", str(consumer),
                    "--base", base,
                    "--head", head,
                    "--out", str(output),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(completed.stdout, "")
            text = output.read_text(encoding="utf-8")
            self.assertIn("examples/gallery/deck.pptx", text)
            self.assertIn("examples/gallery/contact-sheet.png", text)
            self.assertIn("Binary files changed (payload omitted from reviewer input):", text)
            self.assertRegex(text, r"deck\.pptx: old=absent, new=\d+ bytes")
            self.assertRegex(text, r"contact-sheet\.png: old=absent, new=\d+ bytes")
            self.assertIn("hello gallery", text)
            self.assertNotIn("secret-binary-payload", text)
            self.assertNotIn("png-payload", text)
            self.assertNotIn("GIT binary patch", text)
            self.assertLess(len(text.encode("utf-8")), 10_000)


if __name__ == "__main__":
    unittest.main()
