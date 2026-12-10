"""Every design page must have an inventory entry and lifecycle label."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DESIGN = REPO / "docs" / "design"
INVENTORY = DESIGN / "inventory.md"


class DesignInventoryTests(unittest.TestCase):
    def test_every_design_page_is_inventoried(self) -> None:
        text = INVENTORY.read_text(encoding="utf-8")
        pages = sorted(
            p.relative_to(DESIGN).as_posix()
            for p in DESIGN.rglob("*.md")
            if p.name != "inventory.md"
        )
        missing = [page for page in pages if f"]({page})" not in text]
        self.assertEqual(missing, [], "design pages missing from inventory: %s" % missing)

    def test_inventory_statuses_are_known(self) -> None:
        allowed = {
            "current",
            "target",
            "historical",
            "research",
            "transitional",
            "mixed",
            "governance",
            "index",
        }
        text = INVENTORY.read_text(encoding="utf-8")
        statuses = re.findall(r"^\| \[[^\]]+\]\([^)]+\) \| ([^|]+) \|", text, re.M)
        self.assertGreater(len(statuses), 40)
        self.assertEqual([s for s in statuses if s.strip() not in allowed], [])
