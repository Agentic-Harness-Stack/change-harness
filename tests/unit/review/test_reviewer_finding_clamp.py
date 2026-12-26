from __future__ import annotations

import unittest

from change_harness.review import reviewers


class ReviewerFindingLengthTests(unittest.TestCase):
    def test_oversized_finding_fields_are_clamped_with_visible_suffix(self) -> None:
        finding = reviewers._runner_normalize_finding(
            {
                "code": "R" * 300,
                "severity": "high",
                "target": "path/" + "t" * 900,
                "message": "m" * 10000,
                "fix": "f" * 6000,
            },
            0,
        )
        self.assertEqual(len(finding["code"]), reviewers.MAX_RUNNER_CODE_CHARS)
        self.assertEqual(len(finding["target"]), reviewers.MAX_RUNNER_TARGET_CHARS)
        self.assertEqual(len(finding["message"]), reviewers.MAX_RUNNER_MESSAGE_CHARS)
        self.assertEqual(len(finding["fix"]), reviewers.MAX_RUNNER_FIX_CHARS)
        for key in ("code", "target", "message", "fix"):
            self.assertTrue(finding[key].endswith("... [truncated]"), key)

    def test_short_finding_fields_are_unchanged(self) -> None:
        finding = reviewers._runner_normalize_finding(
            {
                "code": "R1",
                "severity": "medium",
                "target": "src/app.py:10",
                "message": "short message",
                "fix": "short fix",
            },
            0,
        )
        self.assertEqual(finding["code"], "R1")
        self.assertEqual(finding["target"], "src/app.py:10")
        self.assertEqual(finding["message"], "short message")
        self.assertEqual(finding["fix"], "short fix")


if __name__ == "__main__":
    unittest.main()
