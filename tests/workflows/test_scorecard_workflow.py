from __future__ import annotations

import unittest

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
WORKFLOW = REPO / ".github" / "workflows" / "scorecard.yml"


class ScorecardWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_action_is_sha_pinned(self) -> None:
        self.assertIn(
            "ossf/scorecard-action@23f22cd43608bae7a1f1fa2603d7314dee9538a5",
            self.text,
        )
        self.assertIn("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", self.text)

    def test_private_repo_does_not_publish(self) -> None:
        self.assertIn("publish_results: false", self.text)
        self.assertNotIn("upload-sarif", self.text)

    def test_permissions_are_read_only(self) -> None:
        for permission in (
            "contents: read",
            "actions: read",
            "issues: read",
            "pull-requests: read",
            "checks: read",
        ):
            self.assertIn(permission, self.text)
        self.assertNotIn("security-events: write", self.text)
        self.assertNotIn("contents: write", self.text)

    def test_schedule_and_artifact_retention(self) -> None:
        self.assertIn('cron: "15 14 * * 0"', self.text)
        self.assertIn("name: scorecard-sarif", self.text)
        self.assertIn("retention-days: 5", self.text)


if __name__ == "__main__":
    unittest.main()
