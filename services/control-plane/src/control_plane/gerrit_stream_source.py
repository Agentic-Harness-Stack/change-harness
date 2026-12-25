"""Authenticated SSH ``gerrit stream-events`` launcher.

The source builds a strict OpenSSH command (batch mode, pinned known_hosts,
identity-only), spawns it through an injected process factory, feeds output
lines through :class:`GerritStreamParser`, and routes new observations to the
authenticated polling worker's ``handle_observation`` path.  It never enables
password auth or host-key trust-on-first-use, never logs stream lines, and
reconnects with a bounded backoff until the stop event is set.
"""

from __future__ import annotations

import re
import selectors
import subprocess
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from change_harness.hosts.gerrit import GerritHostAdapter
from change_harness.hosts.gerrit_stream import (
    DEFAULT_MAX_LINE_BYTES,
    GerritStreamParser,
)
from .gerrit_worker import GerritPollingWorker
from .settings import Settings

SCHEMA = "change-harness/gerrit-stream-source/v0.1"
DEFAULT_SSH_PORT = 29418
_HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}")
_USER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@+-]{0,127}")


class GerritStreamSourceError(RuntimeError):
    """The SSH stream source is not configured safely."""


def build_ssh_stream_command(
    *,
    host: str,
    user: str,
    known_hosts: str | Path,
    port: int = DEFAULT_SSH_PORT,
    identity: str | Path | None = None,
) -> tuple[str, ...]:
    """Build a strict non-interactive SSH command for ``gerrit stream-events``."""

    if not isinstance(host, str) or _HOST.fullmatch(host.strip()) is None:
        raise GerritStreamSourceError("Gerrit SSH host is invalid")
    if not isinstance(user, str) or _USER.fullmatch(user.strip()) is None:
        raise GerritStreamSourceError("Gerrit SSH user is invalid")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise GerritStreamSourceError("Gerrit SSH port must be between 1 and 65535")
    known_path = _validated_local_path(known_hosts, "known_hosts")
    command = [
        "ssh",
        "-T",
        "-p",
        str(port),
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        f"UserKnownHostsFile={known_path}",
        "-o",
        "IdentitiesOnly=yes",
    ]
    if identity is not None:
        identity_path = _validated_local_path(identity, "identity")
        command.extend(["-i", identity_path])
    command.append(f"{user.strip()}@{host.strip()}")
    command.extend(["gerrit", "stream-events"])
    return tuple(command)


def ssh_source_command_from_settings(settings: Settings) -> tuple[str, ...]:
    """Resolve the SSH stream command from deployment settings."""

    if not isinstance(settings, Settings):
        raise TypeError("settings must be a Settings instance")
    if not settings.gerrit_ssh_host or not settings.gerrit_ssh_user:
        raise GerritStreamSourceError(
            "Gerrit SSH host and user are required for stream-events"
        )
    if not settings.gerrit_ssh_known_hosts:
        raise GerritStreamSourceError(
            "Gerrit SSH known_hosts path is required for stream-events"
        )
    return build_ssh_stream_command(
        host=settings.gerrit_ssh_host,
        user=settings.gerrit_ssh_user,
        known_hosts=settings.gerrit_ssh_known_hosts,
        port=settings.gerrit_ssh_port or DEFAULT_SSH_PORT,
        identity=settings.gerrit_ssh_identity,
    )


