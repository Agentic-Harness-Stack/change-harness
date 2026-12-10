"""Validate the third-party integration registry."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
SCHEMA = REPO / "spec" / "admission" / "schemas" / "integration-manifest.schema.json"
INTEGRATIONS = REPO / "integrations"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
PATHS = ("adapter", "tool", "conformance", "examples")
REQUIRED = (
    "schema",
    "id",
    "upstream",
    "authority",
    "adapter",
    "tool",
    "conformance",
    "examples",
    "docs",
    "status",
)


class IntegrationManifestTests(unittest.TestCase):
    def test_schema_is_parseable(self) -> None:
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        self.assertEqual(schema["$id"], "change-harness/integration-manifest/v0.1")

    def test_manifests_are_valid_and_paths_exist(self) -> None:
        seen: set[str] = set()
        for path in sorted(INTEGRATIONS.glob("*.json")):
            with self.subTest(manifest=path.name):
                data = json.loads(path.read_text(encoding="utf-8"))
                for key in REQUIRED:
                    self.assertIn(key, data)
                self.assertEqual(data["schema"], "change-harness/integration/v0.1")
                self.assertRegex(data["id"], ID_RE)
                self.assertNotIn(data["id"], seen)
                seen.add(data["id"])
                self.assertEqual(data["authority"], "none")
                self.assertIn(data["status"], {"phase-0", "active", "retired"})
                self.assertIn(data["upstream"]["channel"], {"production", "canary", "experimental"})
                if data["upstream"]["pin"] is not None:
                    self.assertIsInstance(data["upstream"]["pin"], str)
                for key in PATHS:
                    value = data[key]
                    if value is not None:
                        self.assertTrue((REPO / value).exists(), f"{path}: missing {key} {value}")
                for doc in data["docs"]:
                    self.assertTrue((REPO / doc).is_file(), f"{path}: missing doc {doc}")

    def test_every_manifest_id_has_one_file(self) -> None:
        for path in sorted(INTEGRATIONS.glob("*.json")):
            self.assertEqual(path.stem, json.loads(path.read_text(encoding="utf-8"))["id"])


if __name__ == "__main__":
    unittest.main()
