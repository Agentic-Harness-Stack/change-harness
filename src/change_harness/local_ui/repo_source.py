"""Resolve a local checkout or clone a hosted repository for the local UI.

The add-repo dialog accepts one source value. A URL is validated, normalized,
and cloned through git without a shell; an absolute local path is used in
place. Both paths end at a normal ``Workspace.add`` call.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, NoReturn, Sequence
from urllib.parse import urlsplit

from .. import resources

SOURCE_SCHEMA = "change-harness/repo-source/v0.1"
_SCHEME_URL = re.compile(r"^(https?|ssh|git)://", re.IGNORECASE)
_SCP_URL = re.compile(r"^[A-Za-z0-9._-]+@[A-Za-z0-9.-]+:.+$")
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
_MAX_URL_CHARS = 2048
_GIT_TIMEOUT = 300.0


class RepoSourceError(ValueError):
    """The source is invalid or a clone could not be completed."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class RepoSource:
    kind: str
    local_path: Path
    full_name: str | None = None
    remote_url: str | None = None
    host: str | None = None
    clone_path: Path | None = None

    def document(self) -> dict[str, object]:
        return {
            "schema": SOURCE_SCHEMA,
            "kind": self.kind,
            "full_name": self.full_name,
            "host": self.host,
            "remote_url": self.remote_url,
            "local_path": str(self.local_path),
        }


def _fail(code: str, message: str) -> NoReturn:
    raise RepoSourceError(code, message)


def _normalize_url(value: str) -> tuple[str, str, str]:
    if len(value) > _MAX_URL_CHARS:
        _fail("ui.workspace.url_too_long", "repository URL is too long")
    if _SCP_URL.fullmatch(value):
        user_host, path = value.split(":", 1)
        host = user_host.rsplit("@", 1)[-1].strip().lower()
        if not host or not path:
            _fail("ui.workspace.url_invalid", "repository URL is invalid")
        normalized = f"ssh://{user_host}/{path.lstrip('/')}"
        return normalized, host, path
    parsed = urlsplit(value)
    if parsed.scheme.lower() not in {"http", "https", "ssh", "git"}:
        _fail("ui.workspace.url_scheme", "only http(s), ssh, or git URLs are supported")
    if parsed.password or (
        parsed.username and parsed.scheme.lower() != "ssh"
    ):
        _fail(
            "ui.workspace.url_credentials",
            "do not put credentials in the URL; use a local credential helper or SSH",
        )
    host = (parsed.hostname or "").strip().lower()
    if not host:
        _fail("ui.workspace.url_invalid", "repository URL has no host")
    if parsed.query or parsed.fragment:
        _fail("ui.workspace.url_invalid", "repository URL must not contain query or fragment")
    path = parsed.path
    if not path or path == "/":
        _fail("ui.workspace.url_invalid", "repository URL must include an owner/name path")
    return value.rstrip("/"), host, path


def _clean_full_name(path: str) -> str:
    parts = [part for part in path.replace("\\", "/").split("/") if part]
    if not parts:
        _fail("ui.workspace.url_invalid", "repository URL must include an owner/name path")
    if any(part in {".", ".."} or "\x00" in part or part.startswith("-") for part in parts):
        _fail("ui.workspace.url_invalid", "repository path contains invalid segments")
    if parts[-1].lower().endswith(".git"):
        parts[-1] = parts[-1][:-4]
        if not parts[-1]:
            _fail("ui.workspace.url_invalid", "repository path has an empty name")
    if len(parts) < 2:
        _fail("ui.workspace.url_invalid", "repository URL must include an owner and name")
    return "/".join(parts)


def _clone_destination(clone_root: Path, host: str, full_name: str) -> Path:
    safe_host = re.sub(r"[^A-Za-z0-9._-]", "-", host).strip(".-") or "host"
    parts = [_clone_part(part) for part in full_name.split("/")]
    return clone_root / safe_host / Path(*parts)


def _clone_part(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]", "-", value).strip(".-")
    if not safe:
        _fail("ui.workspace.url_invalid", "repository path has an invalid segment")
    return safe


def _local_source(value: str, *, require_absolute: bool = False) -> Path:
    try:
        path = Path(value).expanduser()
    except (OSError, ValueError) as exc:
        raise RepoSourceError(
            "ui.workspace.path_invalid", "local repository path is invalid"
        ) from exc
    if require_absolute and not path.is_absolute():
        _fail("ui.workspace.path_invalid", "local repository path must be absolute")
    try:
        return path.resolve()
    except (OSError, ValueError) as exc:
        raise RepoSourceError(
            "ui.workspace.path_invalid", "local repository path is invalid"
        ) from exc


