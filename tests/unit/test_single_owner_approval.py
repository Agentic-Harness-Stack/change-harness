from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "single_owner_approval.py"


class SingleOwnerApprovalTests(unittest.TestCase):
    def _run(self, reviews, *, author="agent-bot", trustees=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "trustees.yaml").write_text(
                trustees
                or (
                    "schema: change-harness/root-trustees/v0.1\n"
                    "threshold: 1\ntrustees:\n"
                    "  - id: ralf003\n"
                    "    kind: human\n"
                    "  - id: bot\n"
                    "    kind: bot\n"
                ),
                encoding="utf-8",
            )
            (root / "reviews.json").write_text(json.dumps(reviews), encoding="utf-8")
            return subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--trustees",
                    str(root / "trustees.yaml"),
                    "--reviews",
                    str(root / "reviews.json"),
                    "--author",
                    author,
                ],
                capture_output=True,
                text=True,
                env={"PYTHONPATH": str(REPO / "src")},
            )

    def test_human_trustee_other_than_author_approves(self):
        proc = self._run(
            [
                [
                    {
                        "state": "APPROVED",
                        "user": {"login": "ralf003", "type": "User"},
                    }
                ]
            ]
        )
        self.assertEqual(proc.returncode, 0)
        self.assertTrue(json.loads(proc.stdout)["approved"])

    def test_author_self_approval_does_not_count(self):
        proc = self._run(
            [
                {
                    "state": "APPROVED",
                    "user": {"login": "ralf003", "type": "User"},
                }
            ],
            author="ralf003",
        )
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(json.loads(proc.stdout)["approved"])

    def test_bot_or_unlisted_reviewer_does_not_count(self):
        for login, user_type in (("bot", "User"), ("ralf003", "Bot"), ("outsider", "User")):
            with self.subTest(login=login, user_type=user_type):
                proc = self._run(
                    [{"state": "APPROVED", "user": {"login": login, "type": user_type}}]
                )
                self.assertEqual(proc.returncode, 1)

    def test_commented_review_does_not_count(self):
        proc = self._run(
            [{"state": "COMMENTED", "user": {"login": "ralf003", "type": "User"}}]
        )
        self.assertEqual(proc.returncode, 1)


if __name__ == "__main__":
    unittest.main()
