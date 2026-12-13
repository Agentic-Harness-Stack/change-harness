from __future__ import annotations

import unittest

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()


def _text(relative: str) -> str:
    return " ".join((REPO / relative).read_text(encoding="utf-8").lower().split())


class C0AuthorityConsistencyTests(unittest.TestCase):
    def test_canonical_model_rejects_c0_standing_grants(self) -> None:
        canonical = _text("docs/design/authority/c0-definition.md")
        self.assertIn("no c0 standing grant", canonical)
        self.assertIn("per-change root threshold", canonical)
        self.assertIn("not a delegated c0 grant", canonical)

    def test_adrs_use_the_canonical_c0_model(self) -> None:
        for relative in (
            "docs/adr/0002-agent-native-authority.md",
            "docs/adr/0005-human-minimal-operating-policy.md",
        ):
            with self.subTest(relative=relative):
                text = _text(relative)
                self.assertIn("no c0 standing grant", text)
                self.assertIn("per-change root threshold", text)

    def test_r3_grants_do_not_cover_c0(self) -> None:
        grants = _text("docs/design/admission/c0-standing-grants.md")
        contract = _text("docs/design/design-contract.md")
        self.assertIn("c0 standing grants are rejected", grants)
        self.assertIn("there is no c0 standing grant", contract)

    def test_seat_registry_states_no_c0_grant(self) -> None:
        text = _text("docs/design/admission/seat-registry.md")
        self.assertIn("c0 grant route is rejected", text)
        self.assertIn("two distinct c0-scoped seats", text)

    def test_old_c0_delegation_phrases_are_gone(self) -> None:
        old_phrases = (
            "c0-scoped changes require a root-signed standing grant",
            "c0-scoped changes may be admitted by a root-signed",
            "c0-scoped/r3: root-signed standing grant",
            "c0-scoped uses a root-signed standing grant",
            "c0-scoped | grant + quorum",
            "c0-scoped 用 standing grant",
            "c0 gate: standing grant/quorum",
            "c0-critical/standing grant",
            "standing grant/quorum or root",
        )
        for relative in (
            "docs/adr/0002-agent-native-authority.md",
            "docs/adr/0005-human-minimal-operating-policy.md",
            "docs/adr/0009-author-agnostic-admission.md",
            "docs/adr/0013-c0-change-approval-path.md",
            "docs/adr/0036-minimal-c0-trust-base.md",
            "docs/adr/README.md",
            "docs/operations/r1/r1-readiness.md",
            "docs/status.md",
            "docs/reviews/README.md",
            "docs/design/research/upstream-adoption.md",
            "docs/design/design-contract.md",
            "docs/design/admission/seat-registry.md",
        ):
            with self.subTest(relative=relative):
                text = _text(relative)
                for phrase in old_phrases:
                    self.assertNotIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
