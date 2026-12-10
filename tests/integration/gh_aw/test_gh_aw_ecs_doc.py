from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import unittest
from pathlib import Path

ROOT = repo_root()
DOC = ROOT / "docs" / "operations" / "pilots" / "gh-aw-ecs.md"
INDEX = ROOT / "docs" / "operations" / "README.md"

REQUIRED_PHRASES = (
    "EC2 Docker",
    "ARC DinD",
    "Fargate",
    "unsupported",
    "Cloud Hypervisor",
    "runs-on",
    "runs-on-slim",
    "$RUNNER_TEMP",
    "non-root",
    "ephemeral",
    "fail closed",
    "firewall",
    "sudo",
    "root",
    "App",
    "evidence",
    "permit",
    "signer",
    "merge",
    "verify",
    "hosted",
    "dry-run",
    "verification",
    "non-claims",
    "Fargate unsupported for systemd/Docker socket",
    "Cloud Hypervisor not self-hosted",
    "no root/App/evidence/permit keys",
    "signer/merge/verify stay hosted",
    "runs-on + runs-on-slim",
)


class GhAwEcsRunbookTests(unittest.TestCase):
    def test_runbook_exists_and_is_indexed(self) -> None:
        self.assertTrue(DOC.is_file(), f"missing {DOC.relative_to(ROOT)}")
        self.assertIn("gh-aw-ecs.md", INDEX.read_text(encoding="utf-8"))

    def test_runbook_covers_required_phase_zero_constraints(self) -> None:
        text = DOC.read_text(encoding="utf-8")
        lowered = text.lower()
        for phrase in REQUIRED_PHRASES:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase.lower(), lowered)

    def test_runbook_keeps_unsafe_claims_out(self) -> None:
        lowered = DOC.read_text(encoding="utf-8").lower()
        forbidden = (
            "fargate is supported",
            "fargate supports systemd",
            "cloud hypervisor is supported on ecs",
            "signer runs on ecs",
            "signer runs on the ecs",
            "merge authority runs on ecs",
            "store root key on the runner",
            "store app key on the runner",
            "store evidence key on the runner",
            "store permit key on the runner",
        )
        for phrase in forbidden:
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, lowered)


if __name__ == "__main__":
    unittest.main()
