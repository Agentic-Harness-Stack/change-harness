from __future__ import annotations

import unittest
from pathlib import Path

from change_harness.hosts.consumer_config import parse_yaml


class YAMLBlockScalarTests(unittest.TestCase):
    def test_folded_and_literal_block_scalars(self) -> None:
        parsed = parse_yaml(
            "schema: change-harness/root-trustees/v0.1\n"
            "notes: >\n"
            "  first line\n"
            "  second line\n"
            "literal: |\n"
            "  one\n"
            "  two\n"
            "next: ok\n"
        )
        self.assertEqual(parsed["notes"], "first line second line")
        self.assertEqual(parsed["literal"], "one\ntwo")
        self.assertEqual(parsed["next"], "ok")

    def test_repository_trustees_file_parses(self) -> None:
        root = Path(__file__).resolve().parents[3]
        parsed = parse_yaml((root / "root" / "trustees.yaml").read_text(encoding="utf-8"))
        self.assertEqual(parsed["schema"], "change-harness/root-trustees/v0.1")
        self.assertEqual(parsed["mode"], "solo")
        self.assertEqual(parsed["threshold"], 1)
        self.assertEqual(len(parsed["trustees"]), 1)
        self.assertIn("Solo 1-of-1 root", parsed["notes"])


if __name__ == "__main__":
    unittest.main()
