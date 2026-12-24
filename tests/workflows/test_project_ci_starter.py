from __future__ import annotations

import re
import unittest
try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
TEMPLATE = REPO / "templates" / "hosts" / "github" / "project-ci.yml"


class ProjectCiStarterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = TEMPLATE.read_text(encoding="utf-8")

    def test_actions_are_pinned_and_optional_jobs_present(self) -> None:
        uses = re.findall(r"uses:\s*([^\s#]+)", self.text)
        self.assertTrue(uses)
        for spec in uses:
            self.assertRegex(spec, r"@[0-9a-f]{40}$")
        self.assertIn("failure-ticket:", self.text)
        self.assertIn("render-preview:", self.text)
        self.assertIn("continue-on-error: true", self.text)

    def test_failure_tickets_are_branch_and_sha_scoped(self) -> None:
        self.assertIn('title_prefix="ci-failure:${TICKET_BRANCH}:"', self.text)
        self.assertIn('ticket_title="${title_prefix}${TICKET_SHA}"', self.text)
        self.assertIn("startswith(\\\"$title_prefix\\\")", self.text)
        self.assertNotIn("close --repo \"$GITHUB_REPOSITORY\" $(gh issue list", self.text)


if __name__ == "__main__":
    unittest.main()
