"""Local advisory root-approval history states."""

from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from change_harness.custody import root_approval_flow as flow


class RootApprovalStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "history.json"
        self.now = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)

    def record(self, *, head_sha="b" * 40, expires_at="2026-12-24T00:00:00Z"):
        flow.record_approval(
            "acme/demo",
            42,
            base_sha="a" * 40,
            head_sha=head_sha,
            approved_at="2026-12-23T00:00:00Z",
            expires_at=expires_at,
            workflow="change-harness-verdict.yml",
            approval_sha256="sha256:" + "0" * 64,
            path=self.path,
        )

    def test_approved_valid_head_and_expiry(self):
        self.record()
        state = flow.approval_state("acme/demo", 42, head_sha="b" * 40, now=self.now, path=self.path)
        self.assertEqual(state["state"], "approved-awaiting-verdict")
        self.assertEqual(state["next_action"], "wait for verdict rerun")

    def test_head_moved_and_expired_require_reapproval(self):
        self.record()
        moved = flow.approval_state("acme/demo", 42, head_sha="c" * 40, now=self.now, path=self.path)
        self.assertEqual(moved["state"], "head-moved")
        self.assertEqual(moved["next_action"], "ch root approve 42")
        self.record(head_sha="b" * 40, expires_at="2026-12-23T01:00:00Z")
        expired = flow.approval_state("acme/demo", 42, head_sha="b" * 40, now=self.now, path=self.path)
        self.assertEqual(expired["state"], "expired")
        self.assertEqual(expired["next_action"], "ch root approve 42")

    def test_unknown_pr_has_no_state_and_history_is_secret_free(self):
        self.assertIsNone(flow.approval_state("acme/demo", 99, head_sha="b" * 40, now=self.now, path=self.path))
        self.record()
        raw = self.path.read_text(encoding="utf-8")
        self.assertNotIn("BEGIN", raw)
        self.assertNotIn("PRIVATE", raw)
        self.assertIn("approval_sha256", raw)


if __name__ == "__main__":
    unittest.main()
