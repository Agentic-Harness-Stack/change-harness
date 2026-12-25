"""Canonical Gerrit remote, web URL, and ``.gitreview`` parsing.

Private Gerrit instances often live on internal hostnames that do not contain
``gerrit`` and may be reached through a gitweb summary URL such as
``https://gerrit.example.test/gitweb?p=team%2Fproject.git;a=summary``.  Host
detection must not guess from a hostname substring alone: this module extracts
the canonical project path, web/API base, and SSH endpoint from the shapes a
consumer actually has (git remote, gitweb URL, or ``.gitreview``).

The module is pure and read-only.  It never opens a socket, reads credential
material, or writes files.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import SplitResult, unquote, urlsplit

SCHEMA = "change-harness/gerrit-remote/v0.1"
DEFAULT_SSH_PORT = 29418

_PROJECT_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_HOSTNAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")
_BRANCH = re.compile(r"[A-Za-z0-9._/-]{1,255}")
_USER = re.compile(r"[A-Za-z0-9._@+-]{1,128}")
_RESERVED_WEB_SEGMENTS = frozenset(
    {
        "a",
        "admin",
        "c",
        "login",
        "logout",
        "plugins",
        "q",
        "static",
    }
)
_SCP_REMOTE = re.compile(
    r"^(?:(?P<user>[^@\s]+)@)?(?P<host>[A-Za-z0-9._-]+):(?P<path>\S+)$"
)


class GerritRemoteError(ValueError):
    """The value cannot be interpreted as a Gerrit remote or web URL."""


@dataclass(frozen=True)
class GerritRemote:
    """Canonical facts extracted from one Gerrit remote or web URL."""

    project: str
    source: str = "remote"
    web_base_url: str | None = None
    ssh_host: str | None = None
    ssh_port: int | None = None
    ssh_user: str | None = None
    default_branch: str | None = None
    username: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": SCHEMA,
            "project": self.project,
            "source": self.source,
            "web_base_url": self.web_base_url,
            "ssh_host": self.ssh_host,
            "ssh_port": self.ssh_port,
            "ssh_user": self.ssh_user,
            "default_branch": self.default_branch,
        }


def normalize_project(value: object, *, name: str = "project") -> str:
    """Validate and normalize a Gerrit project path."""

    if not isinstance(value, str):
        raise GerritRemoteError(f"{name} must be a non-empty string")
    text = value.strip()
    if not text:
        raise GerritRemoteError(f"{name} must be a non-empty string")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        raise GerritRemoteError(f"{name} must not contain control characters")
    text = text.strip("/")
    if text.lower().endswith(".git"):
        text = text[:-4]
    if not text or len(text) > 300:
        raise GerritRemoteError(f"{name} must be a URL-safe project path")
    segments = text.split("/")
    for segment in segments:
        if segment in {".", ".."} or segment.startswith("-"):
            raise GerritRemoteError(f"{name} must be a URL-safe project path")
        if _PROJECT_SEGMENT.fullmatch(segment) is None:
            raise GerritRemoteError(f"{name} must be a URL-safe project path")
    return "/".join(segments)


def parse_gitweb_url(url: str) -> GerritRemote:
    """Parse a gitweb summary URL (``.../gitweb?p=PROJECT.git;a=summary``)."""

    if not isinstance(url, str):
        raise GerritRemoteError("URL must be a string")
    try:
        parts = urlsplit(url.strip())
        parts.port
    except ValueError:
        raise GerritRemoteError("URL is invalid") from None
    if parts.scheme.lower() not in {"http", "https"}:
        raise GerritRemoteError("gitweb URL must use http or https")
    if not parts.hostname or parts.username is not None or parts.password is not None:
        raise GerritRemoteError("gitweb URL must identify a host without credentials")
    if parts.path.rstrip("/").rsplit("/", 1)[-1].lower() != "gitweb":
        raise GerritRemoteError("URL is not a gitweb URL")
    query = _parse_query(parts.query)
    raw_project = query.get("p")
    if not raw_project:
        raise GerritRemoteError("gitweb URL is missing the project parameter")
    project = normalize_project(raw_project, name="gitweb project")
    return GerritRemote(
        project=project,
        source="gitweb",
        web_base_url=_origin(parts),
    )


def parse_gerrit_remote(value: object) -> GerritRemote:
    """Parse an HTTPS/SSH/scp Gerrit clone URL or Gitweb summary URL."""

    if not isinstance(value, str):
        raise GerritRemoteError("remote must be a string")
    text = value.strip()
    if not text or any(char in text for char in "\r\n\0"):
        raise GerritRemoteError("remote is empty or contains control characters")
    if "://" in text:
        return _parse_url_remote(text)
    if _SCP_REMOTE.fullmatch(text) is not None:
        return _parse_scp_remote(text)
    raise GerritRemoteError("remote must be an http(s), ssh, or scp-like URL")


def parse_gitreview(text: str, *, source: str = "gitreview") -> GerritRemote:
    """Parse a ``.gitreview`` file without accepting credentials."""

    if not isinstance(text, str):
        raise GerritRemoteError(".gitreview must be text")
    if len(text) > 64 * 1024:
        raise GerritRemoteError(".gitreview is too large")
    values: dict[str, str] = {}
    section: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if section not in {None, "gerrit"} or "=" not in line:
            continue
        key, raw_value = line.split("=", 1)
        key = key.strip().lower()
        raw_value = raw_value.strip()
        if key in {"host", "port", "project", "defaultbranch", "username"}:
            if any(ord(char) < 0x20 or ord(char) == 0x7F for char in raw_value):
                raise GerritRemoteError(".gitreview contains control characters")
            values[key] = raw_value
    project = values.get("project")
    host = values.get("host")
    if not project:
        raise GerritRemoteError(".gitreview is missing project")
    if not host:
        raise GerritRemoteError(".gitreview is missing host")
    web_base: str | None = None
    ssh_host = host
    if "://" in host:
        web_base = _validated_web_base(host)
        ssh_host = urlsplit(web_base).hostname or ""
    else:
        _validate_host(host)
        ssh_host = host.lower()
    port = DEFAULT_SSH_PORT
    if values.get("port"):
        port = _parse_port(values["port"])
    branch = values.get("defaultbranch")
    if branch is not None and _BRANCH.fullmatch(branch) is None:
        raise GerritRemoteError(".gitreview defaultbranch is invalid")
    username = values.get("username")
    if username is not None and _USER.fullmatch(username) is None:
        raise GerritRemoteError(".gitreview username is invalid")
    return GerritRemote(
        project=normalize_project(project),
        source=source,
        web_base_url=web_base,
        ssh_host=ssh_host.lower() or None,
        ssh_port=port,
        ssh_user=username,
        default_branch=branch,
        username=username,
    )


def read_gitreview(root: Path | str) -> GerritRemote | None:
    """Read ``<root>/.gitreview`` if present and safe; otherwise return ``None``."""

    base = Path(root)
    path = base / ".gitreview"
    try:
        if path.is_symlink() or not path.is_file():
            return None
        if path.stat().st_size > 64 * 1024:
            return None
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    try:
        return parse_gitreview(text)
    except GerritRemoteError:
        return None


def looks_like_gerrit_remote(value: object) -> bool:
    """Return whether a remote is unambiguously a Gerrit URL.

    A hostname hint (``gerrit``), a gitweb summary URL, an SSH port 29418, or
    an authenticated ``/a/`` clone path is an explicit Gerrit signal.  Generic
    private hostnames without any of those signals stay unclassified instead of
    being guessed as Gerrit.
    """

    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip()
    if "://" in text:
        try:
            parts = urlsplit(text)
            port = parts.port
        except ValueError:
            return False
        hostname = (parts.hostname or "").lower()
        if "gerrit" in hostname:
            return True
        if parts.scheme.lower() in {"http", "https"} and parts.path.rstrip("/").endswith("/gitweb"):
            return True
        if port == DEFAULT_SSH_PORT:
            return True
        if parts.scheme.lower() in {"http", "https", "ssh"} and parts.path.startswith("/a/"):
            return True
        return False
    match = _SCP_REMOTE.fullmatch(text)
    if match is None:
        return False
    return "gerrit" in match.group("host").lower()


def _parse_url_remote(text: str) -> GerritRemote:
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise GerritRemoteError("remote URL is invalid") from None
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https", "ssh", "git"}:
        raise GerritRemoteError("remote URL must use http(s), ssh, or git")
    if not parts.hostname:
        raise GerritRemoteError("remote URL must identify a host")
    if scheme in {"http", "https", "git"} and (
        parts.username is not None or parts.password is not None
    ):
        raise GerritRemoteError("remote URL must identify a host without credentials")
    if scheme == "ssh" and parts.password is not None:
        raise GerritRemoteError("SSH remote URL must not embed a password")
    if scheme in {"http", "https"} and parts.path.rstrip("/").endswith("/gitweb"):
        if not parts.query:
            raise GerritRemoteError("gitweb URL is missing the project parameter")
        return parse_gitweb_url(text)
    if scheme in {"http", "https"} and "?" in text:
        # A Gerrit change or plugin URL is not a clone remote.
        if any(segment in {"c", "+"} for segment in parts.path.split("/")):
            raise GerritRemoteError("Gerrit web URL is not a clone remote")
    raw_path = parts.path
    if scheme in {"http", "https"} and raw_path.startswith("/a/"):
        raw_path = raw_path[2:]
    if scheme in {"http", "https"}:
        segments = [part for part in raw_path.strip("/").split("/") if part]
        if segments and segments[0] in _RESERVED_WEB_SEGMENTS:
            raise GerritRemoteError("Gerrit web URL is not a clone remote")
    project = normalize_project(raw_path)
    if scheme in {"http", "https"}:
        return GerritRemote(
            project=project,
            source="web",
            web_base_url=_origin(parts),
        )
    user = parts.username
    host = parts.hostname.lower()
    _validate_host(host)
    return GerritRemote(
        project=project,
        source="ssh",
        ssh_host=host,
        ssh_port=port if port is not None else DEFAULT_SSH_PORT,
        ssh_user=user,
    )


def _parse_scp_remote(text: str) -> GerritRemote:
    match = _SCP_REMOTE.fullmatch(text)
    if match is None:
        raise GerritRemoteError("remote must be an scp-like Git URL")
    host = match.group("host").lower()
    _validate_host(host)
    path = match.group("path")
    if path.startswith(("/", ".")):
        raise GerritRemoteError("scp-like remote path is invalid")
    user = match.group("user")
    if user is not None and _USER.fullmatch(user) is None:
        raise GerritRemoteError("scp-like remote user is invalid")
    return GerritRemote(
        project=normalize_project(path),
        source="scp",
        ssh_host=host,
        ssh_port=DEFAULT_SSH_PORT,
        ssh_user=user,
    )


def _origin(parts: SplitResult) -> str:
    hostname = parts.hostname
    if not hostname:
        raise GerritRemoteError("URL is missing a host")
    host = f"[{hostname}]" if ":" in hostname else hostname
    return f"{parts.scheme.lower()}://{host}" + (
        f":{parts.port}" if parts.port is not None else ""
    )


def _parse_query(query: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for part in re.split(r"[;&]", query):
        if "=" not in part:
            continue
        key, raw_value = part.split("=", 1)
        key = unquote(key.strip())
        if key == "p" and key not in values:
            values[key] = unquote(raw_value.strip())
    return values


def _parse_port(value: str) -> int:
    if not value.isascii() or not value.isdigit():
        raise GerritRemoteError(".gitreview port must be a positive integer")
    port = int(value)
    if port <= 0 or port > 65535:
        raise GerritRemoteError(".gitreview port must be between 1 and 65535")
    return port


def _validate_host(host: str) -> None:
    if not host or _HOSTNAME.fullmatch(host) is None or len(host) == 1:
        raise GerritRemoteError("remote host is invalid")


def resolve_gerrit_remote(
    remote_url: str | None = None,
    *,
    root: Path | str | None = None,
    project: str | None = None,
    web_base_url: str | None = None,
) -> GerritRemote:
    """Resolve explicit inputs, a ``.gitreview`` file, and a remote URL.

    Explicit project/web base values win over derived ones.  A ``.gitreview``
    file contributes SSH facts and default branch; a clone remote contributes
    the web base or SSH endpoint.  Conflicting explicit project names fail
    closed rather than silently choosing one.
    """

    base = read_gitreview(root) if root is not None else None
    parsed: GerritRemote | None = None
    if isinstance(remote_url, str) and remote_url.strip():
        try:
            parsed = parse_gerrit_remote(remote_url)
        except GerritRemoteError:
            parsed = None
    candidates = [
        normalize_project(project) if project is not None else None,
        base.project if base is not None else None,
        parsed.project if parsed is not None else None,
    ]
    projects = {value for value in candidates if value is not None}
    if len(projects) > 1:
        raise GerritRemoteError("conflicting Gerrit project bindings")
    if not projects:
        raise GerritRemoteError("Gerrit project is not configured")
    canonical = projects.pop()
    if base is not None and parsed is not None and base.project != parsed.project:
        raise GerritRemoteError("gitreview and remote project disagree")
    if project is not None:
        source = "explicit"
    elif base is not None:
        source = base.source
    elif parsed is not None:
        source = parsed.source
    else:
        raise GerritRemoteError("Gerrit project is not configured")
    resolved_web = web_base_url or (
        parsed.web_base_url if parsed is not None else None
    ) or (base.web_base_url if base is not None else None)
    if resolved_web is not None:
        resolved_web = _validated_web_base(resolved_web)
    ssh_host = (parsed.ssh_host if parsed is not None else None) or (
        base.ssh_host if base is not None else None
    )
    ssh_port = (parsed.ssh_port if parsed is not None else None) or (
        base.ssh_port if base is not None else None
    )
    ssh_user = (parsed.ssh_user if parsed is not None else None) or (
        base.ssh_user if base is not None else None
    )
    return GerritRemote(
        project=canonical,
        source=source,
        web_base_url=resolved_web,
        ssh_host=ssh_host,
        ssh_port=ssh_port,
        ssh_user=ssh_user,
        default_branch=base.default_branch if base is not None else None,
        username=base.username if base is not None else None,
    )


def _validated_web_base(value: str) -> str:
    try:
        parts = urlsplit(value.strip())
        parts.port
    except ValueError:
        raise GerritRemoteError("web base URL is invalid") from None
    if parts.scheme.lower() not in {"http", "https"}:
        raise GerritRemoteError("web base URL must use http or https")
    if not parts.hostname or parts.username is not None or parts.password is not None:
        raise GerritRemoteError("web base URL must identify a host without credentials")
    if parts.path not in {"", "/"} or parts.query or parts.fragment:
        raise GerritRemoteError("web base URL must be an origin without a path")
    return _origin(parts)


__all__ = [
    "DEFAULT_SSH_PORT",
    "GerritRemote",
    "GerritRemoteError",
    "SCHEMA",
    "looks_like_gerrit_remote",
    "normalize_project",
    "parse_gerrit_remote",
    "parse_gitreview",
    "parse_gitweb_url",
    "read_gitreview",
    "resolve_gerrit_remote",
]
