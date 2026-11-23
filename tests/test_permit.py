from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime
from pathlib import Path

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

    def test_ci_oidc_matches_permit_schema(self) -> None:
        schema = json.loads((Path(__file__).resolve().parents[1] / "spec" / "v0.1" / "merge-permit.schema.json").read_text(encoding="utf-8"))
        allowed = set(schema["properties"]["ci_oidc"]["properties"])
        permit = build_permit(make_bundle(), now=NOW)
        self.assertLessEqual(set(permit["ci_oidc"]), allowed)

    def test_verification_binding(self) -> None:
        bundle = make_bundle()
        bundle["verification"] = {
            "report_digest": "sha256:" + "7" * 64,
            "cadence": "verify",
            "risk": "R1",
            "passed": True,
            "artifact_digest": "sha256:" + "8" * 64,
        }
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(permit["verification_digest"], bundle["verification"]["report_digest"])
        self.assertEqual(permit["artifact_digest"], bundle["verification"]["artifact_digest"])

    def test_custom_ttl_and_ref(self) -> None:
        permit = build_permit(make_bundle(), now=NOW, ttl_seconds=30, merge_group_ref="refs/heads/queue/x")
        self.assertEqual(permit["expires_at"], "2026-11-22T00:00:30Z")
        self.assertEqual(permit["merge_group_ref"], "refs/heads/queue/x")


if __name__ == "__main__":
    unittest.main()
