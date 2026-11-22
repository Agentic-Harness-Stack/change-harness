from __future__ import annotations

import unittest
from datetime import UTC, datetime

from change_harness.permit import build_permit
from change_harness.verify import digest
from test_verify import make_bundle

NOW = datetime(2026, 11, 22, tzinfo=UTC)


class PermitTests(unittest.TestCase):
    def test_build_from_bundle(self) -> None:
        bundle = make_bundle()
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(permit["repo"], bundle["repo"])
        self.assertEqual(permit["head_sha"], bundle["subject"]["head_sha"])
        self.assertEqual(permit["result_tree_sha"], bundle["subject"]["tree_sha"])
        self.assertEqual(permit["evidence_bundle_digest"], digest(bundle))
        self.assertEqual(permit["policy_digest"], bundle["policy"]["bundle_digest"])
        self.assertEqual(permit["expires_at"], "2026-11-22T00:10:00Z")
        self.assertEqual(permit["signatures"], [])
        self.assertIn("gh-readonly-queue/main/pr-1", permit["merge_group_ref"])

    def test_custom_ttl_and_ref(self) -> None:
        permit = build_permit(make_bundle(), now=NOW, ttl_seconds=30, merge_group_ref="refs/heads/queue/x")
        self.assertEqual(permit["expires_at"], "2026-11-22T00:00:30Z")
        self.assertEqual(permit["merge_group_ref"], "refs/heads/queue/x")


if __name__ == "__main__":
    unittest.main()
