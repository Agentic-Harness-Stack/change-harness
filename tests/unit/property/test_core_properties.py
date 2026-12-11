"""Property tests for pure core invariants."""

from __future__ import annotations

import unittest

from change_harness.local_ui.workspace import RepoEntry
from change_harness.policy.policy import (
    RISK_LABELS,
    classify,
    load_policy,
    normalize_paths,
)

try:
    from hypothesis import given, settings, strategies as st
except ImportError:  # base installs without the test extra
    hypothesis = False

    def settings(*_args: object, **_kwargs: object):
        def decorator(func: object) -> object:
            return func

        return decorator

    def given(*_args: object, **_kwargs: object):
        def decorator(func: object) -> object:
            return func

        return decorator

    class _MissingStrategies:
        def __getattr__(self, _name: str) -> "_MissingStrategies":
            return self

        def __call__(self, *_args: object, **_kwargs: object) -> "_MissingStrategies":
            return self

    st = _MissingStrategies()
else:
    hypothesis = True

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root  # type: ignore[no-redef]

REPO = repo_root()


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
