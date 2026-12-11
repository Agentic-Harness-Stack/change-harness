"""Durable SQLite publication request intake.

This store is intentionally separate from the control-plane read-model schema.
It gives publisher/merger workers one small, idempotent, tenant-scoped queue
without inventing merge authority or adding a new migration to the main Store.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from pathlib import Path

from . import PublicationRequest, PublicationRequestError

_TABLE = "publication_requests"
_IDENTITY_FIELDS = (
    "provider",
    "repo",
    "change_id",
    "base_sha",
    "head_sha",
    "tree_sha",
    "policy_digest",
    "evidence_digest",
    "permit_digest",
    "check_name",
)
_STATES = frozenset({"pending", "published", "failed"})


class SQLitePublicationRequestStore:
    """A durable, tenant-scoped publication queue."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(
            str(self.path), timeout=5.0, isolation_level=None
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA journal_mode = WAL")
        self._connection.execute("PRAGMA busy_timeout = 5000")
        self._connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {_TABLE} (
                tenant_id TEXT NOT NULL,
                delivery_id TEXT NOT NULL,
                provider TEXT NOT NULL,
                repo TEXT NOT NULL,
                change_id TEXT NOT NULL,
                base_sha TEXT NOT NULL,
                head_sha TEXT NOT NULL,
                tree_sha TEXT NOT NULL,
                policy_digest TEXT NOT NULL,
                evidence_digest TEXT NOT NULL,
                permit_digest TEXT NOT NULL,
                check_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                state TEXT NOT NULL,
                PRIMARY KEY (tenant_id, delivery_id)
            )
            """
        )
        self._connection.execute(
            f"CREATE INDEX IF NOT EXISTS {_TABLE}_pending_idx "
            f"ON {_TABLE}(tenant_id, state, created_at)"
        )
        if str(path) != ":memory:":
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass

    def close(self) -> None:
        self._connection.close()

    def _row(self, row: sqlite3.Row) -> PublicationRequest:
        return PublicationRequest(
            tenant_id=row["tenant_id"],
            provider=row["provider"],
            repo=row["repo"],
            change_id=row["change_id"],
            base_sha=row["base_sha"],
            head_sha=row["head_sha"],
            tree_sha=row["tree_sha"],
            policy_digest=row["policy_digest"],
            delivery_id=row["delivery_id"],
            evidence_digest=row["evidence_digest"],
            permit_digest=row["permit_digest"],
            check_name=row["check_name"],
            created_at=row["created_at"],
            state=row["state"],
        )

    def submit(self, request: PublicationRequest) -> PublicationRequest:
        if not isinstance(request, PublicationRequest):
            raise PublicationRequestError("request must be a PublicationRequest")
        existing = self.get(request.tenant_id, request.delivery_id)
        if existing is not None:
            if any(
                getattr(existing, field) != getattr(request, field)
                for field in _IDENTITY_FIELDS
            ):
                raise PublicationRequestError(
                    "delivery_id was reused with a different request"
                )
            return existing
        created_at = request.created_at
        if not isinstance(created_at, datetime):
            raise PublicationRequestError("created_at must be a datetime")
        try:
            self._connection.execute(
                f"""
                INSERT INTO {_TABLE} (
                    tenant_id, delivery_id, provider, repo, change_id,
                    base_sha, head_sha, tree_sha, policy_digest,
                    evidence_digest, permit_digest, check_name, created_at, state
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request.tenant_id,
                    request.delivery_id,
                    request.provider,
                    request.repo,
                    request.change_id,
                    request.base_sha,
                    request.head_sha,
                    request.tree_sha,
                    request.policy_digest,
                    request.evidence_digest,
                    request.permit_digest,
                    request.check_name,
                    created_at.isoformat(),
                    request.state,
                ),
            )
        except sqlite3.IntegrityError:
            existing = self.get(request.tenant_id, request.delivery_id)
            if existing is None:
                raise PublicationRequestError(
                    "publication request could not be stored"
                ) from None
            return existing
        except sqlite3.Error as exc:
            raise PublicationRequestError(
                f"publication request store failed: {exc}"
            ) from None
        return request

    def get(self, tenant_id: str, delivery_id: str) -> PublicationRequest | None:
        row = self._connection.execute(
            f"SELECT * FROM {_TABLE} WHERE tenant_id = ? AND delivery_id = ?",
            (str(tenant_id), str(delivery_id)),
        ).fetchone()
        return None if row is None else self._row(row)

    def mark(
        self, tenant_id: str, delivery_id: str, state: str
    ) -> PublicationRequest:
        state = str(state).casefold()
        if state not in _STATES:
            raise PublicationRequestError(
                "state must be pending, published, or failed"
            )
        existing = self.get(tenant_id, delivery_id)
        if existing is None:
            raise PublicationRequestError("publication request is not found")
        self._connection.execute(
            f"UPDATE {_TABLE} SET state = ? WHERE tenant_id = ? AND delivery_id = ?",
            (state, str(tenant_id), str(delivery_id)),
        )
        updated = self.get(tenant_id, delivery_id)
        if updated is None:
            raise PublicationRequestError("publication request disappeared")
        return updated

    def pending(self, tenant_id: str) -> tuple[PublicationRequest, ...]:
        rows = self._connection.execute(
            f"SELECT * FROM {_TABLE} "
            "WHERE tenant_id = ? AND state = 'pending' "
            "ORDER BY created_at, delivery_id",
            (str(tenant_id),),
        ).fetchall()
        return tuple(self._row(row) for row in rows)
