from __future__ import annotations

import unittest
from collections.abc import Mapping
from typing import Any

from change_harness.forge import ChangeRef, ForgePort, MergePort
from change_harness.gitlab_forge import (
    GitLabForge,
    GitLabForgeError,
    HttpTransport,
)

BASE = "a" * 40
HEAD = "b" * 40
OTHER = "c" * 40
TREE = "d" * 40
MERGE = "e" * 40
PROJECT = "group/subgroup/project"
ENCODED_PROJECT = "group%2Fsubgroup%2Fproject"
API = "https://gitlab.com/api/v4"
MR_URL = f"{API}/projects/{ENCODED_PROJECT}/merge_requests/42"
MERGE_URL = f"{MR_URL}/merge"
MERGE_REF = "refs/merge-requests/42/head"
COMMIT_URL = f"{API}/projects/{ENCODED_PROJECT}/repository/commits/{MERGE}"


def mr_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "iid": 42,
        "title": "Add GitLab forge adapter",
        "state": "opened",
        "web_url": (
            "https://gitlab.com/group/subgroup/project/-/merge_requests/42"
        ),
        "merge_status": "can_be_merged",
        "diff_refs": {
            "base_sha": BASE,
            "head_sha": HEAD,
            "start_sha": BASE,
        },
    }
    payload.update(overrides)
    return payload


class FakeTransport:
    def __init__(
        self,
        get_responses: Mapping[str, Any] | None = None,
        put_responses: Mapping[str, Any] | None = None,
    ) -> None:
        self.get_responses = dict(get_responses or {})
        self.put_responses = dict(put_responses or {})
        self.get_calls: list[tuple[str, str | None]] = []
        self.put_calls: list[tuple[str, str | None, Mapping[str, Any]]] = []

    def get_json(self, url: str, token: str | None) -> Any:
        self.get_calls.append((url, token))
        if url not in self.get_responses:
            raise AssertionError(f"unexpected GET {url}")
        return self.get_responses[url]

    def put_json(
        self, url: str, token: str | None, payload: Mapping[str, Any]
    ) -> Any:
        self.put_calls.append((url, token, payload))
        if url not in self.put_responses:
            raise AssertionError(f"unexpected PUT {url}")
        return self.put_responses[url]


class GetOnlyTransport:
    def __init__(self, response: Mapping[str, Any]) -> None:
        self.response = response
        self.calls: list[tuple[str, str | None]] = []

    def get_json(self, url: str, token: str | None) -> Mapping[str, Any]:
        self.calls.append((url, token))
        return self.response


def make_ref(**overrides: Any) -> ChangeRef:
    values: dict[str, Any] = {
        "provider": "gitlab",
        "repository": PROJECT,
        "change_id": "42",
        "base_sha": BASE,
        "head_sha": HEAD,
        "merge_ref": MERGE_REF,
    }
    values.update(overrides)
    return ChangeRef(**values)


