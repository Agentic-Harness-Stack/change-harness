"""Polling/reconciliation helper for private Gerrit deployments.

The helper is scheduler-agnostic and pure: a deployment supplies an already
authenticated :class:`GerritForge` and a :class:`GerritEventStore`, then calls
``poll_open_changes`` and ``poll_target_branches`` on its own schedule.  Every
open change is re-read from Gerrit before an observation is recorded, so a
stale list result cannot become a current observation.  No network sockets are
opened here and no verdict is published or submitted.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .forge import ChangeRef
from .gerrit import GerritObservation, REF_UPDATED
from .gerrit_events import GerritEventStore
from .gerrit_forge import GerritForge
from .host_contract import body_digest

SCHEMA = "change-harness/gerrit-poll/v0.1"


@dataclass(frozen=True)
class GerritPollReport:
    project: str
    new_observations: tuple[GerritObservation, ...]
    current_changes: tuple[ChangeRef, ...]
    target_heads: Mapping[str, str]

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": SCHEMA,
            "project": self.project,
            "new_event_keys": [item.event_key for item in self.new_observations],
            "current_changes": [
                {
                    "change_id": item.change_id,
                    "head_sha": item.head_sha,
                    "patchset": item.metadata.get("patchset"),
                    "ref": item.merge_ref,
                }
                for item in self.current_changes
            ],
            "target_heads": dict(self.target_heads),
        }


class GerritReconciler:
    """Turn authenticated REST observations into deduplicated Gerrit events."""

    def __init__(
        self, forge: GerritForge, store: GerritEventStore
    ) -> None:
        if not isinstance(forge, GerritForge):
            raise TypeError("forge must be a GerritForge")
        if not isinstance(store, GerritEventStore):
            raise TypeError("store must be a GerritEventStore")
        self._forge = forge
        self._store = store
        self._heads: dict[str, str] = {}

    def poll_open_changes(
        self, *, limit: int = 100
    ) -> tuple[GerritObservation, ...]:
        """Re-read open changes and record observations only for new revisions."""

        listed = self._forge.query_open_changes(limit=limit)
        new_observations: list[GerritObservation] = []
        for item in listed:
            fresh = self._forge.get_change(item.change_id)
            if (
                fresh.provider != "gerrit"
                or fresh.repository != self._forge.project
            ):
                raise ValueError("Gerrit change binding does not match project")
            if fresh.head_sha != item.head_sha:
                # The change advanced between list and read; record only what
                # the re-read proved, never the stale query result.
                listed_ref = fresh
            else:
                listed_ref = item
            observation = self._change_observation(listed_ref)
            if self._store.record(observation):
                new_observations.append(observation)
        return tuple(new_observations)

    def poll_target_branches(
        self, branches: Sequence[str]
    ) -> tuple[GerritObservation, ...]:
        """Observe branch heads and emit ref-updated events on movement."""

        if isinstance(branches, (str, bytes)):
            raise ValueError("branches must be a sequence of branch names")
        heads: dict[str, str] = {}
        observations: list[GerritObservation] = []
        for branch in branches:
            if not isinstance(branch, str) or not branch.strip():
                raise ValueError("branch names must be non-empty strings")
            name = branch.strip()
            head = self._forge.get_branch_head(name)
            previous = self._heads.get(name)
            heads[name] = head
            if previous == head:
                continue
            observation = GerritObservation(
                kind=REF_UPDATED,
                project=self._forge.project,
                raw_digest=_digest(
                    {
                        "kind": REF_UPDATED,
                        "project": self._forge.project,
                        "branch": name,
                        "old": previous,
                        "new": head,
                    }
                ),
                branch=name,
                base_sha=previous,
                revision=head,
                ref=f"refs/heads/{name}",
            )
            if self._store.record(observation):
                observations.append(observation)
        self._heads.update(heads)
        return tuple(observations)

    def _change_observation(self, ref: ChangeRef) -> GerritObservation:
        number = _change_number(ref.change_id)
        metadata = ref.metadata
        patchset = metadata.get("patchset")
        if isinstance(patchset, bool) or not isinstance(patchset, int):
            raise ValueError("change metadata is missing a positive patchset")
        branch = metadata.get("branch")
        if not isinstance(branch, str) or not branch:
            raise ValueError("change metadata is missing a branch")
        change_id = metadata.get("change_id")
        if change_id is not None and not isinstance(change_id, str):
            raise ValueError("change metadata change_id must be text")
        labels = metadata.get("labels")
        label_names: tuple[str, ...] = ()
        if isinstance(labels, Mapping):
            label_names = tuple(str(name) for name in labels)
        owner = metadata.get("owner")
        actor = owner if isinstance(owner, str) and owner.strip() else None
        raw = _digest(
            {
                "kind": "patchset-created",
                "project": ref.repository,
                "change": number,
                "patchset": patchset,
                "revision": ref.head_sha,
                "base": ref.base_sha,
                "ref": ref.merge_ref,
            }
        )
        observation = GerritObservation(
            kind="patchset-created",
            project=ref.repository,
            raw_digest=raw,
            change_number=number,
            change_id=change_id,
            branch=branch,
            patchset=patchset,
            revision=ref.head_sha,
            base_sha=ref.base_sha,
            actor=actor,
            labels=label_names,
            ref=ref.merge_ref,
        )
        return observation


def _change_number(value: str) -> int:
    if not value.isascii() or not value.isdigit() or int(value) <= 0:
        raise ValueError("Gerrit change_id must be a positive numeric number")
    return int(value)


def _digest(document: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return body_digest(encoded)


__all__ = [
    "GerritPollReport",
    "GerritReconciler",
    "SCHEMA",
]
