from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import unittest
from pathlib import Path

from change_harness.review.reviewers import REJECT, parse_reviewer_output
from change_harness.review.reviewer_config import load_reviewers_config

REPO = repo_root()
EXAMPLE = REPO / "examples" / "open-code-review" / "change-harness.yaml"
CONFORMANCE = REPO / "spec" / "integrations" / "open-code-review"


class OpenCodeReviewConnectorTests(unittest.TestCase):
    def test_example_config_loads_as_a_reviewer_seat(self) -> None:
        config = load_reviewers_config(EXAMPLE)
        reviewer = config.for_seat("primary_reviewer")
        self.assertEqual(reviewer.principal, "agent:open-code-review")
        self.assertEqual(reviewer.adapter, "open-code-review")
        self.assertIn("{sarif}", reviewer.command)

    def test_json_findings_parse(self) -> None:
        document = json.loads((CONFORMANCE / "findings.json").read_text(encoding="utf-8"))
        output = parse_reviewer_output(document)
        self.assertEqual(output.verdict, REJECT)
        self.assertEqual(output.format, "json")
        self.assertEqual(len(output.findings), 1)
        self.assertEqual(output.findings[0].path, "src/app/query.py")
        self.assertEqual(output.findings[0].line, 42)

    def test_sarif_findings_parse(self) -> None:
        document = json.loads((CONFORMANCE / "findings.sarif").read_text(encoding="utf-8"))
        output = parse_reviewer_output(document)
        self.assertEqual(output.verdict, REJECT)
        self.assertEqual(output.format, "sarif")
        self.assertEqual(output.findings[0].rule_id, "OCR-SQL-001")

    def test_prose_only_is_rejected(self) -> None:
        from change_harness.review.reviewers import ReviewerOutputError

        with self.assertRaises(ReviewerOutputError):
            parse_reviewer_output("LGTM, thanks")


if __name__ == "__main__":
    unittest.main()