class MappingTests(unittest.TestCase):
    def test_maps_merge_request_to_change_ref(self) -> None:
        transport = FakeTransport({MR_URL: mr_payload()})
        forge = GitLabForge(transport, PROJECT, token="secret")

        ref = forge.get_change("42")

        self.assertEqual(
            ref,
            ChangeRef(
                provider="gitlab",
                repository=PROJECT,
                change_id="42",
                base_sha=BASE,
                head_sha=HEAD,
                merge_ref=MERGE_REF,
                metadata={
                    "title": "Add GitLab forge adapter",
                    "state": "opened",
                    "web_url": (
                        "https://gitlab.com/group/subgroup/project/-/merge_requests/42"
                    ),
                    "merge_status": "can_be_merged",
                },
            ),
        )
        self.assertEqual(transport.get_calls, [(MR_URL, "secret")])
        self.assertIsInstance(forge, ForgePort)
        self.assertIsInstance(forge, MergePort)

    def test_nested_project_path_is_encoded_and_preserved(self) -> None:
        project = "acme/platform/runtime"
        encoded = "acme%2Fplatform%2Fruntime"
        url = f"{API}/projects/{encoded}/merge_requests/7"
        transport = FakeTransport({url: mr_payload(iid=7)})
        forge = GitLabForge(transport, project)

        ref = forge.get_change("7")

        self.assertEqual(ref.repository, project)
        self.assertEqual(ref.change_id, "7")
        self.assertEqual(ref.merge_ref, "refs/merge-requests/7/head")
        self.assertEqual(transport.get_calls, [(url, None)])
        self.assertEqual(forge.merge_ref(ref), "refs/merge-requests/7/head")

    def test_malformed_response_is_rejected(self) -> None:
        missing_iid = mr_payload()
        del missing_iid["iid"]
        missing_base = mr_payload()
        del missing_base["diff_refs"]["base_sha"]
        empty_head = mr_payload()
        empty_head["diff_refs"]["head_sha"] = ""
        null_head = mr_payload()
        null_head["diff_refs"]["head_sha"] = None
        short_head = mr_payload()
        short_head["diff_refs"]["head_sha"] = "abc"
        cases = {
            "not-an-object": [],
            "missing-iid": missing_iid,
            "boolean-iid": mr_payload(iid=True),
            "mismatched-iid": mr_payload(iid=43),
            "diff-refs-not-an-object": mr_payload(diff_refs="not-an-object"),
            "missing-base": missing_base,
            "empty-head": empty_head,
            "null-head": null_head,
            "short-head": short_head,
        }
        for name, payload in cases.items():
            with self.subTest(name=name):
                transport = FakeTransport({MR_URL: payload})
                with self.assertRaises(GitLabForgeError):
                    GitLabForge(transport, PROJECT).get_change("42")

    def test_non_numeric_change_ids_are_rejected(self) -> None:
        transport = FakeTransport()
        forge = GitLabForge(transport, PROJECT)
        for change_id in ("", "abc", "0", "-1", "4.2", "\u0661\u0662"):
            with self.subTest(change_id=change_id):
                with self.assertRaises(GitLabForgeError):
                    forge.get_change(change_id)
        for change_id in ("abc", "0", "-1", "4.2", "\u0661\u0662"):
            with self.subTest(merge_ref_change_id=change_id):
                with self.assertRaises(GitLabForgeError):
                    forge.merge_ref(make_ref(change_id=change_id))
        self.assertEqual(transport.get_calls, [])

    def test_unsafe_project_paths_are_rejected(self) -> None:
        cases = (
            "",
            " ",
            "group",
            "/group/project",
            "group/project/",
            "group//project",
            "group/../project",
            "group/project?x",
            "group/%2F/project",
        )
        for project in cases:
            with self.subTest(project=project):
                with self.assertRaises(ValueError):
                    GitLabForge(FakeTransport(), project)
        with self.assertRaises(ValueError):
            GitLabForge(FakeTransport(), 42)  # type: ignore[arg-type]

    def test_unsafe_api_base_and_token_are_rejected(self) -> None:
        for api_base in ("", " ", "ftp://gitlab.com/api/v4", "gitlab.com/api/v4"):
            with self.subTest(api_base=api_base):
                with self.assertRaises(ValueError):
                    GitLabForge(FakeTransport(), PROJECT, api_base=api_base)
        with self.assertRaises(ValueError):
            GitLabForge(FakeTransport(), PROJECT, token=42)  # type: ignore[arg-type]

    def test_api_base_trailing_slash_is_normalised(self) -> None:
        transport = FakeTransport({MR_URL: mr_payload()})
        forge = GitLabForge(transport, PROJECT, api_base=f"{API}/")

        forge.get_change("42")

        self.assertEqual(transport.get_calls, [(MR_URL, None)])


