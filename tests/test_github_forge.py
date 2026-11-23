from __future__ import annotations

import unittest
from collections.abc import Mapping
from typing import Any

from change_harness.forge import ChangeRef, ForgePort, MergePort
from change_harness.github_forge import GitHubForge, GitHubForgeError, HttpTransport

BASE = "a" * 40
HEAD = "b" * 40
OTHER = "c" * 40
TREE = "d" * 40
MERGE = "e" * 40
REPO = "example/change-harness"
API = "https://api.github.com"
PULL_URL = f"{API}/repos/{REPO}/pulls/42"
MERGE_URL = f"{PULL_URL}/merge"
MERGE_REF = "refs/pull/42/merge"
COMMIT_URL = f"{API}/repos/{REPO}/git/commits/{MERGE}"


def pull_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "number": 42,
        "base": {"sha": BASE},
        "head": {"sha": HEAD},
        "title": "Add GitHub forge adapter",
        "state": "open",
        "draft": False,
        "html_url": "https://github.com/example/change-harness/pull/42",
    }
    payload.update(overrides)
    return payload


class FakeTransport:
    def __init__(
        self,
        get_responses: Mapping[str, Any] | None = None,
        post_responses: Mapping[str, Any] | None = None,
    ) -> None:
        self.get_responses = dict(get_responses or {})
        self.post_responses = dict(post_responses or {})
        self.get_calls: list[tuple[str, str | None]] = []
        self.post_calls: list[tuple[str, str | None, Mapping[str, Any]]] = []

    def get_json(self, url: str, token: str | None) -> Any:
        self.get_calls.append((url, token))
        if url not in self.get_responses:
            raise AssertionError(f"unexpected GET {url}")
        return self.get_responses[url]

    def post_json(
        self, url: str, token: str | None, payload: Mapping[str, Any]
    ) -> Any:
        self.post_calls.append((url, token, payload))
        if url not in self.post_responses:
            raise AssertionError(f"unexpected POST {url}")
        return self.post_responses[url]


class GetOnlyTransport:
    def __init__(self, response: Mapping[str, Any]) -> None:
        self.response = response
        self.calls: list[tuple[str, str | None]] = []

    def get_json(self, url: str, token: str | None) -> Mapping[str, Any]:
        self.calls.append((url, token))
        return self.response


def make_ref(**overrides: Any) -> ChangeRef:
    values: dict[str, Any] = {
        "provider": "github",
        "repository": REPO,
        "change_id": "42",
        "base_sha": BASE,
        "head_sha": HEAD,
        "merge_ref": MERGE_REF,
    }
    values.update(overrides)
    return ChangeRef(**values)


class MappingTests(unittest.TestCase):
    def test_maps_pull_request_to_change_ref(self) -> None:
        transport = FakeTransport({PULL_URL: pull_payload()})
        forge = GitHubForge(transport, REPO, token="secret")

        ref = forge.get_change("42")

        self.assertEqual(
            ref,
            ChangeRef(
                provider="github",
                repository=REPO,
                change_id="42",
                base_sha=BASE,
                head_sha=HEAD,
                merge_ref=MERGE_REF,
                metadata={
                    "title": "Add GitHub forge adapter",
                    "state": "open",
                    "draft": False,
                    "html_url": "https://github.com/example/change-harness/pull/42",
                },
            ),
        )
        self.assertEqual(transport.get_calls, [(PULL_URL, "secret")])
        self.assertIsInstance(forge, ForgePort)
        self.assertIsInstance(forge, MergePort)

    def test_nested_repository_path_is_preserved(self) -> None:
        repository = "acme/platform/runtime"
        url = f"{API}/repos/{repository}/pulls/7"
        transport = FakeTransport({url: pull_payload(number=7)})
        forge = GitHubForge(transport, repository)

        ref = forge.get_change("7")

        self.assertEqual(ref.repository, repository)
        self.assertEqual(ref.change_id, "7")
        self.assertEqual(ref.merge_ref, "refs/pull/7/merge")
        self.assertEqual(transport.get_calls, [(url, None)])
        self.assertEqual(forge.merge_ref(ref), "refs/pull/7/merge")

    def test_malformed_response_is_rejected(self) -> None:
        missing_number = pull_payload()
        del missing_number["number"]
        wrong_number = pull_payload(number=43)
        non_object_base = pull_payload()
        non_object_base["base"] = "not-an-object"
        non_object_head = pull_payload()
        non_object_head["head"] = ["not", "an", "object"]
        cases = {
            "not-an-object": [],
            "missing-number": missing_number,
            "boolean-number": pull_payload(number=True),
            "mismatched-number": wrong_number,
            "base-not-an-object": non_object_base,
            "head-not-an-object": non_object_head,
        }
        for name, payload in cases.items():
            with self.subTest(name=name):
                transport = FakeTransport({PULL_URL: payload})
                forge = GitHubForge(transport, REPO)
                with self.assertRaises(GitHubForgeError):
                    forge.get_change("42")

    def test_missing_or_invalid_shas_are_rejected(self) -> None:
        missing_base = pull_payload()
        del missing_base["base"]["sha"]
        empty_head = pull_payload()
        empty_head["head"]["sha"] = ""
        null_head = pull_payload()
        null_head["head"]["sha"] = None
        short_head = pull_payload()
        short_head["head"]["sha"] = "abc"
        cases = {
            "missing-base": missing_base,
            "empty-head": empty_head,
            "null-head": null_head,
            "short-head": short_head,
        }
        for name, payload in cases.items():
            with self.subTest(name=name):
                transport = FakeTransport({PULL_URL: payload})
                with self.assertRaises(GitHubForgeError):
                    GitHubForge(transport, REPO).get_change("42")

    def test_non_numeric_change_ids_are_rejected(self) -> None:
        transport = FakeTransport()
        forge = GitHubForge(transport, REPO)
        for change_id in ("", "abc", "0", "-1", "4.2"):
            with self.subTest(change_id=change_id):
                with self.assertRaises(GitHubForgeError):
                    forge.get_change(change_id)
        with self.assertRaises(GitHubForgeError):
            forge.merge_ref(make_ref(change_id="abc"))
        self.assertEqual(transport.get_calls, [])

    def test_repository_must_be_a_nested_url_safe_path(self) -> None:
        for repository in ("", " ", "owner", "/owner/repo", "owner/repo/", "owner//repo"):
            with self.subTest(repository=repository):
                with self.assertRaises(ValueError):
                    GitHubForge(FakeTransport(), repository)


