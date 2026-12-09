from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from change_harness.evidence.artifact import collect_artifacts, write_manifest


class ArtifactManifestTests(unittest.TestCase):
    def test_collect_and_digest_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a.whl"
            second = Path(tmp) / "b.txt"
            first.write_bytes(b"wheel")
            second.write_bytes(b"notes")
            one = collect_artifacts([first, second], head_sha="a" * 40)
            two = collect_artifacts([second, first], head_sha="a" * 40)
            self.assertEqual(one.digest, two.digest)
            self.assertEqual([item.name for item in one.artifacts], ["a.whl", "b.txt"])
            self.assertEqual(one.artifacts[0].size, 5)
            target = Path(tmp) / "manifest.json"
            write_manifest(target, one)
            self.assertIn("manifest_digest", target.read_text(encoding="utf-8"))

    def test_missing_artifact_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                collect_artifacts([Path(tmp) / "missing.whl"])

    def test_duplicate_name_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "one" / "same.whl"
            second = Path(tmp) / "two" / "same.whl"
            first.parent.mkdir()
            second.parent.mkdir()
            first.write_bytes(b"1")
            second.write_bytes(b"2")
            with self.assertRaises(ValueError):
                collect_artifacts([first, second])


if __name__ == "__main__":
    unittest.main()
