"""Local single-use permit ledger for the M2 rehearsal stage."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .verify import canonical_bytes, digest


@dataclass(frozen=True)
class LedgerResult:
    ok: bool
    state: str
    reason: str
    record: dict[str, Any] | None = None


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


class LocalLedger:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.permits = root / "permits"
        self.tmp = root / "tmp"
        self.permits.mkdir(parents=True, exist_ok=True)
        self.tmp.mkdir(parents=True, exist_ok=True)

    def _path_for(self, permit_id: str) -> Path:
        key = hashlib.sha256(permit_id.encode("utf-8")).hexdigest()
        return self.permits / f"{key}.json"

    def consume(
        self,
        permit: dict[str, Any],
        request_id: str,
        now: datetime | None = None,
    ) -> LedgerResult:
        current = now or datetime.now(UTC)
        permit_id = permit.get("permit_id")
        expires_at = permit.get("expires_at")
        if not permit_id or not expires_at:
            return LedgerResult(False, "INVALID", "permit_id and expires_at are required")
        if not request_id:
            return LedgerResult(False, "INVALID", "request_id is required")
        try:
            if _parse_time(expires_at) <= current:
                return LedgerResult(False, "EXPIRED", "permit is expired")
        except ValueError:
            return LedgerResult(False, "INVALID", "permit expiry is invalid")

        record = {
            "schema": "change-harness/local-ledger-record/v0.1",
            "permit_id": permit_id,
            "request_id": request_id,
            "permit_digest": digest(permit),
            "repo": permit.get("repo"),
            "head_sha": permit.get("head_sha"),
            "head_tree_sha": permit.get("head_tree_sha"),
            "result_tree_sha": permit.get("result_tree_sha"),
            "consumed_at": current.isoformat().replace("+00:00", "Z"),
            "state": "CONSUMED",
        }
        path = self._path_for(permit_id)
        temp_path = self.tmp / f"{uuid.uuid4().hex}.json"
        fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, canonical_bytes(record))
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            os.link(temp_path, path)
        except FileExistsError:
            return self._existing(path, permit, request_id)
        finally:
            temp_path.unlink(missing_ok=True)
        return LedgerResult(True, "CONSUMED", "permit consumed", record)

    def lookup(self, permit: dict[str, Any], request_id: str) -> LedgerResult:
        permit_id = permit.get("permit_id")
        if not permit_id:
            return LedgerResult(False, "INVALID", "permit_id is required")
        path = self._path_for(permit_id)
        if not path.exists():
            return LedgerResult(False, "NOT_FOUND", "permit has not been consumed")
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return LedgerResult(False, "CORRUPT", "ledger record is unreadable")
        if record.get("permit_digest") != digest(permit):
            return LedgerResult(False, "BINDING_MISMATCH", "ledger record permit digest mismatch")
        for field in ("repo", "head_sha", "head_tree_sha", "result_tree_sha"):
            if record.get(field) != permit.get(field):
                return LedgerResult(False, "BINDING_MISMATCH", f"ledger record {field} mismatch")
        if record.get("request_id") != request_id:
            return LedgerResult(False, "REQUEST_MISMATCH", "ledger record request id mismatch")
        return LedgerResult(True, "CONSUMED", "permit already consumed", record)

    def _existing(self, path: Path, permit: dict[str, Any], request_id: str) -> LedgerResult:
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return LedgerResult(False, "CORRUPT", "existing record is unreadable")
        if existing.get("permit_digest") != digest(permit):
            return LedgerResult(False, "BINDING_MISMATCH", "existing permit digest mismatch", existing)
        for field in ("repo", "head_sha", "head_tree_sha", "result_tree_sha"):
            if existing.get(field) != permit.get(field):
                return LedgerResult(False, "BINDING_MISMATCH", f"existing {field} mismatch", existing)
        if existing.get("request_id") == request_id:
            return LedgerResult(True, "ALREADY_CONSUMED", "idempotent retry", existing)
        return LedgerResult(False, "REPLAY", "permit was already consumed", existing)


EVENT_TYPES = ("CONSUMED", "MERGED", "FAILED")


def _sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_ledger_text(text: str) -> tuple[list[str], int]:
    """Verify the append-only ledger's chain and event linkage.

    Each event's ``prev`` is the sha256 of the file text before that line, so the
    check hashes the raw lines rather than re-serialized JSON.
    """

    errors: list[str] = []
    lines = [line for line in text.splitlines(keepends=True) if line.strip()]
    consumed: dict[int, dict[str, Any]] = {}
    merged: set[str] = set()
    seen_permits: set[str] = set()
    seen_consumed = False
    legacy = 0
    running = ""
    for index, line in enumerate(lines, start=1):
        try:
            event = json.loads(line)
        except ValueError:
            errors.append(f"line {index} is not valid JSON")
            running += line
            continue
        if not isinstance(event, dict):
            errors.append(f"line {index} is not a JSON object")
            running += line
            continue
        if event.get("schema") != "change-harness/ledger-event/v0.1":
            errors.append(f"line {index} has an unknown schema")
        if event.get("seq") != index:
            errors.append(f"line {index} has seq {event.get('seq')!r}, expected {index}")
        if event.get("prev") != _sha256_text(running):
            errors.append(f"line {index} prev does not match the preceding text")
        event_type = event.get("type")
        if event_type not in EVENT_TYPES:
            errors.append(f"line {index} has unknown type {event_type!r}")
        permit_id = event.get("permit_id")
        if event_type == "CONSUMED":
            seen_consumed = True
        if event_type == "CONSUMED" and isinstance(permit_id, str):
            if permit_id in seen_permits:
                errors.append(f"line {index} consumes an already consumed permit")
            seen_permits.add(permit_id)
            consumed[index] = event
        if event_type == "MERGED" and event.get("consumed_seq") is None:
            if seen_consumed:
                errors.append(
                    f"line {index} merges without a consumed_seq after the protocol began"
                )
            else:
                legacy += 1
        elif event_type in {"MERGED", "FAILED"}:
            reference = event.get("consumed_seq")
            reference_event = consumed.get(reference) if isinstance(reference, int) else None
            if reference_event is None:
                errors.append(f"line {index} references a missing CONSUMED seq {reference!r}")
            elif reference_event.get("permit_id") != permit_id:
                errors.append(f"line {index} references a CONSUMED event for another permit")
        if event_type == "MERGED" and isinstance(permit_id, str):
            if permit_id in merged:
                errors.append(f"line {index} merges a permit twice")
            merged.add(permit_id)
        running += line
    if not lines:
        errors.append("ledger is empty")
    return errors, legacy