def run_ssh_stream_loop(
    command: tuple[str, ...],
    parser: GerritStreamParser,
    worker: GerritPollingWorker,
    *,
    stop_event: threading.Event,
    emit: Callable[[dict[str, object]], None],
    on_connect: Callable[[], Mapping[str, object] | None] | None = None,
    process_factory: Callable[..., Any] = subprocess.Popen,
    reconnect_delay: float = 5.0,
    max_sessions: int | None = None,
    line_limit: int = DEFAULT_MAX_LINE_BYTES,
) -> int:
    """Run SSH stream sessions until stopped, emitting processed reports."""

    if not isinstance(parser, GerritStreamParser):
        raise TypeError("parser must be a GerritStreamParser")
    if not isinstance(worker, GerritPollingWorker):
        raise TypeError("worker must be a GerritPollingWorker")
    if not isinstance(command, tuple) or not command or not all(
        isinstance(item, str) and item for item in command
    ):
        raise GerritStreamSourceError("SSH stream command is invalid")
    if (
        isinstance(reconnect_delay, bool)
        or not isinstance(reconnect_delay, (int, float))
        or reconnect_delay < 0
    ):
        raise ValueError("reconnect_delay must be non-negative")
    if max_sessions is not None and (
        isinstance(max_sessions, bool)
        or not isinstance(max_sessions, int)
        or max_sessions <= 0
    ):
        raise ValueError("max_sessions must be a positive integer or None")
    if isinstance(line_limit, bool) or not isinstance(line_limit, int) or line_limit <= 0:
        raise ValueError("line_limit must be positive")
    _ensure_stream_files(command)
    sessions = 0
    while not stop_event.is_set():
        if max_sessions is not None and sessions >= max_sessions:
            break
        if on_connect is not None:
            try:
                reconciled = on_connect()
            except Exception:
                emit(
                    {
                        "schema": SCHEMA,
                        "stream_error": "startup reconciliation failed",
                    }
                )
            else:
                if reconciled is not None:
                    emit({"schema": SCHEMA, "reconcile": dict(reconciled)})
        process: Any = None
        try:
            process = process_factory(
                list(command),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            stdout = getattr(process, "stdout", None)
            if stdout is None:
                raise GerritStreamSourceError("SSH stream has no stdout pipe")
            _consume_stream(stdout, parser, worker, stop_event, emit, line_limit)
        except Exception:
            emit(
                {
                    "schema": SCHEMA,
                    "stream_error": "SSH stream session failed",
                }
            )
        finally:
            _stop_process(process, force=stop_event.is_set())
        sessions += 1
        if stop_event.is_set():
            break
        if max_sessions is not None and sessions >= max_sessions:
            break
        if stop_event.wait(float(reconnect_delay)):
            break
    return sessions


def _consume_stream(
    stdout: Any,
    parser: GerritStreamParser,
    worker: GerritPollingWorker,
    stop_event: threading.Event,
    emit: Callable[[dict[str, object]], None],
    line_limit: int,
) -> None:
    if hasattr(stdout, "fileno") and _has_fileno(stdout):
        selector = selectors.DefaultSelector()
        try:
            selector.register(stdout, selectors.EVENT_READ)
            while not stop_event.is_set():
                if not selector.select(timeout=0.5):
                    continue
                if not _read_and_process(stdout, parser, worker, emit, line_limit):
                    break
        finally:
            selector.close()
    else:
        while not stop_event.is_set():
            if not _read_and_process(stdout, parser, worker, emit, line_limit):
                break


def _has_fileno(stream: Any) -> bool:
    try:
        return isinstance(stream.fileno(), int)
    except (OSError, ValueError, AttributeError):
        return False


def _read_and_process(
    stdout: Any,
    parser: GerritStreamParser,
    worker: GerritPollingWorker,
    emit: Callable[[dict[str, object]], None],
    line_limit: int,
) -> bool:
    raw = stdout.readline(line_limit + 1)
    if raw == b"" or raw == "":
        return False
    result = parser.feed_line(raw)
    if result.status == "observation" and result.observation is not None:
        emit(worker.handle_observation(result.observation))
    elif result.status == "error":
        emit({"schema": SCHEMA, "stream_error": result.detail})
    return True


def _ensure_stream_files(command: tuple[str, ...]) -> None:
    try:
        port_index = command.index("-p")
    except ValueError:
        port_index = -1
    if port_index < 0 or port_index + 1 >= len(command):
        raise GerritStreamSourceError("SSH stream command is missing a port")
    if (
        "BatchMode=yes" not in command
        or "StrictHostKeyChecking=yes" not in command
        or not any(item.startswith("UserKnownHostsFile=") for item in command)
    ):
        raise GerritStreamSourceError(
            "SSH stream command lacks strict host-key or batch-mode options"
        )
    for index, item in enumerate(command):
        if item.startswith("UserKnownHostsFile="):
            path = Path(item.split("=", 1)[1])
            if not path.is_file():
                raise GerritStreamSourceError("known_hosts file does not exist")
        elif item == "-i" and index + 1 < len(command):
            path = Path(command[index + 1])
            if not path.is_file():
                raise GerritStreamSourceError("SSH identity file does not exist")


def _stop_process(process: Any, *, force: bool) -> None:
    if process is None:
        return
    stdout = getattr(process, "stdout", None)
    if force and hasattr(process, "poll") and process.poll() is None:
        terminate = getattr(process, "terminate", None)
        if callable(terminate):
            try:
                terminate()
            except OSError:
                pass
    wait = getattr(process, "wait", None)
    if callable(wait):
        try:
            wait(timeout=5)
        except Exception:
            kill = getattr(process, "kill", None)
            if callable(kill):
                try:
                    kill()
                except OSError:
                    pass
    if stdout is not None and hasattr(stdout, "close"):
        try:
            stdout.close()
        except OSError:
            pass


def _validated_local_path(value: str | Path, name: str) -> str:
    if not isinstance(value, (str, Path)):
        raise GerritStreamSourceError(f"{name} must be a path")
    text = str(value).strip()
    if not text or any(char.isspace() or ord(char) < 0x20 for char in text):
        raise GerritStreamSourceError(f"{name} path is invalid")
    path = Path(text)
    if not path.is_absolute():
        raise GerritStreamSourceError(f"{name} path must be absolute")
    return str(path)


def stream_source_from_settings(
    settings: Settings,
) -> tuple[str, tuple[str, ...]]:
    """Return ``(host_adapter_project, ssh_command)`` for stream mode."""

    project = settings.gerrit_project
    if not project:
        raise GerritStreamSourceError("Gerrit project is required for stream-events")
    GerritHostAdapter(expected_project=project)
    return project, ssh_source_command_from_settings(settings)


__all__ = [
    "DEFAULT_SSH_PORT",
    "GerritStreamSourceError",
    "SCHEMA",
    "build_ssh_stream_command",
    "run_ssh_stream_loop",
    "ssh_source_command_from_settings",
    "stream_source_from_settings",
]
