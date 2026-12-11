"""Unit tests for the release-matrix output parsers."""

from __future__ import annotations

import unittest

from tests.run_release_matrix import _parse_node, _parse_unittest


class ReleaseMatrixParserTests(unittest.TestCase):
    def test_unittest_skip_count(self) -> None:
        self.assertEqual(_parse_unittest("Ran 12 tests in 0.1s\n\nOK (skipped=2)\n"), (12, 2))

    def test_unittest_no_skips(self) -> None:
        self.assertEqual(_parse_unittest("Ran 3 tests in 0.1s\n\nOK\n"), (3, 0))

    def test_unittest_failure_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            _parse_unittest("Ran 3 tests in 0.1s\n\nFAILED (failures=1)\n")

    def test_node_summary(self) -> None:
        self.assertEqual(_parse_node("ℹ pass 53\nℹ fail 0\n"), (53, 0))
