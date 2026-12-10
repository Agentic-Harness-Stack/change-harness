"""Keep the flat test tree from growing while tiers are migrated."""

from __future__ import annotations

import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
FLAT_TEST_BASELINE = 214


class TestTreePolicyTests(unittest.TestCase):
    def test_flat_test_count_does_not_grow(self) -> None:
        flat = sorted(TESTS.glob("test_*.py"))
        self.assertLessEqual(
            len(flat),
            FLAT_TEST_BASELINE,
            "new tests must go under tests/unit, tests/contract, tests/e2e, "
            "tests/package, tests/integration or a new explicit tier, not the "
            "flat tests/ root",
        )

    def test_tiers_are_present_and_discoverable(self) -> None:
        for name in ("unit", "contract", "e2e", "package", "integration"):
            with self.subTest(tier=name):
                directory = TESTS / name
                self.assertTrue((directory / "__init__.py").is_file())
                self.assertTrue(list(directory.glob("test_*.py")))
