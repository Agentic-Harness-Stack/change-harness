"""Append-only, hash-chained JSONL audit log for the Remote UI.

Each line is one :class:`AuditEvent` with a timestamp, actor, tenant, action,
target, result, sequence number, the previous event digest, and its own
digest.  The digest covers the canonical JSON event (without the ``digest``
field), so changing any recorded value, deleting a line, reordering events, or
reformatting a line is detectable.  ``append`` serializes writers with an
advisory file lock and writes the complete line with one ``O_APPEND`` file
descriptor, then fsyncs before returning.

The schema is closed: only these metadata fields are accepted.  Raw request
bodies, headers, credentials, and other sensitive fields are refused by name,
and neither an error nor a verification result ever includes a stored value.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

try:  # pragma: no cover - Windows fallback is exercised only off POSIX
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

try:  # pragma: no cover - POSIX has no msvcrt
    import msvcrt
except ImportError:  # pragma: no cover
    msvcrt = None  # type: ignore[assignment]


def _lock_exclusive(descriptor: int) -> None:
    """Take an exclusive lock on the audit log.

    POSIX uses ``flock``. Windows has no ``fcntl``, so without a ``msvcrt``
    fallback ``_locked`` would hand the same file to every thread at once: they
    all read the same tail, compute the same next ``seq`` and append
    conflicting lines, breaking the chain. ``msvcrt.locking`` needs a byte
    range, so the lock covers the first byte.
    """
    if fcntl is not None:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
    elif msvcrt is not None:
        os.lseek(descriptor, 0, os.SEEK_SET)
        while True:
            try:
                msvcrt.locking(descriptor, msvcrt.LK_LOCK, 1)
                return
            except OSError:  # LK_LOCK gives up after ~10s; keep waiting
                continue


def _unlock(descriptor: int) -> None:
    if fcntl is not None:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
    elif msvcrt is not None:
        os.lseek(descriptor, 0, os.SEEK_SET)
        try:
            msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
        except OSError:
            pass


AUDIT_SCHEMA = "change-harness/audit-event/v0.1"
GENESIS_DIGEST = "sha256:" + "0" * 64
DIGEST_PREFIX = "sha256:"

_REQUIRED_FIELDS = (
    "timestamp",
    "actor",
    "tenant",
    "action",
    "target",
    "result",
)
_EVENT_FIELDS = frozenset(
    {"schema", "seq", "prev", "digest", *_REQUIRED_FIELDS}
)
_EVENT_INPUT_FIELDS = _EVENT_FIELDS | {"prev_digest"}
_FORBIDDEN_FIELDS = frozenset(
    {
        "body",
        "raw",
        "raw_body",
        "headers",
        "payload",
        "secret",
        "token",
        "password",
        "authorization",
        "cookie",
        "private_key",
        "client_secret",
    }
)
_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}\Z")


class AuditError(RuntimeError):
    """The audit event or log is invalid; messages never contain stored data."""


class AuditVerification:
    """The result of verifying a log.

    Truthy when the chain is valid and falsy when it is not.  It also compares
    equal to a list/tuple of error strings (empty when valid) and to a boolean,
    so callers can use either ``assertTrue(verify(...))`` or
    ``assertEqual(verify(...), [])`` without ambiguity.
    """

    __slots__ = ("_errors",)

    def __init__(self, errors: Iterable[object] = ()) -> None:
        self._errors = tuple(str(error) for error in errors)

    @property
    def ok(self) -> bool:
        return not self._errors

    @property
    def valid(self) -> bool:
        return not self._errors

    @property
    def errors(self) -> list[str]:
        return list(self._errors)

    def __bool__(self) -> bool:
        return not self._errors

    def __len__(self) -> int:
        return len(self._errors)

    def __iter__(self) -> Iterator[str]:
        return iter(self._errors)

    def __getitem__(self, index: int) -> str:
        return self._errors[index]

    def __eq__(self, other: object) -> bool:
        if isinstance(other, bool):
            return bool(self) is other
        if isinstance(other, AuditVerification):
            return self._errors == other._errors
        if isinstance(other, (list, tuple)):
            return list(self._errors) == list(other)
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        if self._errors:
            return f"AuditVerification(ok=False, errors={len(self._errors)})"
        return "AuditVerification(ok=True)"


def canonical_bytes(value: object) -> bytes:
    """Stable UTF-8 JSON used for both the line and its digest."""

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _require_text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise AuditError(f"audit {label} is invalid")
    if any(character in value for character in ("\n", "\r", "\x00")):
        raise AuditError(f"audit {label} is invalid")
    return value


def _require_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise AuditError(f"audit {label} is invalid")
    return value


def _normalize_timestamp(value: object) -> str:
    if isinstance(value, datetime):
        moment = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    elif isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise AuditError("audit timestamp is invalid") from None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
    elif isinstance(value, bool):
        raise AuditError("audit timestamp is invalid")
    elif isinstance(value, (int, float)):
        if value != value or value in (float("inf"), float("-inf")):
            raise AuditError("audit timestamp is invalid")
        moment = datetime.fromtimestamp(value, UTC)
    else:
        raise AuditError("audit timestamp is invalid")
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse_timestamp(value: object) -> str:
    return _normalize_timestamp(value)


def _event_digest(data: Mapping[str, object]) -> str:
    payload = {key: value for key, value in data.items() if key != "digest"}
    return DIGEST_PREFIX + hashlib.sha256(canonical_bytes(payload)).hexdigest()


def event_digest(event: AuditEvent | Mapping[str, object]) -> str:
    """Return the digest an event must carry for its current fields."""

    if isinstance(event, AuditEvent):
        data = event.to_dict(include_digest=False)
    else:
        data = dict(event)
    return _event_digest(data)


def _reject_duplicate_keys(
    pairs: list[tuple[str, object]],
) -> dict[str, object]:
    seen: set[str] = set()
    for key, _ in pairs:
        if key in seen:
            raise ValueError(f"duplicate key {key!r}")
        seen.add(key)
    return dict(pairs)


def _as_event(value: object) -> dict[str, object]:
    if isinstance(value, AuditEvent):
        return value.to_dict(include_digest=False)
    if not isinstance(value, Mapping):
        raise AuditError("audit event must be an AuditEvent or mapping")
    keys = {key for key in value if isinstance(key, str)}
    if len(keys) != len(value):
        raise AuditError("audit event keys must be strings")
    forbidden = keys & _FORBIDDEN_FIELDS
    if forbidden:
        raise AuditError(
            "audit event contains forbidden fields: "
            + ", ".join(sorted(forbidden))
        )
    unknown = keys - _EVENT_INPUT_FIELDS
    if unknown:
        raise AuditError(
            "audit event contains unknown fields: "
            + ", ".join(sorted(unknown))
        )
    data = dict(value)
    data.pop("digest", None)
    if "prev" not in data and "prev_digest" in data:
        data["prev"] = data.pop("prev_digest")
    data.pop("seq", None)
    data.pop("schema", None)
    return data


@dataclass(frozen=True)
class AuditEvent:
    """One append-only audit record.

    The first six fields are the caller-supplied metadata.  ``seq``, ``prev``,
    ``digest``, and ``schema`` are assigned by :class:`AuditLog`.
    """

    timestamp: str
    actor: str
    tenant: str
    action: str
    target: str
    result: str
    seq: int = 1
    prev: str = GENESIS_DIGEST
    digest: str = ""
    schema: str = AUDIT_SCHEMA

    def to_dict(self, *, include_digest: bool = True) -> dict[str, object]:
        data: dict[str, object] = {
            "schema": self.schema,
            "seq": self.seq,
            "timestamp": self.timestamp,
            "actor": self.actor,
            "tenant": self.tenant,
            "action": self.action,
            "target": self.target,
            "result": self.result,
            "prev": self.prev,
        }
        if include_digest:
            data["digest"] = self.digest
        return data

    @property
    def prev_digest(self) -> str:
        return self.prev

    @property
    def chain_digest(self) -> str:
        return self.digest

    def computed_digest(self) -> str:
        return _event_digest(self.to_dict(include_digest=False))

    def to_json(self) -> str:
        return canonical_bytes(self.to_dict()).decode("utf-8")

    def as_dict(self) -> dict[str, object]:
        return self.to_dict()

    def __getitem__(self, key: str) -> object:
        return self.to_dict()[key]

    def get(self, key: str, default: object = None) -> object:
        return self.to_dict().get(key, default)


AuditRecord = AuditEvent


def _valid_digest(value: object) -> bool:
    return isinstance(value, str) and _DIGEST_RE.fullmatch(value) is not None


def _text_error(value: object) -> bool:
    return (
        not isinstance(value, str)
        or not value
        or value.strip() != value
        or any(character in value for character in ("\n", "\r", "\x00"))
    )


def _check_event(
    event: Mapping[str, object],
    index: int,
    running: str | None,
    errors: list[str],
) -> str | None:
    keys = set(event)
    unknown = keys - _EVENT_FIELDS
    if unknown:
        errors.append(
            f"line {index} has unknown fields: {', '.join(sorted(unknown))}"
        )
    missing = _EVENT_FIELDS - keys
    if missing:
        errors.append(
            f"line {index} is missing fields: {', '.join(sorted(missing))}"
        )
    if event.get("schema") != AUDIT_SCHEMA:
        errors.append(f"line {index} has an unknown schema")
    if type(event.get("seq")) is not int or event.get("seq") != index:
        errors.append(
            f"line {index} has seq {event.get('seq')!r}, expected {index}"
        )
    if running is None or event.get("prev") != running:
        errors.append(f"line {index} prev does not match the preceding digest")
    for field in _REQUIRED_FIELDS:
        if _text_error(event.get(field)):
            errors.append(f"line {index} has an invalid {field}")
    timestamp = event.get("timestamp")
    if not _text_error(timestamp):
        try:
            _parse_timestamp(timestamp)
        except AuditError:
            errors.append(f"line {index} has an invalid timestamp")
    supplied = event.get("digest")
    if not _valid_digest(supplied):
        errors.append(f"line {index} has an invalid digest")
    elif supplied != _event_digest(event):
        errors.append(f"line {index} digest does not match its event")
    if isinstance(supplied, str) and _valid_digest(supplied):
        return supplied
    return None


def check_audit_text(
    text: object, *, expected_head: str | None = None
) -> AuditVerification:
    """Verify a JSONL audit log held in memory without echoing its values."""

    if isinstance(text, (bytes, bytearray, memoryview)):
        try:
            text = bytes(text).decode("utf-8")
        except UnicodeDecodeError:
            return AuditVerification(["audit log is not valid UTF-8"])
    if not isinstance(text, str):
        return AuditVerification(["audit log must be text or bytes"])
    if text == "":
        result = AuditVerification()
        if expected_head is not None and expected_head != GENESIS_DIGEST:
            return AuditVerification(
                ["audit log head does not match the expected digest"]
            )
        return result
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    errors: list[str] = []
    running: str | None = GENESIS_DIGEST
    last_digest: str | None = None
    for index, line in enumerate(lines, start=1):
        if not line.strip():
            errors.append(f"line {index} is blank")
            running = None
            last_digest = None
            continue
        try:
            event = json.loads(line, object_pairs_hook=_reject_duplicate_keys)
        except ValueError:
            errors.append(f"line {index} is not valid JSON")
            running = None
            last_digest = None
            continue
        if not isinstance(event, dict):
            errors.append(f"line {index} is not a JSON object")
            running = None
            last_digest = None
            continue
        if canonical_bytes(event).decode("utf-8") != line:
            errors.append(f"line {index} is not in canonical form")
        running = _check_event(event, index, running, errors)
        last_digest = running
    if expected_head is not None:
        if not _valid_digest(expected_head):
            errors.append("expected audit head is invalid")
        elif last_digest != expected_head:
            errors.append(
                "audit log head does not match the expected digest"
            )
    return AuditVerification(errors)


class AuditLog:
    """Append-only JSONL file with a per-file advisory writer lock."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        clock: Callable[[], object] | None = None,
    ) -> None:
        self.path = Path(path)
        self._clock = clock
        self._known_head: str | None = None

    def _now(self, timestamp: object | None = None) -> str:
        if timestamp is not None:
            return _normalize_timestamp(timestamp)
        if self._clock is not None:
            return _normalize_timestamp(self._clock())
        return _normalize_timestamp(time.time())

    @contextmanager
    def _locked(self) -> Iterator[int]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # O_BINARY matters on Windows: without it the CRT opens the file in
        # text mode and translates "\n" into "\r\n" on write, so the audit
        # chain would never round-trip (canonical_bytes(event) != line).
        # On POSIX platforms os.O_BINARY is absent; getattr defaults to 0 and
        # the flags are byte-identical to the previous behaviour.
        descriptor = os.open(
            self.path,
            os.O_RDWR | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0),
            0o600,
        )
        try:
            _lock_exclusive(descriptor)
            try:
                yield descriptor
            finally:
                _unlock(descriptor)
        finally:
            os.close(descriptor)

    @staticmethod
    def _read_descriptor(descriptor: int) -> bytes:
        os.lseek(descriptor, 0, os.SEEK_SET)
        chunks: list[bytes] = []
        while True:
            chunk = os.read(descriptor, 65536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)

    def _tail(self, descriptor: int) -> tuple[str, int]:
        raw = self._read_descriptor(descriptor)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise AuditError(
                "existing audit log is not valid UTF-8; refusing to append"
            ) from None
        if text and not text.endswith("\n"):
            raise AuditError(
                "existing audit log does not end with a newline; "
                "refusing to append"
            )
        verification = check_audit_text(text)
        if not verification:
            raise AuditError(
                "existing audit log failed verification; refusing to append"
            )
        if not text:
            return GENESIS_DIGEST, 1
        last_line = text[:-1].split("\n")[-1]
        try:
            last = json.loads(
                last_line, object_pairs_hook=_reject_duplicate_keys
            )
        except ValueError:
            raise AuditError(
                "existing audit log is invalid; refusing to append"
            ) from None
        if not isinstance(last, dict):
            raise AuditError(
                "existing audit log is invalid; refusing to append"
            )
        prev = last.get("digest")
        seq = last.get("seq")
        if not _valid_digest(prev) or type(seq) is not int:
            raise AuditError(
                "existing audit log is invalid; refusing to append"
            )
        return str(prev), seq + 1

    @staticmethod
    def _write_all(descriptor: int, data: bytes) -> None:
        view = memoryview(data)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise AuditError("audit append failed")
            view = view[written:]

    def append_event(
        self,
        event: AuditEvent | Mapping[str, object],
        *,
        timestamp: object | None = None,
    ) -> AuditEvent:
        fields = _as_event(event)
        if timestamp is not None:
            fields["timestamp"] = self._now(timestamp)
        elif "timestamp" in fields:
            fields["timestamp"] = self._now(fields["timestamp"])
        else:
            fields["timestamp"] = self._now()
        for name in ("actor", "tenant", "action", "target", "result"):
            fields[name] = _require_text(fields.get(name), name)
        with self._locked() as descriptor:
            prev, seq = self._tail(descriptor)
            record = AuditEvent(
                timestamp=str(fields["timestamp"]),
                actor=str(fields["actor"]),
                tenant=str(fields["tenant"]),
                action=str(fields["action"]),
                target=str(fields["target"]),
                result=str(fields["result"]),
                seq=seq,
                prev=prev,
            )
            record = replace(record, digest=record.computed_digest())
            line = canonical_bytes(record.to_dict()) + b"\n"
            self._write_all(descriptor, line)
            os.fsync(descriptor)
        self._known_head = record.digest
        return record

    def append(
        self,
        actor: object = None,
        tenant: object = None,
        action: object = None,
        target: object = None,
        result: object = None,
        *,
        timestamp: object | None = None,
    ) -> AuditEvent:
        if isinstance(actor, (AuditEvent, Mapping)):
            if any(
                value is not None
                for value in (tenant, action, target, result)
            ):
                raise AuditError(
                    "append accepts an event or individual fields, not both"
                )
            return self.append_event(actor, timestamp=timestamp)
        return self.append_event(
            {
                "actor": actor,
                "tenant": tenant,
                "action": action,
                "target": target,
                "result": result,
            },
            timestamp=timestamp,
        )

    def read(self) -> list[AuditEvent]:
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            raise AuditError("audit log does not exist") from None
        except OSError:
            raise AuditError("audit log cannot be read") from None
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise AuditError("audit log is not valid UTF-8") from None
        verification = check_audit_text(text)
        if not verification:
            raise AuditError("audit log failed verification")
        events: list[AuditEvent] = []
        lines = text.split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        for line in lines:
            event = json.loads(
                line, object_pairs_hook=_reject_duplicate_keys
            )
            events.append(
                AuditEvent(
                    timestamp=str(event["timestamp"]),
                    actor=str(event["actor"]),
                    tenant=str(event["tenant"]),
                    action=str(event["action"]),
                    target=str(event["target"]),
                    result=str(event["result"]),
                    seq=event["seq"],
                    prev=str(event["prev"]),
                    digest=str(event["digest"]),
                    schema=str(event["schema"]),
                )
            )
        self._known_head = events[-1].digest if events else GENESIS_DIGEST
        return events

    def events(self) -> list[AuditEvent]:
        return self.read()

    def verify(self, *, expected_head: str | None = None) -> AuditVerification:
        expected = expected_head if expected_head is not None else self._known_head
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return AuditVerification(["audit log does not exist"])
        except OSError:
            return AuditVerification(["audit log cannot be read"])
        return check_audit_text(raw, expected_head=expected)

    def verify_file(
        self, *, expected_head: str | None = None
    ) -> AuditVerification:
        return self.verify(expected_head=expected_head)

    verify_chain = verify

    def __len__(self) -> int:
        return len(self.read())


