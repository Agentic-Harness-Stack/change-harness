from __future__ import annotations

import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / ".github" / "workflows" / "change-harness-merge-group.yml"


class MergeGroupWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_triggers_only_on_merge_group(self) -> None:
        self.assertIn("on:\n  merge_group:", self.text)
        self.assertNotIn("pull_request:", self.text)

    def test_checks_out_the_trusted_base_and_fetches_the_candidate(self) -> None:
        self.assertIn(
            "ref: ${{ github.event.merge_group.base_sha }}", self.text
        )
        self.assertIn(
            'git fetch --no-tags origin "${{ github.event.merge_group.head_sha }}"',
            self.text,
        )
        self.assertIn("scripts/merge_group_check.py", self.text)
        self.assertIn("--fetch-pr-head", self.text)

    def test_read_only_permissions(self) -> None:
        self.assertIn("permissions:\n  contents: read", self.text)
        self.assertNotIn("contents: write", self.text)
        self.assertNotIn("pull-requests: write", self.text)


if __name__ == "__main__":
    unittest.main()