class MergeTests(unittest.TestCase):
    def test_expected_head_mismatch_fails_before_put(self) -> None:
        transport = FakeTransport()
        forge = GitLabForge(transport, PROJECT)

        with self.assertRaises(GitLabForgeError):
            forge.merge(make_ref(), OTHER, TREE)

        self.assertEqual(transport.put_calls, [])

    def test_provider_mismatch_fails_before_put(self) -> None:
        transport = FakeTransport()
        forge = GitLabForge(transport, PROJECT)

        with self.assertRaises(GitLabForgeError):
            forge.merge(make_ref(provider="github"), HEAD, TREE)

        self.assertEqual(transport.put_calls, [])

    def test_result_tree_mismatch_fails_closed(self) -> None:
        transport = FakeTransport(
            put_responses={
                MERGE_URL: {
                    "state": "merged",
                    "merge_commit_sha": MERGE,
                    "tree_sha": OTHER,
                }
            }
        )
        forge = GitLabForge(transport, PROJECT)

        with self.assertRaises(GitLabForgeError):
            forge.merge(make_ref(), HEAD, TREE)

        self.assertEqual(
            transport.put_calls, [(MERGE_URL, None, {"sha": HEAD})]
        )

    def test_missing_merge_commit_fails_closed(self) -> None:
        transport = FakeTransport(
            put_responses={MERGE_URL: {"state": "merged"}}
        )
        forge = GitLabForge(transport, PROJECT)

        with self.assertRaises(GitLabForgeError):
            forge.merge(make_ref(), HEAD, TREE)

        self.assertEqual(transport.get_calls, [])

    def test_invalid_merge_commit_fails_closed(self) -> None:
        transport = FakeTransport(
            put_responses={
                MERGE_URL: {"state": "merged", "merge_commit_sha": "abc"}
            }
        )
        forge = GitLabForge(transport, PROJECT)

        with self.assertRaises(GitLabForgeError):
            forge.merge(make_ref(), HEAD, TREE)

        self.assertEqual(transport.get_calls, [])

    def test_ambiguous_merge_response_fails_closed(self) -> None:
        transport = FakeTransport(
            put_responses={MERGE_URL: {"merge_commit_sha": MERGE}}
        )
        forge = GitLabForge(transport, PROJECT)
        with self.assertRaises(GitLabForgeError):
            forge.merge(make_ref(), HEAD, TREE)

    def test_unmerged_response_fails_closed(self) -> None:
        transport = FakeTransport(
            put_responses={
                MERGE_URL: {"merged": False, "message": "not mergeable"}
            }
        )
        forge = GitLabForge(transport, PROJECT)

        with self.assertRaises(GitLabForgeError) as caught:
            forge.merge(make_ref(), HEAD, TREE)

        self.assertIn("not mergeable", str(caught.exception))

    def test_open_state_response_fails_closed(self) -> None:
        transport = FakeTransport(
            put_responses={
                MERGE_URL: {"state": "opened", "merge_commit_sha": MERGE}
            }
        )
        forge = GitLabForge(transport, PROJECT)

        with self.assertRaises(GitLabForgeError):
            forge.merge(make_ref(), HEAD, TREE)

    def test_merge_success_returns_response_and_verifies_tree(self) -> None:
        response = {"state": "merged", "merge_commit_sha": MERGE}
        transport = FakeTransport(
            get_responses={COMMIT_URL: {"id": MERGE, "tree_id": TREE}},
            put_responses={MERGE_URL: response},
        )
        forge = GitLabForge(transport, PROJECT, token="secret")

        result = forge.merge(make_ref(), HEAD, TREE)

        self.assertEqual(result, response)
        self.assertEqual(
            transport.put_calls, [(MERGE_URL, "secret", {"sha": HEAD})]
        )
        self.assertEqual(transport.get_calls, [(COMMIT_URL, "secret")])

    def test_merge_success_with_response_tree_skips_commit_lookup(self) -> None:
        response = {
            "state": "merged",
            "merge_commit_sha": MERGE,
            "tree_sha": TREE,
        }
        transport = FakeTransport(put_responses={MERGE_URL: response})
        forge = GitLabForge(transport, PROJECT)

        result = forge.merge(make_ref(), HEAD, TREE)

        self.assertEqual(result, response)
        self.assertEqual(transport.get_calls, [])

    def test_merge_can_use_sha_when_merge_commit_sha_is_absent(self) -> None:
        transport = FakeTransport(
            get_responses={COMMIT_URL: {"id": MERGE, "tree_id": TREE}},
            put_responses={MERGE_URL: {"state": "merged", "sha": MERGE}},
        )
        forge = GitLabForge(transport, PROJECT)

        forge.merge(make_ref(), HEAD, TREE)

        self.assertEqual(transport.get_calls, [(COMMIT_URL, None)])

    def test_invalid_merge_arguments_fail_before_put(self) -> None:
        transport = FakeTransport()
        forge = GitLabForge(transport, PROJECT)

        with self.assertRaises(GitLabForgeError):
            forge.merge(make_ref(), "abc", TREE)
        with self.assertRaises(GitLabForgeError):
            forge.merge(make_ref(), HEAD, "xyz")

        self.assertEqual(transport.put_calls, [])

    def test_transport_without_put_fails_closed(self) -> None:
        transport = GetOnlyTransport(mr_payload())
        forge = GitLabForge(transport, PROJECT)

        self.assertFalse(callable(getattr(transport, "put_json", None)))
        with self.assertRaises(GitLabForgeError):
            forge.merge(make_ref(), HEAD, TREE)


class TokenTests(unittest.TestCase):
    def test_token_is_optional(self) -> None:
        transport = FakeTransport({MR_URL: mr_payload()})
        forge = GitLabForge(transport, PROJECT)

        forge.get_change("42")

        self.assertEqual(transport.get_calls, [(MR_URL, None)])

    def test_token_is_forwarded_to_both_transport_methods(self) -> None:
        transport = FakeTransport(
            get_responses={MR_URL: mr_payload()},
            put_responses={
                MERGE_URL: {
                    "state": "merged",
                    "merge_commit_sha": MERGE,
                    "tree_sha": TREE,
                }
            },
        )
        forge = GitLabForge(transport, PROJECT, token="secret")

        ref = forge.get_change("42")
        forge.merge(ref, HEAD, TREE)

        self.assertEqual(transport.get_calls, [(MR_URL, "secret")])
        self.assertEqual(
            transport.put_calls, [(MERGE_URL, "secret", {"sha": HEAD})]
        )


class TransportProtocolTests(unittest.TestCase):
    def test_fake_transport_satisfies_protocol(self) -> None:
        self.assertIsInstance(FakeTransport(), HttpTransport)


if __name__ == "__main__":
    unittest.main()