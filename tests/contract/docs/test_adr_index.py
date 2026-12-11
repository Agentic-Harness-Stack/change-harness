from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import unittest
from pathlib import Path

REPO = repo_root()
ADR_DIR = REPO / "docs" / "adr"
STATUS = ADR_DIR / "status.json"
README = ADR_DIR / "README.md"


class AdrIndexTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data = json.loads(STATUS.read_text(encoding="utf-8"))
        self.entries = self.data["adrs"]
        self.by_id = {entry["id"]: entry for entry in self.entries}
        self.ids = set(self.by_id)

    def test_registry_covers_every_adr_file(self) -> None:
        files = sorted(path.name for path in ADR_DIR.glob("0*.md"))
        recorded = sorted(entry["file"] for entry in self.entries)
        self.assertEqual(recorded, files)
        for entry in self.entries:
            self.assertTrue((ADR_DIR / entry["file"]).is_file(), entry["file"])

    def test_ids_are_unique(self) -> None:
        self.assertEqual(len(self.ids), len(self.entries))

    def test_status_and_implementation_enums(self) -> None:
        statuses = set(self.data["status_values"])
        implementations = set(self.data["implementation_values"])
        for entry in self.entries:
            self.assertIn(entry["status"], statuses, entry["file"])
            self.assertIn(entry["implementation"], implementations, entry["file"])

    def test_scope_values(self) -> None:
        scopes = set(self.data.get("scope_values", []))
        for entry in self.entries:
            self.assertIn(entry.get("scope", "current"), scopes, entry["file"])

    def test_relations_resolve_to_known_adrs(self) -> None:
        for entry in self.entries:
            for field in ("amends", "amended_by", "supersedes", "superseded_by"):
                targets = entry.get(field, [])
                if isinstance(targets, str):
                    targets = [targets]
                for target in targets:
                    self.assertIn(target, self.ids, f"{entry['file']} -> {field}:{target}")
            target = entry.get("amendment_of")
            if target is not None:
                self.assertIn(target, self.ids, f"{entry['file']} -> amendment_of:{target}")

    def test_amends_relations_are_reciprocal(self) -> None:
        for entry in self.entries:
            if entry["status"] == "Proposed":
                continue
            for target in entry.get("amends", []):
                self.assertIn(
                    entry["id"],
                    self.by_id[target].get("amended_by", []),
                    f"{entry['id']} amends {target}, but {target}.amended_by does not list it",
                )

    def test_readme_links_every_adr(self) -> None:
        text = README.read_text(encoding="utf-8")
        for entry in self.entries:
            self.assertIn(f"]({entry['file']})", text, entry["file"])

    def test_gaps_are_documented(self) -> None:
        text = README.read_text(encoding="utf-8")
        for gap in self.data["gaps"]:
            self.assertIn(f"**{gap}**", text, gap)

    def test_known_status_corrections_are_explicit(self) -> None:
        self.assertEqual(self.by_id["0012"]["status"], "Superseded")
        self.assertEqual(self.by_id["0012"]["superseded_by"], ["0036"])
        self.assertEqual(self.by_id["0013"]["status"], "Accepted")
        self.assertEqual(self.by_id["0005"]["status"], "Accepted")
        self.assertEqual(self.by_id["0016"]["status"], "Rejected")
        self.assertIn("premise", self.by_id["0016"]["note"])
        self.assertEqual(self.by_id["0019"]["status"], "Superseded")
        self.assertEqual(self.by_id["0010"]["status"], "Withdrawn")
        self.assertEqual(self.by_id["0020"]["status"], "Accepted")
        self.assertEqual(self.by_id["0027"]["status"], "Accepted")
        self.assertEqual(self.by_id["0030"]["status"], "Accepted")
        self.assertEqual(self.by_id["0028"]["status"], "Deferred")
        self.assertEqual(self.by_id["0035"]["status"], "Rejected")
        self.assertEqual(self.by_id["0024-rev-1"]["amendment_of"], "0024")
        self.assertEqual(self.by_id["0040"]["status"], "Accepted")
        self.assertEqual(self.by_id["0036"]["implementation"], "partial")
        self.assertEqual(self.by_id["0036"]["scope"], "transitional")

    def test_status_and_implementation_are_separate(self) -> None:
        # These are the review's proof cases: a Proposed decision with shipped
        # code, and an Accepted decision with no applied implementation.
        self.assertEqual(self.by_id["0028"]["status"], "Deferred")
        self.assertEqual(self.by_id["0028"]["implementation"], "shipped")
        self.assertEqual(self.by_id["0022"]["status"], "Accepted")
        self.assertEqual(self.by_id["0022"]["implementation"], "none")


if __name__ == "__main__":
    unittest.main()
