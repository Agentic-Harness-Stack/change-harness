"""Keep the design/operations indexes complete.

`test_docs_layout` verifies that links resolve. This test verifies the inverse:
every page under `docs/design` and `docs/operations` is discoverable from its
index. Without it, a new design page can be correct and completely invisible.
"""

from __future__ import annotations

import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs"

INDEXES = (
    ("design", DOCS / "design" / "README.md"),
    ("operations", DOCS / "operations" / "README.md"),
)


class DocsIndexTests(unittest.TestCase):
    def test_every_design_and_operations_page_is_indexed(self) -> None:
        for directory, index in INDEXES:
            with self.subTest(directory=directory):
                pages = sorted(
                    path.name
                    for path in (DOCS / directory).glob("*.md")
                    if path.name != "README.md"
                )
                text = index.read_text(encoding="utf-8")
                missing = [name for name in pages if f"]({name})" not in text]
                self.assertEqual(
                    missing,
                    [],
                    "unindexed docs/%s pages: %s" % (directory, missing),
                )


if __name__ == "__main__":
    unittest.main()
