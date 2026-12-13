from __future__ import annotations

import json
import unittest

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()


def _text(relative: str) -> str:
    return " ".join((REPO / relative).read_text(encoding="utf-8").lower().split())


class RootContinuityDesignTests(unittest.TestCase):
    def test_canonical_design_covers_loss_rotation_and_readoption(self) -> None:
        text = _text("docs/design/authority/root-continuity.md")
        for phrase in (
            "lost",
            "new deployment root",
            "external establishment",
            "two-sided rotation",
            "consumer",
            "1-of-1",
            "no silent new root",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)

    def test_root_lifecycle_is_accepted_design_but_not_implemented(self) -> None:
        status = json.loads((REPO / "docs/adr/status.json").read_text())
        by_id = {item["id"]: item for item in status["adrs"]}
        self.assertEqual(by_id["0046"]["status"], "Accepted")
        self.assertEqual(by_id["0046"]["implementation"], "none")
        self.assertEqual(by_id["0037"]["status"], "Accepted")
        self.assertIn("no active root", _text("docs/operations/root/root-limitations.md"))

    def test_path_b_new_root_runbook_is_present_and_not_executed(self) -> None:
        text = _text("docs/operations/root/new-deployment-root.md")
        for phrase in (
            "2-of-3",
            "new deployment root",
            "no private key is generated or read by an agent",
            "not executed",
            "consumer",
            "re-adopt",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)
        self.assertIn(
            "new-deployment-root.md",
            (REPO / "docs/operations/root/README.md").read_text(),
        )

    def test_authority_index_links_root_continuity(self) -> None:
        self.assertIn(
            "root-continuity.md",
            (REPO / "docs/design/authority/README.md").read_text(),
        )
        self.assertIn(
            "root-continuity.md",
            (REPO / "docs/design/inventory.md").read_text(),
        )


if __name__ == "__main__":
    unittest.main()
