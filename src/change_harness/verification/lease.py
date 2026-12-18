"""Persistent landing lease primitives with attempt/fence tokens.

A lease is a bounded pre-merge authorization attempt. It is not a permit and
does not land anything: a permit authorizes one eventual landing, while a lease
records who currently owns an attempt and which fence must match at the forge.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

LEASE_SCHEMA = "change-harness/landing-lease/v0.1"


class LeaseError(ValueError):
    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(code if not detail else f"{code}: {detail}")


@dataclass(frozen=True)
class Lease:
    landing_object_id: str
    permit_id: str
    permit_digest: str
    owner: str
    attempt: int
    fence: int
    acquired_at: str
    deadline: str
    status: str = "active"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": LEASE_SCHEMA,
            "landing_object_id": self.landing_object_id,
            "permit_id": self.permit_id,
            "permit_digest": self.permit_digest,
            "owner": self.owner,
            "attempt": self.attempt,
            "fence": self.fence,
            "acquired_at": self.acquired_at,
            "deadline": self.deadline,
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Lease":
        if not isinstance(data, dict):
            raise LeaseError("LEASE_CORRUPT", "lease must be an object")
        required = {
            "schema",
            "landing_object_id",
            "permit_id",
            "permit_digest",
            "owner",
            "attempt",
            "fence",
            "acquired_at",
            "deadline",
            "status",
        }
        if not required <= set(data):
            raise LeaseError("LEASE_CORRUPT", "lease is missing fields")
        if data["schema"] != LEASE_SCHEMA:
            raise LeaseError("LEASE_CORRUPT", "lease schema mismatch")
        if not isinstance(data["attempt"], int) or data["attempt"] < 1:
            raise LeaseError("LEASE_CORRUPT", "lease attempt must be positive")
        if not isinstance(data["fence"], int) or data["fence"] < 1:
            raise LeaseError("LEASE_CORRUPT", "lease fence must be positive")
        for field in (
            "landing_object_id",
            "permit_id",
            "permit_digest",
            "owner",
            "acquired_at",
            "deadline",
            "status",
        ):
            if not isinstance(data[field], str) or not data[field]:
                raise LeaseError("LEASE_CORRUPT", f"lease {field} is invalid")
        return cls(
            landing_object_id=data["landing_object_id"],
            permit_id=data["permit_id"],
            permit_digest=data["permit_digest"],
            owner=data["owner"],
            attempt=data["attempt"],
            fence=data["fence"],
            acquired_at=data["acquired_at"],
            deadline=data["deadline"],
            status=data["status"],
        )


def _now(value: datetime | None) -> datetime:
    return (value or datetime.now(UTC)).astimezone(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError as exc:
        raise LeaseError("LEASE_CORRUPT", "lease timestamp is invalid") from exc


def landing_object_id_from_permit(permit: Mapping[str, Any]) -> str:
    """Derive the subject-only landing object id from a permit.

    Permit envelope fields (permit_id, nonce, expiry, epoch, revocation,
    ledger_seq, proofs) are excluded so reissue/freshness does not change the
    object identity.
    """

    from ..evidence.canonical import digest

    candidate = permit.get("candidate_tree_sha") or permit.get("result_tree_sha")
    evidence = permit.get("evidence_collection_digest") or permit.get("evidence_bundle_digest")
    subject = {
        "repo": permit.get("repo"),
        "base_sha": permit.get("base_sha"),
        "head_sha": permit.get("head_sha"),
        "head_tree_sha": permit.get("head_tree_sha"),
        "candidate_tree_sha": candidate,
        "policy_digest": permit.get("policy_digest"),
        "evidence_digest": evidence,
        "risk_class": permit.get("risk_class"),
    }
    if not all(isinstance(value, str) and value for value in subject.values()):
        raise LeaseError("INVALID_PERMIT", "permit lacks required subject fields")
    return digest(dict(subject))


class LeaseStore:
    """One JSON lease file per landing object, written atomically."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.directory = self.root / "leases"

    def _path(self, landing_object_id: str) -> Path:
        if not isinstance(landing_object_id, str) or not landing_object_id:
            raise LeaseError("INVALID_OBJECT", "landing_object_id is required")
        name = hashlib.sha256(landing_object_id.encode("utf-8")).hexdigest()
        return self.directory / f"{name}.json"

    def read(self, landing_object_id: str) -> Lease | None:
        path = self._path(landing_object_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            raise LeaseError("LEASE_CORRUPT", "lease is unreadable") from exc
        lease = Lease.from_dict(data)
        if lease.landing_object_id != landing_object_id:
            raise LeaseError("LEASE_CORRUPT", "lease object identity mismatch")
        return lease

    def write(self, lease: Lease) -> None:
        data = lease.to_dict()
        self.directory.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            dir=self.directory, prefix=".lease-", suffix=".json"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self._path(lease.landing_object_id))
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def acquire(
        self,
        *,
        landing_object_id: str,
        permit_id: str,
        permit_digest: str,
        permit_expires_at: datetime,
        owner: str,
        now: datetime | None = None,
        lease_seconds: int = 300,
    ) -> Lease:
        current = _now(now)
        expiry = permit_expires_at.astimezone(UTC)
        if not owner:
            raise LeaseError("INVALID_OWNER", "lease owner is required")
        if lease_seconds <= 0:
            raise LeaseError("INVALID_TTL", "lease_seconds must be positive")
        if current >= expiry:
            raise LeaseError("PERMIT_EXPIRED", "permit expiry has elapsed")
        existing = self.read(landing_object_id)
        if existing is not None and existing.status != "active":
            raise LeaseError("LEASE_NOT_ACTIVE", f"lease is {existing.status}")
        if existing is not None and current < _parse(existing.deadline):
            if existing.permit_digest != permit_digest and existing.permit_id == permit_id:
                raise LeaseError("LEASE_PERMIT_MISMATCH", "lease permit digest mismatch")
            if existing.owner != owner or existing.permit_id != permit_id:
                raise LeaseError("LEASE_EXISTS", "another owner holds the lease")
            return existing
        attempt = 1 if existing is None else existing.attempt + 1
        fence = 1 if existing is None else existing.fence + 1
        deadline = min(current + timedelta(seconds=lease_seconds), expiry)
        lease = Lease(
            landing_object_id=landing_object_id,
            permit_id=permit_id,
            permit_digest=permit_digest,
            owner=owner,
            attempt=attempt,
            fence=fence,
            acquired_at=_iso(current),
            deadline=_iso(deadline),
        )
        self.write(lease)
        return lease

    def takeover(
        self,
        *,
        landing_object_id: str,
        permit_id: str,
        permit_expires_at: datetime,
        owner: str,
        now: datetime | None = None,
        lease_seconds: int = 300,
    ) -> Lease:
        current = _now(now)
        existing = self.read(landing_object_id)
        if existing is None or existing.status != "active":
            raise LeaseError("NO_LEASE", "no active lease to take over")
        if existing.permit_id != permit_id:
            raise LeaseError("LEASE_PERMIT_MISMATCH", "lease belongs to another permit")
        if current < _parse(existing.deadline):
            raise LeaseError("LEASE_NOT_EXPIRED", "lease deadline has not passed")
        if current >= permit_expires_at.astimezone(UTC):
            raise LeaseError("PERMIT_EXPIRED", "permit expiry has elapsed")
        if not owner:
            raise LeaseError("INVALID_OWNER", "lease owner is required")
        if lease_seconds <= 0:
            raise LeaseError("INVALID_TTL", "lease_seconds must be positive")
        deadline = min(current + timedelta(seconds=lease_seconds), permit_expires_at.astimezone(UTC))
        lease = Lease(
            landing_object_id=landing_object_id,
            permit_id=permit_id,
            permit_digest=existing.permit_digest,
            owner=owner,
            attempt=existing.attempt + 1,
            fence=existing.fence + 1,
            acquired_at=_iso(current),
            deadline=_iso(deadline),
        )
        self.write(lease)
        return lease

    def check(
        self,
        *,
        landing_object_id: str,
        owner: str,
        fence: int,
        now: datetime | None = None,
    ) -> Lease:
        current = _now(now)
        lease = self.read(landing_object_id)
        if lease is None or lease.status != "active":
            raise LeaseError("NO_LEASE", "no active lease")
        if lease.owner != owner or lease.fence != fence:
            raise LeaseError("STALE_FENCE", "lease owner/fence does not match")
        if current > _parse(lease.deadline):
            raise LeaseError("LEASE_EXPIRED", "lease deadline has passed")
        return lease

    def release(self, landing_object_id: str, *, status: str) -> Lease:
        lease = self.read(landing_object_id)
        if lease is None:
            raise LeaseError("NO_LEASE", "no lease to update")
        if status not in {"consumed", "abandoned", "expired"}:
            raise LeaseError("INVALID_STATUS", "lease status is not terminal")
        updated = Lease(
            landing_object_id=lease.landing_object_id,
            permit_id=lease.permit_id,
            permit_digest=lease.permit_digest,
            owner=lease.owner,
            attempt=lease.attempt,
            fence=lease.fence,
            acquired_at=lease.acquired_at,
            deadline=lease.deadline,
            status=status,
        )
        self.write(updated)
        return updated


__all__ = [
    "LEASE_SCHEMA",
    "Lease",
    "LeaseError",
    "LeaseStore",
    "landing_object_id_from_permit",
]
