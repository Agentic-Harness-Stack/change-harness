"""#1351: consumer enforce permit issuance passes installed cosign path."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()
ENFORCE = REPO / ".github" / "workflows" / "change-harness-enforce.yml"
VERDICT = REPO / ".github" / "workflows" / "verdict.yml"


class PermitIssueCosignWiringTests(unittest.TestCase):
    def test_consumer_permit_issue_call_passes_installed_cosign(self) -> None:
        text = ENFORCE.read_text(encoding="utf-8")
        start = text.index("if ! python3 .change-harness-runtime/scripts/permit_issue.py")
        end = text.index("; then", start)
        block = text[start:end]
        self.assertIn("--root-approval", block)
        self.assertIn("--cosign /tmp/cosign", block)
        self.assertIn("--root-approval-bundle", block)

    def test_self_permit_issue_call_passes_installed_cosign(self) -> None:
        text = VERDICT.read_text(encoding="utf-8")
        line = next(
            line for line in text.splitlines() if "scripts/permit_issue.py --bundle" in line
        )
        self.assertIn("--cosign /tmp/cosign", line)


if __name__ == "__main__":
    unittest.main()
