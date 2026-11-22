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
            return self._existing(path, request_id)
        finally:
            temp_path.unlink(missing_ok=True)
        return LedgerResult(True, "CONSUMED", "permit consumed", record)

    def _existing(self, path: Path, request_id: str) -> LedgerResult:
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return LedgerResult(False, "CORRUPT", "existing record is unreadable")
        if existing.get("request_id") == request_id:
            return LedgerResult(True, "ALREADY_CONSUMED", "idempotent retry", existing)
        return LedgerResult(False, "REPLAY", "permit was already consumed", existing)
