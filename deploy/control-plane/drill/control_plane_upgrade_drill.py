#!/usr/bin/env python3
"""Bounded install/upgrade/rollback drill for the single-tenant control plane.

The drill runs entirely in a fresh scratch directory. It never opens a
production store, never reads real OAuth/App credentials, and never pulls,
builds, tags, pushes, or publishes an image. Image mode uses one image that
already exists in the local Docker daemon; local mode uses the checkout's
Python packages instead.

The schema fixture is the v0.1/v1 store shape. The "previous runtime" in
image mode is a fake schema gate served from the same local image (a Python
command override, not a second image): it accepts schema v1 and fails closed on
anything newer. That keeps the drill cheap and honest without claiming to run a
real previous release binary. The report states this limitation.

Exit codes:
  0  the full drill passed
  1  a check failed
  2  the drill was skipped because a documented precondition was unavailable
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

REPORT_SCHEMA = "change-harness/control-plane-upgrade-drill/v0.1"
SCRIPT_PATH = Path(__file__).resolve()
try:
    REPO_ROOT = SCRIPT_PATH.parents[3]
except IndexError:  # the script is mounted at /drill inside the image
    REPO_ROOT = SCRIPT_PATH.parent
CORE_SRC = REPO_ROOT / "src"
SERVICE_SRC = REPO_ROOT / "services" / "control-plane" / "src"
DEFAULT_IMAGE = "change-harness-control-plane:local"
SCRIPT_NAME = SCRIPT_PATH.name
STORE_NAME = "control-plane.sqlite3"
SCHEMA_NAME = "change-harness/control-plane-store/v0.1"
APPLICATION_ID = 0x43485053
SCHEMA_V1 = 1
SCHEMA_V2 = 2
SCHEMA_V2_MIN_TABLES = 10
NEWER_SCHEMA = 999
EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_SKIP = 2

FAKE_WEBHOOK_SECRET = "drill-webhook-secret-not-a-real-credential"
FAKE_CLIENT_ID = "drill-client-id"
FAKE_CLIENT_SECRET = "drill-client-secret-not-a-real-credential"
FAKE_STATE_SECRET = "drill-state-secret-not-a-real-credential"
FAKE_SESSION_SECRET = "drill-session-secret-not-a-real-credential"
FAKE_REPO = "drill-owner/drill-repo"
FAKE_TENANT = "drill-tenant"
FAKE_OPERATOR = "drill-operator"

LIMITATIONS = [
    "The previous runtime is a fake schema-v1 gate process built from the same "
    "local image by overriding the command. The drill does not execute an "
    "actual previous release binary or prove that an older image digest is "
    "still available.",
    "OAuth login is not completed. The checks cover the login page, the "
    "authorize redirect, and fail-closed callback handling only; no GitHub App "
    "or OAuth credentials are used and no external request is made.",
    "TLS, reverse-proxy behavior, browser-enforced __Host- cookies, a real "
    "login/logout, cross-restart session revocation, and audit-log login events "
    "are not exercised.",
    "The image is taken from the local Docker daemon by tag as supplied. Image "
    "digest provenance, registry pulls, signing, Helm, compose orchestration, "
    "and clean-host behavior are out of scope.",
    "Rollback proves the pre-upgrade SQLite backup restores into the scratch "
    "store and is accepted by the schema-v1 gate. It does not prove a real "
    "older service binary reads every v1 feature.",
]


class DrillFailure(RuntimeError):
    """A drill check failed."""

    def __init__(self, check: str, detail: str) -> None:
        super().__init__(detail)
        self.check = check
        self.detail = detail


class SkipDrill(RuntimeError):
    """A documented precondition is unavailable; this is not a pass."""


def _log(args: argparse.Namespace, message: str) -> None:
    if getattr(args, "verbose", False):
        print(f"drill: {message}", file=sys.stderr, flush=True)


def _tail(text: str, lines: int = 80) -> str:
    return "\n".join(text.splitlines()[-lines:])


def _extract_json(text: str) -> dict[str, Any] | None:
    stripped = text.strip()
    if stripped:
        try:
            document = json.loads(stripped)
        except json.JSONDecodeError:
            pass
        else:
            if isinstance(document, dict):
                return document
    for line in reversed([line for line in text.splitlines() if line.strip()]):
        try:
            document = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(document, dict):
            return document
    return None


def _ensure_within(root: Path, candidate: str | os.PathLike[str]) -> Path:
    """Resolve a path and refuse anything outside the drill scratch root."""

    root = Path(root).resolve()
    path = Path(candidate).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        raise DrillFailure(
            "path-safety", f"path {path} escapes the drill scratch directory"
        ) from None
    return path


def _read_schema(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise DrillFailure("schema", f"store does not exist: {path}")
    uri = path.resolve().as_uri() + "?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True, timeout=5)
    except sqlite3.Error as error:
        raise DrillFailure("schema", f"store cannot be opened read-only: {error}") from None
    try:
        meta = {
            str(row[0]): str(row[1])
            for row in connection.execute("SELECT key, value FROM schema_meta")
        }
        raw_version = meta.get("schema_version")
        try:
            version = int(str(raw_version))
        except (TypeError, ValueError):
            raise DrillFailure("schema", "store schema version is malformed") from None
        tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        session_columns = {
            str(row[1]) for row in connection.execute("PRAGMA table_info(sessions)")
        }
        tenant_rows = (
            int(connection.execute("SELECT count(*) FROM tenants").fetchone()[0])
            if "tenants" in tables
            else 0
        )
        session_rows = (
            int(connection.execute("SELECT count(*) FROM sessions").fetchone()[0])
            if "sessions" in tables
            else 0
        )
        return {
            "schema_name": meta.get("schema_name"),
            "schema_version": version,
            "user_version": int(
                connection.execute("PRAGMA user_version").fetchone()[0]
            ),
            "application_id": int(
                connection.execute("PRAGMA application_id").fetchone()[0]
            ),
            "table_count": len(tables),
            "has_repo_id": "repo_id" in session_columns,
            "tenant_rows": tenant_rows,
            "session_rows": session_rows,
        }
    except sqlite3.Error as error:
        raise DrillFailure("schema", f"store schema cannot be read: {error}") from None
    finally:
        connection.close()


def _fixture_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=f"{SCRIPT_NAME} _fixture",
        description="Internal scratch-store fixture operations for the drill.",
    )
    parser.add_argument("--root", required=True, help="drill scratch root")
    sub = parser.add_subparsers(dest="fixture_command", required=True)

    init = sub.add_parser("init-v1", help="create a scratch schema-v1 store")
    init.add_argument("--store", required=True)

    schema = sub.add_parser("schema", help="read schema metadata without migrating")
    schema.add_argument("--store", required=True)

    backup = sub.add_parser("backup", help="copy a store through the SQLite backup API")
    backup.add_argument("--source", required=True)
    backup.add_argument("--dest", required=True)

    restore = sub.add_parser("restore", help="restore a backup into a scratch store")
    restore.add_argument("--backup", required=True)
    restore.add_argument("--store", required=True)

    mark = sub.add_parser("mark-schema", help="set an invalid future schema version")
    mark.add_argument("--store", required=True)
    mark.add_argument("--version", type=int, required=True)

    data = sub.add_parser("check-data", help="count fixture rows without migrating")
    data.add_argument("--store", required=True)
    return parser


def _fixture_main(argv: list[str]) -> int:
    parser = _fixture_parser()
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        command = args.fixture_command
        if command == "init-v1":
            store = _ensure_within(root, args.store)
            if store.exists():
                raise DrillFailure("fixture", "fixture store already exists")
            store.parent.mkdir(parents=True, exist_ok=True)
            _create_v1_store(store)
            print(json.dumps({"ok": True, "schema": _read_schema(store)}))
            return EXIT_PASS
        if command == "schema":
            schema = _read_schema(_ensure_within(root, args.store))
            print(json.dumps({"ok": True, "schema": schema}))
            return EXIT_PASS
        if command == "backup":
            source = _ensure_within(root, args.source)
            dest = _ensure_within(root, args.dest)
            if dest.exists():
                raise DrillFailure("fixture", "backup destination already exists")
            dest.parent.mkdir(parents=True, exist_ok=True)
            _sqlite_backup(source, dest)
            os.chmod(dest, 0o644)
            print(json.dumps({"ok": True, "schema": _read_schema(dest)}))
            return EXIT_PASS
        if command == "restore":
            backup = _ensure_within(root, args.backup)
            store = _ensure_within(root, args.store)
            _restore_store(backup, store)
            os.chmod(store, 0o644)
            print(json.dumps({"ok": True, "schema": _read_schema(store)}))
            return EXIT_PASS
        if command == "mark-schema":
            store = _ensure_within(root, args.store)
            with sqlite3.connect(store) as connection:
                connection.execute(
                    "UPDATE schema_meta SET value = ? WHERE key = 'schema_version'",
                    (str(args.version),),
                )
                connection.execute(f"PRAGMA user_version = {int(args.version)}")
                connection.commit()
            os.chmod(store, 0o644)
            print(json.dumps({"ok": True, "schema": _read_schema(store)}))
            return EXIT_PASS
        if command == "check-data":
            store = _ensure_within(root, args.store)
            print(json.dumps({"ok": True, "data": _read_fixture_data(store)}))
            return EXIT_PASS
        raise DrillFailure("fixture", f"unknown fixture command {command!r}")
    except SkipDrill as error:
        print(json.dumps({"ok": False, "skipped": True, "error": str(error)}))
        return EXIT_SKIP
    except Exception as error:  # noqa: BLE001 - bounded JSON error for the parent
        print(json.dumps({"ok": False, "error": str(error)}))
        return EXIT_FAIL


def _create_v1_store(store: Path) -> None:
    """Create the current store, then rewrite it to the v1 read-model shape."""

    from control_plane.persistence import Store

    if sqlite3.sqlite_version_info < (3, 35, 0):
        raise SkipDrill(
            "SQLite 3.35 or newer is required to construct the v1 fixture "
            f"(found {sqlite3.sqlite_version})"
        )
    if Store.SCHEMA_VERSION != SCHEMA_V2:
        raise DrillFailure(
            "fixture",
            "this drill targets the v0.2 schema (v2); update the fixture for "
            f"schema v{Store.SCHEMA_VERSION}",
        )
    with Store(store):
        pass
    connection = sqlite3.connect(store)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(
            "INSERT INTO tenants (tenant_id, display_name, provider, status, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                FAKE_TENANT,
                "Drill tenant",
                "github",
                "active",
                "2026-01-01T00:00:00Z",
                "2026-01-01T00:00:00Z",
            ),
        )
        connection.execute(
            "INSERT INTO sessions (session_hash, tenant_id, operator_id, "
            "repo_id, issued_at, idle_expires_at, absolute_expires_at, "
            "csrf_hash, revoked_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "drill-session-hash",
                FAKE_TENANT,
                FAKE_OPERATOR,
                "drill-repo",
                "2026-01-01T00:00:00Z",
                "2026-01-01T01:00:00Z",
                "2026-01-01T02:00:00Z",
                None,
                None,
            ),
        )
        columns = {
            str(row[1]) for row in connection.execute("PRAGMA table_info(sessions)")
        }
        if "repo_id" not in columns:
            raise DrillFailure("fixture", "sessions table has no repo_id column")
        connection.execute("ALTER TABLE sessions DROP COLUMN repo_id")
        connection.execute(
            "UPDATE schema_meta SET value = ? WHERE key = 'schema_version'",
            (str(SCHEMA_V1),),
        )
        connection.execute(f"PRAGMA user_version = {SCHEMA_V1}")
        connection.commit()
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        connection.close()
    os.chmod(store, 0o644)


def _sqlite_backup(source: Path, dest: Path) -> None:
    source_connection = sqlite3.connect(source, timeout=10)
    try:
        target_connection = sqlite3.connect(dest, timeout=10)
        try:
            source_connection.backup(target_connection)
        finally:
            target_connection.close()
    finally:
        source_connection.close()


def _restore_store(backup: Path, store: Path) -> None:
    store.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("-wal", "-shm"):
        sidecar = Path(str(store) + suffix)
        sidecar.unlink(missing_ok=True)
    _sqlite_backup(backup, store)


def _read_fixture_data(store: Path) -> dict[str, Any]:
    uri = store.resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=5)
    try:
        tenant = connection.execute(
            "SELECT tenant_id, status FROM tenants WHERE tenant_id = ?",
            (FAKE_TENANT,),
        ).fetchone()
        session = connection.execute(
            "SELECT session_hash, operator_id FROM sessions WHERE session_hash = ?",
            ("drill-session-hash",),
        ).fetchone()
        return {
            "tenant": list(tenant) if tenant else None,
            "session": list(session) if session else None,
        }
    finally:
        connection.close()


def _fake_old_runtime_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=f"{SCRIPT_NAME} _fake-old-runtime")
    parser.add_argument("--store", required=True)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    try:
        schema = _read_schema(Path(args.store))
    except DrillFailure as error:
        print(json.dumps({"ok": False, "runtime": "fake-v1", "error": str(error)}))
        return EXIT_FAIL
    if schema["schema_version"] != SCHEMA_V1:
        print(
            json.dumps(
                {
                    "ok": False,
                    "runtime": "fake-v1",
                    "error": "store schema is newer than this runtime",
                    "schema_version": schema["schema_version"],
                }
            )
        )
        return EXIT_FAIL
    print(
        json.dumps(
            {
                "ok": True,
                "runtime": "fake-v1",
                "schema_version": schema["schema_version"],
                "port": args.port,
            }
        ),
        flush=True,
    )
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
            if self.path == "/healthz":
                body = json.dumps({"status": "ok"}).encode()
                status = 200
                content_type = "application/json"
            elif self.path == "/readyz":
                body = json.dumps({"status": "ready"}).encode()
                status = 200
                content_type = "application/json"
            elif self.path == "/version":
                body = json.dumps(
                    {
                        "name": "fake-previous-runtime",
                        "version": "0.1.0.dev0",
                        "api_version": "v1",
                    }
                ).encode()
                status = 200
                content_type = "application/json"
            else:
                body = b"not found"
                status = 404
                content_type = "text/plain"
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("0.0.0.0", args.port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return EXIT_PASS


def _probe_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=f"{SCRIPT_NAME} _probe")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--mode", choices=("health", "full"), default="full")
    parser.add_argument("--expect-name", default="")
    args = parser.parse_args(argv)
    checks: list[dict[str, Any]] = []

    def request(path: str) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", args.port, timeout=5)
        try:
            connection.request("GET", path, headers={"Host": "127.0.0.1"})
            response = connection.getresponse()
            body = response.read(262144)
            headers = {key.lower(): value for key, value in response.getheaders()}
            return response.status, headers, body
        finally:
            connection.close()

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"id": name, "ok": bool(ok), "detail": detail})

    try:
        status, _, body = request("/healthz")
        document = json.loads(body or b"null")
        add(
            "healthz",
            status == 200 and document == {"status": "ok"},
            f"status={status} body={body[:120]!r}",
        )
        status, _, body = request("/readyz")
        document = json.loads(body or b"null")
        add(
            "readyz",
            status == 200 and document == {"status": "ready"},
            f"status={status} body={body[:120]!r}",
        )
        status, _, body = request("/version")
        document = json.loads(body or b"null")
        expected_name = args.expect_name
        if args.mode == "full" and not expected_name:
            expected_name = "change-harness-control-plane"
        add(
            "version",
            status == 200
            and isinstance(document, dict)
            and document.get("api_version") == "v1"
            and (not expected_name or document.get("name") == expected_name),
            f"status={status} body={body[:160]!r}",
        )
        if args.mode == "full":
            status, headers, body = request("/metrics")
            add(
                "metrics",
                status == 200
                and b"change_harness_ready 1" in body
                and "text/plain" in headers.get("content-type", ""),
                f"status={status} content-type={headers.get('content-type')!r}",
            )
            status, _, body = request("/ui/login")
            add(
                "ui-login",
                status == 200 and "使用 GitHub 登录".encode("utf-8") in body,
                f"status={status} bytes={len(body)}",
            )
            status, _, body = request("/ui/")
            add(
                "ui-requires-session",
                status == 401 and "需要登录".encode("utf-8") in body,
                f"status={status} bytes={len(body)}",
            )
            status, _, body = request("/ui/config")
            add(
                "ui-config-requires-session",
                status == 401 and "需要登录".encode("utf-8") in body,
                f"status={status} bytes={len(body)}",
            )
            status, headers, _ = request("/ui/login/start")
            location = headers.get("location", "")
            add(
                "ui-login-start",
                status == 303
                and location.startswith("https://github.com/login/oauth/authorize?")
                and f"client_id={FAKE_CLIENT_ID}" in location
                and "__Host-ch_oauth_state=" in headers.get("set-cookie", ""),
                f"status={status} location={location[:120]!r}",
            )
            status, _, body = request("/ui/callback?error=access_denied")
            add(
                "ui-callback-fails-closed",
                status == 400 and "OAuth 登录未完成。".encode("utf-8") in body,
                f"status={status} bytes={len(body)}",
            )
            status, headers, body = request("/ui/assets/app.css")
            add(
                "ui-stylesheet",
                status == 200 and "text/css" in headers.get("content-type", ""),
                f"status={status} content-type={headers.get('content-type')!r}",
            )
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as error:
        checks.append(
            {"id": "probe", "ok": False, "detail": f"{type(error).__name__}: {error}"}
        )
    document = {"ok": all(check["ok"] for check in checks), "checks": checks}
    print(json.dumps(document))
    return EXIT_PASS if document["ok"] else EXIT_FAIL


@dataclass
class Handle:
    role: str
    name: str
    port: int
    process: subprocess.Popen[str] | None = None
    log_path: Path | None = None
    stopped: bool = False


@dataclass
class RuntimeLab:
    scratch: Path
    timeout: float
    verbose: bool = False
    handles: list[Handle] = field(default_factory=list)
    data_dir: Path = field(init=False)
    audit_dir: Path = field(init=False)
    backup_dir: Path = field(init=False)
    logs_dir: Path = field(init=False)

    def __post_init__(self) -> None:
        self.data_dir = self.scratch / "data"
        self.audit_dir = self.scratch / "audit"
        self.backup_dir = self.scratch / "backup"
        self.logs_dir = self.scratch / "logs"

    @property
    def main_store(self) -> Path:
        return self.data_dir / STORE_NAME

    @property
    def install_store(self) -> Path:
        return self.data_dir / "control-plane-install.sqlite3"

    @property
    def newer_store(self) -> Path:
        return self.data_dir / "control-plane-newer.sqlite3"

    @property
    def v1_backup(self) -> Path:
        return self.backup_dir / "control-plane-v1.sqlite3"

    def helper_path(self, host_path: Path) -> str:
        raise NotImplementedError

    def service_path(self, host_path: Path) -> str:
        raise NotImplementedError

    def prepare(self) -> dict[str, Any]:
        raise NotImplementedError

    def run_helper(self, *arguments: str) -> dict[str, Any]:
        raise NotImplementedError

    def run_check(self) -> tuple[int, dict[str, Any] | None, str]:
        raise NotImplementedError

    def run_migration(self, host_store: Path) -> tuple[int, dict[str, Any] | None, str]:
        raise NotImplementedError

    def start_service(self) -> Handle:
        raise NotImplementedError

    def start_old_runtime(self) -> Handle:
        raise NotImplementedError

    def probe(self, handle: Handle, mode: str) -> dict[str, Any]:
        raise NotImplementedError

    def running(self, handle: Handle) -> bool:
        raise NotImplementedError

    def wait_exit(self, handle: Handle, timeout: float) -> int:
        raise NotImplementedError

    def stop(self, handle: Handle) -> None:
        raise NotImplementedError

    def logs(self, handle: Handle) -> str:
        raise NotImplementedError

    def fixture_schema(self, host_store: Path | None = None) -> dict[str, Any]:
        store = self.main_store if host_store is None else host_store
        document = self.run_helper("schema", "--store", self.helper_path(store))
        return self._require_helper(document, "schema")["schema"]

    def fixture_check_data(self, host_store: Path | None = None) -> dict[str, Any]:
        store = self.main_store if host_store is None else host_store
        document = self.run_helper("check-data", "--store", self.helper_path(store))
        return self._require_helper(document, "check-data")["data"]

    def fixture_init_v1(self) -> dict[str, Any]:
        document = self.run_helper(
            "init-v1", "--store", self.helper_path(self.main_store)
        )
        return self._require_helper(document, "init-v1")["schema"]

    def fixture_backup(self, source: Path, dest: Path) -> dict[str, Any]:
        document = self.run_helper(
            "backup",
            "--source",
            self.helper_path(source),
            "--dest",
            self.helper_path(dest),
        )
        return self._require_helper(document, "backup")["schema"]

    def fixture_restore(self, backup: Path, store: Path) -> dict[str, Any]:
        document = self.run_helper(
            "restore",
            "--backup",
            self.helper_path(backup),
            "--store",
            self.helper_path(store),
        )
        return self._require_helper(document, "restore")["schema"]

    def fixture_mark_schema(self, store: Path, version: int) -> dict[str, Any]:
        document = self.run_helper(
            "mark-schema",
            "--store",
            self.helper_path(store),
            "--version",
            str(version),
        )
        return self._require_helper(document, "mark-schema")["schema"]

    @staticmethod
    def _require_helper(
        document: dict[str, Any], operation: str
    ) -> dict[str, Any]:
        if document.get("skipped"):
            raise SkipDrill(str(document.get("error") or "fixture skipped"))
        if not document.get("ok"):
            raise DrillFailure(
                f"fixture-{operation}",
                str(document.get("error") or "scratch fixture operation failed"),
            )
        return document

    def wait_healthy(self, handle: Handle) -> dict[str, Any]:
        deadline = time.monotonic() + self.timeout
        last: dict[str, Any] = {}
        while time.monotonic() < deadline:
            if not self.running(handle):
                raise DrillFailure(
                    f"{handle.role}-health",
                    f"{handle.role} exited before it became healthy:\n"
                    f"{self.logs(handle)}",
                )
            last = self.probe(handle, "health")
            if last.get("ok"):
                return last
            time.sleep(0.25)
        raise DrillFailure(
            f"{handle.role}-health",
            f"{handle.role} did not become healthy within {self.timeout}s; "
            f"last probe: {json.dumps(last, sort_keys=True)}\n{self.logs(handle)}",
        )

    def close(self) -> None:
        for handle in list(self.handles):
            try:
                self.stop(handle)
            except Exception:  # noqa: BLE001 - cleanup must never mask the result
                pass

    def _remember(self, handle: Handle) -> Handle:
        self.handles.append(handle)
        return handle


class LocalLab(RuntimeLab):
    def __init__(self, *args: Any, python: str = "", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.python = python or sys.executable

    def _base_env(self, port: int | None = None) -> dict[str, str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(
                (
                    "CHANGE_HARNESS_",
                    "CONTROL_PLANE_",
                    "GITHUB_",
                    "GITLAB_",
                    "GERRIT_",
                    "GH_",
                    "EXPECTED_",
                    "TENANT_",
                    "OPERATOR_",
                    "SIGNER_",
                )
            )
        }
        existing = env.get("PYTHONPATH")
        paths = [str(CORE_SRC), str(SERVICE_SRC)]
        if existing:
            paths.append(existing)
        env["PYTHONPATH"] = os.pathsep.join(paths)
        redirect_port = port if port is not None else 8765
        env.update(
            {
                "CHANGE_HARNESS_PROVIDERS": "github",
                "CHANGE_HARNESS_HOST": "127.0.0.1",
                "CHANGE_HARNESS_PORT": str(redirect_port),
                "CHANGE_HARNESS_EXPECTED_REPO": FAKE_REPO,
                "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": FAKE_WEBHOOK_SECRET,
                "CHANGE_HARNESS_REMOTE_UI": "1",
                "CHANGE_HARNESS_TENANT_ID": FAKE_TENANT,
                "CHANGE_HARNESS_TENANT_PROVIDER": "github",
                "CHANGE_HARNESS_OPERATOR_ID": FAKE_OPERATOR,
                "CHANGE_HARNESS_STORE": str(self.main_store),
                "CHANGE_HARNESS_REMOTE_UI_AUDIT_LOG": str(
                    self.audit_dir / "remote-ui-audit.jsonl"
                ),
                "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID": FAKE_CLIENT_ID,
                "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_SECRET": FAKE_CLIENT_SECRET,
                "CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI": (
                    f"http://127.0.0.1:{redirect_port}/ui/callback"
                ),
                "CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET": FAKE_STATE_SECRET,
                "CHANGE_HARNESS_SESSION_SECRET": FAKE_SESSION_SECRET,
                "CHANGE_HARNESS_GITHUB_OAUTH_EXPECTED_OPERATOR": FAKE_OPERATOR,
            }
        )
        return env

    def helper_path(self, host_path: Path) -> str:
        return str(host_path)

    def service_path(self, host_path: Path) -> str:
        return str(host_path)

    def prepare(self) -> dict[str, Any]:
        if not CORE_SRC.is_dir() or not SERVICE_SRC.is_dir():
            raise SkipDrill(
                "local runtime needs a repository checkout with src/ and "
                "services/control-plane/src"
            )
        command = (
            "import fastapi, uvicorn; import change_harness; import control_plane"
        )
        try:
            completed = subprocess.run(
                [self.python, "-c", command],
                env=self._base_env(),
                text=True,
                capture_output=True,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise SkipDrill(f"local Python runtime is unavailable: {error}") from None
        if completed.returncode != 0:
            detail = _tail(completed.stderr or completed.stdout, lines=20)
            raise SkipDrill(
                "local runtime is unavailable; install the core package and "
                f'`change-harness-control-plane[server]` with Python 3.12: {detail}'
            )
        return {"runtime": "local", "python": self.python}

    def run_helper(self, *arguments: str) -> dict[str, Any]:
        completed = subprocess.run(
            [
                self.python,
                str(SCRIPT_PATH),
                "_fixture",
                "--root",
                str(self.scratch),
                *arguments,
            ],
            env=self._base_env(),
            text=True,
            capture_output=True,
            timeout=min(self.timeout, 60),
        )
        document = _extract_json(completed.stdout) or _extract_json(completed.stderr)
        if document is None:
            raise DrillFailure(
                "fixture", f"scratch fixture produced no JSON: {_tail(completed.stderr)}"
            )
        if completed.returncode != 0 and document.get("ok"):
            document["ok"] = False
        return document

    def run_check(self) -> tuple[int, dict[str, Any] | None, str]:
        completed = subprocess.run(
            [self.python, "-m", "change_harness", "server", "--check"],
            env=self._base_env(),
            text=True,
            capture_output=True,
            timeout=min(self.timeout, 60),
        )
        return (
            completed.returncode,
            _extract_json(completed.stdout),
            _tail(completed.stdout + completed.stderr),
        )

    def run_migration(self, host_store: Path) -> tuple[int, dict[str, Any] | None, str]:
        completed = subprocess.run(
            [
                self.python,
                "-m",
                "control_plane.migration",
                "--store",
                self.service_path(host_store),
            ],
            env=self._base_env(),
            text=True,
            capture_output=True,
            timeout=min(self.timeout, 60),
        )
        return (
            completed.returncode,
            _extract_json(completed.stdout) or _extract_json(completed.stderr),
            _tail(completed.stdout + completed.stderr),
        )

    def start_service(self) -> Handle:
        port = _free_port()
        log_path = self.logs_dir / "service.log"
        log_path.write_text("", encoding="utf-8")
        log = log_path.open("w", encoding="utf-8")
        try:
            process = subprocess.Popen(
                [self.python, "-m", "control_plane"],
                env=self._base_env(port),
                stdout=log,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
            )
        finally:
            log.close()
        return self._remember(
            Handle(
                role="service",
                name="new-service",
                port=port,
                process=process,
                log_path=log_path,
            )
        )

    def start_old_runtime(self) -> Handle:
        port = _free_port()
        log_path = self.logs_dir / "fake-old-runtime.log"
        log_path.write_text("", encoding="utf-8")
        log = log_path.open("w", encoding="utf-8")
        try:
            process = subprocess.Popen(
                [
                    self.python,
                    str(SCRIPT_PATH),
                    "_fake-old-runtime",
                    "--store",
                    str(self.main_store),
                    "--port",
                    str(port),
                ],
                env=self._base_env(port),
                stdout=log,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
            )
        finally:
            log.close()
        return self._remember(
            Handle(
                role="old-runtime",
                name="fake-old-runtime",
                port=port,
                process=process,
                log_path=log_path,
            )
        )

    def probe(self, handle: Handle, mode: str) -> dict[str, Any]:
        completed = subprocess.run(
            [
                self.python,
                str(SCRIPT_PATH),
                "_probe",
                "--port",
                str(handle.port),
                "--mode",
                mode,
            ],
            env=self._base_env(handle.port),
            text=True,
            capture_output=True,
            timeout=min(self.timeout, 30),
        )
        document = _extract_json(completed.stdout)
        if document is None:
            return {
                "ok": False,
                "checks": [
                    {
                        "id": "probe",
                        "ok": False,
                        "detail": _tail(completed.stdout + completed.stderr),
                    }
                ],
            }
        return document

    def running(self, handle: Handle) -> bool:
        return handle.process is not None and handle.process.poll() is None

    def wait_exit(self, handle: Handle, timeout: float) -> int:
        if handle.process is None:
            raise DrillFailure(handle.role, "process handle has no process")
        try:
            return int(handle.process.wait(timeout=timeout))
        except subprocess.TimeoutExpired:
            raise DrillFailure(
                f"{handle.role}-exit",
                f"{handle.role} did not exit within {timeout}s",
            ) from None

    def stop(self, handle: Handle) -> None:
        if handle.stopped:
            return
        handle.stopped = True
        process = handle.process
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass

    def logs(self, handle: Handle) -> str:
        if handle.log_path is None or not handle.log_path.is_file():
            return "<no logs>"
        return _tail(handle.log_path.read_text(encoding="utf-8", errors="replace"))


class ImageLab(RuntimeLab):
    def __init__(
        self,
        *args: Any,
        docker: str = "docker",
        image: str = DEFAULT_IMAGE,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.docker = docker
        self.image = image
        self.image_id = ""
        self.env_file = self.scratch / "drill.env"

    def _docker(self) -> str:
        candidate = self.docker
        if os.sep in candidate or (os.altsep and os.altsep in candidate):
            path = Path(candidate).expanduser()
            return str(path) if path.is_file() and os.access(path, os.X_OK) else ""
        return shutil.which(candidate) or ""

    def helper_path(self, host_path: Path) -> str:
        return "/scratch/" + host_path.resolve().relative_to(
            self.scratch.resolve()
        ).as_posix()

    def service_path(self, host_path: Path) -> str:
        resolved = host_path.resolve()
        try:
            relative = resolved.relative_to(self.data_dir.resolve())
        except ValueError:
            return self.helper_path(host_path)
        return "/var/lib/change-harness/" + relative.as_posix()

    def _write_env_file(self) -> None:
        values = {
            "CHANGE_HARNESS_PROVIDERS": "github",
            "CHANGE_HARNESS_EXPECTED_REPO": FAKE_REPO,
            "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": FAKE_WEBHOOK_SECRET,
            "CHANGE_HARNESS_REMOTE_UI": "1",
            "CHANGE_HARNESS_TENANT_ID": FAKE_TENANT,
            "CHANGE_HARNESS_TENANT_PROVIDER": "github",
            "CHANGE_HARNESS_OPERATOR_ID": FAKE_OPERATOR,
            "CHANGE_HARNESS_STORE": "/var/lib/change-harness/" + STORE_NAME,
            "CHANGE_HARNESS_REMOTE_UI_AUDIT_LOG": (
                "/var/log/change-harness/remote-ui-audit.jsonl"
            ),
            "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID": FAKE_CLIENT_ID,
            "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_SECRET": FAKE_CLIENT_SECRET,
            "CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI": (
                "http://127.0.0.1:8765/ui/callback"
            ),
            "CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET": FAKE_STATE_SECRET,
            "CHANGE_HARNESS_SESSION_SECRET": FAKE_SESSION_SECRET,
            "CHANGE_HARNESS_GITHUB_OAUTH_EXPECTED_OPERATOR": FAKE_OPERATOR,
        }
        self.env_file.write_text(
            "".join(f"{key}={value}\n" for key, value in sorted(values.items())),
            encoding="utf-8",
        )
        os.chmod(self.env_file, 0o600)

    def _run_args(self) -> list[str]:
        return [
            self._docker(),
            "run",
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--user",
            "10001:10001",
            "--label",
            "change-harness-drill=1",
            "-v",
            f"{self.data_dir}:/var/lib/change-harness",
            "-v",
            f"{self.audit_dir}:/var/log/change-harness",
            "-v",
            f"{SCRIPT_PATH.parent}:/drill:ro",
            "-v",
            f"{self.scratch}:/scratch",
            "--env-file",
            str(self.env_file),
        ]

    def prepare(self) -> dict[str, Any]:
        docker = self._docker()
        if not docker:
            raise SkipDrill(
                "Docker is unavailable; the image drill cannot run. Install "
                "Docker or rerun with --runtime local for the reduced drill."
            )
        try:
            completed = subprocess.run(
                [docker, "version", "--format", "{{.Server.Version}}"],
                text=True,
                capture_output=True,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise SkipDrill(f"Docker is unavailable; the image drill cannot run: {error}") from None
        if completed.returncode != 0:
            raise SkipDrill(
                "Docker is unavailable; the image drill cannot run: "
                + _tail(completed.stderr or completed.stdout, lines=10)
            )
        try:
            completed = subprocess.run(
                [docker, "image", "inspect", self.image, "--format", "{{.Id}}"],
                text=True,
                capture_output=True,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise SkipDrill(f"local image {self.image!r} cannot be inspected: {error}") from None
        if completed.returncode != 0:
            raise SkipDrill(
                f"local image {self.image!r} is unavailable; build it with "
                "`make control-plane-image` (or pass --image). The drill never "
                "pulls, builds, tags, or pushes an image."
            )
        self.image_id = completed.stdout.strip()
        self._write_env_file()
        return {
            "runtime": "image",
            "docker": docker,
            "image": self.image,
            "image_id": self.image_id,
        }

    def run_helper(self, *arguments: str) -> dict[str, Any]:
        completed = subprocess.run(
            [
                *self._run_args(),
                "--rm",
                self.image,
                "python",
                f"/drill/{SCRIPT_NAME}",
                "_fixture",
                "--root",
                "/scratch",
                *arguments,
            ],
            text=True,
            capture_output=True,
            timeout=min(self.timeout, 60),
        )
        document = _extract_json(completed.stdout) or _extract_json(completed.stderr)
        if document is None:
            raise DrillFailure(
                "fixture", f"scratch fixture produced no JSON: {_tail(completed.stderr)}"
            )
        if completed.returncode != 0 and document.get("ok"):
            document["ok"] = False
        return document

    def run_check(self) -> tuple[int, dict[str, Any] | None, str]:
        completed = subprocess.run(
            [
                *self._run_args(),
                "--rm",
                self.image,
                "ch",
                "server",
                "--check",
            ],
            text=True,
            capture_output=True,
            timeout=min(self.timeout, 60),
        )
        return (
            completed.returncode,
            _extract_json(completed.stdout),
            _tail(completed.stdout + completed.stderr),
        )

    def run_migration(self, host_store: Path) -> tuple[int, dict[str, Any] | None, str]:
        completed = subprocess.run(
            [
                *self._run_args(),
                "--rm",
                self.image,
                "change-harness-control-plane-migrate",
                "--store",
                self.service_path(host_store),
            ],
            text=True,
            capture_output=True,
            timeout=min(self.timeout, 60),
        )
        return (
            completed.returncode,
            _extract_json(completed.stdout) or _extract_json(completed.stderr),
            _tail(completed.stdout + completed.stderr),
        )

    def _start(
        self, role: str, command: list[str] | None
    ) -> Handle:
        name = f"ch-drill-{role}-{secrets.token_hex(5)}"
        completed = subprocess.run(
            [
                *self._run_args(),
                "-d",
                "--name",
                name,
                self.image,
                *(command or []),
            ],
            text=True,
            capture_output=True,
            timeout=min(self.timeout, 60),
        )
        if completed.returncode != 0:
            raise DrillFailure(
                f"{role}-start",
                f"container start failed: {_tail(completed.stderr or completed.stdout)}",
            )
        return self._remember(Handle(role=role, name=name, port=8765))

    def start_service(self) -> Handle:
        return self._start("service", None)

    def start_old_runtime(self) -> Handle:
        return self._start(
            "old-runtime",
            [
                "python",
                f"/drill/{SCRIPT_NAME}",
                "_fake-old-runtime",
                "--store",
                "/var/lib/change-harness/" + STORE_NAME,
                "--port",
                "8765",
            ],
        )

    def probe(self, handle: Handle, mode: str) -> dict[str, Any]:
        completed = subprocess.run(
            [
                self._docker(),
                "exec",
                handle.name,
                "python",
                f"/drill/{SCRIPT_NAME}",
                "_probe",
                "--port",
                str(handle.port),
                "--mode",
                mode,
            ],
            text=True,
            capture_output=True,
            timeout=min(self.timeout, 30),
        )
        document = _extract_json(completed.stdout)
        if document is None:
            return {
                "ok": False,
                "checks": [
                    {
                        "id": "probe",
                        "ok": False,
                        "detail": _tail(completed.stdout + completed.stderr),
                    }
                ],
            }
        return document

    def running(self, handle: Handle) -> bool:
        completed = subprocess.run(
            [
                self._docker(),
                "inspect",
                handle.name,
                "--format",
                "{{.State.Running}}",
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        return completed.returncode == 0 and completed.stdout.strip() == "true"

    def wait_exit(self, handle: Handle, timeout: float) -> int:
        try:
            completed = subprocess.run(
                [self._docker(), "wait", handle.name],
                text=True,
                capture_output=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            raise DrillFailure(
                f"{handle.role}-exit",
                f"{handle.role} did not exit within {timeout}s",
            ) from None
        if completed.returncode != 0:
            raise DrillFailure(
                f"{handle.role}-exit",
                f"could not read exit code: {_tail(completed.stderr)}",
            )
        try:
            return int(completed.stdout.strip())
        except ValueError:
            raise DrillFailure(
                f"{handle.role}-exit", "container wait returned a non-integer"
            ) from None

    def stop(self, handle: Handle) -> None:
        if handle.stopped:
            return
        handle.stopped = True
        subprocess.run(
            [self._docker(), "stop", "--time", "5", handle.name],
            text=True,
            capture_output=True,
            timeout=30,
        )
        subprocess.run(
            [self._docker(), "rm", "-f", handle.name],
            text=True,
            capture_output=True,
            timeout=30,
        )

    def logs(self, handle: Handle) -> str:
        completed = subprocess.run(
            [self._docker(), "logs", "--tail", "80", handle.name],
            text=True,
            capture_output=True,
            timeout=30,
        )
        return _tail(completed.stdout + completed.stderr)


class Drill:
    def __init__(self, lab: RuntimeLab) -> None:
        self.lab = lab
        self.checks: list[dict[str, Any]] = []
        self.details: dict[str, Any] = {}

    def record(self, check: str, ok: bool, detail: str) -> None:
        self.checks.append({"id": check, "ok": bool(ok), "detail": detail})

    def require(self, check: str, ok: bool, detail: str) -> None:
        self.record(check, ok, detail)
        if not ok:
            raise DrillFailure(check, detail)

    def record_probe(self, prefix: str, result: dict[str, Any]) -> None:
        checks = result.get("checks") or []
        for item in checks:
            self.record(
                f"{prefix}.{item.get('id', 'check')}",
                bool(item.get("ok")),
                str(item.get("detail", "")),
            )
        failed = sum(1 for item in checks if not item.get("ok"))
        outcome = "passed" if result.get("ok") else "failed"
        self.require(
            prefix,
            bool(result.get("ok")),
            f"probe {outcome}; {len(checks)} checks, {failed} failed",
        )

    def run(self) -> None:
        lab = self.lab
        self.details = lab.prepare()

        code, document, output = lab.run_check()
        self.require(
            "install.server-check",
            code == 0
            and bool(document and document.get("ok"))
            and document.get("providers") == ["github"],
            f"exit={code} output={output}",
        )

        code, document, output = lab.run_migration(lab.install_store)
        self.require(
            "install.fresh-store",
            code == 0
            and bool(document and document.get("ok"))
            and int(document.get("schema_version", -1)) == SCHEMA_V2,
            f"exit={code} output={output}",
        )
        installed = lab.fixture_schema(lab.install_store)
        self.require(
            "install.schema",
            installed["schema_version"] == SCHEMA_V2
            and installed["has_repo_id"]
            and installed["table_count"] >= SCHEMA_V2_MIN_TABLES,
            json.dumps(installed, sort_keys=True),
        )

        store = lab.main_store
        v1 = lab.fixture_init_v1()
        self.require(
            "store.v1-fixture",
            v1["schema_version"] == SCHEMA_V1
            and v1["schema_name"] == SCHEMA_NAME
            and not v1["has_repo_id"]
            and v1["session_rows"] == 1,
            json.dumps(v1, sort_keys=True),
        )

        old = lab.start_old_runtime()
        try:
            self.record_probe("old-runtime", lab.wait_healthy(old))
            backup_schema = lab.fixture_backup(store, lab.v1_backup)
            self.require(
                "backup.v1",
                backup_schema["schema_version"] == SCHEMA_V1
                and backup_schema["session_rows"] == 1,
                json.dumps(backup_schema, sort_keys=True),
            )
        finally:
            lab.stop(old)

        code, document, output = lab.run_migration(store)
        self.require(
            "upgrade.migrate",
            code == 0 and bool(document and document.get("ok"))
            and int(document.get("schema_version", -1)) == SCHEMA_V2,
            f"exit={code} output={output}",
        )
        v2 = lab.fixture_schema()
        self.require(
            "upgrade.schema",
            v2["schema_version"] == SCHEMA_V2
            and v2["has_repo_id"]
            and v2["session_rows"] == 1,
            json.dumps(v2, sort_keys=True),
        )
        data = lab.fixture_check_data()
        self.require(
            "upgrade.data-preserved",
            data["tenant"] is not None and data["session"] is not None,
            json.dumps(data, sort_keys=True),
        )

        service = lab.start_service()
        try:
            self.record_probe("service", lab.wait_healthy(service))
            self.record_probe("service.full", lab.probe(service, "full"))
        finally:
            lab.stop(service)

        old_on_v2 = lab.start_old_runtime()
        try:
            code = lab.wait_exit(old_on_v2, timeout=min(lab.timeout, 15))
            old_logs = lab.logs(old_on_v2)
        finally:
            lab.stop(old_on_v2)
        self.require(
            "fail-closed.old-runtime-v2",
            code != 0 and "newer than this runtime" in old_logs,
            f"exit={code} logs={old_logs}",
        )

        newer_schema = lab.fixture_backup(store, lab.newer_store)
        self.require(
            "newer-copy.created",
            newer_schema["schema_version"] == SCHEMA_V2,
            json.dumps(newer_schema, sort_keys=True),
        )
        lab.fixture_mark_schema(lab.newer_store, NEWER_SCHEMA)
        code, document, output = lab.run_migration(lab.newer_store)
        self.require(
            "fail-closed.newer-schema",
            code != 0 and bool(document and document.get("ok") is False),
            f"exit={code} output={output}",
        )

        restored = lab.fixture_restore(lab.v1_backup, store)
        self.require(
            "rollback.restore",
            restored["schema_version"] == SCHEMA_V1
            and not restored["has_repo_id"]
            and restored["session_rows"] == 1,
            json.dumps(restored, sort_keys=True),
        )
        data = lab.fixture_check_data()
        self.require(
            "rollback.data-restored",
            data["tenant"] is not None and data["session"] is not None,
            json.dumps(data, sort_keys=True),
        )

        old = lab.start_old_runtime()
        try:
            self.record_probe("rollback.old-runtime", lab.wait_healthy(old))
        finally:
            lab.stop(old)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _prepare_scratch(workdir: str | None) -> Path:
    if workdir:
        base = Path(workdir).expanduser().resolve()
        base.mkdir(parents=True, exist_ok=True)
        scratch = Path(tempfile.mkdtemp(prefix="control-plane-drill-", dir=base))
    else:
        scratch = Path(tempfile.mkdtemp(prefix="control-plane-upgrade-drill-"))
    os.chmod(scratch, 0o755)
    for name in ("data", "audit", "backup", "logs"):
        path = scratch / name
        path.mkdir(mode=0o777)
        os.chmod(path, 0o777)
    return scratch


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run a bounded local control-plane install/upgrade/rollback drill. "
            "The default image mode uses an existing local image and never "
            "pulls, builds, tags, or pushes. Local mode is the reduced "
            "no-Docker variant."
        )
    )
    parser.add_argument(
        "--runtime",
        choices=("image", "local"),
        default="image",
        help="image (default) requires Docker and --image; local uses this "
        "checkout's Python packages and needs the server extra",
    )
    parser.add_argument(
        "--image",
        default=os.environ.get("CONTROL_PLANE_IMAGE") or DEFAULT_IMAGE,
        help=f"local image tag (default: {DEFAULT_IMAGE} or $CONTROL_PLANE_IMAGE)",
    )
    parser.add_argument(
        "--docker",
        default="docker",
        help="docker CLI to use (default: docker)",
    )
    parser.add_argument(
        "--python",
        default=sys.executable,
        help="Python interpreter for local mode (default: this interpreter)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=45.0,
        help="per-phase timeout in seconds (default: 45)",
    )
    parser.add_argument(
        "--workdir",
        default=None,
        help="parent for the scratch directory (default: a new system temp dir)",
    )
    parser.add_argument(
        "--keep",
        action="store_true",
        help="keep the scratch directory and print its path",
    )
    parser.add_argument(
        "--report",
        default=None,
        help="also write the JSON report to this path",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="print phase progress to stderr",
    )
    return parser


def _make_lab(args: argparse.Namespace, scratch: Path) -> RuntimeLab:
    if args.runtime == "image":
        return ImageLab(
            scratch=scratch,
            timeout=args.timeout,
            verbose=args.verbose,
            docker=args.docker,
            image=args.image,
        )
    return LocalLab(
        scratch=scratch,
        timeout=args.timeout,
        verbose=args.verbose,
        python=args.python,
    )


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == "_fixture":
        return _fixture_main(arguments[1:])
    if arguments and arguments[0] == "_fake-old-runtime":
        return _fake_old_runtime_main(arguments[1:])
    if arguments and arguments[0] == "_probe":
        return _probe_main(arguments[1:])

    parser = build_parser()
    args = parser.parse_args(arguments)
    started = time.monotonic()
    try:
        scratch = _prepare_scratch(args.workdir)
    except OSError as error:
        document = {
            "schema": REPORT_SCHEMA,
            "ok": False,
            "status": "failed",
            "runtime": args.runtime,
            "reason": f"scratch directory could not be created: {error}",
            "checks": [],
            "limitations": list(LIMITATIONS),
        }
        print(json.dumps(document, indent=2, sort_keys=True))
        return EXIT_FAIL
    report: dict[str, Any] = {
        "schema": REPORT_SCHEMA,
        "runtime": args.runtime,
        "image": args.image if args.runtime == "image" else None,
        "checks": [],
        "limitations": list(LIMITATIONS),
    }
    lab = _make_lab(args, scratch)
    drill = Drill(lab)
    status = "passed"
    exit_code = EXIT_PASS
    try:
        _log(args, f"scratch={scratch}")
        _log(args, "preflight and scratch store")
        drill.run()
        report["checks"] = drill.checks
    except SkipDrill as error:
        status = "skipped"
        exit_code = EXIT_SKIP
        report["checks"] = drill.checks
        report["reason"] = str(error)
        _log(args, f"skipped: {error}")
    except DrillFailure as error:
        status = "failed"
        exit_code = EXIT_FAIL
        if not any(item["id"] == error.check for item in drill.checks):
            drill.record(error.check, False, error.detail)
        report["checks"] = drill.checks
        report["reason"] = error.detail
        _log(args, f"failed: {error.check}: {error.detail}")
    except Exception as error:  # noqa: BLE001 - bounded report for an unexpected error
        status = "failed"
        exit_code = EXIT_FAIL
        report["checks"] = drill.checks
        report["reason"] = f"{type(error).__name__}: {error}"
        _log(args, f"failed: {type(error).__name__}: {error}")
    finally:
        lab.close()
        report.update(
            {
                "ok": exit_code == EXIT_PASS,
                "status": status,
                "scratch": str(scratch) if args.keep else None,
                "duration_seconds": round(time.monotonic() - started, 3),
                "details": drill.details,
            }
        )
        if not args.keep:
            shutil.rmtree(scratch, ignore_errors=True)
    document = json.dumps(report, indent=2, sort_keys=True)
    print(document)
    if args.report:
        target = Path(args.report).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(document + "\n", encoding="utf-8")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
