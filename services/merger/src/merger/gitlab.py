"""GitLab host adapter for the independent consumed-permit merger."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from change_harness.hosts.gitlab_forge import (
    GitLabForge,
    GitLabForgeError,
    HttpTransport,
)

from . import HostChange, MergeTarget
from . import MergerError


class GitLabMergerHostError(MergerError):
    """GitLab host state or merge could not be verified safely."""


class GitLabSubmitHost:
    def __init__(
        self,
        transport: HttpTransport,
        project: str,
        api_base: str,
        *,
        token: str,
        tree_resolver: Callable[[str], str] | None = None,
    ) -> None:
        if not isinstance(token, str) or not token.strip():
            raise GitLabMergerHostError("GitLab merger token is required")
        try:
            self._forge = GitLabForge(
                transport,
                project,
                api_base=api_base,
                token=token.strip(),
                tree_resolver=tree_resolver,
            )
        except (ValueError, TypeError) as exc:
            raise GitLabMergerHostError(str(exc)) from None

    def _validated(self, target: MergeTarget) -> None:
        if not isinstance(target, MergeTarget):
            raise GitLabMergerHostError("target must be a MergeTarget")
        if target.provider != "gitlab":
            raise GitLabMergerHostError("target provider must be gitlab")
        if target.repo != self._forge._project:
            raise GitLabMergerHostError("target repo does not match GitLab project")

    def current_change(self, target: MergeTarget) -> HostChange:
        self._validated(target)
        try:
            ref = self._forge.get_change(target.change_id)
            state = str(ref.metadata.get("state", "")).lower()
            if state and state != "opened":
                raise GitLabMergerHostError(
                    f"GitLab merge request is not opened (state={state})"
                )
            tree = self._forge.commit_tree_sha(ref.head_sha)
        except GitLabMergerHostError:
            raise
        except (GitLabForgeError, ValueError) as exc:
            raise GitLabMergerHostError(str(exc)) from None
        return HostChange(
            base_sha=ref.base_sha,
            head_sha=ref.head_sha,
            tree_sha=tree,
        )

    def merge(self, target: MergeTarget, *, expected_head: str) -> dict[str, Any]:
        self._validated(target)
        try:
            expected = expected_head.lower()
            ref = self._forge.get_change(target.change_id)
            if ref.head_sha.lower() != expected:
                raise GitLabMergerHostError(
                    "GitLab merge request head moved before merge"
                )
            response = self._forge.merge(ref, expected, target.tree_sha)
            merged_sha = str(
                response.get("merge_commit_sha")
                or response.get("sha")
                or expected
            )
            return {"sha": merged_sha, "tree_sha": target.tree_sha}
        except GitLabMergerHostError:
            raise
        except (GitLabForgeError, ValueError) as exc:
            raise GitLabMergerHostError(str(exc)) from None