class MergeTests(unittest.TestCase):
    def test_expected_head_mismatch_fails_before_post(self) -> None:
        transport = FakeTransport()
        forge = GitHubForge(transport, REPO)

        with self.assertRaises(GitHubForgeError):
            forge.merge(make_ref(), OTHER, TREE)

        self.assertEqual(transport.post_calls, [])

    def test_result_tree_mismatch_fails_closed(self) -> None:
        transport = FakeTransport(
            post_responses={
                MERGE_URL: {"merged": True, "sha": MERGE, "tree_sha": OTHER}
            }
        )
        forge = GitHubForge(transport, REPO)

        with self.assertRaises(GitHubForgeError):
            forge.merge(make_ref(), HEAD, TREE)

        self.assertEqual(
            transport.post_calls, [(MERGE_URL, None, {"sha": HEAD})]
        )

    def test_missing_result_tree_fails_closed(self) -> None:
        transport = FakeTransport(
            get_responses={COMMIT_URL: {"sha": MERGE, "tree": {}}},
            post_responses={MERGE_URL: {"merged": True, "sha": MERGE}},
        )
        forge = GitHubForge(transport, REPO)

        with self.assertRaises(GitHubForgeError):
            forge.merge(make_ref(), HEAD, TREE)

    def test_unmerged_response_fails_closed(self) -> None:
        transport = FakeTransport(
            post_responses={
                MERGE_URL: {"merged": False, "message": "not mergeable"}
            }
        )
        forge = GitHubForge(transport, REPO)

        with self.assertRaises(GitHubForgeError) as caught:
            forge.merge(make_ref(), HEAD, TREE)

        self.assertIn("not mergeable", str(caught.exception))

    def test_merge_success_returns_response_and_verifies_tree(self) -> None:
        response = {"merged": True, "sha": MERGE, "tree_sha": TREE}
        transport = FakeTransport(post_responses={MERGE_URL: response})
        forge = GitHubForge(transport, REPO, token="secret")

        result = forge.merge(make_ref(), HEAD, TREE)

        self.assertEqual(result, response)
        self.assertEqual(
            transport.post_calls, [(MERGE_URL, "secret", {"sha": HEAD})]
        )
        self.assertEqual(transport.get_calls, [])

    def test_merge_can_verify_tree_from_merge_commit(self) -> None:
        transport = FakeTransport(
            get_responses={
                COMMIT_URL: {"sha": MERGE, "tree": {"sha": TREE}},
            },
            post_responses={MERGE_URL: {"merged": True, "sha": MERGE}},
        )
        forge = GitHubForge(transport, REPO)

        result = forge.merge(make_ref(), HEAD, TREE)

        self.assertTrue(result["merged"])
        self.assertEqual(transport.get_calls, [(COMMIT_URL, None)])

    def test_transport_without_post_fails_closed(self) -> None:
        transport = GetOnlyTransport(pull_payload())
        forge = GitHubForge(transport, REPO)

        self.assertIsInstance(transport, HttpTransport)
        with self.assertRaises(GitHubForgeError):
            forge.merge(make_ref(), HEAD, TREE)


class TokenTests(unittest.TestCase):
    def test_token_is_optional(self) -> None:
        transport = FakeTransport({PULL_URL: pull_payload()})
        forge = GitHubForge(transport, REPO)

        forge.get_change("42")

        self.assertEqual(transport.get_calls, [(PULL_URL, None)])

    def test_token_is_forwarded_to_both_transport_methods(self) -> None:
        transport = FakeTransport(
            get_responses={PULL_URL: pull_payload()},
            post_responses={
                MERGE_URL: {"merged": True, "sha": MERGE, "tree_sha": TREE}
            },
        )
        forge = GitHubForge(transport, REPO, token="secret")

        ref = forge.get_change("42")
        forge.merge(ref, HEAD, TREE)

        self.assertEqual(transport.get_calls, [(PULL_URL, "secret")])
        self.assertEqual(
            transport.post_calls, [(MERGE_URL, "secret", {"sha": HEAD})]
        )


if __name__ == "__main__":
    unittest.main()