#!/usr/bin/env python3
"""Run one shell command, retrying transient failures with a backoff.

CI jobs that reach the network for a *gate input* (a ``git fetch`` of a branch a
checker compares against) fail red when the runner loses its grip on
github.com: curl 7 connection timeouts, "Empty reply from server", "expected
flush after ref listing". Those are transport failures, not verdicts. A retry
that still ends in a failure keeps the gate honest -- the final attempt's exit
status is the step's exit status, and the last stderr block is printed verbatim
-- while a single dropped connection no longer turns a good PR red.

This is a tool, not a gate: it never decides whether a check *should* pass, it
only gives a gate input the same "network is unreliable" treatment every other
network call in CI already gets.

Usage::

    python3 tools/retry_cmd.py -- git fetch --no-tags origin '+refs/heads/main:refs/remotes/origin/main'

Delay schedule defaults to ``2,4,8`` (seconds) for at most 4 attempts total.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from collections.abc import Callable, Sequence

DEFAULT_ATTEMPTS = 4
DEFAULT_DELAYS = (2, 4, 8)


def _as_text(data: object) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    return str(data)


def run_with_retries(
    command: Sequence[str],
    *,
    attempts: int = DEFAULT_ATTEMPTS,
    delays: Sequence[float] = DEFAULT_DELAYS,
    runner: Callable[..., object] | None = None,
    sleeper: Callable[[float], None] = time.sleep,
    out: object = sys.stdout,
    err: object = sys.stderr,
) -> int:
    """Return the exit status of the last attempt; never raise on child failure.

    ``runner`` defaults to :func:`subprocess.run` and is injectable so the
    schedule can be exercised without a network or a real sleep.
    """

    if attempts < 1:
        raise ValueError("attempts must be >= 1")
    run = subprocess.run if runner is None else runner
    status = 1
    for index in range(1, attempts + 1):
        failure = ""
        try:
            result = run(list(command), capture_output=True, text=True, check=False)
            status = int(getattr(result, "returncode", 1))
            stdout = _as_text(getattr(result, "stdout", ""))
            stderr = _as_text(getattr(result, "stderr", ""))
        except OSError as exc:  # the command itself is unusable: no retry helps
            print(f"FAIL: cannot run {command[0]!r}: {exc}", file=err)
            return 127
        if status == 0:
            if stdout:
                print(stdout, end="", file=out)
            return 0
        failure = stderr.strip() or stdout.strip() or "(no output)"
        if index == attempts:
            break
        delay = delays[min(index - 1, len(delays) - 1)] if delays else 0
        print(
            f"WARN: attempt {index}/{attempts} failed (exit {status}): "
            f"{failure}; retrying in {delay}s",
            file=err,
        )
        sleeper(delay)
    print(
        f"FAIL: {command[0]} still failing after {attempts} attempts "
        f"(last exit {status})",
        file=err,
    )
    print(failure, file=err)
    return status


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--attempts",
        type=int,
        default=DEFAULT_ATTEMPTS,
        help=f"total attempts, including the first (default {DEFAULT_ATTEMPTS})",
    )
    parser.add_argument(
        "--delays",
        default=",".join(str(d) for d in DEFAULT_DELAYS),
        help="comma-separated seconds to sleep between attempts "
        f"(default {','.join(str(d) for d in DEFAULT_DELAYS)})",
    )
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="command after a `--` separator",
    )
    args = parser.parse_args(argv)
    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        parser.error("no command given; pass it after `--`")
    try:
        delays = [float(part) for part in args.delays.split(",") if part.strip()]
    except ValueError:
        parser.error("--delays must be comma-separated numbers")
    return run_with_retries(command, attempts=args.attempts, delays=delays)


if __name__ == "__main__":
    raise SystemExit(main())
