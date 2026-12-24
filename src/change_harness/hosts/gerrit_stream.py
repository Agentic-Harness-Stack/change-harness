"""Line parser for authenticated Gerrit SSH ``stream-events`` output.

This module is transport-agnostic: a deployment that runs
``ssh ... gerrit stream-events`` feeds each output line through
:class:`GerritStreamParser` and routes returned observations to the gate or a
durable reconciler.  It performs no SSH, subprocess, or socket I/O, and it does
not authenticate the stream by itself; the caller must own the authenticated
SSH session and pinned host key.

Unsupported event types (for example ``comment-added``) are ignored rather
than aborting the stream.  Malformed supported events return an error result
without echoing the raw payload, so credentials or private content in a line
cannot leak into logs.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass

from .gerrit import GerritHostAdapter, GerritObservation, GerritWebhookError
from .gerrit_events import GerritEventStore

DEFAULT_MAX_LINE_BYTES = 1024 * 1024
SCHEMA = "change-harness/gerrit-stream/v0.1"


@dataclass(frozen=True)
class GerritStreamResult:
    status: str
    observation: GerritObservation | None = None
    detail: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "event_key": (
                self.observation.event_key
                if self.observation is not None
                else None
            ),
            "detail": self.detail,
        }


class GerritStreamParser:
    """Parse authenticated Gerrit stream lines into deduplicated observations."""

    def __init__(
        self,
        adapter: GerritHostAdapter,
        store: GerritEventStore,
        *,
        max_line_bytes: int = DEFAULT_MAX_LINE_BYTES,
    ) -> None:
        if not isinstance(adapter, GerritHostAdapter):
            raise TypeError("adapter must be a GerritHostAdapter")
        if not isinstance(store, GerritEventStore):
            raise TypeError("store must be a GerritEventStore")
        if (
            isinstance(max_line_bytes, bool)
            or not isinstance(max_line_bytes, int)
            or max_line_bytes <= 0
        ):
            raise ValueError("max_line_bytes must be a positive integer")
        self._adapter = adapter
        self._store = store
        self._max_line_bytes = max_line_bytes

    def feed_line(self, line: bytes | bytearray | memoryview | str) -> GerritStreamResult:
        """Process one Gerrit stream line without raising on event errors."""

        if isinstance(line, str):
            raw = line.encode("utf-8")
        elif isinstance(line, (bytes, bytearray, memoryview)):
            raw = bytes(line)
        else:
            return GerritStreamResult("error", detail="stream line must be bytes or text")
        if len(raw) > self._max_line_bytes:
            return GerritStreamResult(
                "error", detail="stream line exceeds the configured size limit"
            )
        stripped = raw.strip()
        if not stripped:
            return GerritStreamResult("ignored", detail="empty stream line")
        try:
            payload = json.loads(stripped.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return GerritStreamResult("error", detail="stream line is not valid UTF-8 JSON")
        event_type = payload.get("type") if isinstance(payload, dict) else None
        try:
            observation = self._adapter.observe({}, payload)
        except GerritWebhookError as exc:
            message = str(exc)
            if message.startswith("unsupported Gerrit event type"):
                return GerritStreamResult(
                    "ignored",
                    detail=(
                        f"unsupported Gerrit event type: {event_type}"
                        if isinstance(event_type, str)
                        else "unsupported Gerrit event type"
                    ),
                )
            return GerritStreamResult(
                "error", detail="supported Gerrit event failed validation"
            )
        if not self._store.record(observation):
            return GerritStreamResult(
                "duplicate", observation, "observation was already recorded"
            )
        return GerritStreamResult("observation", observation, "new observation")

    def feed_lines(
        self, lines: Iterable[bytes | str]
    ) -> tuple[GerritStreamResult, ...]:
        return tuple(self.feed_line(line) for line in lines)


__all__ = [
    "DEFAULT_MAX_LINE_BYTES",
    "GerritStreamParser",
    "GerritStreamResult",
    "SCHEMA",
]