def verify_audit_log(
    target: object,
    *,
    text: object | None = None,
    expected_head: str | None = None,
) -> AuditVerification:
    """Verify an :class:`AuditLog`, a path, or in-memory JSONL text."""

    if text is not None:
        return check_audit_text(text, expected_head=expected_head)
    if isinstance(target, AuditLog):
        return target.verify(expected_head=expected_head)
    if isinstance(target, (bytes, bytearray, memoryview)):
        return check_audit_text(target, expected_head=expected_head)
    if isinstance(target, Path):
        return AuditLog(target).verify(expected_head=expected_head)
    if isinstance(target, str):
        if "\n" in target or target.lstrip().startswith(("{", "[")):
            return check_audit_text(target, expected_head=expected_head)
        return AuditLog(target).verify(expected_head=expected_head)
    raise AuditError("audit log target must be a path, AuditLog, or text")


def append_event(
    path: str | os.PathLike[str] | AuditLog,
    actor: object = None,
    tenant: object = None,
    action: object = None,
    target: object = None,
    result: object = None,
    *,
    timestamp: object | None = None,
    clock: Callable[[], object] | None = None,
) -> AuditEvent:
    log = path if isinstance(path, AuditLog) else AuditLog(path, clock=clock)
    return log.append(
        actor,
        tenant,
        action,
        target,
        result,
        timestamp=timestamp,
    )


append_audit_event = append_event
verify_log = verify_audit_log
AuditChain = AuditLog
AuditTrail = AuditLog
GENESIS = GENESIS_DIGEST


__all__ = [
    "AUDIT_SCHEMA",
    "AuditChain",
    "AuditError",
    "AuditEvent",
    "AuditLog",
    "AuditRecord",
    "AuditTrail",
    "AuditVerification",
    "DIGEST_PREFIX",
    "GENESIS",
    "GENESIS_DIGEST",
    "append_audit_event",
    "append_event",
    "canonical_bytes",
    "check_audit_text",
    "event_digest",
    "verify_audit_log",
    "verify_log",
]
