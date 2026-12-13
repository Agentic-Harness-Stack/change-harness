"""SQLite persistence for the single-tenant control plane.

The store is deliberately small and self-contained: it persists tenant and
repository bindings, configuration snapshots, the evidence *index* (metadata
and digests, never evidence bodies), a per-tenant hash-chained audit log, and
optional single-use OAuth/session state.  It performs no network I/O and can
be used from more than one thread or process.

Security properties:

* every tenant-owned query carries an explicit ``tenant_id`` predicate;
* the database path is confined to a storage root, rejects symlink components
  and absolute/``..`` escapes, and is opened with WAL, a busy timeout, and
  foreign keys enabled;
* configuration, evidence metadata, and audit fields reject secret-shaped
  names and values, and session/OAuth tokens are persisted only as SHA-256
  hashes;
* initialization verifies the schema version and required columns and fails
  closed on a corrupt or foreign database instead of creating tables over it;
* the audit chain is per tenant, append-only in normal operation, and
  verification recomputes every digest.  Retention may prune a complete
  prefix but records an anchor so later events still chain and verify.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .. import audit as audit_module
from ..auth import OAuthStateBackend, SessionBackend

OAuthStateStoreBackend = OAuthStateBackend
OAuthStateStoreBackendProtocol = OAuthStateBackend
OAuthStateStoreProtocol = OAuthStateBackend
StateStoreBackend = OAuthStateBackend
StateBackend = OAuthStateBackend
SessionStoreBackend = SessionBackend
SessionStoreBackendProtocol = SessionBackend
SessionStoreProtocol = SessionBackend
SessionBackendProtocol = SessionBackend

SCHEMA_VERSION = 2
SCHEMA_NAME = "change-harness/control-plane-store/v0.1"
EXPORT_SCHEMA = "change-harness/control-plane-store-export/v0.1"
APPLICATION_ID = 0x43485053  # "CHPS"
DEFAULT_BUSY_TIMEOUT_MS = 5_000
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_TEXT_LENGTH = 65_536

KNOWN_PROVIDERS = frozenset({"github", "gitlab", "gerrit"})
TENANT_STATUSES = frozenset({"active", "suspended", "disabled"})

_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}\Z")
_REF_DIGEST_RE = re.compile(r"(?:sha256:)?[0-9a-f]{40,64}\Z")
_TENANT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}\Z")
_TARGET_RE = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_TOKEN_VALUE_RE = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|glpat-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})"
)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_FORBIDDEN_KEYS = frozenset(
    {
        "authorization",
        "body",
        "client_secret",
        "cookie",
        "cookies",
        "csrf",
        "csrf_token",
        "headers",
        "id_token",
        "jwt",
        "passphrase",
        "password",
        "payload",
        "private_key",
        "raw",
        "raw_body",
        "refresh_token",
        "secret",
        "secrets",
        "token",
        "tokens",
        "webhook_secret",
    }
)
_FORBIDDEN_KEY_MARKERS = (
    "access_token",
    "app_jwt",
    "client_secret",
    "id_token",
    "passphrase",
    "password",
    "private_key",
    "refresh_token",
    "webhook_secret",
)
_SAFE_KEY_SUFFIXES = ("_digest", "_hash", "_id", "_ref")

_EVENT_KEYS = frozenset(
    {
        "actor",
        "action",
        "digest",
        "prev",
        "prev_digest",
        "result",
        "schema",
        "seq",
        "target",
        "tenant",
        "tenant_id",
        "timestamp",
    }
)
_REQUIRED_EVENT_FIELDS = ("actor", "action", "target", "result")

_REQUIRED_TABLES: dict[str, frozenset[str]] = {
    "schema_meta": frozenset({"key", "value"}),
    "tenants": frozenset(
        {
            "tenant_id",
            "display_name",
            "provider",
            "status",
            "created_at",
            "updated_at",
        }
    ),
    "repo_bindings": frozenset(
        {
            "tenant_id",
            "provider",
            "repo_id",
            "default_branch",
            "policy_digest",
            "created_at",
            "updated_at",
        }
    ),
    "config_snapshots": frozenset(
        {"tenant_id", "version", "digest", "document_json", "actor", "created_at"}
    ),
    "evidence_refs": frozenset(
        {
            "tenant_id",
            "digest",
            "subject_json",
            "provider",
            "repo_id",
            "base_digest",
            "head_digest",
            "result_digest",
            "signer",
            "media_type",
            "size_bytes",
            "object_uri",
            "expires_at",
            "created_at",
        }
    ),
    "audit_events": frozenset(
        {
            "tenant_id",
            "seq",
            "timestamp",
            "actor",
            "action",
            "target",
            "result",
            "prev",
            "digest",
            "schema",
        }
    ),
    "audit_anchors": frozenset({"tenant_id", "seq", "digest", "pruned_at"}),
    "audit_heads": frozenset({"tenant_id", "seq", "digest", "updated_at"}),
    "oauth_states": frozenset(
        {
            "state_hash",
            "tenant_id",
            "provider",
            "created_at",
            "expires_at",
            "consumed_at",
            "payload_json",
        }
    ),
    "sessions": frozenset(
        {
            "session_hash",
            "tenant_id",
            "operator_id",
            "repo_id",
            "issued_at",
            "idle_expires_at",
            "absolute_expires_at",
            "csrf_hash",
            "revoked_at",
        }
    ),
}

_CREATE_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS schema_meta (
        key TEXT PRIMARY KEY NOT NULL,
        value TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tenants (
        tenant_id TEXT PRIMARY KEY NOT NULL,
        display_name TEXT NOT NULL,
        provider TEXT,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS repo_bindings (
        tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
        provider TEXT NOT NULL,
        repo_id TEXT NOT NULL,
        default_branch TEXT,
        policy_digest TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (tenant_id, provider, repo_id),
        UNIQUE (provider, repo_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS config_snapshots (
        tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
        version INTEGER NOT NULL CHECK (version >= 1),
        digest TEXT NOT NULL,
        document_json TEXT NOT NULL,
        actor TEXT,
        created_at TEXT NOT NULL,
        PRIMARY KEY (tenant_id, version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS evidence_refs (
        tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
        digest TEXT NOT NULL,
        subject_json TEXT NOT NULL,
        provider TEXT,
        repo_id TEXT,
        base_digest TEXT,
        head_digest TEXT,
        result_digest TEXT,
        signer TEXT,
        media_type TEXT,
        size_bytes INTEGER,
        object_uri TEXT,
        expires_at TEXT,
        created_at TEXT NOT NULL,
        PRIMARY KEY (tenant_id, digest)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_events (
        tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
        seq INTEGER NOT NULL CHECK (seq >= 1),
        timestamp TEXT NOT NULL,
        actor TEXT NOT NULL,
        action TEXT NOT NULL,
        target TEXT NOT NULL,
        result TEXT NOT NULL,
        prev TEXT NOT NULL,
        digest TEXT NOT NULL,
        schema TEXT NOT NULL,
        PRIMARY KEY (tenant_id, seq),
        UNIQUE (tenant_id, digest)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_anchors (
        tenant_id TEXT PRIMARY KEY NOT NULL
            REFERENCES tenants(tenant_id) ON DELETE CASCADE,
        seq INTEGER NOT NULL CHECK (seq >= 0),
        digest TEXT NOT NULL,
        pruned_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_heads (
        tenant_id TEXT PRIMARY KEY NOT NULL
            REFERENCES tenants(tenant_id) ON DELETE CASCADE,
        seq INTEGER NOT NULL CHECK (seq >= 1),
        digest TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS oauth_states (
        state_hash TEXT PRIMARY KEY NOT NULL,
        tenant_id TEXT,
        provider TEXT,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        consumed_at TEXT,
        payload_json TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        session_hash TEXT PRIMARY KEY NOT NULL,
        tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
        operator_id TEXT,
        repo_id TEXT,
        issued_at TEXT NOT NULL,
        idle_expires_at TEXT NOT NULL,
        absolute_expires_at TEXT NOT NULL,
        csrf_hash TEXT,
        revoked_at TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS repo_bindings_tenant_idx "
    "ON repo_bindings(tenant_id, provider, repo_id)",
    "CREATE INDEX IF NOT EXISTS config_snapshots_tenant_idx "
    "ON config_snapshots(tenant_id, version)",
    "CREATE INDEX IF NOT EXISTS evidence_refs_tenant_idx "
    "ON evidence_refs(tenant_id, created_at, digest)",
    "CREATE INDEX IF NOT EXISTS evidence_refs_subject_idx "
    "ON evidence_refs(tenant_id, provider, repo_id, head_digest)",
    "CREATE INDEX IF NOT EXISTS audit_events_tenant_idx "
    "ON audit_events(tenant_id, timestamp, seq)",
    "CREATE INDEX IF NOT EXISTS oauth_states_expiry_idx "
    "ON oauth_states(expires_at)",
    "CREATE INDEX IF NOT EXISTS sessions_tenant_idx "
    "ON sessions(tenant_id, absolute_expires_at)",
)


class StoreError(RuntimeError):
    """Base class for control-plane persistence failures."""


class StorePathError(StoreError, ValueError):
    """A database or object path is unsafe or escapes its storage root."""


class StoreValidationError(StoreError, ValueError):
    """Caller input is malformed or contains forbidden secret material."""


class StoreConflictError(StoreError, ValueError):
    """A binding or content-addressed record conflicts with stored state."""


class StoreMismatchError(StoreError):
    """A read was requested outside the configured tenant/repository scope."""


class StoreSchemaError(StoreError):
    """The database schema is unknown, newer, or missing required parts."""


class StoreCorruptError(StoreError):
    """The database is not a usable control-plane store."""


class StoreClosedError(StoreError):
    """The store has already been closed."""


class Record(dict[str, Any]):
    """A JSON-like row that also supports attribute access."""

    _ALIASES = {
        "base_digest": "base",
        "head_digest": "head",
        "result_digest": "result",
        "tenant": "tenant_id",
    }

    def __getitem__(self, key: str) -> Any:
        if not super().__contains__(key) and key in self._ALIASES:
            key = self._ALIASES[key]
        return super().__getitem__(key)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key: object) -> bool:
        if isinstance(key, str) and key in self._ALIASES:
            if super().__contains__(self._ALIASES[key]):
                return True
        return super().__contains__(key)

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


def _now(clock: Callable[[], object] | None) -> str:
    value: object = datetime.now(UTC) if clock is None else clock()
    return _timestamp(value)


def _timestamp(value: object) -> str:
    if isinstance(value, datetime):
        moment = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    elif isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise StoreValidationError("timestamp is invalid") from None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
    elif isinstance(value, bool):
        raise StoreValidationError("timestamp is invalid")
    elif isinstance(value, (int, float)):
        if value != value or value in (float("inf"), float("-inf")):
            raise StoreValidationError("timestamp is invalid")
        moment = datetime.fromtimestamp(value, UTC)
    else:
        raise StoreValidationError("timestamp is invalid")
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _validate_text(value: object, label: str, *, max_length: int = 512) -> str:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise StoreValidationError(f"{label} is invalid")
    if len(value) > max_length:
        raise StoreValidationError(f"{label} is too long")
    if "\n" in value or "\r" in value or "\x00" in value:
        raise StoreValidationError(f"{label} is invalid")
    if _CONTROL_RE.search(value):
        raise StoreValidationError(f"{label} is invalid")
    return value


def _validate_tenant(tenant_id: object) -> str:
    if not isinstance(tenant_id, str) or _TENANT_RE.fullmatch(tenant_id) is None:
        raise StoreValidationError("tenant_id is invalid")
    return tenant_id


def _validate_provider(provider: object) -> str:
    if not isinstance(provider, str):
        raise StoreValidationError("provider is invalid")
    normalized = provider.strip().casefold()
    if normalized not in KNOWN_PROVIDERS:
        raise StoreValidationError("provider is not supported")
    return normalized


def _validate_target(value: object, label: str) -> str:
    text = _validate_text(value, label, max_length=512)
    if any(character in "*?" for character in text):
        raise StoreValidationError(f"{label} must not contain a wildcard")
    if "\\" in text or text.startswith("/") or text.endswith("/") or "//" in text:
        raise StoreValidationError(f"{label} is invalid")
    if any(segment in {".", ".."} for segment in text.split("/")):
        raise StoreValidationError(f"{label} is invalid")
    if _TARGET_RE.fullmatch(text) is None:
        raise StoreValidationError(f"{label} is invalid")
    return text


def _validate_digest(value: object, label: str = "digest") -> str:
    if not isinstance(value, str) or _DIGEST_RE.fullmatch(value) is None:
        raise StoreValidationError(f"{label} must be a sha256 digest")
    return value


def _optional_digest(value: object, label: str) -> str | None:
    if value is None:
        return None
    return _validate_digest(value, label)


def _validate_ref_digest(value: object, label: str) -> str:
    if not isinstance(value, str) or _REF_DIGEST_RE.fullmatch(value) is None:
        raise StoreValidationError(f"{label} must be a hex digest")
    return value


def _optional_ref_digest(value: object, label: str) -> str | None:
    if value is None:
        return None
    return _validate_ref_digest(value, label)


def _check_secret_key(key: str) -> None:
    normalized = key.strip().casefold().replace("-", "_")
    if normalized.endswith(_SAFE_KEY_SUFFIXES):
        return
    if normalized in _FORBIDDEN_KEYS:
        raise StoreValidationError(f"field {key!r} must not be stored")
    if any(marker in normalized for marker in _FORBIDDEN_KEY_MARKERS):
        raise StoreValidationError(f"field {key!r} must not be stored")
    if any(
        marker in normalized
        for marker in ("token", "secret", "password", "passphrase", "private_key")
    ):
        raise StoreValidationError(f"field {key!r} must not be stored")
    parts = set(normalized.split("_"))
    if parts & {"body", "cookie", "cookies", "headers", "payload", "raw"}:
        raise StoreValidationError(f"field {key!r} must not be stored")
    if normalized in {
        "access_key",
        "api_key",
        "app_key",
        "secret_key",
        "signing_key",
    }:
        raise StoreValidationError(f"field {key!r} must not be stored")


def _check_secret_value(value: str) -> None:
    if _PRIVATE_KEY_RE.search(value):
        raise StoreValidationError("private key material must not be stored")
    if _TOKEN_VALUE_RE.search(value):
        raise StoreValidationError("token-like values must not be stored")


def _assert_json_safe(value: object, label: str) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise StoreValidationError(f"{label} keys must be strings")
            _check_secret_key(key)
            _assert_json_safe(item, label)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _assert_json_safe(item, label)
        return
    if isinstance(value, str):
        if len(value) > MAX_TEXT_LENGTH:
            raise StoreValidationError(f"{label} contains an oversized value")
        if "\x00" in value:
            raise StoreValidationError(f"{label} contains a NUL byte")
        _check_secret_value(value)
        return
    if value is None or isinstance(value, (bool, int, float)):
        return
    raise StoreValidationError(f"{label} contains a non-JSON value")


def _canonical_json(value: object, label: str) -> str:
    _assert_json_safe(value, label)
    try:
        data = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        raise StoreValidationError(f"{label} is not valid JSON") from None
    if len(data) > MAX_JSON_BYTES:
        raise StoreValidationError(f"{label} is too large")
    return data.decode("utf-8")


def _load_json(text: object, label: str) -> object:
    if not isinstance(text, str):
        raise StoreCorruptError(f"stored {label} is invalid")
    try:
        return json.loads(text)
    except ValueError:
        raise StoreCorruptError(f"stored {label} is invalid") from None


def _hash_token(value: object, label: str) -> str:
    text = _validate_text(value, label, max_length=4096)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _reject_symlinks(path: Path, *, stop: Path | None = None) -> None:
    chain: list[Path] = []
    current = path
    while True:
        chain.append(current)
        if stop is not None and current == stop:
            break
        if current.parent == current:
            break
        current = current.parent
    for component in reversed(chain):
        try:
            if component.is_symlink():
                raise StorePathError("store paths must not use symlinks")
        except OSError:
            raise StorePathError("store path cannot be inspected") from None


def _resolve_store_path(
    path: str | os.PathLike[str],
    root: str | os.PathLike[str] | None,
) -> tuple[str, Path]:
    try:
        raw = os.fspath(path)
    except TypeError:
        raise StorePathError("store path is invalid") from None
    if not isinstance(raw, str) or not raw:
        raise StorePathError("store path is invalid")
    if raw == ":memory:":
        base = Path(os.path.abspath(os.fspath(root) if root is not None else "."))
        return ":memory:", base
    if "\x00" in raw:
        raise StorePathError("store path is invalid")

    candidate = Path(raw)
    if root is None:
        candidate = Path(os.path.abspath(candidate))
        root_path = candidate.parent
        _reject_symlinks(candidate)
    else:
        root_path = Path(os.path.abspath(os.fspath(root)))
        if candidate.is_absolute():
            candidate = Path(os.path.abspath(candidate))
        else:
            candidate = Path(os.path.abspath(root_path / candidate))
        _reject_symlinks(root_path)
        try:
            candidate.relative_to(root_path)
        except ValueError:
            raise StorePathError("store path escapes the configured root") from None
        _reject_symlinks(candidate, stop=root_path)

    if candidate.exists() and candidate.is_dir():
        raise StorePathError("store path must be a file, not a directory")
    return str(candidate), root_path


def validate_store_path(
    path: str | os.PathLike[str],
    *,
    root: str | os.PathLike[str] | None = None,
) -> None:
    """Validate a store path without creating a directory or opening SQLite."""

    _resolve_store_path(path, root)


def _check_table_columns(connection: sqlite3.Connection) -> None:
    tables = {
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    missing_tables = sorted(set(_REQUIRED_TABLES) - tables)
    if missing_tables:
        raise StoreSchemaError("store schema is missing required tables")
    for table, required in _REQUIRED_TABLES.items():
        columns = {
            str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})")
        }
        if not required.issubset(columns):
            raise StoreSchemaError(f"store table {table!r} is malformed")


class Store:
    """A single-tenant SQLite persistence store."""

    SCHEMA_VERSION = SCHEMA_VERSION
    SCHEMA_NAME = SCHEMA_NAME

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        root: str | os.PathLike[str] | None = None,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        clock: Callable[[], object] | None = None,
        create: bool = True,
    ) -> None:
        if isinstance(busy_timeout_ms, bool) or not isinstance(busy_timeout_ms, int):
            raise StoreValidationError("busy_timeout_ms is invalid")
        if busy_timeout_ms < 0:
            raise StoreValidationError("busy_timeout_ms is invalid")
        self._path, self._root = _resolve_store_path(path, root)
        self._busy_timeout_ms = busy_timeout_ms
        self._clock = clock
        self._lock = threading.RLock()
        self._depth = 0
        self._closed = False
        self._connection: sqlite3.Connection | None = None
        self._open(create=create)

    @classmethod
    def open(cls, path: str | os.PathLike[str], **kwargs: Any) -> Store:
        return cls(path, **kwargs)

    @property
    def path(self) -> str:
        return self._path

    @property
    def root(self) -> Path:
        return self._root

    @property
    def schema_version(self) -> int:
        return SCHEMA_VERSION

    @property
    def closed(self) -> bool:
        return self._closed

    def ping(self) -> bool:
        """Return whether the open store answers a trivial read."""

        with self._lock:
            if self._closed or self._connection is None:
                return False
            try:
                row = self._connection.execute("SELECT 1").fetchone()
            except sqlite3.Error:
                return False
            return row is not None and int(row[0]) == 1

    def _open(self, *, create: bool) -> None:
        if not create and self._path != ":memory:" and not Path(self._path).exists():
            raise StorePathError("store database does not exist")
        if self._path != ":memory:":
            parent = Path(self._path).parent
            try:
                parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                raise StorePathError("store directory cannot be created") from None
            _reject_symlinks(parent)
        try:
            connection = sqlite3.connect(
                self._path,
                timeout=max(self._busy_timeout_ms, 1) / 1000.0,
                isolation_level=None,
                check_same_thread=False,
            )
        except sqlite3.OperationalError:
            raise StorePathError("store database cannot be opened") from None
        connection.row_factory = sqlite3.Row
        self._connection = connection
        try:
            self._configure(connection)
            self._initialize()
        except BaseException:
            connection.close()
            self._connection = None
            raise
        if self._path != ":memory:":
            try:
                os.chmod(self._path, 0o600)
            except OSError:
                pass

    def _configure(self, connection: sqlite3.Connection) -> None:
        try:
            connection.execute(f"PRAGMA busy_timeout = {self._busy_timeout_ms}")
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA synchronous = FULL")
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute("PRAGMA journal_mode = WAL")
        except sqlite3.DatabaseError:
            raise StoreCorruptError(
                "store database is corrupt or is not a SQLite database"
            ) from None

    def _connection_or_raise(self) -> sqlite3.Connection:
        if self._closed or self._connection is None:
            raise StoreClosedError("store is closed")
        return self._connection

    @contextmanager
    def _transaction(self, *, write: bool) -> Iterator[sqlite3.Connection]:
        with self._lock:
            connection = self._connection_or_raise()
            if self._depth:
                self._depth += 1
                try:
                    yield connection
                finally:
                    self._depth -= 1
                return
            statement = "BEGIN IMMEDIATE" if write else "BEGIN"
            deadline = time.monotonic() + max(self._busy_timeout_ms, 1) / 1000.0
            while True:
                try:
                    connection.execute(statement)
                    break
                except sqlite3.OperationalError as error:
                    if "locked" not in str(error).lower() or (
                        time.monotonic() >= deadline
                    ):
                        raise
                    time.sleep(0.01)
            self._depth = 1
            try:
                yield connection
            except BaseException:
                self._depth = 0
                try:
                    connection.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            else:
                self._depth = 0
                try:
                    connection.execute("COMMIT")
                except BaseException:
                    try:
                        connection.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    raise

    def _initialize(self) -> None:
        try:
            with self._transaction(write=True):
                connection = self._connection_or_raise()
                user_version = int(
                    connection.execute("PRAGMA user_version").fetchone()[0]
                )
                application_id = int(
                    connection.execute("PRAGMA application_id").fetchone()[0]
                )
                tables = {
                    str(row[0])
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }
                if not tables:
                    if user_version != 0 or application_id not in (
                        0,
                        APPLICATION_ID,
                    ):
                        raise StoreCorruptError(
                            "store database has an inconsistent header"
                        )
                    for statement in _CREATE_SCHEMA:
                        connection.execute(statement)
                    connection.execute(
                        "INSERT INTO schema_meta (key, value) VALUES (?, ?)",
                        ("schema_name", SCHEMA_NAME),
                    )
                    connection.execute(
                        "INSERT INTO schema_meta (key, value) VALUES (?, ?)",
                        ("schema_version", str(SCHEMA_VERSION)),
                    )
                else:
                    if "schema_meta" not in tables:
                        raise StoreSchemaError(
                            "database is not a control-plane store"
                        )
                    meta = {
                        str(row[0]): str(row[1])
                        for row in connection.execute(
                            "SELECT key, value FROM schema_meta"
                        )
                    }
                    if meta.get("schema_name") != SCHEMA_NAME:
                        raise StoreSchemaError("store schema name is unknown")
                    raw_version = meta.get("schema_version")
                    try:
                        version = int(str(raw_version))
                    except (TypeError, ValueError):
                        raise StoreSchemaError(
                            "store schema version is malformed"
                        ) from None
                    if version > SCHEMA_VERSION:
                        raise StoreSchemaError(
                            "store schema is newer than this runtime"
                        )
                    stored_version = version
                    if version == 1 and SCHEMA_VERSION >= 2:
                        columns = {
                            str(row[1])
                            for row in connection.execute(
                                "PRAGMA table_info(sessions)"
                            )
                        }
                        if "repo_id" not in columns:
                            connection.execute(
                                "ALTER TABLE sessions ADD COLUMN repo_id TEXT"
                            )
                        connection.execute(
                            "UPDATE schema_meta SET value = ? "
                            "WHERE key = 'schema_version'",
                            (str(SCHEMA_VERSION),),
                        )
                        version = SCHEMA_VERSION
                    if version != SCHEMA_VERSION:
                        raise StoreSchemaError(
                            "store schema version is unsupported"
                        )
                    if application_id not in (0, APPLICATION_ID):
                        raise StoreCorruptError(
                            "store database belongs to another application"
                        )
                    if int(
                        connection.execute("PRAGMA user_version").fetchone()[0]
                    ) not in (0, SCHEMA_VERSION, stored_version):
                        raise StoreSchemaError("store schema header is inconsistent")
                    _check_table_columns(connection)
                check = connection.execute("PRAGMA quick_check").fetchone()
                if check is None or str(check[0]).casefold() != "ok":
                    raise StoreCorruptError("store database failed integrity check")
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        except sqlite3.DatabaseError:
            raise StoreCorruptError(
                "store database is corrupt or malformed"
            ) from None

    def initialize(self) -> None:
        """Create or validate the schema; safe to call repeatedly."""

        with self._lock:
            self._connection_or_raise()
            self._initialize()

    migrate = initialize

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            connection = self._connection
            self._connection = None
            if connection is not None:
                try:
                    connection.execute("PRAGMA optimize")
                except sqlite3.Error:
                    pass
                connection.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def __repr__(self) -> str:
        state = "closed" if self._closed else "open"
        return f"Store(path={self._path!r}, state={state})"

    # ------------------------------------------------------------------
    # Paths
    # ------------------------------------------------------------------

    def storage_path(self, relative: str | os.PathLike[str]) -> Path:
        """Resolve a relative object key beneath the store root."""

        try:
            raw = os.fspath(relative)
        except TypeError:
            raise StorePathError("storage path is invalid") from None
        if not isinstance(raw, str) or not raw:
            raise StorePathError("storage path is invalid")
        if (
            "\x00" in raw
            or "\\" in raw
            or raw.startswith("/")
            or "://" in raw
            or "?" in raw
            or "#" in raw
        ):
            raise StorePathError("storage path must be a relative key")
        parts = Path(raw).parts
        if not parts or any(part in {"", ".", ".."} for part in parts):
            raise StorePathError("storage path escapes the configured root")
        candidate = Path(os.path.abspath(self._root / raw))
        try:
            candidate.relative_to(self._root)
        except ValueError:
            raise StorePathError("storage path escapes the configured root") from None
        _reject_symlinks(candidate, stop=self._root)
        return candidate

    def _validate_object_uri(self, value: object) -> str | None:
        if value is None:
            return None
        text = _validate_text(value, "object_uri", max_length=1024)
        _check_secret_value(text)
        self.storage_path(text)
        return text

    # ------------------------------------------------------------------
    # Tenants and repository bindings
    # ------------------------------------------------------------------

    def _ensure_tenant_row(
        self,
        connection: sqlite3.Connection,
        tenant_id: str,
        timestamp: str,
        provider: str | None = None,
    ) -> None:
        connection.execute(
            "INSERT INTO tenants "
            "(tenant_id, display_name, provider, status, created_at, updated_at) "
            "VALUES (?, '', ?, 'active', ?, ?) "
            "ON CONFLICT(tenant_id) DO UPDATE SET "
            "provider = COALESCE(tenants.provider, excluded.provider)",
            (tenant_id, provider, timestamp, timestamp),
        )

    def bind_tenant(
        self,
        tenant_id: str,
        *,
        display_name: str | None = None,
        provider: str | None = None,
        status: str | None = None,
        created_at: object | None = None,
        updated_at: object | None = None,
    ) -> Record:
        tenant = _validate_tenant(tenant_id)
        if display_name is not None:
            display_name = _validate_text(display_name, "display_name", max_length=200)
        normalized_provider = (
            None if provider is None else _validate_provider(provider)
        )
        if status is not None and status not in TENANT_STATUSES:
            raise StoreValidationError("tenant status is invalid")
        moment = _timestamp(created_at) if created_at is not None else _now(self._clock)
        updated = _timestamp(updated_at) if updated_at is not None else moment
        with self._transaction(write=True) as connection:
            row = connection.execute(
                "SELECT * FROM tenants WHERE tenant_id = ?", (tenant,)
            ).fetchone()
            if row is None:
                connection.execute(
                    "INSERT INTO tenants "
                    "(tenant_id, display_name, provider, status, created_at, "
                    "updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        tenant,
                        "" if display_name is None else display_name,
                        normalized_provider,
                        "active" if status is None else status,
                        moment,
                        updated,
                    ),
                )
            else:
                connection.execute(
                    "UPDATE tenants SET display_name = ?, provider = ?, "
                    "status = ?, updated_at = ? WHERE tenant_id = ?",
                    (
                        row["display_name"] if display_name is None else display_name,
                        row["provider"]
                        if normalized_provider is None
                        else normalized_provider,
                        row["status"] if status is None else status,
                        updated,
                        tenant,
                    ),
                )
            result = connection.execute(
                "SELECT * FROM tenants WHERE tenant_id = ?", (tenant,)
            ).fetchone()
        assert result is not None
        return Record(dict(result))

    ensure_tenant = bind_tenant

    def get_tenant(self, tenant_id: str) -> Record | None:
        tenant = _validate_tenant(tenant_id)
        with self._lock:
            connection = self._connection_or_raise()
            row = connection.execute(
                "SELECT * FROM tenants WHERE tenant_id = ?", (tenant,)
            ).fetchone()
        return None if row is None else Record(dict(row))

    def list_tenants(self) -> list[Record]:
        with self._lock:
            connection = self._connection_or_raise()
            rows = connection.execute(
                "SELECT * FROM tenants ORDER BY tenant_id"
            ).fetchall()
        return [Record(dict(row)) for row in rows]

    def bind_repo(
        self,
        tenant_id: str,
        provider: str,
        repo_id: str,
        *,
        default_branch: str | None = None,
        policy_digest: str | None = None,
        created_at: object | None = None,
        updated_at: object | None = None,
    ) -> Record:
        tenant = _validate_tenant(tenant_id)
        normalized = _validate_provider(provider)
        repo = _validate_target(repo_id, "repo_id")
        if default_branch is not None:
            default_branch = _validate_text(
                default_branch, "default_branch", max_length=255
            )
        policy = _optional_digest(policy_digest, "policy_digest")
        moment = _timestamp(created_at) if created_at is not None else _now(self._clock)
        updated = _timestamp(updated_at) if updated_at is not None else moment
        with self._transaction(write=True) as connection:
            self._ensure_tenant_row(connection, tenant, moment, normalized)
            conflict = connection.execute(
                "SELECT tenant_id FROM repo_bindings "
                "WHERE provider = ? AND repo_id = ? AND tenant_id <> ?",
                (normalized, repo, tenant),
            ).fetchone()
            if conflict is not None:
                raise StoreConflictError(
                    "repository is already bound to another tenant"
                )
            row = connection.execute(
                "SELECT * FROM repo_bindings WHERE tenant_id = ? "
                "AND provider = ? AND repo_id = ?",
                (tenant, normalized, repo),
            ).fetchone()
            if row is None:
                connection.execute(
                    "INSERT INTO repo_bindings "
                    "(tenant_id, provider, repo_id, default_branch, "
                    "policy_digest, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        tenant,
                        normalized,
                        repo,
                        default_branch,
                        policy,
                        moment,
                        updated,
                    ),
                )
            else:
                connection.execute(
                    "UPDATE repo_bindings SET default_branch = ?, "
                    "policy_digest = ?, updated_at = ? "
                    "WHERE tenant_id = ? AND provider = ? AND repo_id = ?",
                    (
                        row["default_branch"]
                        if default_branch is None
                        else default_branch,
                        row["policy_digest"] if policy is None else policy,
                        updated,
                        tenant,
                        normalized,
                        repo,
                    ),
                )
            result = connection.execute(
                "SELECT * FROM repo_bindings WHERE tenant_id = ? "
                "AND provider = ? AND repo_id = ?",
                (tenant, normalized, repo),
            ).fetchone()
        assert result is not None
        return Record(dict(result))

    bind_repository = bind_repo

    def get_repo(self, tenant_id: str, provider: str, repo_id: str) -> Record | None:
        tenant = _validate_tenant(tenant_id)
        normalized = _validate_provider(provider)
        repo = _validate_target(repo_id, "repo_id")
        with self._lock:
            connection = self._connection_or_raise()
            row = connection.execute(
                "SELECT * FROM repo_bindings WHERE tenant_id = ? "
                "AND provider = ? AND repo_id = ?",
                (tenant, normalized, repo),
            ).fetchone()
        return None if row is None else Record(dict(row))

    get_repository = get_repo

    def list_repos(
        self, tenant_id: str, *, provider: str | None = None
    ) -> list[Record]:
        tenant = _validate_tenant(tenant_id)
        parameters: list[object] = [tenant]
        clause = "WHERE tenant_id = ?"
        if provider is not None:
            clause += " AND provider = ?"
            parameters.append(_validate_provider(provider))
        with self._lock:
            connection = self._connection_or_raise()
            rows = connection.execute(
                "SELECT * FROM repo_bindings "
                f"{clause} ORDER BY provider, repo_id",
                parameters,
            ).fetchall()
        return [Record(dict(row)) for row in rows]

    list_repositories = list_repos

    def unbind_repo(self, tenant_id: str, provider: str, repo_id: str) -> bool:
        tenant = _validate_tenant(tenant_id)
        normalized = _validate_provider(provider)
        repo = _validate_target(repo_id, "repo_id")
        with self._transaction(write=True) as connection:
            cursor = connection.execute(
                "DELETE FROM repo_bindings WHERE tenant_id = ? "
                "AND provider = ? AND repo_id = ?",
                (tenant, normalized, repo),
            )
            return cursor.rowcount > 0

    unbind_repository = unbind_repo

    # ------------------------------------------------------------------
    # Configuration snapshots
    # ------------------------------------------------------------------

    def save_config_snapshot(
        self,
        tenant_id: str,
        config: Mapping[str, object] | None = None,
        *,
        document: Mapping[str, object] | None = None,
        actor: str | None = None,
        created_at: object | None = None,
    ) -> Record:
        tenant = _validate_tenant(tenant_id)
        if document is not None:
            if config is not None:
                raise StoreValidationError("config and document are mutually exclusive")
            config = document
        if not isinstance(config, Mapping):
            raise StoreValidationError("config must be a JSON object")
        document = dict(config)
        text = _canonical_json(document, "config")
        digest = "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
        if actor is not None:
            actor = _validate_text(actor, "actor", max_length=256)
        moment = _timestamp(created_at) if created_at is not None else _now(self._clock)
        with self._transaction(write=True) as connection:
            self._ensure_tenant_row(connection, tenant, moment)
            latest = connection.execute(
                "SELECT * FROM config_snapshots WHERE tenant_id = ? "
                "ORDER BY version DESC LIMIT 1",
                (tenant,),
            ).fetchone()
            if latest is not None and latest["digest"] == digest:
                return self._config_record(latest)
            version = 1 if latest is None else int(latest["version"]) + 1
            connection.execute(
                "INSERT INTO config_snapshots "
                "(tenant_id, version, digest, document_json, actor, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (tenant, version, digest, text, actor, moment),
            )
            row = connection.execute(
                "SELECT * FROM config_snapshots WHERE tenant_id = ? AND version = ?",
                (tenant, version),
            ).fetchone()
        assert row is not None
        return self._config_record(row)

    save_config = save_config_snapshot

    @staticmethod
    def _config_record(row: sqlite3.Row) -> Record:
        return Record(
            {
                "tenant_id": row["tenant_id"],
                "version": int(row["version"]),
                "digest": row["digest"],
                "config": _load_json(row["document_json"], "config"),
                "actor": row["actor"],
                "created_at": row["created_at"],
            }
        )

    def get_config_snapshot(
        self, tenant_id: str, version: int | None = None
    ) -> Record | None:
        tenant = _validate_tenant(tenant_id)
        if version is not None and (
            isinstance(version, bool) or not isinstance(version, int) or version < 1
        ):
            raise StoreValidationError("version is invalid")
        with self._lock:
            connection = self._connection_or_raise()
            if version is None:
                row = connection.execute(
                    "SELECT * FROM config_snapshots WHERE tenant_id = ? "
                    "ORDER BY version DESC LIMIT 1",
                    (tenant,),
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT * FROM config_snapshots WHERE tenant_id = ? "
                    "AND version = ?",
                    (tenant, version),
                ).fetchone()
        return None if row is None else self._config_record(row)

    get_config = get_config_snapshot

    def list_config_snapshots(
        self, tenant_id: str, *, limit: int | None = None
    ) -> list[Record]:
        tenant = _validate_tenant(tenant_id)
        limit_clause = ""
        parameters: list[object] = [tenant]
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
                raise StoreValidationError("limit is invalid")
            limit_clause = " LIMIT ?"
            parameters.append(limit)
        with self._lock:
            connection = self._connection_or_raise()
            rows = connection.execute(
                "SELECT * FROM config_snapshots WHERE tenant_id = ? "
                f"ORDER BY version{limit_clause}",
                parameters,
            ).fetchall()
        return [self._config_record(row) for row in rows]

    # ------------------------------------------------------------------
    # Evidence index
    # ------------------------------------------------------------------

    def save_evidence(
        self,
        tenant_id: str,
        digest: str,
        *,
        subject: object | None = None,
        metadata: object | None = None,
        provider: str | None = None,
        repo_id: str | None = None,
        repo: str | None = None,
        repository: str | None = None,
        base: str | None = None,
        head: str | None = None,
        result: str | None = None,
        base_digest: str | None = None,
        head_digest: str | None = None,
        result_digest: str | None = None,
        signer: str | None = None,
        signer_key_id: str | None = None,
        media_type: str | None = None,
        size_bytes: int | None = None,
        object_uri: str | None = None,
        object_key: str | None = None,
        expires_at: object | None = None,
        expires: object | None = None,
        created_at: object | None = None,
    ) -> Record:
        tenant = _validate_tenant(tenant_id)
        evidence_digest = _validate_digest(digest)
        if metadata is not None:
            if subject is not None:
                raise StoreValidationError("subject and metadata are mutually exclusive")
            subject = metadata
        if subject is None:
            subject = {}
        subject_text = _canonical_json(subject, "evidence subject")
        for alias, value, current in (
            ("base_digest", base_digest, base),
            ("head_digest", head_digest, head),
            ("result_digest", result_digest, result),
        ):
            if value is not None:
                if current is not None and current != value:
                    raise StoreValidationError(
                        f"{alias} disagrees with its canonical field"
                    )
                if alias == "base_digest":
                    base = value
                elif alias == "head_digest":
                    head = value
                else:
                    result = value
        if signer_key_id is not None:
            if signer is not None and signer != signer_key_id:
                raise StoreValidationError(
                    "signer and signer_key_id disagree"
                )
            signer = signer_key_id
        for alias, value in (("repo", repo), ("repository", repository)):
            if value is None:
                continue
            if repo_id is not None and repo_id != value:
                raise StoreValidationError(
                    f"repo_id and {alias} disagree"
                )
            repo_id = value
        if object_key is not None:
            if object_uri is not None and object_uri != object_key:
                raise StoreValidationError("object_uri and object_key disagree")
            object_uri = object_key
        if expires is not None:
            if expires_at is not None and expires_at != expires:
                raise StoreValidationError("expires_at and expires disagree")
            expires_at = expires
        normalized_provider = (
            None if provider is None else _validate_provider(provider)
        )
        normalized_repo = (
            None if repo_id is None else _validate_target(repo_id, "repo_id")
        )
        base_value = _optional_ref_digest(base, "base")
        head_value = _optional_ref_digest(head, "head")
        result_value = _optional_ref_digest(result, "result")
        if signer is not None:
            signer = _validate_text(signer, "signer", max_length=256)
        if media_type is not None:
            media_type = _validate_text(media_type, "media_type", max_length=128)
        if size_bytes is not None and (
            isinstance(size_bytes, bool)
            or not isinstance(size_bytes, int)
            or size_bytes < 0
        ):
            raise StoreValidationError("size_bytes is invalid")
        object_key = self._validate_object_uri(object_uri)
        expires = _timestamp(expires_at) if expires_at is not None else None
        moment = _timestamp(created_at) if created_at is not None else _now(self._clock)
        values = (
            subject_text,
            normalized_provider,
            normalized_repo,
            base_value,
            head_value,
            result_value,
            signer,
            media_type,
            size_bytes,
            object_key,
            expires,
            moment,
        )
        with self._transaction(write=True) as connection:
            self._ensure_tenant_row(connection, tenant, moment)
            row = connection.execute(
                "SELECT * FROM evidence_refs WHERE tenant_id = ? AND digest = ?",
                (tenant, evidence_digest),
            ).fetchone()
            if row is not None:
                stored = (
                    row["subject_json"],
                    row["provider"],
                    row["repo_id"],
                    row["base_digest"],
                    row["head_digest"],
                    row["result_digest"],
                    row["signer"],
                    row["media_type"],
                    row["size_bytes"],
                    row["object_uri"],
                    row["expires_at"],
                    row["created_at"],
                )
                if stored[:11] != values[:11] or (
                    created_at is not None and stored[11] != values[11]
                ):
                    raise StoreConflictError(
                        "evidence digest already has different metadata"
                    )
                return self._evidence_record(row)
            connection.execute(
                "INSERT INTO evidence_refs "
                "(tenant_id, digest, subject_json, provider, repo_id, "
                "base_digest, head_digest, result_digest, signer, media_type, "
                "size_bytes, object_uri, expires_at, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (tenant, evidence_digest, *values),
            )
            row = connection.execute(
                "SELECT * FROM evidence_refs WHERE tenant_id = ? AND digest = ?",
                (tenant, evidence_digest),
            ).fetchone()
        assert row is not None
        return self._evidence_record(row)

    save_evidence_metadata = save_evidence
    save_evidence_ref = save_evidence

    @staticmethod
    def _evidence_record(row: sqlite3.Row) -> Record:
        return Record(
            {
                "tenant_id": row["tenant_id"],
                "digest": row["digest"],
                "subject": _load_json(row["subject_json"], "evidence subject"),
                "provider": row["provider"],
                "repo_id": row["repo_id"],
                "base": row["base_digest"],
                "head": row["head_digest"],
                "result": row["result_digest"],
                "signer": row["signer"],
                "media_type": row["media_type"],
                "size_bytes": row["size_bytes"],
                "object_uri": row["object_uri"],
                "expires_at": row["expires_at"],
                "created_at": row["created_at"],
            }
        )

    def get_evidence(self, tenant_id: str, digest: str) -> Record | None:
        tenant = _validate_tenant(tenant_id)
        evidence_digest = _validate_digest(digest)
        with self._lock:
            connection = self._connection_or_raise()
            row = connection.execute(
                "SELECT * FROM evidence_refs WHERE tenant_id = ? AND digest = ?",
                (tenant, evidence_digest),
            ).fetchone()
        return None if row is None else self._evidence_record(row)

    def get_evidence_ref(self, tenant_id: str, digest: str) -> Record | None:
        return self.get_evidence(tenant_id, digest)

    def list_evidence(
        self,
        tenant_id: str,
        *,
        provider: str | None = None,
        repo_id: str | None = None,
        repo: str | None = None,
        base: str | None = None,
        head: str | None = None,
        result: str | None = None,
        base_digest: str | None = None,
        head_digest: str | None = None,
        result_digest: str | None = None,
        digest: str | None = None,
        include_expired: bool = True,
        limit: int | None = None,
        now: object | None = None,
    ) -> list[Record]:
        tenant = _validate_tenant(tenant_id)
        clauses = ["tenant_id = ?"]
        parameters: list[object] = [tenant]
        if provider is not None:
            clauses.append("provider = ?")
            parameters.append(_validate_provider(provider))
        if repo is not None:
            if repo_id is not None and repo_id != repo:
                raise StoreValidationError("repo_id and repo disagree")
            repo_id = repo
        for alias, value, current in (
            ("base_digest", base_digest, base),
            ("head_digest", head_digest, head),
            ("result_digest", result_digest, result),
        ):
            if value is not None:
                if current is not None and current != value:
                    raise StoreValidationError(
                        f"{alias} disagrees with its canonical field"
                    )
                if alias == "base_digest":
                    base = value
                elif alias == "head_digest":
                    head = value
                else:
                    result = value
        if repo_id is not None:
            clauses.append("repo_id = ?")
            parameters.append(_validate_target(repo_id, "repo_id"))
        if base is not None:
            clauses.append("base_digest = ?")
            parameters.append(_validate_ref_digest(base, "base"))
        if head is not None:
            clauses.append("head_digest = ?")
            parameters.append(_validate_ref_digest(head, "head"))
        if result is not None:
            clauses.append("result_digest = ?")
            parameters.append(_validate_ref_digest(result, "result"))
        if digest is not None:
            clauses.append("digest = ?")
            parameters.append(_validate_digest(digest))
        if not include_expired:
            clauses.append("(expires_at IS NULL OR expires_at >= ?)")
            parameters.append(_timestamp(now) if now is not None else _now(self._clock))
        limit_clause = ""
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
                raise StoreValidationError("limit is invalid")
            limit_clause = " LIMIT ?"
            parameters.append(limit)
        with self._lock:
            connection = self._connection_or_raise()
            rows = connection.execute(
                "SELECT * FROM evidence_refs WHERE "
                + " AND ".join(clauses)
                + f" ORDER BY created_at, digest{limit_clause}",
                parameters,
            ).fetchall()
        return [self._evidence_record(row) for row in rows]

    list_evidence_refs = list_evidence

    def delete_evidence(self, tenant_id: str, digest: str) -> bool:
        tenant = _validate_tenant(tenant_id)
        evidence_digest = _validate_digest(digest)
        with self._transaction(write=True) as connection:
            cursor = connection.execute(
                "DELETE FROM evidence_refs WHERE tenant_id = ? AND digest = ?",
                (tenant, evidence_digest),
            )
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Audit chain
    # ------------------------------------------------------------------

    def _audit_input(
        self,
        tenant_id: object,
        actor: object,
        action: object,
        target: object,
        result: object,
        *,
        tenant: object,
        event: object,
        timestamp: object,
    ) -> tuple[str, str, str, str, str, str]:
        if event is not None:
            if any(
                value is not None
                for value in (tenant_id, actor, action, target, result)
            ):
                raise StoreValidationError(
                    "append_audit accepts an event or individual fields, not both"
                )
        elif isinstance(tenant_id, (audit_module.AuditEvent, Mapping)):
            if any(
                value is not None
                for value in (actor, action, target, result, tenant)
            ):
                raise StoreValidationError(
                    "append_audit accepts an event or individual fields, not both"
                )
            event = tenant_id
            tenant_id = None
        if event is not None:
            if isinstance(event, audit_module.AuditEvent):
                data = event.to_dict(include_digest=False)
            elif isinstance(event, Mapping):
                data = dict(event)
            else:
                raise StoreValidationError("audit event must be a mapping")
            unknown = {str(key) for key in data} - _EVENT_KEYS
            if unknown:
                raise StoreValidationError("audit event contains unknown fields")
            tenant_id = data.get("tenant_id", data.get("tenant"))
            actor = data.get("actor")
            action = data.get("action")
            target = data.get("target")
            result = data.get("result")
            if timestamp is None:
                timestamp = data.get("timestamp")
            elif data.get("timestamp") is not None:
                timestamp = timestamp
        resolved_tenant = tenant if tenant_id is None else tenant_id
        if tenant is not None and tenant_id is not None and tenant != tenant_id:
            raise StoreValidationError("tenant and tenant_id disagree")
        tenant_text = _validate_tenant(resolved_tenant)
        actor_text = _validate_text(actor, "actor", max_length=256)
        action_text = _validate_text(action, "action", max_length=128)
        target_text = _validate_text(target, "target", max_length=512)
        result_text = _validate_text(result, "result", max_length=128)
        for text in (actor_text, action_text, target_text, result_text):
            _check_secret_value(text)
        moment = _timestamp(timestamp) if timestamp is not None else _now(self._clock)
        return (
            tenant_text,
            actor_text,
            action_text,
            target_text,
            result_text,
            moment,
        )

    def append_audit(
        self,
        tenant_id: object = None,
        actor: object = None,
        action: object = None,
        target: object = None,
        result: object = None,
        *,
        tenant: object = None,
        timestamp: object = None,
        event: object = None,
    ) -> audit_module.AuditEvent:
        (
            tenant_text,
            actor_text,
            action_text,
            target_text,
            result_text,
            moment,
        ) = self._audit_input(
            tenant_id,
            actor,
            action,
            target,
            result,
            tenant=tenant,
            event=event,
            timestamp=timestamp,
        )
        with self._transaction(write=True) as connection:
            self._ensure_tenant_row(connection, tenant_text, moment)
            anchor = connection.execute(
                "SELECT * FROM audit_anchors WHERE tenant_id = ?", (tenant_text,)
            ).fetchone()
            last = connection.execute(
                "SELECT * FROM audit_events WHERE tenant_id = ? "
                "ORDER BY seq DESC LIMIT 1",
                (tenant_text,),
            ).fetchone()
            seq = 1
            prev = audit_module.GENESIS_DIGEST
            if anchor is not None:
                seq = int(anchor["seq"]) + 1
                prev = str(anchor["digest"])
            if last is not None:
                seq = max(seq, int(last["seq"]) + 1)
                prev = str(last["digest"])
            record = audit_module.AuditEvent(
                timestamp=moment,
                actor=actor_text,
                tenant=tenant_text,
                action=action_text,
                target=target_text,
                result=result_text,
                seq=seq,
                prev=prev,
            )
            record = replace(record, digest=record.computed_digest())
            connection.execute(
                "INSERT INTO audit_events "
                "(tenant_id, seq, timestamp, actor, action, target, result, "
                "prev, digest, schema) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    tenant_text,
                    record.seq,
                    record.timestamp,
                    record.actor,
                    record.action,
                    record.target,
                    record.result,
                    record.prev,
                    record.digest,
                    record.schema,
                ),
            )
            connection.execute(
                "INSERT INTO audit_heads (tenant_id, seq, digest, updated_at) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(tenant_id) DO UPDATE SET "
                "seq = excluded.seq, digest = excluded.digest, "
                "updated_at = excluded.updated_at",
                (tenant_text, record.seq, record.digest, moment),
            )
        return record

    append_audit_event = append_audit

    @staticmethod
    def _audit_record(row: sqlite3.Row) -> audit_module.AuditEvent:
        return audit_module.AuditEvent(
            timestamp=str(row["timestamp"]),
            actor=str(row["actor"]),
            tenant=str(row["tenant_id"]),
            action=str(row["action"]),
            target=str(row["target"]),
            result=str(row["result"]),
            seq=int(row["seq"]),
            prev=str(row["prev"]),
            digest=str(row["digest"]),
            schema=str(row["schema"]),
        )

    def list_audit(
        self,
        tenant_id: str,
        *,
        after_seq: int | None = None,
        since: object | None = None,
        until: object | None = None,
        actor: str | None = None,
        action: str | None = None,
        result: str | None = None,
        limit: int | None = None,
    ) -> list[audit_module.AuditEvent]:
        tenant = _validate_tenant(tenant_id)
        clauses = ["tenant_id = ?"]
        parameters: list[object] = [tenant]
        if after_seq is not None:
            if (
                isinstance(after_seq, bool)
                or not isinstance(after_seq, int)
                or after_seq < 0
            ):
                raise StoreValidationError("after_seq is invalid")
            clauses.append("seq > ?")
            parameters.append(after_seq)
        if since is not None:
            clauses.append("timestamp >= ?")
            parameters.append(_timestamp(since))
        if until is not None:
            clauses.append("timestamp <= ?")
            parameters.append(_timestamp(until))
        if actor is not None:
            clauses.append("actor = ?")
            parameters.append(_validate_text(actor, "actor", max_length=256))
        if action is not None:
            clauses.append("action = ?")
            parameters.append(_validate_text(action, "action", max_length=128))
        if result is not None:
            clauses.append("result = ?")
            parameters.append(_validate_text(result, "result", max_length=128))
        limit_clause = ""
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
                raise StoreValidationError("limit is invalid")
            limit_clause = " LIMIT ?"
            parameters.append(limit)
        with self._lock:
            connection = self._connection_or_raise()
            rows = connection.execute(
                "SELECT * FROM audit_events WHERE "
                + " AND ".join(clauses)
                + f" ORDER BY seq{limit_clause}",
                parameters,
            ).fetchall()
        return [self._audit_record(row) for row in rows]

    list_audit_events = list_audit

    def audit_head(self, tenant_id: str) -> str:
        tenant = _validate_tenant(tenant_id)
        with self._lock:
            connection = self._connection_or_raise()
            head = connection.execute(
                "SELECT digest FROM audit_heads WHERE tenant_id = ?", (tenant,)
            ).fetchone()
            row = connection.execute(
                "SELECT digest FROM audit_events WHERE tenant_id = ? "
                "ORDER BY seq DESC LIMIT 1",
                (tenant,),
            ).fetchone()
            anchor = connection.execute(
                "SELECT digest FROM audit_anchors WHERE tenant_id = ?", (tenant,)
            ).fetchone()
        if head is not None:
            return str(head["digest"])
        if row is not None:
            return str(row["digest"])
        if anchor is not None:
            return str(anchor["digest"])
        return audit_module.GENESIS_DIGEST

    audit_head_digest = audit_head

    def verify_audit(self, tenant_id: str) -> audit_module.AuditVerification:
        tenant = _validate_tenant(tenant_id)
        errors: list[str] = []
        try:
            with self._lock:
                connection = self._connection_or_raise()
                anchor = connection.execute(
                    "SELECT * FROM audit_anchors WHERE tenant_id = ?", (tenant,)
                ).fetchone()
                head = connection.execute(
                    "SELECT * FROM audit_heads WHERE tenant_id = ?", (tenant,)
                ).fetchone()
                rows = connection.execute(
                    "SELECT * FROM audit_events WHERE tenant_id = ? ORDER BY seq",
                    (tenant,),
                ).fetchall()
        except StoreError:
            return audit_module.AuditVerification(["audit store is unavailable"])
        except sqlite3.DatabaseError:
            return audit_module.AuditVerification(["audit store is unreadable"])
        expected_seq = 1
        expected_prev = audit_module.GENESIS_DIGEST
        if anchor is not None:
            expected_seq = int(anchor["seq"]) + 1
            expected_prev = str(anchor["digest"])
            if not _DIGEST_RE.fullmatch(expected_prev):
                errors.append("audit anchor digest is invalid")
        last_digest = expected_prev
        last_seq = expected_seq - 1
        for index, row in enumerate(rows, start=expected_seq):
            if int(row["seq"]) != index:
                errors.append(f"event {index} has a non-contiguous sequence")
            if str(row["schema"]) != audit_module.AUDIT_SCHEMA:
                errors.append(f"event {index} has an unknown schema")
            if str(row["prev"]) != expected_prev:
                errors.append(f"event {index} prev does not match the chain")
            for field in _REQUIRED_EVENT_FIELDS:
                try:
                    _validate_text(row[field], field)
                except StoreValidationError:
                    errors.append(f"event {index} has an invalid {field}")
            try:
                _timestamp(row["timestamp"])
            except StoreValidationError:
                errors.append(f"event {index} has an invalid timestamp")
            supplied = str(row["digest"])
            if not _DIGEST_RE.fullmatch(supplied):
                errors.append(f"event {index} has an invalid digest")
            else:
                candidate = {
                    "schema": str(row["schema"]),
                    "seq": int(row["seq"]),
                    "timestamp": str(row["timestamp"]),
                    "actor": str(row["actor"]),
                    "tenant": str(row["tenant_id"]),
                    "action": str(row["action"]),
                    "target": str(row["target"]),
                    "result": str(row["result"]),
                    "prev": str(row["prev"]),
                }
                if supplied != audit_module.event_digest(candidate):
                    errors.append(f"event {index} digest does not match its event")
            expected_prev = supplied
            last_digest = supplied
            last_seq = index
        if head is not None:
            if int(head["seq"]) != last_seq:
                errors.append("audit head sequence does not match the chain")
            if str(head["digest"]) != last_digest:
                errors.append("audit head does not match the chain")
        elif last_digest != self.audit_head(tenant):
            errors.append("audit head does not match the chain")
        return audit_module.AuditVerification(errors)

    # ------------------------------------------------------------------
    # Retention
    # ------------------------------------------------------------------

    def prune(
        self,
        *,
        tenant_id: str | None = None,
        before: object | None = None,
        older_than: object | None = None,
        evidence_before: object | None = None,
        audit_before: object | None = None,
        session_before: object | None = None,
        retention_days: int | float | None = None,
        now: object | None = None,
        dry_run: bool = False,
    ) -> Record:
        tenant = None if tenant_id is None else _validate_tenant(tenant_id)
        if older_than is not None:
            if before is not None and before != older_than:
                raise StoreValidationError("before and older_than disagree")
            before = older_than
        moment = _timestamp(now) if now is not None else _now(self._clock)
        if retention_days is not None:
            if (
                isinstance(retention_days, bool)
                or not isinstance(retention_days, (int, float))
                or retention_days != retention_days
                or retention_days < 0
            ):
                raise StoreValidationError("retention_days is invalid")
            cutoff = _timestamp(
                datetime.fromisoformat(moment.replace("Z", "+00:00"))
                - timedelta(days=float(retention_days))
            )
            if before is None:
                before = cutoff
            if evidence_before is None:
                evidence_before = cutoff
            if audit_before is None:
                audit_before = cutoff
            if session_before is None:
                session_before = cutoff
        if before is not None:
            common = _timestamp(before)
            evidence_before = common if evidence_before is None else evidence_before
            audit_before = common if audit_before is None else audit_before
        evidence_cutoff = (
            None if evidence_before is None else _timestamp(evidence_before)
        )
        audit_cutoff = None if audit_before is None else _timestamp(audit_before)
        session_cutoff = (
            None if session_before is None else _timestamp(session_before)
        )
        counts = {
            "evidence": 0,
            "audit": 0,
            "audit_anchors": 0,
            "sessions": 0,
            "oauth_states": 0,
        }
        with self._transaction(write=True) as connection:
            if evidence_cutoff is None:
                clause = "expires_at IS NOT NULL AND expires_at < ?"
                parameters: list[object] = [moment]
            else:
                clause = (
                    "(created_at < ? OR "
                    "(expires_at IS NOT NULL AND expires_at < ?))"
                )
                parameters = [evidence_cutoff, moment]
            if tenant is not None:
                clause += " AND tenant_id = ?"
                parameters.append(tenant)
            counts["evidence"] = int(
                connection.execute(
                    f"SELECT COUNT(*) FROM evidence_refs WHERE {clause}",
                    parameters,
                ).fetchone()[0]
            )
            if not dry_run:
                connection.execute(
                    f"DELETE FROM evidence_refs WHERE {clause}", parameters
                )
            if audit_cutoff is not None:
                tenants = (
                    [tenant]
                    if tenant is not None
                    else [
                        str(row[0])
                        for row in connection.execute(
                            "SELECT tenant_id FROM tenants ORDER BY tenant_id"
                        )
                    ]
                )
                for current in tenants:
                    rows = connection.execute(
                        "SELECT seq, digest, timestamp FROM audit_events "
                        "WHERE tenant_id = ? ORDER BY seq",
                        (current,),
                    ).fetchall()
                    prefix: list[sqlite3.Row] = []
                    for row in rows:
                        if str(row["timestamp"]) < audit_cutoff:
                            prefix.append(row)
                        else:
                            break
                    if not prefix:
                        continue
                    counts["audit"] += len(prefix)
                    if dry_run:
                        continue
                    last = prefix[-1]
                    connection.execute(
                        "DELETE FROM audit_events WHERE tenant_id = ? AND seq <= ?",
                        (current, int(last["seq"])),
                    )
                    connection.execute(
                        "INSERT INTO audit_anchors "
                        "(tenant_id, seq, digest, pruned_at) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(tenant_id) DO UPDATE SET "
                        "seq = excluded.seq, digest = excluded.digest, "
                        "pruned_at = excluded.pruned_at",
                        (current, int(last["seq"]), str(last["digest"]), moment),
                    )
                    counts["audit_anchors"] += 1
            session_clauses = ["absolute_expires_at < ?"]
            session_parameters: list[object] = [moment]
            if session_cutoff is not None:
                session_clauses.append("issued_at < ?")
                session_parameters.append(session_cutoff)
            if tenant is not None:
                session_clauses.append("tenant_id = ?")
                session_parameters.append(tenant)
            session_where = " AND ".join(session_clauses)
            counts["sessions"] = int(
                connection.execute(
                    f"SELECT COUNT(*) FROM sessions WHERE {session_where}",
                    session_parameters,
                ).fetchone()[0]
            )
            if not dry_run:
                connection.execute(
                    f"DELETE FROM sessions WHERE {session_where}", session_parameters
                )
            oauth_clauses = ["expires_at < ?"]
            oauth_parameters: list[object] = [moment]
            if session_cutoff is not None:
                oauth_clauses.append(
                    "(consumed_at IS NOT NULL AND created_at < ?)"
                )
                oauth_parameters.append(session_cutoff)
            if tenant is not None:
                oauth_clauses.append("tenant_id = ?")
                oauth_parameters.append(tenant)
            oauth_where = " AND ".join(oauth_clauses)
            counts["oauth_states"] = int(
                connection.execute(
                    f"SELECT COUNT(*) FROM oauth_states WHERE {oauth_where}",
                    oauth_parameters,
                ).fetchone()[0]
            )
            if not dry_run:
                connection.execute(
                    f"DELETE FROM oauth_states WHERE {oauth_where}",
                    oauth_parameters,
                )
        counts["deleted"] = (
            counts["evidence"]
            + counts["audit"]
            + counts["sessions"]
            + counts["oauth_states"]
        )
        counts["dry_run"] = bool(dry_run)
        return Record(counts)

    prune_retention = prune

    # ------------------------------------------------------------------
    # OAuth and session state (hashes only)
    # ------------------------------------------------------------------

    def save_oauth_state(
        self,
        state: object,
        *,
        tenant_id: str | None = None,
        provider: str | None = None,
        ttl_seconds: int = 600,
        expires_at: object | None = None,
        created_at: object | None = None,
        payload: Mapping[str, object] | None = None,
    ) -> str:
        state_hash = _hash_token(state, "oauth state")
        tenant = None if tenant_id is None else _validate_tenant(tenant_id)
        normalized = None if provider is None else _validate_provider(provider)
        if (
            isinstance(ttl_seconds, bool)
            or not isinstance(ttl_seconds, int)
            or ttl_seconds <= 0
        ):
            raise StoreValidationError("ttl_seconds is invalid")
        moment = _timestamp(created_at) if created_at is not None else _now(self._clock)
        if expires_at is not None:
            expires = _timestamp(expires_at)
            if expires <= moment:
                raise StoreValidationError("oauth state expires_at must be in the future")
        else:
            expires = _timestamp(
                datetime.fromisoformat(moment.replace("Z", "+00:00"))
                + timedelta(seconds=ttl_seconds)
            )
        payload_text = _canonical_json({} if payload is None else dict(payload), "payload")
        with self._transaction(write=True) as connection:
            if tenant is not None:
                self._ensure_tenant_row(connection, tenant, moment)
            try:
                connection.execute(
                    "INSERT INTO oauth_states "
                    "(state_hash, tenant_id, provider, created_at, expires_at, "
                    "consumed_at, payload_json) VALUES (?, ?, ?, ?, ?, NULL, ?)",
                    (state_hash, tenant, normalized, moment, expires, payload_text),
                )
            except sqlite3.IntegrityError:
                raise StoreConflictError("oauth state is already recorded") from None
        return state_hash

    def get_oauth_state(
        self,
        state: object,
        *,
        tenant_id: str | None = None,
    ) -> Record | None:
        """Return the stored state record including consumed/expired rows."""

        state_hash = _hash_token(state, "oauth state")
        tenant = None if tenant_id is None else _validate_tenant(tenant_id)
        clause = "state_hash = ?"
        parameters: list[object] = [state_hash]
        if tenant is not None:
            clause += " AND tenant_id = ?"
            parameters.append(tenant)
        with self._lock:
            connection = self._connection_or_raise()
            row = connection.execute(
                f"SELECT * FROM oauth_states WHERE {clause}", parameters
            ).fetchone()
        if row is None:
            return None
        record = Record(dict(row))
        record["payload"] = _load_json(record.pop("payload_json"), "payload")
        return record

    load_oauth_state = get_oauth_state

    def delete_oauth_state(
        self,
        state: object,
        *,
        tenant_id: str | None = None,
    ) -> bool:
        state_hash = _hash_token(state, "oauth state")
        tenant = None if tenant_id is None else _validate_tenant(tenant_id)
        clause = "state_hash = ?"
        parameters: list[object] = [state_hash]
        if tenant is not None:
            clause += " AND tenant_id = ?"
            parameters.append(tenant)
        with self._transaction(write=True) as connection:
            cursor = connection.execute(
                f"DELETE FROM oauth_states WHERE {clause}", parameters
            )
            return cursor.rowcount > 0

    def consume_oauth_state(
        self,
        state: object,
        *,
        tenant_id: str | None = None,
        now: object | None = None,
    ) -> Record | None:
        state_hash = _hash_token(state, "oauth state")
        tenant = None if tenant_id is None else _validate_tenant(tenant_id)
        moment = _timestamp(now) if now is not None else _now(self._clock)
        clause = "state_hash = ? AND consumed_at IS NULL"
        parameters: list[object] = [state_hash]
        if tenant is not None:
            clause += " AND tenant_id = ?"
            parameters.append(tenant)
        with self._transaction(write=True) as connection:
            row = connection.execute(
                f"SELECT * FROM oauth_states WHERE {clause}", parameters
            ).fetchone()
            if row is None:
                return None
            if str(row["expires_at"]) <= moment:
                connection.execute(
                    "DELETE FROM oauth_states WHERE state_hash = ?", (state_hash,)
                )
                return None
            connection.execute(
                "UPDATE oauth_states SET consumed_at = ? WHERE state_hash = ?",
                (moment, state_hash),
            )
            result = connection.execute(
                "SELECT * FROM oauth_states WHERE state_hash = ?", (state_hash,)
            ).fetchone()
        assert result is not None
        record = Record(dict(result))
        record["payload"] = _load_json(record.pop("payload_json"), "payload")
        return record

    def save_session(
        self,
        session_token: object,
        tenant_id: str,
        *,
        operator_id: str | None = None,
        repo_id: str | None = None,
        idle_ttl_seconds: int = 1_800,
        absolute_ttl_seconds: int = 28_800,
        csrf_token: object | None = None,
        issued_at: object | None = None,
    ) -> Record:
        tenant = _validate_tenant(tenant_id)
        session_hash = _hash_token(session_token, "session token")
        if operator_id is not None:
            operator_id = _validate_text(operator_id, "operator_id", max_length=256)
        if repo_id is not None:
            repo_id = _validate_target(repo_id, "repo_id")
        for label, value in (
            ("idle_ttl_seconds", idle_ttl_seconds),
            ("absolute_ttl_seconds", absolute_ttl_seconds),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise StoreValidationError(f"{label} is invalid")
        if absolute_ttl_seconds < idle_ttl_seconds:
            raise StoreValidationError("absolute ttl must not be shorter than idle ttl")
        csrf_hash = None if csrf_token is None else _hash_token(csrf_token, "csrf token")
        moment = _timestamp(issued_at) if issued_at is not None else _now(self._clock)
        issued = datetime.fromisoformat(moment.replace("Z", "+00:00"))
        idle = _timestamp(issued + timedelta(seconds=idle_ttl_seconds))
        absolute = _timestamp(issued + timedelta(seconds=absolute_ttl_seconds))
        with self._transaction(write=True) as connection:
            self._ensure_tenant_row(connection, tenant, moment)
            try:
                connection.execute(
                    "INSERT INTO sessions "
                    "(session_hash, tenant_id, operator_id, repo_id, issued_at, "
                    "idle_expires_at, absolute_expires_at, csrf_hash, revoked_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                    (
                        session_hash,
                        tenant,
                        operator_id,
                        repo_id,
                        moment,
                        idle,
                        absolute,
                        csrf_hash,
                    ),
                )
            except sqlite3.IntegrityError:
                raise StoreConflictError("session is already recorded") from None
            row = connection.execute(
                "SELECT * FROM sessions WHERE session_hash = ?", (session_hash,)
            ).fetchone()
        assert row is not None
        return Record(dict(row))

    def get_session_record(
        self,
        session_token: object,
        *,
        tenant_id: str | None = None,
    ) -> Record | None:
        """Return the session row even when expired or revoked."""

        session_hash = _hash_token(session_token, "session token")
        tenant = None if tenant_id is None else _validate_tenant(tenant_id)
        clause = "session_hash = ?"
        parameters: list[object] = [session_hash]
        if tenant is not None:
            clause += " AND tenant_id = ?"
            parameters.append(tenant)
        with self._lock:
            connection = self._connection_or_raise()
            row = connection.execute(
                f"SELECT * FROM sessions WHERE {clause}", parameters
            ).fetchone()
        return None if row is None else Record(dict(row))

    inspect_session = get_session_record

    def get_session(
        self,
        session_token: object,
        *,
        tenant_id: str | None = None,
        now: object | None = None,
        touch_idle: bool = False,
        idle_ttl_seconds: int = 1_800,
    ) -> Record | None:
        session_hash = _hash_token(session_token, "session token")
        tenant = None if tenant_id is None else _validate_tenant(tenant_id)
        moment = _timestamp(now) if now is not None else _now(self._clock)
        clause = "session_hash = ?"
        parameters: list[object] = [session_hash]
        if tenant is not None:
            clause += " AND tenant_id = ?"
            parameters.append(tenant)
        if touch_idle:
            with self._transaction(write=True) as connection:
                row = connection.execute(
                    f"SELECT * FROM sessions WHERE {clause}", parameters
                ).fetchone()
                if not self._session_live(row, moment):
                    return None
                idle = _timestamp(
                    datetime.fromisoformat(moment.replace("Z", "+00:00"))
                    + timedelta(seconds=max(idle_ttl_seconds, 1))
                )
                absolute = str(row["absolute_expires_at"])
                if idle > absolute:
                    idle = absolute
                connection.execute(
                    "UPDATE sessions SET idle_expires_at = ? WHERE session_hash = ?",
                    (idle, session_hash),
                )
                row = connection.execute(
                    f"SELECT * FROM sessions WHERE {clause}", parameters
                ).fetchone()
        else:
            with self._lock:
                connection = self._connection_or_raise()
                row = connection.execute(
                    f"SELECT * FROM sessions WHERE {clause}", parameters
                ).fetchone()
        if not self._session_live(row, moment):
            return None
        assert row is not None
        return Record(dict(row))

    @staticmethod
    def _session_live(row: sqlite3.Row | None, moment: str) -> bool:
        if row is None or row["revoked_at"] is not None:
            return False
        return not (
            str(row["idle_expires_at"]) <= moment
            or str(row["absolute_expires_at"]) <= moment
        )

    def revoke_session(
        self,
        session_token: object,
        *,
        tenant_id: str | None = None,
        now: object | None = None,
    ) -> bool:
        session_hash = _hash_token(session_token, "session token")
        tenant = None if tenant_id is None else _validate_tenant(tenant_id)
        moment = _timestamp(now) if now is not None else _now(self._clock)
        clause = "session_hash = ? AND revoked_at IS NULL"
        parameters: list[object] = [moment, session_hash]
        if tenant is not None:
            clause += " AND tenant_id = ?"
            parameters.append(tenant)
        with self._transaction(write=True) as connection:
            cursor = connection.execute(
                f"UPDATE sessions SET revoked_at = ? WHERE {clause}", parameters
            )
            return cursor.rowcount > 0

    def revoke_all_sessions(
        self,
        *,
        tenant_id: str | None = None,
        operator_id: str | None = None,
        now: object | None = None,
    ) -> int:
        """Revoke every live session matching the tenant/operator filter.

        Returns the number of newly revoked rows.  Rows already revoked are
        left untouched, so a repeated call is idempotent and returns zero.
        """

        tenant = None if tenant_id is None else _validate_tenant(tenant_id)
        operator = (
            None
            if operator_id is None
            else _validate_text(operator_id, "operator_id", max_length=256)
        )
        moment = _timestamp(now) if now is not None else _now(self._clock)
        clauses = ["revoked_at IS NULL"]
        parameters: list[object] = [moment]
        if tenant is not None:
            clauses.append("tenant_id = ?")
            parameters.append(tenant)
        if operator is not None:
            clauses.append("operator_id = ?")
            parameters.append(operator)
        with self._transaction(write=True) as connection:
            cursor = connection.execute(
                "UPDATE sessions SET revoked_at = ? WHERE "
                + " AND ".join(clauses),
                parameters,
            )
            return max(int(cursor.rowcount), 0)

    revoke_sessions = revoke_all_sessions

    # ------------------------------------------------------------------
    # Deterministic export
    # ------------------------------------------------------------------

    def export_json(self, tenant_id: str | None = None) -> str:
        """Return a deterministic, secret-free JSON export."""

        tenant = None if tenant_id is None else _validate_tenant(tenant_id)
        with self._transaction(write=False) as connection:
            if tenant is None:
                tenant_rows = connection.execute(
                    "SELECT * FROM tenants ORDER BY tenant_id"
                ).fetchall()
            else:
                tenant_rows = connection.execute(
                    "SELECT * FROM tenants WHERE tenant_id = ?", (tenant,)
                ).fetchall()
            tenant_ids = [str(row["tenant_id"]) for row in tenant_rows]

            def scoped(statement: str, order: str) -> list[sqlite3.Row]:
                if tenant is None:
                    return connection.execute(
                        f"{statement} ORDER BY {order}"
                    ).fetchall()
                return connection.execute(
                    f"{statement} WHERE tenant_id = ? ORDER BY {order}",
                    (tenant,),
                ).fetchall()

            repo_rows = scoped(
                "SELECT * FROM repo_bindings", "tenant_id, provider, repo_id"
            )
            config_rows = scoped(
                "SELECT * FROM config_snapshots", "tenant_id, version"
            )
            evidence_rows = scoped(
                "SELECT * FROM evidence_refs", "tenant_id, created_at, digest"
            )
            audit_rows = scoped(
                "SELECT * FROM audit_events", "tenant_id, seq"
            )
            anchor_rows = scoped(
                "SELECT * FROM audit_anchors", "tenant_id"
            )
            audit_head_rows = scoped(
                "SELECT * FROM audit_heads", "tenant_id"
            )
        events = [self._audit_record(row).to_dict() for row in audit_rows]
        heads = {tenant_id_value: audit_module.GENESIS_DIGEST for tenant_id_value in tenant_ids}
        for event in events:
            heads[str(event["tenant"])] = str(event["digest"])
        for anchor in anchor_rows:
            current = str(anchor["tenant_id"])
            if heads.get(current) == audit_module.GENESIS_DIGEST:
                heads[current] = str(anchor["digest"])
        for head in audit_head_rows:
            heads[str(head["tenant_id"])] = str(head["digest"])
        export = {
            "schema": EXPORT_SCHEMA,
            "schema_version": SCHEMA_VERSION,
            "tenant": tenant,
            "tenants": [
                {
                    "tenant_id": row["tenant_id"],
                    "display_name": row["display_name"],
                    "provider": row["provider"],
                    "status": row["status"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
                for row in tenant_rows
            ],
            "repo_bindings": [
                {
                    "tenant_id": row["tenant_id"],
                    "provider": row["provider"],
                    "repo_id": row["repo_id"],
                    "default_branch": row["default_branch"],
                    "policy_digest": row["policy_digest"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
                for row in repo_rows
            ],
            "config_snapshots": [
                self._config_record(row) for row in config_rows
            ],
            "evidence": [self._evidence_record(row) for row in evidence_rows],
            "audit_anchors": [
                {
                    "tenant_id": row["tenant_id"],
                    "seq": int(row["seq"]),
                    "digest": row["digest"],
                    "pruned_at": row["pruned_at"],
                }
                for row in anchor_rows
            ],
            "audit_heads": [
                {
                    "tenant_id": row["tenant_id"],
                    "seq": int(row["seq"]),
                    "digest": row["digest"],
                    "updated_at": row["updated_at"],
                }
                for row in audit_head_rows
            ],
            "audit_events": events,
            "audit_head_digests": [
                {"tenant_id": key, "digest": heads[key]} for key in sorted(heads)
            ],
        }
        return _canonical_json(export, "export")

    export = export_json

    def __len__(self) -> int:
        with self._lock:
            connection = self._connection_or_raise()
            row = connection.execute("SELECT COUNT(*) FROM tenants").fetchone()
        return int(row[0])


def _session_claim(session: object, keys: tuple[str, ...]) -> object | None:
    if isinstance(session, Mapping):
        for key in keys:
            if key in session and session[key] is not None:
                return session[key]
        return None
    for key in keys:
        try:
            value = getattr(session, key)
        except AttributeError:
            continue
        if value is not None:
            return value
    return None


class StoreViewProvider:
    """Read-only tenant/repository-scoped view over a :class:`Store`.

    The provider exposes exactly the reads a Remote UI page needs: tenant and
    repository bindings, the latest configuration snapshot, evidence metadata,
    and audit events.  Every read carries the configured ``tenant_id``; when a
    ``repo_id`` is configured the evidence query is additionally filtered.  It
    never writes, never exposes the database path or object URIs, and raises
    :class:`StoreMismatchError` when a caller-supplied session claims another
    tenant or repository.
    """

    def __init__(
        self,
        store: Store,
        tenant_id: str,
        repo_id: str | None = None,
        *,
        evidence_limit: int = 50,
        audit_limit: int = 50,
    ) -> None:
        if not isinstance(store, Store):
            raise StoreValidationError("store is invalid")
        for label, value in (
            ("evidence_limit", evidence_limit),
            ("audit_limit", audit_limit),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise StoreValidationError(f"{label} is invalid")
        self._store = store
        self._tenant_id = _validate_tenant(tenant_id)
        self._repo_id = (
            None if repo_id is None else _validate_target(repo_id, "repo_id")
        )
        self._evidence_limit = evidence_limit
        self._audit_limit = audit_limit

    @property
    def tenant_id(self) -> str:
        return self._tenant_id

    @property
    def repo_id(self) -> str | None:
        return self._repo_id

    def _authorize(self, session: object) -> None:
        if session is None:
            return
        tenant = _session_claim(session, ("tenant_id", "tenant"))
        if tenant is not None and tenant != self._tenant_id:
            raise StoreMismatchError(
                "session is not authorized for the configured tenant"
            )
        repository = _session_claim(
            session, ("repo", "repository", "project", "target")
        )
        if (
            repository is not None
            and self._repo_id is not None
            and repository != self._repo_id
        ):
            raise StoreMismatchError(
                "session is not authorized for the configured repository"
            )

    def tenant(self, session: object = None) -> Record | None:
        self._authorize(session)
        return self._store.get_tenant(self._tenant_id)

    def repositories(self, session: object = None) -> list[Record]:
        self._authorize(session)
        return self._store.list_repos(self._tenant_id)

    def config_snapshot(self, session: object = None) -> Record | None:
        self._authorize(session)
        return self._store.get_config_snapshot(self._tenant_id)

    def config(self, session: object = None) -> dict[str, object]:
        snapshot = self.config_snapshot(session)
        if snapshot is None:
            return {}
        document = snapshot.get("config")
        if not isinstance(document, Mapping):
            return {}
        return {str(key): value for key, value in document.items()}

    def evidence(self, session: object = None) -> list[dict[str, object]]:
        self._authorize(session)
        rows = self._store.list_evidence(
            self._tenant_id,
            repo_id=self._repo_id,
            limit=self._evidence_limit,
        )
        items: list[dict[str, object]] = []
        for row in rows:
            subject = row.get("subject")
            if not isinstance(subject, Mapping):
                subject = {}
            title = (
                subject.get("title")
                or subject.get("label")
                or subject.get("name")
                or row.get("digest")
            )
            status = (
                subject.get("status")
                or subject.get("verdict")
                or subject.get("outcome")
                or "recorded"
            )
            item: dict[str, object] = {
                "title": title,
                "status": status,
                "digest": row.get("digest"),
            }
            href = subject.get("href") or subject.get("url")
            if isinstance(href, str):
                item["href"] = href
            claimed = subject.get("fresh")
            expires_at = row.get("expires_at")
            if isinstance(expires_at, str):
                try:
                    expiry = datetime.fromisoformat(
                        expires_at.replace("Z", "+00:00")
                    )
                    expiry_fresh = expiry > datetime.now(UTC)
                except (TypeError, ValueError):
                    expiry_fresh = False
                if not expiry_fresh or claimed is False:
                    fresh = False
                else:
                    fresh = True
            elif isinstance(claimed, bool):
                fresh = claimed
            else:
                fresh = None
            if isinstance(fresh, bool):
                item["fresh"] = fresh
            items.append(item)
        return items

    def audit(self, session: object = None) -> list[dict[str, object]]:
        self._authorize(session)
        return [
            event.to_dict()
            for event in self._store.list_audit(
                self._tenant_id, limit=self._audit_limit
            )
        ]

    def snapshot(self, session: object = None) -> dict[str, object]:
        self._authorize(session)
        config = self.config(session)
        return {
            "tenant_id": self._tenant_id,
            "repo": self._repo_id,
            "reviewer_status": config.get(
                "reviewer_status", config.get("reviewer", "unknown")
            ),
            "grant_status": config.get(
                "grant_status", config.get("grant", "unknown")
            ),
            "verification_status": config.get(
                "verification_status",
                config.get("verification", "unknown"),
            ),
            "evidence": self.evidence(session),
            "config": config,
        }


StoreUIProvider = StoreViewProvider
StoreDataProvider = StoreViewProvider
