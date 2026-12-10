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

CURRENT_PAGES = tuple(
    DESIGN / path
    for path in (
        "admission/author-principal-mapping.md",
        "admission/role-contract.md",
        "adoption/local-ui.md",
        "adoption/new-project-bootstrap.md",
        "architecture/factory-product-consumer.md",
        "architecture/repository-layout.md",
        "architecture/runtime-contract.md",
        "authority/c0-and-root.md",
        "coverage-matrix.md",
        "hosts/host-adapters.md",
        "permits/ledger.md",
        "permits/mechanism-token.md",
        "permits/merger-identity.md",
        "permits/permit-signing.md",
        "verification/keyless-signing-mode.md",
        "verification/transparency-modes.md",
        "verification/trusted-verifier.md",
        "verification/verification-profile.md",
    )
)

STALE_CLAIMS = (
    "ch onboarding",
    "Auto-merge is enabled after a successful verdict",
    "Ledger is a protected `ledger` branch",
    "Both are templates until copied",
    "control plane never creates a green verdict from an injected decision",
    "18-file skeleton",
    "single-use in-memory store",
    "reviewer routing (being added)",
    "no reviewer setup flow",
    "Live workflow wiring is a deployment residual",
    "That check does not exist yet",
    "Report/ledger events are not cryptographically chained",
    "No `merge_group` candidate-tree re-gating",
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

    def test_current_pages_do_not_repeat_superseded_claims(self) -> None:
        for page in CURRENT_PAGES:
            text = page.read_text(encoding="utf-8")
            for stale in STALE_CLAIMS:
                with self.subTest(page=str(page.relative_to(REPO)), claim=stale):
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
                if "target" in lowered or "historical" in lowered or "not require" in lowered or "no " in lowered or "lacks" in lowered:
                    continue
                self.assertNotIn("required", lowered, f"{page}: {line}")
