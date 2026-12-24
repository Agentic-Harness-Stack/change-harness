"""GitLab merge request adapter for the provider-neutral forge boundary."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol, runtime_checkable
from urllib.parse import quote

from .forge import ChangeRef, Commit

DEFAULT_API_BASE = "https://gitlab.com/api/v4"

_SHA_PATTERN = re.compile(r"[0-9a-fA-F]{40}")
_PROJECT_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_METADATA_KEYS = ("title", "state", "web_url", "merge_status")


class GitLabForgeError(ValueError):
    """Raised when GitLab data is malformed or a merge cannot be verified."""


@runtime_checkable
class HttpTransport(Protocol):
    def get_json(self, url: str, token: str | None) -> Mapping[str, Any]:
        ...

    def put_json(
        self,
        url: str,
        token: str | None,
        payload: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        ...


class GitLabForge:
    """Map GitLab merge request semantics onto the neutral forge ports."""

    def __init__(
        self,
        transport: HttpTransport,
        project: str,
        api_base: str = DEFAULT_API_BASE,
        token: str | None = None,
        tree_resolver: Callable[[str], str] | None = None,
    ) -> None:
        self._transport = transport
        self._project = _validated_project(project)
        self._api_base = _validated_api_base(api_base)
        if token is not None and not isinstance(token, str):
            raise ValueError("token must be a string or None")
        if tree_resolver is not None and not callable(tree_resolver):
            raise ValueError("tree_resolver must be callable or None")
        self._token = token
        self._tree_resolver = tree_resolver

    def commit_tree_sha(self, sha: str) -> str:
        return self._commit_tree_sha(_sha(sha, "commit sha"))

    def get_change(self, change_id: str) -> ChangeRef:
        iid = _change_iid(change_id)
        payload = self._get_json(self._merge_request_url(iid))
        response_iid = payload.get("iid")
        if (
            isinstance(response_iid, bool)
            or not isinstance(response_iid, int)
            or response_iid <= 0
        ):
            raise GitLabForgeError(
                "merge request response is missing a positive iid"
            )
        if response_iid != iid:
            raise GitLabForgeError(
                f"merge request iid {response_iid} does not match requested {iid}"
            )
        diff_refs = payload.get("diff_refs")
        if not isinstance(diff_refs, Mapping):
            raise GitLabForgeError(
                "merge request response is missing diff_refs data"
            )
        base_sha = _sha(diff_refs.get("base_sha"), "diff_refs.base_sha")
        head_sha = _sha(diff_refs.get("head_sha"), "diff_refs.head_sha")
        return ChangeRef(
            provider="gitlab",
            repository=self._project,
            change_id=str(response_iid),
            base_sha=base_sha,
            head_sha=head_sha,
            merge_ref=self._merge_ref_for(response_iid),
            metadata={
                key: payload[key] for key in _METADATA_KEYS if key in payload
            },
        )

    def fetch_commits(self, ref: ChangeRef) -> Sequence[Commit]:
        raise NotImplementedError(
            "GitLabForge does not enumerate commits through HttpTransport"
        )

    def merge_ref(self, change_ref: ChangeRef) -> str:
        return self._merge_ref_for(_change_iid(change_ref.change_id))

    def merge(
        self,
        change_ref: ChangeRef,
        expected_head_sha: str,
        result_tree_sha: str,
    ) -> dict[str, Any]:
        expected_head = _sha(expected_head_sha, "expected_head_sha")
        result_tree = _sha(result_tree_sha, "result_tree_sha")
        if change_ref.provider != "gitlab":
            raise GitLabForgeError("change_ref provider must be 'gitlab'")
        iid = _change_iid(change_ref.change_id)
        if change_ref.head_sha.lower() != expected_head.lower():
            raise GitLabForgeError(
                f"change head {change_ref.head_sha} does not match expected head {expected_head}"
            )
        response = self._put_json(
            f"{self._merge_request_url(iid)}/merge",
            {"sha": expected_head},
        )
        _require_merged(response)
        merge_sha = _merge_commit_sha(response)
        actual_tree = self._result_tree_sha(response)
        if actual_tree is None:
            actual_tree = self._commit_tree_sha(merge_sha)
        if actual_tree.lower() != result_tree.lower():
            raise GitLabForgeError(
                f"merge produced tree {actual_tree}, expected {result_tree}"
            )
        return dict(response)

    def _get_json(self, url: str) -> Mapping[str, Any]:
        payload = self._transport.get_json(url, self._token)
        if not isinstance(payload, Mapping):
            raise GitLabForgeError("GitLab response must be a JSON object")
        return payload

    def _put_json(
        self, url: str, body: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        put = getattr(self._transport, "put_json", None)
        if not callable(put):
            raise GitLabForgeError("transport does not support merge writes")
        payload = put(url, self._token, body)
        if not isinstance(payload, Mapping):
            raise GitLabForgeError("GitLab merge response must be a JSON object")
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
        payload = self._get_json(
            f"{self._project_url()}/repository/commits/{sha}"
        )
        tree_sha = payload.get("tree_id")
        if tree_sha is None:
            tree = payload.get("tree")
            if isinstance(tree, Mapping):
                tree_sha = tree.get("sha")
        if tree_sha is None and self._tree_resolver is not None:
            tree_sha = self._tree_resolver(sha)
        return _sha(tree_sha, "commit tree sha")

    def _project_url(self) -> str:
        return f"{self._api_base}/projects/{quote(self._project, safe='')}"

    def _merge_request_url(self, iid: int) -> str:
        return f"{self._project_url()}/merge_requests/{iid}"

    def _merge_ref_for(self, iid: int) -> str:
        return f"refs/merge-requests/{iid}/head"


def _require_merged(response: Mapping[str, Any]) -> None:
    if response.get("merged") is True:
        return
    state = response.get("state")
    if isinstance(state, str) and state.strip().lower() == "merged":
        return
    detail = response.get("message")
    raise GitLabForgeError(
        f"merge was not performed: {detail or 'no positive merged state returned'}"
    )


def _merge_commit_sha(response: Mapping[str, Any]) -> str:
    for key in ("merge_commit_sha", "sha"):
        value = response.get(key)
        if value is not None:
            return _sha(value, f"merge response {key}")
    raise GitLabForgeError("merge response did not identify the merge commit")


def _sha(value: object, name: str) -> str:
    if not isinstance(value, str) or not _SHA_PATTERN.fullmatch(value):
        raise GitLabForgeError(f"{name} must be a 40-character hexadecimal SHA")
    return value


def _change_iid(value: object) -> int:
    if (
        not isinstance(value, str)
        or not value.isascii()
        or not value.isdigit()
        or int(value) <= 0
    ):
        raise GitLabForgeError(
            "change_id must be a positive numeric merge request iid"
        )
    return int(value)


def _validated_project(project: object) -> str:
    if not isinstance(project, str):
        raise ValueError("project must be a string")
    value = project.strip()
    if not value:
        raise ValueError("project must be a non-empty string")
    parts = value.split("/")
    if len(parts) < 2:
        raise ValueError("project must include a namespace and project name")
    if any(not _PROJECT_SEGMENT.fullmatch(part) for part in parts):
        raise ValueError("project must be a URL-safe namespace/project path")
    return value


def _validated_api_base(api_base: object) -> str:
    if not isinstance(api_base, str) or not api_base.strip():
        raise ValueError("api_base must be a non-empty string")
    value = api_base.strip().rstrip("/")
    if not value.startswith(("http://", "https://")):
        raise ValueError("api_base must be an http(s) URL")
    return value