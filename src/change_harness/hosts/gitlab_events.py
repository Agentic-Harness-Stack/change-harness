"""Durable deduplication for authenticated GitLab webhook events."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone

from .host_contract import HostEvent


class GitLabEventStore:
    """Record webhook deliveries by event key before any side effect."""

    def __init__(self, path: str = ":memory:") -> None:
        self._path = str(path)
        self._lock = threading.RLock()
        try:
            self._connection = sqlite3.connect(
                self._path, check_same_thread=False
            )
            self._connection.execute(
                "CREATE TABLE IF NOT EXISTS gitlab_events ("
                "event_key TEXT PRIMARY KEY, repo TEXT NOT NULL, "
                "change_id TEXT NOT NULL, head_sha TEXT NOT NULL, "
                "raw_digest TEXT NOT NULL, observed_at TEXT NOT NULL)"
            )
            self._connection.commit()
        except sqlite3.Error:
            raise RuntimeError("GitLab event store is unavailable") from None

    def record(
        self, event: HostEvent, *, observed_at: str | None = None
    ) -> bool:
        if not isinstance(event, HostEvent):
            raise ValueError("event must be a HostEvent")
        key = (
            f"{event.provider}|{event.repo}|{event.change_id}|"
            f"{event.head_sha}|{event.raw_digest}"
        )
        timestamp = observed_at or datetime.now(tz=timezone.utc).isoformat()
        with self._lock:
            try:
                cursor = self._connection.execute(
                    "INSERT OR IGNORE INTO gitlab_events "
                    "(event_key, repo, change_id, head_sha, raw_digest, observed_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        key,
                        event.repo,
                        event.change_id,
                        event.head_sha,
                        event.raw_digest,
                        timestamp,
                    ),
                )
                self._connection.commit()
            except sqlite3.Error:
                raise RuntimeError(
                    "GitLab event store could not record the event"
                ) from None
        return cursor.rowcount == 1

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def __enter__(self) -> GitLabEventStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


__all__ = ["GitLabEventStore"]
