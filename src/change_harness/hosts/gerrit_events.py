"""Durable deduplication for Gerrit event observations.

Gerrit events can be delivered at least once, replayed after a reconnect, or
observed again by a REST poll.  Publishing the same decision twice is wasteful
and can duplicate comments, so observations are recorded by their stable
``event_key`` before any side effect.  The store is a small SQLite table with
no secrets and no raw event bodies.
"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .gerrit import GerritObservation

SCHEMA = "change-harness/gerrit-event-store/v0.1"


class GerritEventStoreError(RuntimeError):
    """The event store could not be opened or updated safely."""


class GerritEventStore:
    """Idempotent event-key store backed by SQLite."""

    def __init__(self, path: str | Path = ":memory:") -> None:
        self._path = str(path)
        self._lock = threading.RLock()
        try:
            self._connection = sqlite3.connect(
                self._path, check_same_thread=False
            )
            self._connection.execute(
                "CREATE TABLE IF NOT EXISTS gerrit_events ("
                "event_key TEXT PRIMARY KEY, "
                "kind TEXT NOT NULL, "
                "project TEXT NOT NULL, "
                "change_number INTEGER, "
                "patchset INTEGER, "
                "revision TEXT, "
                "raw_digest TEXT NOT NULL, "
                "observed_at TEXT NOT NULL)"
            )
            self._connection.commit()
        except sqlite3.Error:
            raise GerritEventStoreError("Gerrit event store is unavailable") from None

    def record(
        self,
        observation: GerritObservation,
        *,
        observed_at: str | None = None,
    ) -> bool:
        """Record one observation; return ``True`` only for the first delivery."""

        if not isinstance(observation, GerritObservation):
            raise ValueError("observation must be a GerritObservation")
        timestamp = observed_at or datetime.now(tz=timezone.utc).isoformat()
        if not isinstance(timestamp, str) or not timestamp.strip():
            raise ValueError("observed_at must be a non-empty string")
        with self._lock:
            try:
                cursor = self._connection.execute(
                    "INSERT OR IGNORE INTO gerrit_events "
                    "(event_key, kind, project, change_number, patchset, "
                    "revision, raw_digest, observed_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        observation.event_key,
                        observation.kind,
                        observation.project,
                        observation.change_number,
                        observation.patchset,
                        observation.revision,
                        observation.raw_digest,
                        timestamp.strip(),
                    ),
                )
                self._connection.commit()
            except sqlite3.Error:
                raise GerritEventStoreError(
                    "Gerrit event store could not record the observation"
                ) from None
            return cursor.rowcount == 1

    def seen(self, event_key: str) -> bool:
        if not isinstance(event_key, str) or not event_key:
            raise ValueError("event_key must be a non-empty string")
        with self._lock:
            try:
                row = self._connection.execute(
                    "SELECT 1 FROM gerrit_events WHERE event_key = ?",
                    (event_key,),
                ).fetchone()
            except sqlite3.Error:
                raise GerritEventStoreError(
                    "Gerrit event store could not be read"
                ) from None
        return row is not None

    def close(self) -> None:
        with self._lock:
            with closing(self._connection):
                pass

    def __enter__(self) -> GerritEventStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


__all__ = [
    "GerritEventStore",
    "GerritEventStoreError",
    "SCHEMA",
]
