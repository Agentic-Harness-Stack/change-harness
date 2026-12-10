"""Keep the docs tree discoverable at every level.

`test_docs_layout` verifies that links resolve. This test verifies the inverse:
every page is linked from the README of the directory that owns it, every
subdirectory has a README, and every subdirectory is linked from its parent index.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import unittest
from pathlib import Path

REPO = repo_root()
DOCS = REPO / "docs"
ROOTS = ("design", "operations", "reports", "reviews", "product", "security", "service", "rfc", "releases")


def _direct_pages(directory: Path) -> list[str]:
    return sorted(
        path.name
        for path in directory.glob("*.md")
        if path.name != "README.md"
    )


def _direct_child_dirs(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir() if path.is_dir())


class DocsIndexTests(unittest.TestCase):
    def test_every_directory_has_an_index_and_covers_its_pages(self) -> None:
        for root_name in ROOTS:
            root = DOCS / root_name
            directories = [root] + sorted(
                path for path in root.rglob("*") if path.is_dir()
            )
            for directory in directories:
                index = directory / "README.md"
                with self.subTest(index=index.relative_to(DOCS)):
                    self.assertTrue(index.is_file(), "missing directory README")
                    text = index.read_text(encoding="utf-8")
                    for page in _direct_pages(directory):
                        self.assertIn(
                            f"]({page})",
                            text,
                            "unindexed page %s" % (directory / page).relative_to(DOCS),
                        )
                    for child in _direct_child_dirs(directory):
                        self.assertIn(
                            f"]({child}/README.md)",
                            text,
                            "unindexed child directory %s"
                            % (directory / child).relative_to(DOCS),
                        )


if __name__ == "__main__":
    unittest.main()
