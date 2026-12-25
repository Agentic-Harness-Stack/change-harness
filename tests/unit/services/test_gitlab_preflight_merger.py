from __future__ import annotations

import sys
import unittest

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

_ROOT = repo_root()
_MERGER_SRC = str(_ROOT / "services" / "merger" / "src")
for _entry in (str(_ROOT / "src"), _MERGER_SRC):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from change_harness.hosts.gitlab_preflight import (  # noqa: E402
    GitLabPreflightError,
    UrllibGitLabTransport,
    normalize_api_base,
    probe,
)
from merger import HostChange, MergeTarget  # noqa: E402
from merger.gitlab import GitLabSubmitHost  # noqa: E402

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
API = "http://127.0.0.1:18081/api/v4"
PROJECT = "demo/change-harness-gitlab"


class FakePreflight:
    def __init__(self, *, access=30, pipeline=True, discussions=True):
        self.access = access
        self.pipeline = pipeline
        self.discussions = discussions
        self.calls = []

    def get_json(self, url, token):
        self.calls.append((url, token))
        if url.endswith("/user"):
            return {"id": 2, "username": "change-harness-bot"}
        if url == f"{API}/projects/demo%2Fchange-harness-gitlab":
            return {
                "id": 2,
                "path_with_namespace": PROJECT,
                "only_allow_merge_if_pipeline_succeeds": self.pipeline,
                "only_allow_merge_if_all_discussions_are_resolved": self.discussions,
            }
        if url == f"{API}/projects/2/members/all/2":
            return {"id": 2, "access_level": self.access}
        if url == f"{API}/projects/2/protected_branches":
            return [{"name": "main"}]
        raise AssertionError(url)


class GitLabPreflightTests(unittest.TestCase):
    def test_adjudicator_preflight_passes_with_required_pipeline(self) -> None:
        transport = FakePreflight(access=30)
        report = probe(
            transport,
            api_base="http://127.0.0.1:18081",
            project=PROJECT,
            token="token",
            role="adjudicator",
        )
        self.assertEqual(report.account_id, 2)
        self.assertEqual(report.access_level, 30)
        self.assertTrue(report.can_publish_commit_status)
        self.assertFalse(report.can_merge)
        self.assertTrue(report.pipeline_must_succeed)
        self.assertEqual(report.protected_branches, ("main",))
        self.assertEqual(report.recommended_surface, "commit_status_required_pipeline")
        self.assertEqual(report.blockers, ())
        self.assertTrue(all(call[0].startswith("http") for call in transport.calls))

    def test_merger_role_requires_maintainer(self) -> None:
        report = probe(
            FakePreflight(access=30),
            api_base=API,
            project=PROJECT,
            token="token",
            role="merger",
        )
        self.assertFalse(report.can_merge)
        self.assertTrue(report.blockers)

    def test_disabled_pipeline_blocks_adjudicator(self) -> None:
        report = probe(
            FakePreflight(access=30, pipeline=False),
            api_base=API,
            project=PROJECT,
            token="token",
            role="adjudicator",
        )
        self.assertEqual(report.recommended_surface, "commit_status_advisory")
        self.assertTrue(report.blockers)
        self.assertTrue(any("pipeline" in item for item in report.blockers))

    def test_transport_and_base_validation(self) -> None:
        self.assertEqual(normalize_api_base("https://gitlab.example"), "https://gitlab.example/api/v4")
        self.assertEqual(normalize_api_base("https://gitlab.example/api/v4/"), "https://gitlab.example/api/v4")
        with self.assertRaises(GitLabPreflightError):
            normalize_api_base("ftp://x")
        with self.assertRaises(GitLabPreflightError):
            UrllibGitLabTransport().get_json("http://gitlab.example/api/v4/user", "x")


class FakeGitLabTransport:
    def __init__(self):
        self.calls = []
        self.merged = False
        self.tree = TREE

    def get_json(self, url, token):
        self.calls.append(("GET", url))
        if url == f"{API}/projects/demo%2Fchange-harness-gitlab/merge_requests/1":
            return {
                "iid": 1,
                "state": "opened",
                "diff_refs": {"base_sha": BASE, "head_sha": HEAD},
                "sha": HEAD,
            }
        if "/repository/commits/" in url:
            return {"id": HEAD}  # real GitLab omits tree_id; use resolver
        raise AssertionError(url)

    def put_json(self, url, token, payload):
        self.calls.append(("PUT", url))
        if url.endswith("/merge"):
            self.merged = True
            return {"merged": True, "merge_commit_sha": HEAD, "state": "merged", "tree_sha": self.tree}
        raise AssertionError(url)


class GitLabSubmitHostTests(unittest.TestCase):
    def test_current_change_and_merge_use_tree_resolver(self) -> None:
        transport = FakeGitLabTransport()
        host = GitLabSubmitHost(
            transport,
            PROJECT,
            API,
            token="merger-token",
            tree_resolver=lambda sha: TREE,
        )
        target = MergeTarget(
            provider="gitlab",
            repo=PROJECT,
            change_id="1",
            base_sha=BASE,
            head_sha=HEAD,
            tree_sha=TREE,
            policy_digest="sha256:" + "1" * 64,
            check_name="change-harness/verdict",
        )
        current = host.current_change(target)
        self.assertEqual(current, HostChange(BASE, HEAD, TREE))
        result = host.merge(target, expected_head=HEAD)
        self.assertEqual(result["sha"], HEAD)
        self.assertTrue(transport.merged)


if __name__ == "__main__":
    unittest.main()
