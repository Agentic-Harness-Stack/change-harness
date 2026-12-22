from __future__ import annotations

import importlib.util
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("branch_hygiene", REPO / "scripts/ops/branch_hygiene.py")
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class BranchHygieneTests(unittest.TestCase):
    NOW = datetime(2026, 12, 22, tzinfo=UTC)

    def _candidates(self, branches, *, open_heads=(), explicit_branch=None, max_age_days=7):
        return module.cleanup_candidates(
            branches,
            open_heads=set(open_heads),
            keep={"main", "ledger"},
            now=self.NOW,
            max_age_days=max_age_days,
            explicit_branch=explicit_branch,
        )

    def test_protected_and_open_pr_heads_are_kept(self):
        branches = [
            {"name": "main", "protected": False, "committed_at": "2020-01-01T00:00:00Z"},
            {"name": "ledger", "protected": False, "committed_at": "2020-01-01T00:00:00Z"},
            {"name": "feature/open", "protected": False, "committed_at": "2020-01-01T00:00:00Z"},
            {"name": "feature/protected", "protected": True, "committed_at": "2020-01-01T00:00:00Z"},
        ]
        self.assertEqual(self._candidates(branches, open_heads={"feature/open"}), [])

    def test_stale_unreferenced_branch_is_candidate(self):
        old = (self.NOW - timedelta(days=8)).isoformat().replace("+00:00", "Z")
        branches = [{"name": "feature/old", "protected": False, "committed_at": old}]
        candidates = self._candidates(branches)
        self.assertEqual(candidates, [{"name": "feature/old", "reason": "stale", "committed_at": old}])

    def test_recent_branch_is_kept(self):
        recent = (self.NOW - timedelta(days=6)).isoformat().replace("+00:00", "Z")
        branches = [{"name": "feature/new", "protected": False, "committed_at": recent}]
        self.assertEqual(self._candidates(branches), [])

    def test_closed_branch_is_removed_immediately_unless_open_or_protected(self):
        recent = (self.NOW - timedelta(days=1)).isoformat().replace("+00:00", "Z")
        branches = [
            {"name": "feature/closed", "protected": False, "committed_at": recent},
            {"name": "feature/open", "protected": False, "committed_at": recent},
            {"name": "main", "protected": False, "committed_at": recent},
        ]
        self.assertEqual(
            self._candidates(branches, explicit_branch="feature/closed", open_heads={"feature/open"}),
            [{"name": "feature/closed", "reason": "closed-pull-request", "committed_at": recent}],
        )
        self.assertEqual(self._candidates(branches, explicit_branch="feature/open", open_heads={"feature/open"}), [])
        self.assertEqual(self._candidates(branches, explicit_branch="main"), [])

    def test_missing_timestamp_is_never_deleted(self):
        branches = [{"name": "feature/unknown", "protected": False, "committed_at": None}]
        self.assertEqual(self._candidates(branches), [])


if __name__ == "__main__":
    unittest.main()
