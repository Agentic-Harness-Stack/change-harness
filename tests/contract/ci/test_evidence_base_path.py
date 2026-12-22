"""Contract check for the evidence workflow test checkout path."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.paths import repo_root

EVIDENCE = repo_root() / ".github/workflows/evidence.yml"


class EvidenceBasePathTests(unittest.TestCase):
    def test_ci_evidence_imports_source_from_the_base_tests_checkout(self) -> None:
        text = EVIDENCE.read_text(encoding="utf-8")
        self.assertIn(
            'PYTHONPATH="$RUNNER_TEMP/base-tests/src" python3 scripts/ci_evidence.py',
            text,
        )
        self.assertNotIn(
            "          PYTHONPATH=src python3 scripts/ci_evidence.py",
            text,
        )


if __name__ == "__main__":
    unittest.main()