def parse_repo_source(
    value: object,
    *,
    clone_root: Path | None = None,
) -> RepoSource:
    if not isinstance(value, str) or not value.strip():
        _fail("ui.workspace.source_required", "a repository URL or local path is required")
    text = value.strip()
    if "\x00" in text:
        _fail("ui.workspace.source_invalid", "repository source contains a NUL")
    if _SCHEME_URL.match(text) or _SCP_URL.fullmatch(text):
        url, host, raw_path = _normalize_url(text)
        full_name = _clean_full_name(raw_path)
        root = Path(clone_root or (resources.state_home() / "repos")).expanduser().resolve()
        destination = _clone_destination(root, host, full_name)
        return RepoSource(
            kind="hosted",
            local_path=destination,
            full_name=full_name,
            remote_url=url,
            host=host,
            clone_path=destination,
        )
    if _WINDOWS_DRIVE.match(text):
        path = _local_source(text)
    elif text.startswith(("/", "~")):
        path = _local_source(text, require_absolute=False)
    else:
        _fail(
            "ui.workspace.source_invalid",
            "enter a GitHub/GitLab URL or an absolute local repository path",
        )
    return RepoSource(kind="local", local_path=path)


def _run_git(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout: float = _GIT_TIMEOUT,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd is not None else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        env=env,
    )


def _redact(value: str, source: RepoSource) -> str:
    if source.remote_url:
        value = value.replace(source.remote_url, "<repository>")
    return value


def _existing_checkout(source: RepoSource) -> bool:
    destination = source.clone_path
    if destination is None or not destination.exists():
        return False
    if not destination.is_dir():
        _fail("ui.workspace.destination_exists", "clone destination is not a directory")
    if not (destination / ".git").exists():
        try:
            empty = not any(destination.iterdir())
        except OSError:
            empty = False
        if empty:
            return False
        _fail(
            "ui.workspace.destination_exists",
            "clone destination exists and is not a git checkout",
        )
    completed = _run_git(["remote", "get-url", "origin"], cwd=destination)
    if completed.returncode != 0:
        _fail(
            "ui.workspace.destination_exists",
            "clone destination is a git checkout without an origin",
        )
    existing_url = completed.stdout.strip().rstrip("/")
    remote_url = (source.remote_url or "").rstrip("/")
    if existing_url and existing_url.removesuffix(".git") != remote_url.removesuffix(".git"):
        _fail(
            "ui.workspace.destination_exists",
            "clone destination already points at a different repository",
        )
    return True


def materialize_repo_source(
    source: RepoSource,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = _run_git,
) -> Path:
    """Clone a hosted source or validate a local source; return a checkout path."""

    if source.kind == "local":
        path = source.local_path
        if not path.is_dir():
            _fail("ui.workspace.path_missing", "local repository path does not exist")
        if not (path / ".git").exists() and not (path / "change-harness.yaml").is_file():
            _fail(
                "ui.workspace.path_invalid",
                "local path is not a git checkout or change-harness repository",
            )
        return path
    clone_path = source.clone_path
    if clone_path is None or source.remote_url is None:
        _fail("ui.workspace.source_invalid", "hosted repository source is incomplete")
    destination = clone_path
    if _existing_checkout(source):
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        try:
            destination.rmdir()
        except OSError as exc:
            raise RepoSourceError(
                "ui.workspace.destination_exists",
                "clone destination exists and is not an empty directory",
            ) from exc
    try:
        completed = runner(
            ["clone", "--", source.remote_url, str(destination)],
            cwd=destination.parent,
            timeout=_GIT_TIMEOUT,
        )
    except subprocess.TimeoutExpired as exc:
        raise RepoSourceError(
            "ui.workspace.clone_timeout", "repository clone timed out"
        ) from exc
    except OSError as exc:
        raise RepoSourceError(
            "ui.workspace.clone_failed", "git is unavailable"
        ) from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        detail = " ".join(detail.split())[-500:]
        message = "repository clone failed"
        if detail:
            message += f": {_redact(detail, source)}"
        _fail("ui.workspace.clone_failed", message)
    if not (destination / ".git").exists():
        _fail("ui.workspace.clone_failed", "git clone did not produce a checkout")
    return destination


__all__ = [
    "RepoSource",
    "RepoSourceError",
    "materialize_repo_source",
    "parse_repo_source",
]
