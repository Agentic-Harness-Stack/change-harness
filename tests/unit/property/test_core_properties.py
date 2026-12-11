"""Property tests for pure core invariants."""

from __future__ import annotations

import unittest
from pathlib import Path

try:
    from hypothesis import given, settings, strategies as st
    hypothesis = True
except ImportError:  # base installs without the test extra
    hypothesis = None

    class _MissingStrategies:
        def lists(self, *args, **kwargs):
            return None

        def text(self, *args, **kwargs):
            return None

        def booleans(self):
            return None

    st = _MissingStrategies()

    def settings(*args, **kwargs):
        return lambda fn: fn

    def given(*args, **kwargs):
        def decorate(fn):
            def skip(self):
                raise unittest.SkipTest("hypothesis is installed by the test extra")

            return skip

        return decorate

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
from change_harness.local_ui.workspace import RepoEntry
from change_harness.policy.policy import RISK_LABELS, classify, load_policy, normalize_paths


@unittest.skipUnless(hypothesis, "hypothesis is installed by the test extra")
class CorePropertyTests(unittest.TestCase):
    @settings(max_examples=40, deadline=None)
    @given(st.lists(st.text(alphabet="abc/._-", max_size=20), max_size=10))
    def test_normalize_paths_is_idempotent(self, paths: list[str]) -> None:
        once = normalize_paths(paths)
        self.assertEqual(normalize_paths(once), once)

    @settings(max_examples=40, deadline=None)
    @given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789/._-", max_size=40))
    def test_unknown_paths_fail_closed_to_a_known_risk(self, path: str) -> None:
        policy = load_policy(REPO / "policies" / "universal.policy.json")
        result = classify([path], policy)
        self.assertIn(result["risk"], set(RISK_LABELS) | {"C0"})
        self.assertEqual(classify([path], policy), result)

    @settings(max_examples=30, deadline=None)
    @given(
        repo_id=st.text(min_size=1, max_size=20),
        full_name=st.text(min_size=1, max_size=40),
        path=st.text(min_size=1, max_size=60),
        display_name=st.text(min_size=1, max_size=40),
        pinned=st.booleans(),
        aliases=st.lists(st.text(max_size=20), max_size=4),
    )
    def test_workspace_entry_round_trips(
        self,
        repo_id: str,
        full_name: str,
        path: str,
        display_name: str,
        pinned: bool,
        aliases: list[str],
    ) -> None:
        entry = RepoEntry(
            repo_id=repo_id,
            full_name=full_name,
            path=path,
            display_name=display_name,
            pinned=pinned,
            aliases=tuple(aliases),
        )
        self.assertEqual(RepoEntry.from_mapping(entry.to_document()), entry)
