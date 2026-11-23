"""Provider-neutral forge boundary for change admission."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Protocol, runtime_checkable

_SHA_PATTERN = re.compile(r"[0-9a-fA-F]{40}")


def _require_text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _require_sha(value: object, name: str) -> None:
    if not isinstance(value, str) or not _SHA_PATTERN.fullmatch(value):
        raise ValueError(f"{name} must be a 40-character hexadecimal SHA")


@dataclass(frozen=True)
class ChangeRef:
    """Provider-neutral identity of a change under review."""

    provider: str
    repository: str
    change_id: str
    base_sha: str
    head_sha: str
    merge_ref: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_text(self.provider, "provider")
        _require_text(self.repository, "repository")
        _require_text(self.change_id, "change_id")
        _require_sha(self.base_sha, "base_sha")
        _require_sha(self.head_sha, "head_sha")
        if self.merge_ref is not None:
            _require_text(self.merge_ref, "merge_ref")
        if not isinstance(self.metadata, Mapping):
            raise ValueError("metadata must be a mapping")
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))

    def __hash__(self) -> int:
        return hash(
            (
                self.provider,
                self.repository,
                self.change_id,
                self.base_sha,
                self.head_sha,
                self.merge_ref,
            )
        )


@dataclass(frozen=True)
class Commit:
    """Provider-neutral commit shape used by ForgePort adapters."""

    sha: str
    tree_sha: str
    parents: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_sha(self.sha, "sha")
        _require_sha(self.tree_sha, "tree_sha")
        parents = tuple(self.parents)
        for parent in parents:
            _require_sha(parent, "parent")
        object.__setattr__(self, "parents", parents)


@runtime_checkable
class ForgePort(Protocol):
    def get_change(self, change_id: str) -> ChangeRef:
        ...

    def fetch_commits(self, ref: ChangeRef) -> Sequence[Commit]:
        ...

    def merge_ref(self, change_ref: ChangeRef) -> str | None:
        ...


@runtime_checkable
class MergePort(Protocol):
    def merge(
        self,
        change_ref: ChangeRef,
        expected_head_sha: str,
        result_tree_sha: str,
    ) -> dict[str, Any]:
        ...


class MemoryForge:
    """Deterministic in-memory ForgePort adapter for tests."""

    def __init__(
        self,
        changes: Iterable[ChangeRef] = (),
        commits: Mapping[str, Iterable[Commit]] | None = None,
    ) -> None:
        self._changes: dict[str, ChangeRef] = {}
        for change in changes:
            if change.change_id in self._changes:
                raise ValueError(f"duplicate change id: {change.change_id}")
            self._changes[change.change_id] = change
        self._commits: dict[str, tuple[Commit, ...]] = {}
        for change_id, items in (commits or {}).items():
            if change_id not in self._changes:
                raise ValueError(f"commits reference unknown change id: {change_id}")
            self._commits[change_id] = tuple(items)

    def get_change(self, change_id: str) -> ChangeRef:
        try:
            return self._changes[change_id]
        except KeyError:
            raise ValueError(f"unknown change id: {change_id}") from None

    def fetch_commits(self, ref: ChangeRef) -> Sequence[Commit]:
        change = self.get_change(ref.change_id)
        return self._commits.get(change.change_id, ())

    def merge_ref(self, change_ref: ChangeRef) -> str | None:
        return self.get_change(change_ref.change_id).merge_ref
