"""Supervised standalone Gerrit polling worker entrypoint.

The deployment supplies the gate callable as ``module:attribute`` (or
``module.attribute``) through ``--gate-module`` or
``CHANGE_HARNESS_GATE_MODULE``.  The entrypoint builds the HTTPS transport,
``HostClient``, ``ControlPlaneService``, and ``GerritPollingWorker`` from
``Settings.from_env()``, runs ``poll_once`` on an interval, and logs one
compact JSON report per poll without secrets.  SIGTERM/SIGINT stop the loop
after the current poll so a supervisor can restart the process cleanly.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import signal
import sys
import threading
from collections.abc import Callable, Sequence
from typing import Any, TextIO

from change_harness.hosts.gerrit import GerritHostAdapter
from change_harness.hosts.gerrit_stream import GerritStreamParser

from .clients import UrllibTransport
from .gerrit_stream_source import (
    GerritStreamSourceError,
    run_ssh_stream_loop,
    stream_source_from_settings,
)
from .gerrit_worker import GerritPollingWorker
from .service import ControlPlaneService, Gate
from .settings import ConfigurationError, Settings

SCHEMA = "change-harness/gerrit-worker-process/v0.1"


class GerritWorkerMainError(RuntimeError):
    """The worker process entrypoint is not configured safely."""


def load_gate(spec: str) -> Gate:
    """Load a deployment-owned gate callable from ``module:attribute``."""

    if not isinstance(spec, str) or not spec.strip():
        raise GerritWorkerMainError(
            "gate module is required (module:attribute)"
        )
    text = spec.strip()
    separator = ":" if ":" in text else "."
    if separator not in text:
        raise GerritWorkerMainError(
            "gate module must be module:attribute or module.attribute"
        )
    module_name, attribute = text.rsplit(separator, 1)
    if not module_name or not attribute or not all(
        part.isidentifier() for part in module_name.split(".")
    ) or not attribute.isidentifier():
        raise GerritWorkerMainError("gate module reference is invalid")
    try:
        module = importlib.import_module(module_name)
    except Exception:
        raise GerritWorkerMainError("gate module could not be imported") from None
    candidate = getattr(module, attribute, None)
    if not callable(candidate):
        raise GerritWorkerMainError("gate reference is not callable")
    return candidate  # type: ignore[return-value]


def build_worker(
    settings: Settings,
    gate: Gate,
    *,
    transport: Any = None,
    host_transport: Any = None,
) -> GerritPollingWorker:
    """Build the worker with its real control-plane service and host client."""

    if not isinstance(settings, Settings):
        raise TypeError("settings must be a Settings instance")
    if not callable(gate):
        raise TypeError("gate must be callable")
    api_transport = host_transport or UrllibTransport(
        ca_bundle=settings.gerrit_ca_bundle
    )
    host_client = _host_client(api_transport, settings)
    service = ControlPlaneService(settings, gate=gate, host_client=host_client)
    return GerritPollingWorker(
        settings, service, transport=transport
    )


def _host_client(transport: Any, settings: Settings) -> Any:
    from .clients import HostClient

    base_url = settings.gerrit_base_url
    if not isinstance(base_url, str) or not base_url.strip():
        raise ConfigurationError("Gerrit base URL is required for the worker")
    return HostClient(transport, gerrit_base_url=base_url)


def run_worker_loop(
    worker: Any,
    *,
    interval_seconds: float = 30.0,
    limit: int = 100,
    branches: Sequence[str] = (),
    once: bool = False,
    stop_event: threading.Event | None = None,
    emit: Callable[[dict[str, object]], None] | None = None,
) -> tuple[dict[str, object], ...]:
    """Poll until ``once`` or ``stop_event`` is set and emit each report."""

    if (
        isinstance(interval_seconds, bool)
        or not isinstance(interval_seconds, (int, float))
        or interval_seconds <= 0
    ):
        raise ValueError("interval_seconds must be positive")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("limit must be a positive integer")
    if isinstance(branches, (str, bytes)):
        raise ValueError("branches must be a sequence of names")
    branch_tuple = tuple(str(item) for item in branches)
    event = stop_event or threading.Event()
    reports: list[dict[str, object]] = []
    while not event.is_set():
        report = worker.poll_once(limit=limit, branches=branch_tuple)
        if not isinstance(report, dict):
            raise GerritWorkerMainError("worker poll returned an invalid report")
        reports.append(report)
        if emit is not None:
            emit(report)
        if once:
            break
        if event.wait(float(interval_seconds)):
            break
    return tuple(reports)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="change-harness-gerrit-worker",
        description="Authenticated private Gerrit polling worker",
    )
    parser.add_argument(
        "--gate-module",
        default=os.environ.get("CHANGE_HARNESS_GATE_MODULE"),
        help="deployment gate callable as module:attribute (or env CHANGE_HARNESS_GATE_MODULE)",
    )
    parser.add_argument(
        "--source",
        choices=("poll", "stream"),
        default="poll",
        help="event source: authenticated REST polling or SSH stream-events",
    )
    parser.add_argument("--once", action="store_true", help="run one poll/session and exit")
    parser.add_argument("--interval", type=float, default=30.0)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument(
        "--branch",
        action="append",
        default=[],
        help="target branch to reconcile (repeatable)",
    )
    parser.add_argument("--reconnect-delay", type=float, default=5.0)
    parser.add_argument("--max-sessions", type=int, default=None)
    parser.add_argument("--json", action="store_true", help="emit JSON reports")
    return parser


def _emit_json(report: dict[str, object], stream: TextIO) -> None:
    stream.write(
        json.dumps(
            {"schema": SCHEMA, "report": report},
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    )
    stream.flush()


def main(
    argv: Sequence[str] | None = None,
    *,
    gate_loader: Callable[[str], Gate] = load_gate,
    worker_builder: Callable[[Settings, Gate], Any] = build_worker,
    environ: Any = None,
    stream: TextIO | None = None,
    install_signal_handlers: bool = True,
) -> int:
    """Run the supervised worker process; returns process exit code."""

    args = build_parser().parse_args(argv)
    output = stream or sys.stdout
    try:
        if not args.gate_module:
            raise GerritWorkerMainError(
                "gate module is required; pass --gate-module or set CHANGE_HARNESS_GATE_MODULE"
            )
        gate = gate_loader(str(args.gate_module))
        settings = (
            Settings.from_env()
            if environ is None
            else Settings.from_env(environ)
        )
        worker = worker_builder(settings, gate)
    except (GerritWorkerMainError, ConfigurationError, TypeError, ValueError, RuntimeError) as exc:
        sys.stderr.write(f"ch gerrit worker: {exc}\n")
        return 2
    stop = threading.Event()
    previous: dict[Any, Any] = {}
    if install_signal_handlers:
        try:
            for sig in (signal.SIGTERM, signal.SIGINT):
                previous[sig] = signal.getsignal(sig)
                signal.signal(sig, lambda *_: stop.set())
        except (ValueError, OSError):
            previous = {}
    try:
        if args.source == "stream":
            project, command = stream_source_from_settings(settings)
            stream_parser = GerritStreamParser(
                GerritHostAdapter(expected_project=project), worker.store
            )
            max_sessions = 1 if args.once else args.max_sessions
            run_ssh_stream_loop(
                command,
                stream_parser,
                worker,
                stop_event=stop,
                emit=lambda report: _emit_json(report, output),
                on_connect=lambda: worker.poll_once(
                    limit=args.limit, branches=tuple(args.branch)
                ),
                reconnect_delay=args.reconnect_delay,
                max_sessions=max_sessions,
            )
        else:
            run_worker_loop(
                worker,
                interval_seconds=args.interval,
                limit=args.limit,
                branches=tuple(args.branch),
                once=args.once,
                stop_event=stop,
                emit=lambda report: _emit_json(report, output),
            )
    except KeyboardInterrupt:
        stop.set()
    except (GerritWorkerMainError, GerritStreamSourceError, ValueError) as exc:
        sys.stderr.write(f"ch gerrit worker: {exc}\n")
        return 1
    finally:
        close = getattr(worker, "close", None)
        if callable(close):
            close()
        if install_signal_handlers:
            try:
                for sig, handler in previous.items():
                    signal.signal(sig, handler)
            except (ValueError, OSError):
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "GerritWorkerMainError",
    "SCHEMA",
    "build_parser",
    "build_worker",
    "load_gate",
    "main",
    "run_worker_loop",
]
