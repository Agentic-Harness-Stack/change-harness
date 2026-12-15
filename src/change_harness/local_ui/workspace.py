"""Local workspace registry for multiple repositories.

The registry is the only writable state of the v0.1 console. It stores repo
links and UI preferences, never tokens, app keys, signing keys, or root
material. It lives outside the checkout and is written atomically.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit

from .. import resources
from ..hosts import consumer_config

SCHEMA = "change-harness/workspace/v0.1"
WORKSPACE_ENV = "CHANGE_HARNESS_WORKSPACE"


class WorkspaceError(ValueError):
    """The registry is unreadable or a repo link is invalid."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def default_workspace_path(environ: Mapping[str, str] | None = None) -> Path:
    """Per-user workspace registry, outside the checkout and executable.

    ``CHANGE_HARNESS_WORKSPACE`` is the explicit file override; otherwise the
    registry lives under the platform config directory (XDG on Linux and
    macOS, ``%LOCALAPPDATA%`` on Windows).
    """

    env = os.environ if environ is None else environ
    explicit = env.get(WORKSPACE_ENV)
    if explicit:
        return Path(explicit).expanduser()
    return resources.config_home(env) / "workspace.json"


def _basename(path: str) -> str:
    parts = [part for part in re.split(r"[\\/]+", path.rstrip("\\/")) if part]
    return parts[-1] if parts else path


def _display_path(path: str) -> str:
    try:
        resolved = Path(path).expanduser().resolve()
        relative = resolved.relative_to(Path.home().resolve())
        return "~/" + relative.as_posix()
    except (OSError, RuntimeError, ValueError):
        return _basename(path)


def _remote_url(path: str) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", path, "config", "--get", "remote.origin.url"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=2,
            check=False,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    value = completed.stdout.strip().strip("\r\n\x00")
    if not value or len(value) > 2048:
        return None
    if value.startswith("git@") and ":" in value:
        user_host, remote_path = value.split(":", 1)
        host = user_host.split("@", 1)[-1]
        value = f"https://{host}/{remote_path.lstrip('/')}"
    elif value.startswith("ssh://"):
        try:
            parsed = urlsplit(value)
        except ValueError:
            return None
        ssh_host = parsed.hostname
        if not ssh_host:
            return None
        value = f"https://{ssh_host}{parsed.path}"
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.query or parsed.fragment or parsed.password or parsed.username:
        return None
    path = parsed.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    if not path:
        return None
    return f"https://{parsed.hostname}{path}"


def _repo_id(path: Path, full_name: str) -> str:
    digest = hashlib.sha256(f"{path}\0{full_name}".encode("utf-8")).hexdigest()
    return f"r-{digest[:12]}"


def _infer_full_name(root: Path) -> str:
    config_path = root / "change-harness.yaml"
    if config_path.is_file():
        try:
            config = consumer_config.load_config(
                config_path, infer_from=root, require_repository=False
            )
            if config.repository:
                return config.repository
        except consumer_config.ConsumerConfigError:
            pass
    try:
        return consumer_config.infer_repository(root)
    except consumer_config.ConsumerConfigError:
        name = root.name or "repo"
        safe = "".join(ch if ch.isalnum() or ch in "._-" else "-" for ch in name)
        return f"local/{safe.strip('-') or 'repo'}"


