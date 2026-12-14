from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()
LEDGER = (
    REPO
    / "docs"
    / "reports"
    / "audits"
    / "2026-12-10-design-code-page-audit"
    / "ledger.jsonl"
)
DESIGN_ROOTS = (
    "docs/design",
    "docs/operations",
    "docs/adr",
    "docs/rfc",
    "docs/releases",
    "docs/security",
    "docs/product",
)


def _page_files() -> set[str]:
    paths = set()
    for root in DESIGN_ROOTS:
        base = REPO / root
        if not base.exists():
            continue
        for path in base.rglob("*.md"):
            paths.add(path.relative_to(REPO).as_posix())
    guide = REPO / "docs" / "user-guide.md"
    if guide.exists():
        paths.add(guide.relative_to(REPO).as_posix())
    return paths


def _ledger_rows() -> list[dict]:
    return [json.loads(line) for line in LEDGER.read_text(encoding="utf-8").splitlines()]


class DesignAuditCoverageTests(unittest.TestCase):
    def test_every_current_design_page_is_in_the_page_audit_ledger(self) -> None:
        ledger = {row["page"] for row in _ledger_rows()}
        missing = sorted(_page_files() - ledger)
        self.assertEqual(missing, [], f"design pages missing from audit ledger: {missing}")

    def test_every_design_bearing_page_has_a_report(self) -> None:
        missing = []
        for row in _ledger_rows():
            if row.get("design_bearing") is not True:
                continue
            report = row.get("report")
            if not report or not (LEDGER.parent / report).exists():
                missing.append(row["page"])
        self.assertEqual(missing, [], f"design-bearing pages without reports: {missing}")


if __name__ == "__main__":
    unittest.main()
