"""Unit tests for the coverage ratchet comparison itself."""

from __future__ import annotations

import unittest

from tests import coverage_ratchet as ratchet


def _report(root_total: float, root_files: dict[str, float], service_total: float = 77.0) -> dict:
    return {
        "root": {"total": root_total, "files": root_files},
        "service": {"total": service_total, "files": {}},
    }


class CoverageRatchetCheckTests(unittest.TestCase):
    def test_matching_baseline_passes(self) -> None:
        report = _report(80.0, {"a.py": 90.0, "b.py": 70.0})
        self.assertEqual(ratchet._check(report, report), [])

    def test_threshold_is_half_a_percentage_point(self) -> None:
        baseline = _report(80.0, {"a.py": 90.0})
        self.assertEqual(
            ratchet._check(_report(79.51, {"a.py": 89.51}), baseline), []
        )
        self.assertEqual(
            ratchet._check(_report(79.49, {"a.py": 89.49}), baseline),
            [
                "root total dropped 80.00 -> 79.49",
                "root/a.py: dropped 90.00 -> 89.49",
            ],
        )

    def test_missing_and_dropped_files_are_reported(self) -> None:
        baseline = _report(80.0, {"a.py": 90.0, "b.py": 70.0})
        errors = ratchet._check(
            _report(80.0, {"a.py": 10.0}, service_total=70.0), baseline
        )
        self.assertEqual(
            errors,
            [
                "root/a.py: dropped 90.00 -> 10.00",
                "root/b.py: missing from current coverage",
                "service total dropped 77.00 -> 70.00",
            ],
        )


if __name__ == "__main__":
    unittest.main()