@dataclass(frozen=True)
class RepoEntry:
    repo_id: str
    full_name: str
    path: str
    display_name: str
    pinned: bool = False
    added_at: str = ""
    last_opened_at: str | None = None
    aliases: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, document: Mapping[str, Any]) -> "RepoEntry":
        repo_id = document.get("repo_id")
        full_name = document.get("full_name")
        path = document.get("path")
        if not isinstance(repo_id, str) or not repo_id:
            raise WorkspaceError("repo entry has no repo_id")
        if not isinstance(full_name, str) or not full_name:
            raise WorkspaceError(f"repo {repo_id} has no full_name")
        if not isinstance(path, str) or not path:
            raise WorkspaceError(f"repo {repo_id} has no path")
        aliases_value = document.get("aliases", [])
        aliases = tuple(str(item) for item in aliases_value) if isinstance(aliases_value, list) else ()
        return cls(
            repo_id=repo_id,
            full_name=full_name,
            path=path,
            display_name=str(document.get("display_name") or Path(path).name or full_name),
            pinned=bool(document.get("pinned", False)),
            added_at=str(document.get("added_at") or ""),
            last_opened_at=(
                str(document["last_opened_at"])
                if document.get("last_opened_at")
                else None
            ),
            aliases=aliases,
        )

    def to_document(
        self, *, redact_path: bool = False, include_remote: bool = True
    ) -> dict[str, Any]:
        document: dict[str, Any] = {
            "repo_id": self.repo_id,
            "full_name": self.full_name,
            "path": _basename(self.path) if redact_path else self.path,
            "display_path": _display_path(self.path),
            "remote_url": _remote_url(self.path) if include_remote else None,
            "display_name": self.display_name,
            "pinned": self.pinned,
            "added_at": self.added_at,
            "last_opened_at": self.last_opened_at,
            "aliases": list(self.aliases),
        }
        return document


