"""Keep the tiered test tree discoverable by unittest."""

from __future__ import annotations

import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]


class TestDiscoveryTests(unittest.TestCase):
    def test_every_nested_test_directory_is_a_package(self) -> None:
        for directory in sorted(TESTS.rglob("*")):
            if not directory.is_dir() or directory == TESTS:
                continue
            if directory.name in {"__pycache__", "fixtures"}:
                continue
            if not any(directory.glob("test_*.py")):
                continue
            with self.subTest(directory=directory.relative_to(TESTS)):
                self.assertTrue(
                    (directory / "__init__.py").is_file(),
                    "nested test directories need __init__.py for discovery",
                )

    def test_tiered_suites_have_tests(self) -> None:
        for name in ("unit", "contract", "e2e", "workflows", "package", "integration"):
            with self.subTest(tier=name):
                directory = TESTS / name
                self.assertTrue((directory / "__init__.py").is_file())
                self.assertGreater(
                    len(list(directory.glob("test_*.py"))), 0, "empty test tier"
                )
