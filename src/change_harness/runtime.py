"""Runtime evidence collection for adopter-defined checks."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SENSITIVE = re.compile(r"(?i)(key|token|secret|password|credential)")
_HEX40 = re.compile(r"[0-9a-fA-F]{40}")


def _digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _clean_env() -> dict[str, str]:
    blocked_prefixes = ("GITHUB_", "ACTIONS_", "RUNNER_")
    return {
        name: value
        for name, value in os.environ.items()
        if name != "CI"
        and not name.startswith(blocked_prefixes)
        and not _SENSITIVE.search(name)
    }


def _junit(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    root = ET.fromstring(data)
    suites = [root] if root.tag == "testsuite" else list(root.findall(".//testsuite"))
    tests = failures = errors = skipped = 0
    for suite in suites:
        tests += int(suite.attrib.get("tests", 0))
        failures += int(suite.attrib.get("failures", 0))
        errors += int(suite.attrib.get("errors", 0))
        skipped += int(suite.attrib.get("skipped", 0))
    return {
        "digest": _digest(data),
        "tests": tests,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
    }


def run_runtime(
    command: str,
    *,
    out: Path,
    cwd: Path | str = ".",
    timeout: int = 600,
    head_sha: str | None = None,
    junit: Path | None = None,
) -> dict[str, Any]:
    """Execute an adopter command in a scrubbed environment and record evidence."""
    if not command.strip():
        raise ValueError("command must be non-empty")
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    if head_sha is not None and not _HEX40.fullmatch(head_sha):
        raise ValueError("head_sha must be a 40-character hexadecimal SHA")
    workdir = Path(cwd)
    if not workdir.is_dir():
        raise ValueError(f"cwd does not exist: {workdir}")
    started = time.monotonic()
    timed_out = False
    try:
        completed = subprocess.run(
            command,
            shell=True,
            cwd=workdir,
            env=_clean_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        exit_code = completed.returncode
        stdout = completed.stdout
        stderr = completed.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        exit_code = 124
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
    duration_ms = int((time.monotonic() - started) * 1000)
    junit_result = None
    if junit is not None:
        if not junit.is_file():
            junit_result = {"error": "junit file is missing"}
        else:
            try:
                junit_result = _junit(junit)
            except (OSError, ET.ParseError) as exc:
                junit_result = {"error": f"junit parse failed: {exc}"}
    junit_ok = junit_result is None or (
        "error" not in junit_result
        and junit_result.get("failures", 0) == 0
        and junit_result.get("errors", 0) == 0
        and junit_result.get("skipped", 0) == 0
        and junit_result.get("tests", 0) > 0
    )
    passed = exit_code == 0 and not timed_out and junit_ok
    result = {
        "schema": "change-harness/runtime-evidence/v0.1",
        "head_sha": head_sha,
        "command": command,
        "cwd": str(workdir),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "duration_ms": duration_ms,
        "stdout_digest": _digest(stdout.encode("utf-8")),
        "stderr_digest": _digest(stderr.encode("utf-8")),
        "junit": junit_result,
        "passed": passed,
        "authorizes_merge": False,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    return result
