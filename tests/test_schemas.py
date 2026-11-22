from __future__ import annotations

import json
import unittest
from pathlib import Path

SCHEMA_DIR = Path(__file__).resolve().parents[1] / "spec" / "v0.1"


class SchemaTests(unittest.TestCase):
    def test_schema_files_parse(self) -> None:
        files = sorted(SCHEMA_DIR.glob("*.schema.json"))
        self.assertTrue(files)
        for path in files:
            document = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(document["$schema"], "https://json-schema.org/draft/2020-12/schema")
            self.assertEqual(document["type"], "object")
            self.assertIn("title", document)


if __name__ == "__main__":
    unittest.main()
