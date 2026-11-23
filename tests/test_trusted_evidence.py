from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from trusted_evidence import parse_tests


class TrustedEvidenceTests(unittest.TestCase):
    def test_parse_success(self) -> None:
        self.assertEqual(
            parse_tests("Ran 12 tests in 0.1s\n\nOK\n", 0),
            {"collected": 12, "passed": 12, "failed": 0, "skipped": 0},
        )

    def test_parse_all_skipped_is_failure(self) -> None:
        parsed = parse_tests("Ran 3 tests in 0.1s\n\nOK (skipped=3)\n", 0)
        self.assertEqual(parsed["collected"], 3)
        self.assertEqual(parsed["skipped"], 3)
        self.assertEqual(parsed["failed"], 1)

    def test_parse_failure(self) -> None:
        self.assertEqual(
            parse_tests("Ran 12 tests in 0.1s\n\nFAILED (failures=1)\n", 1),
            {"collected": 12, "passed": 0, "failed": 1, "skipped": 0},
        )


if __name__ == "__main__":
    unittest.main()