class Workspace:
    """Read and write the local workspace registry."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path).expanduser() if path is not None else default_workspace_path()
        self._document: dict[str, Any] | None = None
        self._lock = threading.RLock()
        self.load_warning: str | None = None

    @property
    def document(self) -> dict[str, Any]:
        with self._lock:
            if self._document is None:
                self._document = self._load()
            return self._document

    def _empty(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "workspace_id": "local",
            "active_repo_id": None,
            "repos": [],
            "preferences": {
                "language": "zh",
                "theme": "auto",
                "default_landing": "auto",
            },
        }

    def _quarantine(self, reason: str) -> dict[str, Any]:
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        backup = self.path.with_name(f"{self.path.name}.corrupt-{timestamp}")
        try:
            if self.path.exists():
                self.path.replace(backup)
                self.load_warning = f"{reason}; moved to {backup.name}"
            else:
                self.load_warning = reason
        except OSError:
            self.load_warning = reason
        return self._empty()

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return self._empty()
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return self._quarantine(f"cannot read workspace registry: {exc.__class__.__name__}")
        if not isinstance(document, dict):
            return self._quarantine("workspace registry is not a JSON object")
        if document.get("schema") != SCHEMA:
            return self._quarantine(
                f"unsupported workspace schema: {document.get('schema')!r}"
            )
        repos = document.get("repos")
        if not isinstance(repos, list):
            return self._quarantine("workspace registry has no repos list")
        try:
            entries = [
                RepoEntry.from_mapping(item) for item in repos if isinstance(item, Mapping)
            ]
        except WorkspaceError as exc:
            return self._quarantine(str(exc))
        document["repos"] = [entry.to_document() for entry in entries]
        document.setdefault("workspace_id", "local")
        document.setdefault("active_repo_id", None)
        document.setdefault("preferences", self._empty()["preferences"])
        return document

    def _save(self, document: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(document, indent=2, sort_keys=True) + "\n"
        descriptor, temporary_name = tempfile.mkstemp(
            dir=self.path.parent,
            prefix=f".{self.path.name}.",
            suffix=".tmp",
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        finally:
            if temporary.exists():
                temporary.unlink(missing_ok=True)
        self._document = document

    def entries(self) -> list[RepoEntry]:
        repos = self.document["repos"]
        return [RepoEntry.from_mapping(item) for item in repos]

    def get(self, repo_id: str) -> RepoEntry | None:
        for entry in self.entries():
            if entry.repo_id == repo_id:
                return entry
        return None

    def active(self) -> RepoEntry | None:
        active_id = self.document.get("active_repo_id")
        if isinstance(active_id, str):
            entry = self.get(active_id)
            if entry is not None:
                return entry
        entries = self.entries()
        return entries[0] if entries else None

    def add(self, root: Path | str, full_name: str | None = None) -> RepoEntry:
        with self._lock:
            return self._add_locked(root, full_name)

    def _add_locked(self, root: Path | str, full_name: str | None = None) -> RepoEntry:
        try:
            resolved = Path(root).expanduser().resolve()
        except (OSError, ValueError) as exc:
            raise WorkspaceError("invalid repository path") from exc
        if not resolved.is_dir():
            raise WorkspaceError(f"not a directory: {_basename(str(resolved))}")
        if not (resolved / ".git").exists() and not (resolved / "change-harness.yaml").is_file():
            raise WorkspaceError(
                "not a git checkout or change-harness repository: "
                f"{_basename(str(resolved))}"
            )
        inferred = (full_name or _infer_full_name(resolved)).strip()
        if not inferred:
            raise WorkspaceError("could not infer owner/name; pass it explicitly")
        document = dict(self.document)
        repos = [dict(item) for item in document["repos"]]
        now = _now()
        for index, item in enumerate(repos):
            if Path(str(item.get("path", ""))).resolve() == resolved:
                existing = RepoEntry.from_mapping(item)
                updated = replace(
                    existing,
                    full_name=inferred,
                    display_name=resolved.name or existing.display_name,
                    last_opened_at=now,
                )
                repos[index] = updated.to_document()
                document["repos"] = repos
                document["active_repo_id"] = existing.repo_id
                self._save(document)
                return updated
        entry = RepoEntry(
            repo_id=_repo_id(resolved, inferred),
            full_name=inferred,
            path=str(resolved),
            display_name=resolved.name or inferred.split("/")[-1],
            added_at=now,
            last_opened_at=now,
        )
        repos.append(entry.to_document())
        document["repos"] = repos
        document["active_repo_id"] = entry.repo_id
        self._save(document)
        return entry

    def remove(self, repo_id: str) -> bool:
        with self._lock:
            return self._remove_locked(repo_id)

    def _remove_locked(self, repo_id: str) -> bool:
        document = dict(self.document)
        repos = [dict(item) for item in document["repos"]]
        remaining = [item for item in repos if item.get("repo_id") != repo_id]
        if len(remaining) == len(repos):
            return False
        document["repos"] = remaining
        if document.get("active_repo_id") == repo_id:
            document["active_repo_id"] = (
                remaining[0].get("repo_id") if remaining else None
            )
        self._save(document)
        return True

    def prune_missing(self) -> list[str]:
        """Remove links whose local checkout no longer exists.

        This only edits the local registry; it never deletes files. It is safe
        for cleaning up stale test/temporary checkouts accumulated by older
        local-console runs.
        """

        with self._lock:
            document = dict(self.document)
            repos = [dict(item) for item in document["repos"]]
            kept: list[dict[str, object]] = []
            removed: list[str] = []
            for item in repos:
                path = Path(str(item.get("path", "")))
                if path.is_dir():
                    kept.append(item)
                else:
                    removed.append(str(item.get("repo_id", "")))
            if removed:
                document["repos"] = kept
                if document.get("active_repo_id") in removed:
                    document["active_repo_id"] = kept[0].get("repo_id") if kept else None
                self._save(document)
            return removed

    def set_active(self, repo_id: str) -> RepoEntry:
        with self._lock:
            return self._set_active_locked(repo_id)

    def _set_active_locked(self, repo_id: str) -> RepoEntry:
        entry = self.get(repo_id)
        if entry is None:
            raise WorkspaceError(f"unknown repo: {repo_id}")
        document = dict(self.document)
        repos = [dict(item) for item in document["repos"]]
        for item in repos:
            if item.get("repo_id") == repo_id:
                item["last_opened_at"] = _now()
        document["repos"] = repos
        document["active_repo_id"] = repo_id
        self._save(document)
        updated = self.get(repo_id)
        if updated is None:
            raise WorkspaceError(f"unknown repo after update: {repo_id}")
        return updated

    def summary(self) -> dict[str, Any]:
        document = self.document
        return {
            "schema": "change-harness/workspace-summary/v0.1",
            "workspace_id": document.get("workspace_id", "local"),
            "active_repo_id": document.get("active_repo_id"),
            "preferences": document.get("preferences", {}),
            "repos": [entry.to_document(redact_path=True) for entry in self.entries()],
            "warnings": [self.load_warning] if self.load_warning else [],
        }
