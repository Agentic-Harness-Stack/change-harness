"""Runtime evidence collection for adopter-defined checks."""

from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

_SENSITIVE = re.compile(r"(?i)(key|token|secret|password|credential)")
_HEX40 = re.compile(r"[0-9a-fA-F]{40}")
# Markers every generator uses for a command the adopter has not filled in yet
# (``scripts/consumer_init.py`` and ``scripts/init_consumer_root.py``). Such a
# command is a placeholder, not a program: running it yields a shell error that
# looks like a failing build. Callers fail closed and point at the file instead.
PLACEHOLDER_PREFIXES = ("REPLACE_WITH_",)
_BLOCKED_ENV_PREFIXES = ("GITHUB_", "ACTIONS_", "RUNNER_")
_BLOCKED_ENV_NAMES = frozenset(
    {
        "CI",
        "GITHUB_ENV",
        "GITHUB_PATH",
        "GITHUB_OUTPUT",
        "GITHUB_STEP_SUMMARY",
    }
)
_REAP_TIMEOUT_SECONDS = 10


def _digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _blocked_env_name(name: str) -> bool:
    upper = name.upper()
    return upper in _BLOCKED_ENV_NAMES or upper.startswith(_BLOCKED_ENV_PREFIXES)


def is_placeholder_command(command: str) -> bool:
    """Return True when a phase command is an unfilled generator placeholder."""
    text = (command or "").strip()
    return any(text.startswith(prefix) for prefix in PLACEHOLDER_PREFIXES)


def placeholder_error(phase: str, command: str, profile: Path) -> str:
    """Explain which profile field holds a placeholder, in operator terms."""
    return (
        f"phase '{phase}' has an unfilled placeholder command ({command.strip()}); "
        f"refusing to execute it. Edit phases.{phase}.command in {profile} "
        f"and replace the '{command.strip()}' value with the real command, "
        "then rerun. Nothing was executed."
    )


def _clean_env() -> dict[str, str]:
    """Return the parent environment without CI provider injection points."""
    return {
        name: value
        for name, value in os.environ.items()
        if not _blocked_env_name(name) and not _SENSITIVE.search(name)
    }


def _text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _git_head(workdir: Path) -> str:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=workdir,
            env=_clean_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"cannot verify head_sha: git rev-parse HEAD failed: {exc}") from exc
    actual = completed.stdout.strip()
    if completed.returncode != 0 or not _HEX40.fullmatch(actual):
        detail = completed.stderr.strip() or "git rev-parse HEAD did not return a SHA"
        raise ValueError(f"cannot verify head_sha in {workdir}: {detail}")
    return actual


def _windows_job_assign(proc: subprocess.Popen[str]) -> tuple[Any, Any] | None:
    """Best-effort Windows Job assignment so a timeout can kill the whole tree."""
    try:
        import ctypes
        from ctypes import wintypes

        # Windows-only attribute; a Linux mypy cannot see it.
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        kernel32.TerminateJobObject.restype = wintypes.BOOL
        kernel32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        # PROCESS_SET_QUOTA | PROCESS_TERMINATE are required by AssignProcessToJobObject.
        handle = kernel32.OpenProcess(0x0100 | 0x0001, False, proc.pid)
        if not handle:
            kernel32.CloseHandle(job)
            return None
        try:
            assigned = kernel32.AssignProcessToJobObject(job, handle)
        finally:
            kernel32.CloseHandle(handle)
        if not assigned:
            kernel32.CloseHandle(job)
            return None
        return kernel32, job
    except Exception:
        return None


def _terminate_windows_job(job: tuple[Any, Any]) -> bool:
    kernel32, handle = job
    try:
        return bool(kernel32.TerminateJobObject(handle, 1))
    except Exception:
        return False


def _close_windows_job(job: tuple[Any, Any]) -> None:
    kernel32, handle = job
    try:
        kernel32.CloseHandle(handle)
    except Exception:
        pass


def _windows_taskkill_tree(pid: int) -> bool:
    try:
        completed = subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0


def _posix_kill_tree(pid: int) -> bool:
    # start_new_session=True makes the shell the session and process-group leader.
    # Kill the whole process group so descendants do not outlive the shell.
    try:
        # ``killpg``/``SIGKILL`` only exist on POSIX; this branch is unreachable
        # on Windows (``os.name == "nt"`` is handled by the caller).
        os.killpg(pid, signal.SIGKILL)  # type: ignore[attr-defined]
        return True
    except ProcessLookupError:
        return True
    except (PermissionError, OSError):
        return False


def _kill_process_tree(proc: subprocess.Popen[str], job: tuple[Any, Any] | None) -> bool:
    if os.name == "nt":
        # taskkill /T catches descendants that raced ahead of the Job assignment;
        # the Job then catches anything taskkill could not see.
        taskkill_killed = _windows_taskkill_tree(proc.pid)
        job_killed = job is not None and _terminate_windows_job(job)
        if taskkill_killed or job_killed:
            return True
        try:
            proc.kill()
        except OSError:
            pass
        return False
    if _posix_kill_tree(proc.pid):
        return True
    try:
        proc.kill()
    except OSError:
        pass
    return False


def _reap_after_timeout(
    proc: subprocess.Popen[str], exc: subprocess.TimeoutExpired
) -> tuple[str, str]:
    try:
        stdout, stderr = proc.communicate(timeout=_REAP_TIMEOUT_SECONDS)
        return _text(stdout), _text(stderr)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except OSError:
            pass
        return _text(exc.stdout), _text(exc.stderr)


def _execute(
    command: str, workdir: Path, timeout: int
) -> tuple[int, str, str, bool, bool]:
    group_kwargs: dict[str, Any]
    if os.name == "nt":
        # Windows-only constant; a Linux mypy cannot see it.
        group_kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}  # type: ignore[attr-defined]
    else:
        group_kwargs = {"start_new_session": True}
    proc: subprocess.Popen[str] = subprocess.Popen(
        command,
        shell=True,
        cwd=workdir,
        env=_clean_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        **group_kwargs,
    )
    job = _windows_job_assign(proc) if os.name == "nt" else None
    try:
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            exit_code = proc.returncode if proc.returncode is not None else 1
            return exit_code, _text(stdout), _text(stderr), False, False
        except subprocess.TimeoutExpired as exc:
            killed_tree = _kill_process_tree(proc, job)
            stdout, stderr = _reap_after_timeout(proc, exc)
            return 124, stdout, stderr, True, killed_tree
    finally:
        if job is not None:
            _close_windows_job(job)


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
    if is_placeholder_command(command):
        raise ValueError(
            f"refusing to execute placeholder command: {command.strip()}"
        )
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    if head_sha is not None and not _HEX40.fullmatch(head_sha):
        raise ValueError("head_sha must be a 40-character hexadecimal SHA")
    workdir = Path(cwd)
    if not workdir.is_dir():
        raise ValueError(f"cwd does not exist: {workdir}")
    head_sha_verified = False
    if head_sha is not None:
        actual_head = _git_head(workdir)
        if actual_head.lower() != head_sha.lower():
            raise ValueError(
                f"head_sha mismatch: expected {head_sha.lower()}, actual {actual_head.lower()}"
            )
        head_sha_verified = True
    started = time.monotonic()
    exit_code, stdout, stderr, timed_out, killed_tree = _execute(command, workdir, timeout)
    duration_ms = int((time.monotonic() - started) * 1000)
    junit_result: dict[str, Any] | None = None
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
        "head_sha_verified": head_sha_verified,
        "command": command,
        "cwd": str(workdir),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "killed_tree": killed_tree,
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