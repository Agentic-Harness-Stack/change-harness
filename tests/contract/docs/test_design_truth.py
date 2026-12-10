"""Guard current design pages against stale implementation paths.

Target and historical pages may mention planned or retired paths. Current
contract pages must point at files that exist in this tree.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DESIGN = REPO / "docs" / "design"

CURRENT_PAGES = (
    DESIGN / "architecture" / "repository-layout.md",
    DESIGN / "architecture" / "source-layout.md",
    DESIGN / "adoption" / "local-ui.md",
    DESIGN / "coverage-matrix.md",
    DESIGN / "authority" / "c0-and-root.md",
    DESIGN / "verification" / "trusted-verifier.md",
    DESIGN / "permits" / "permit-signing.md",
    DESIGN / "permits" / "merger-identity.md",
    DESIGN / "hosts" / "host-adapters.md",
)

STALE_PATHS = (
    "src/change_harness/ui",
    "tests/test_packaging.py",
    "tests/test_gate_import_closure.py",
    "tests/test_layout_contract.py",
    "tests/test_repository_layout.py",
    "tests/test_no_runtime_asserts.py",
)

TEST_PATH = re.compile(r"tests/[A-Za-z0-9_./-]+\.py")


class DesignTruthTests(unittest.TestCase):
    def test_current_pages_do_not_reference_removed_paths(self) -> None:
        for page in CURRENT_PAGES:
            text = page.read_text(encoding="utf-8")
            for stale in STALE_PATHS:
                with self.subTest(page=str(page.relative_to(REPO)), path=stale):
                    self.assertNotIn(stale, text)

    def test_current_page_test_references_exist(self) -> None:
        for page in CURRENT_PAGES:
            text = page.read_text(encoding="utf-8")
            for match in TEST_PATH.finditer(text):
                path = match.group(0).rstrip(".,;:)")
                with self.subTest(page=str(page.relative_to(REPO)), path=path):
                    self.assertTrue((REPO / path).is_file(), path)

    def test_current_page_required_verdict_is_not_claimed_live(self) -> None:
        for page in CURRENT_PAGES:
            text = page.read_text(encoding="utf-8")
            for line in text.splitlines():
                lowered = line.lower()
                if "change-harness/verdict" not in lowered:
                    continue
                if "target" in lowered or "historical" in lowered or "not require" in lowered:
                    continue
                self.assertNotIn("required", lowered, f"{page}: {line}")
