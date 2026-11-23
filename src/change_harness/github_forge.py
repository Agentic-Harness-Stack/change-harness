"""GitHub adapter for the provider-neutral forge boundary."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

from change_harness.forge import ChangeRef, Commit, ForgePort

DEFAULT_API_BASE = "https://api.github.com"

_SHA_PATTERN = re.compile(r"[0-9a-fA-F]{40}")
_REPOSITORY_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_METADATA_KEYS = ("title", "state", "draft", "html_url")


class GitHubForgeError(ValueError):
    """Raised when GitHub data is malformed or a merge cannot be verified."""


@runtime_checkable
class HttpTransport(Protocol):
    def get_json(self, url: str, token: str | None) -> Mapping[str, Any]:
        ...


@runtime_checkable
class HttpPostTransport(Protocol):
    def post_json(
        self,
        url: str,
        token: str | None,
        payload: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        ...


@runtime_checkable
class HttpPutTransport(Protocol):
    def put_json(
        self,
        url: str,
        token: str | None,
        payload: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        ...


class GitHubForge:
    """Map GitHub pull request semantics onto the neutral forge ports."""

    def __init__(
        self,
        transport: HttpTransport,
        repository: str,
        api_base: str = DEFAULT_API_BASE,
        token: str | None = None,
    ) -> None:
        self._transport = transport
        self._repository = _validated_repository(repository)
        self._api_base = _validated_api_base(api_base)
        if token is not None and not isinstance(token, str):
            raise ValueError("token must be a string or None")
        self._token = token

    def get_change(self, change_id: str) -> ChangeRef:
        number = _change_number(change_id)
        payload = self._get_json(self._pull_url(number))
        response_number = payload.get("number")
        if (
            isinstance(response_number, bool)
            or not isinstance(response_number, int)
            or response_number <= 0
        ):
            raise GitHubForgeError(
                "pull request response is missing a positive number"
            )
        if response_number != number:
            raise GitHubForgeError(
                f"pull request number {response_number} does not match requested {number}"
            )
        base_sha = _nested_sha(payload, "base", "base")
        head_sha = _nested_sha(payload, "head", "head")
        return ChangeRef(
            provider="github",
            repository=self._repository,
            change_id=str(response_number),
            base_sha=base_sha,
            head_sha=head_sha,
            merge_ref=f"refs/pull/{response_number}/merge",
            metadata={
                key: payload[key] for key in _METADATA_KEYS if key in payload
            },
        )

    def fetch_commits(self, ref: ChangeRef) -> Sequence[Commit]:
        raise NotImplementedError(
            "GitHubForge does not enumerate commits through HttpTransport"
        )

    def merge_ref(self, change_ref: ChangeRef) -> str:
        return f"refs/pull/{_change_number(change_ref.change_id)}/merge"

    def merge(
        self,
        change_ref: ChangeRef,
        expected_head_sha: str,
        result_tree_sha: str,
    ) -> dict[str, Any]:
        expected_head = _sha(expected_head_sha, "expected_head_sha")
        result_tree = _sha(result_tree_sha, "result_tree_sha")
        if change_ref.provider != "github":
            raise GitHubForgeError("change_ref provider must be 'github'")
        number = _change_number(change_ref.change_id)
        if change_ref.head_sha.lower() != expected_head.lower():
            raise GitHubForgeError(
                f"change head {change_ref.head_sha} does not match expected head {expected_head}"
            )
        response = self._merge_json(
            f"{self._pull_url(number)}/merge", {"sha": expected_head}
        )
        if response.get("merged") is not True:
            detail = response.get("message")
            raise GitHubForgeError(
                f"merge was not performed: {detail or 'no reason returned'}"
            )
        actual_tree = self._result_tree_sha(response)
        if actual_tree is None:
            merged_sha = response.get("sha")
            if not isinstance(merged_sha, str) or not _SHA_PATTERN.fullmatch(
                merged_sha
            ):
                raise GitHubForgeError(
                    "merge response did not identify the merge commit"
                )
            actual_tree = self._commit_tree_sha(merged_sha)
        if actual_tree.lower() != result_tree.lower():
            raise GitHubForgeError(
                f"merge produced tree {actual_tree}, expected {result_tree}"
            )
        return dict(response)

    def _get_json(self, url: str) -> Mapping[str, Any]:
        payload = self._transport.get_json(url, self._token)
        if not isinstance(payload, Mapping):
            raise GitHubForgeError("GitHub response must be a JSON object")
        return payload

    def _merge_json(
        self, url: str, body: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        put = getattr(self._transport, "put_json", None)
        if callable(put):
            payload = put(url, self._token, body)
        else:
            post = getattr(self._transport, "post_json", None)
            if not callable(post):
                raise GitHubForgeError("transport does not support merge writes")
            payload = post(url, self._token, body)
        if not isinstance(payload, Mapping):
            raise GitHubForgeError("GitHub merge response must be a JSON object")
        return payload

    def _result_tree_sha(self, response: Mapping[str, Any]) -> str | None:
        tree = response.get("tree")
        if isinstance(tree, Mapping) and tree.get("sha") is not None:
            return _sha(tree.get("sha"), "merge tree sha")
        direct = response.get("tree_sha")
        if direct is not None:
            return _sha(direct, "merge tree sha")
        return None

    def _commit_tree_sha(self, sha: str) -> str:
        payload = self._get_json(f"{self._repos_url()}/git/commits/{sha}")
        tree = payload.get("tree")
        if not isinstance(tree, Mapping):
            raise GitHubForgeError("commit response is missing tree data")
        return _sha(tree.get("sha"), "commit tree sha")

    def _repos_url(self) -> str:
        return f"{self._api_base}/repos/{self._repository}"

    def _pull_url(self, number: int) -> str:
        return f"{self._repos_url()}/pulls/{number}"


def _sha(value: object, name: str) -> str:
    if not isinstance(value, str) or not _SHA_PATTERN.fullmatch(value):
        raise GitHubForgeError(
            f"{name} must be a 40-character hexadecimal SHA"
        )
    return value


def _change_number(value: object) -> int:
    if (
        not isinstance(value, str)
        or not value.isascii()
        or not value.isdigit()
        or int(value) <= 0
    ):
        raise GitHubForgeError(
            "change_id must be a positive numeric pull request id"
        )
    return int(value)


def _nested_sha(payload: Mapping[str, Any], key: str, name: str) -> str:
    section = payload.get(key)
    if not isinstance(section, Mapping):
        raise GitHubForgeError(
            f"pull request response is missing {name} data"
        )
    return _sha(section.get("sha"), f"{name}.sha")


def _validated_repository(repository: object) -> str:
    if not isinstance(repository, str):
        raise ValueError("repository must be a string")
    value = repository.strip()
    if not value:
        raise ValueError("repository must be a non-empty string")
    parts = value.split("/")
    if len(parts) < 2:
        raise ValueError("repository must include an owner and repository name")
    if any(not _REPOSITORY_SEGMENT.fullmatch(part) for part in parts):
        raise ValueError("repository must be a URL-safe owner/repository path")
    return value


def _validated_api_base(api_base: object) -> str:
    if not isinstance(api_base, str) or not api_base.strip():
        raise ValueError("api_base must be a non-empty string")
    value = api_base.strip().rstrip("/")
    if not value.startswith(("http://", "https://")):
        raise ValueError("api_base must be an http(s) URL")
    return value