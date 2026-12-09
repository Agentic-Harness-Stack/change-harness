#!/usr/bin/env python
"""Offline base-ref sandbox harness for a local base/head fixture.

The harness reproduces the trust shape of ``templates/hosts/github/base-ref.yml`` on
local directories or local commit SHAs: it copies the head tree into a temporary
workspace, overlays the trusted base-owned tests and test configuration, runs
the trusted test command there, and records digests plus an evidence-bound
result.

It never calls the network, never forwards secrets, never installs the head
package, and writes only inside a temporary directory that is removed before it
returns. Test dependencies must already be installed in the interpreter that
runs the command; this harness installs nothing. It does not provide OS-level
isolation for the test command itself: the command is trusted base-owned input
and the result is evidence, not a merge authority.

Usage::

    python tools/base_ref_sandbox.py \
        --base /path/to/base --head /path/to/head \
        --test-command "python -m pytest" --json

    python tools/base_ref_sandbox.py \
        --repo /path/to/local/repository \
        --base <base-sha> --head <head-sha> \
        --policy root/verification.json --require-pass

    python tools/base_ref_sandbox.py \
        --base /path/to/base --head /path/to/head \
        --test-command "python -m pytest" \
        --expect-base-digest <sha256> --replay-result prior.json

Exit codes: ``0`` when inspection completed (pass or fail), ``1`` with
``--require-pass`` when the result is not ok, ``2`` when the fixture, policy, or
command cannot be inspected safely.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

SCHEMA = "change-harness/base-ref-sandbox/v0.1"
DEFAULT_OVERLAY_PATHS = (
    "tests",
    "profiles",
    "change-harness.yaml",
    "pytest.ini",
    "tox.ini",
    "setup.cfg",
    "conftest.py",
)
PYPROJECT_PYTEST_HEADERS = ("[tool.pytest.ini_options]", "[tool.pytest]")
SUPPORTED_PROVIDERS = ("base-ref",)
KNOWN_PROVIDERS = ("base-ref", "hidden-tests")
HIDDEN_SUITE_VALUES = ("disabled", "enabled")
EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
    }
)
SECRET_MARKERS = (
    "-----BEGIN",
    "PRIVATE KEY",
    "OPENSSH PRIVATE",
    "SSH-RSA ",
    "SSH-ED25519 ",
    "GHP_",
    "GHO_",
    "GHS_",
    "GITHUB_PAT_",
    "XOXB-",
    "XOXP-",
    "AKIA",
)
TRIVIAL_COMMANDS = frozenset({"true", "false", ":", "exit 0"})
_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_DIGEST = re.compile(r"^(?:sha256:)?([0-9a-fA-F]{64})$")
MAX_REPLAY_RESULT_BYTES = 4 * 1024 * 1024
EXPECTED_DIGEST_KEYS = (
    "base_digest",
    "head_digest",
    "test_digest",
    "environment_digest",
    "result_digest",
)
EVIDENCE_INPUT_KEYS = (
    "schema",
    "base_digest",
    "head_digest",
    "command",
    "test_digest",
    "environment_digest",
    "policy_sha256",
)
EVIDENCE_RUN_KEYS = ("exit_code", "timed_out", "output_digest")


class SandboxError(ValueError):
    """The fixture, overlay, policy, command, or evidence cannot be inspected safely."""


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def _entry_exists(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def _relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _expected_digest(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise SandboxError(f"the expected {label} digest must be a string")
    match = _DIGEST.fullmatch(value.strip())
    if match is None:
        raise SandboxError(
            f"the expected {label} digest must be a 64-character sha256 hex string"
        )
    return match.group(1).lower()


def _iter_files(root: Path, label: str) -> Iterable[Path]:
    """Yield regular files, refusing links and special files as they appear."""

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        kept: list[str] = []
        for name in sorted(dirnames):
            path = current / name
            if path.is_symlink():
                raise SandboxError(
                    f"{label} tree contains a symlink: {_relative(path, root)}"
                )
            if name in EXCLUDED_DIRS:
                continue
            if not path.is_dir():
                raise SandboxError(
                    f"{label} tree contains a non-directory entry: "
                    f"{_relative(path, root)}"
                )
            kept.append(name)
        dirnames[:] = kept
        for name in sorted(filenames):
            path = current / name
            if path.is_symlink():
                raise SandboxError(
                    f"{label} tree contains a symlink: {_relative(path, root)}"
                )
            if name in EXCLUDED_DIRS:
                continue
            if not path.is_file():
                raise SandboxError(
                    f"{label} tree contains a special file: {_relative(path, root)}"
                )
            yield path


def tree_digest(root: Path, label: str = "input") -> str:
    """Return a deterministic digest over relative names, modes, and bytes."""

    hasher = hashlib.sha256()
    count = 0
    for path in _iter_files(root, label):
        relative = _relative(path, root)
        mode = stat.S_IMODE(path.stat().st_mode)
        file_hasher = hashlib.sha256()
        try:
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    file_hasher.update(chunk)
        except OSError as exc:
            raise SandboxError(f"cannot read {label} file: {relative}") from exc
        hasher.update(b"F\0")
        hasher.update(relative.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(str(mode).encode("ascii"))
        hasher.update(b"\0")
        hasher.update(file_hasher.hexdigest().encode("ascii"))
        hasher.update(b"\n")
        count += 1
    hasher.update(b"COUNT\0")
    hasher.update(str(count).encode("ascii"))
    hasher.update(b"\n")
    return hasher.hexdigest()


def _file_record(path: Path, root: Path, relative: str, label: str) -> dict[str, Any]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise SandboxError(f"cannot read {label} file: {relative}") from exc
    return {
        "path": relative,
        "mode": stat.S_IMODE(path.stat().st_mode),
        "bytes": len(data),
        "sha256": _sha256_hex(data),
    }


def _copy_tree(source: Path, destination: Path, label: str) -> None:
    try:
        destination.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        raise SandboxError("the destination directory could not be created") from exc
    for dirpath, dirnames, filenames in os.walk(source, followlinks=False):
        current = Path(dirpath)
        target_dir = destination / current.relative_to(source)
        target_dir.mkdir(parents=True, exist_ok=True)
        kept: list[str] = []
        for name in sorted(dirnames):
            path = current / name
            if path.is_symlink():
                raise SandboxError(
                    f"{label} tree contains a symlink: {_relative(path, source)}"
                )
            if name in EXCLUDED_DIRS:
                continue
            if not path.is_dir():
                raise SandboxError(
                    f"{label} tree contains a non-directory entry: "
                    f"{_relative(path, source)}"
                )
            kept.append(name)
        dirnames[:] = kept
        for name in sorted(filenames):
            path = current / name
            if path.is_symlink():
                raise SandboxError(
                    f"{label} tree contains a symlink: {_relative(path, source)}"
                )
            if name in EXCLUDED_DIRS:
                continue
            if not path.is_file():
                raise SandboxError(
                    f"{label} tree contains a special file: "
                    f"{_relative(path, source)}"
                )
            try:
                shutil.copy2(path, target_dir / name)
            except OSError as exc:
                raise SandboxError(
                    f"cannot copy {label} file: {_relative(path, source)}"
                ) from exc


def _remove_entry(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        _force_rmtree(path)


def _overlay_path(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SandboxError("overlay paths must be non-empty strings")
    if value != value.strip():
        raise SandboxError("overlay paths must not have whitespace at the edges")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise SandboxError("overlay paths must not contain control characters")
    if "://" in value:
        raise SandboxError("overlay paths must be relative repository paths")
    if value.startswith(("/", "\\", "~")) or _WINDOWS_ABSOLUTE.match(value):
        raise SandboxError(
            "overlay paths must be relative repository paths, not absolute or "
            "home-relative"
        )
    if "\\" in value:
        raise SandboxError("overlay paths must use '/' separators")
    path = Path(value)
    if path.is_absolute():
        raise SandboxError(
            "overlay paths must be relative repository paths, not absolute"
        )
    parts = path.parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise SandboxError("overlay paths must not traverse outside the tree")
    if parts[0] in EXCLUDED_DIRS:
        raise SandboxError("overlay paths must not name excluded directories")
    return path.as_posix()


def _overlay_paths(values: Sequence[str] | None) -> tuple[str, ...]:
    if values is None:
        return DEFAULT_OVERLAY_PATHS
    result: list[str] = []
    for value in values:
        normalized = _overlay_path(value)
        if normalized not in result:
            result.append(normalized)
    if not result:
        raise SandboxError("at least one overlay path is required")
    return tuple(result)


def _git(repo: Path, *args: str) -> bytes:
    env = {
        "PATH": os.environ.get("PATH", os.defpath),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_TERMINAL_PROMPT": "0",
    }
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            check=False,
            env=env,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise SandboxError("git is unavailable for local commit resolution") from exc
    if completed.returncode != 0:
        raise SandboxError("the local git object could not be read")
    return completed.stdout


def _rev_parse(repo: Path, value: str) -> str:
    output = _git(repo, "rev-parse", "--verify", "--end-of-options", f"{value}^{{commit}}")
    try:
        sha = output.decode("ascii").strip()
    except UnicodeError as exc:
        raise SandboxError("the local git object did not resolve to a commit") from exc
    if _SHA.fullmatch(sha) is None:
        raise SandboxError("the local git object did not resolve to a commit")
    return sha


def _extract_commit(repo: Path, sha: str, destination: Path) -> None:
    archive = _git(repo, "archive", "--format=tar", sha)
    destination.mkdir(parents=True, exist_ok=False)
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as handle:
            for member in handle.getmembers():
                parts = Path(member.name).parts
                if member.name.startswith(("/", "\\")) or any(
                    part == ".." for part in parts
                ):
                    raise SandboxError("the local git archive contains an unsafe path")
                if member.issym() or member.islnk():
                    raise SandboxError(
                        "the local git archive contains a symlink or hardlink"
                    )
                if not (member.isfile() or member.isdir()):
                    raise SandboxError(
                        "the local git archive contains a special file"
                    )
            handle.extractall(destination, filter="data")
    except (tarfile.TarError, OSError) as exc:
        raise SandboxError("the local git archive could not be extracted") from exc


def _resolve_input(
    value: str | Path,
    repo: str | Path | None,
    destination: Path,
    label: str,
) -> tuple[Path, dict[str, str]]:
    candidate = Path(value).expanduser()
    if candidate.is_symlink():
        raise SandboxError(f"{label} input must not be a symlink")
    if candidate.is_dir():
        return candidate.resolve(), {"kind": "directory"}
    if candidate.exists():
        raise SandboxError(f"{label} must be a directory or a local commit")
    repo_path = Path(repo).expanduser() if repo is not None else Path.cwd()
    if repo_path.is_symlink():
        raise SandboxError("the repository path must not be a symlink")
    if not repo_path.is_dir():
        raise SandboxError("the repository path is not a directory")
    sha = _rev_parse(repo_path, str(value))
    _extract_commit(repo_path, sha, destination)
    return destination, {"kind": "commit", "sha": sha}


def _has_secret_markers(value: Any) -> bool:
    if isinstance(value, str):
        upper = value.upper()
        return any(marker in upper for marker in SECRET_MARKERS) or (
            "REPLACE_WITH" in upper
        )
    if isinstance(value, Mapping):
        return any(
            _has_secret_markers(key) or _has_secret_markers(item)
            for key, item in value.items()
        )
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return any(_has_secret_markers(item) for item in value)
    return False


def _load_policy(
    policy_arg: str | Path | None, base: Path
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if policy_arg is None:
        candidate = base / "root" / "verification.json"
        if candidate.is_symlink():
            raise SandboxError("the policy file must not be a symlink")
        if not candidate.is_file():
            return None, None
        path = candidate
        name = "root/verification.json"
    else:
        path = Path(policy_arg).expanduser()
        name = path.name
        if path.is_symlink():
            raise SandboxError("the policy file must not be a symlink")
        if not path.is_file() and not path.is_absolute() and ".." not in path.parts:
            candidate = base / path
            if candidate.is_symlink():
                raise SandboxError("the policy file must not be a symlink")
            if candidate.is_file():
                path = candidate
                name = _relative(candidate, base)
        if path.is_symlink():
            raise SandboxError("the policy file must not be a symlink")
        if not path.is_file():
            raise SandboxError("the policy file does not exist")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SandboxError(f"the policy file {name} could not be read") from exc
    try:
        document = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError) as exc:
        raise SandboxError(f"the policy file {name} is not valid JSON") from exc
    if not isinstance(document, dict):
        raise SandboxError(f"the policy file {name} must be a JSON object")
    if _has_secret_markers(document):
        raise SandboxError("the policy file must not contain secrets or placeholders")
    info: dict[str, Any] = {"name": name, "sha256": _sha256_hex(raw)}
    return document, info


def _provider_settings(
    policy: Mapping[str, Any] | None, explicit: str | None
) -> tuple[str, str]:
    policy_provider = policy.get("provider") if policy is not None else None
    if policy_provider is not None and policy_provider not in KNOWN_PROVIDERS:
        raise SandboxError("the policy provider must be base-ref or hidden-tests")
    provider = explicit or policy_provider or "base-ref"
    if provider not in KNOWN_PROVIDERS:
        raise SandboxError("the provider must be base-ref or hidden-tests")
    if provider not in SUPPORTED_PROVIDERS:
        raise SandboxError("this sandbox supports only the base-ref provider")
    if explicit is not None and policy_provider is not None and explicit != policy_provider:
        raise SandboxError("the provider conflicts with the policy provider")

    hidden = policy.get("hidden_suite") if policy is not None else None
    if policy is not None and policy_provider is not None and hidden is None:
        raise SandboxError(
            "a base-ref verification policy must declare hidden_suite disabled"
        )
    if hidden is None:
        hidden = "disabled"
    if hidden not in HIDDEN_SUITE_VALUES:
        raise SandboxError("hidden_suite must be enabled or disabled")
    if hidden == "enabled":
        raise SandboxError("hidden tests must stay disabled for this pilot")
    return "base-ref", "disabled"


def _normalized_command(value: str) -> str:
    return " ".join(value.split())


def _command_error(value: str) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return "a non-empty test command is required"
    if "\x00" in value:
        return "the test command must not contain NUL bytes"
    if _normalized_command(value).lower() in TRIVIAL_COMMANDS:
        return "the test command must run a test suite, not true/false/:/exit 0"
    return None


def _resolve_command(
    test_command: str | None, policy: Mapping[str, Any] | None
) -> str:
    policy_command = policy.get("command") if policy is not None else None
    if policy_command is not None:
        if not isinstance(policy_command, str) or not policy_command.strip():
            raise SandboxError("the policy command must be a non-empty string")
        policy_command = policy_command.strip()
    if test_command is not None:
        command = test_command.strip()
        error = _command_error(command)
        if error is not None:
            raise SandboxError(error)
        if policy_command is not None and _normalized_command(
            command
        ) != _normalized_command(policy_command):
            raise SandboxError("the test command conflicts with the policy command")
        return command
    if policy_command is not None:
        error = _command_error(policy_command)
        if error is not None:
            raise SandboxError(error)
        return policy_command
    raise SandboxError("a test command is required")


def _base_overlay_gap(base: Path, overlays: Sequence[str]) -> str | None:
    if "tests" in overlays and not (base / "tests").is_dir():
        return "missing base tests: base has no tests/ directory to overlay onto head"
    if not any(_entry_exists(base / path) for path in overlays):
        return (
            "missing base tests: base has no trusted test or configuration "
            "overlay paths"
        )
    return None


def _overlay(
    base: Path, workspace: Path, overlays: Sequence[str]
) -> dict[str, Any]:
    applied: list[str] = []
    absent: list[str] = []
    for relative in overlays:
        source = base / relative
        destination = workspace / relative
        _remove_entry(destination)
        if not _entry_exists(source):
            absent.append(relative)
            continue
        if source.is_symlink():
            raise SandboxError(f"overlay source is a symlink: {relative}")
        if source.is_dir():
            _copy_tree(source, destination, "base")
        elif source.is_file():
            try:
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
            except OSError as exc:
                raise SandboxError(f"overlay source could not be copied: {relative}") from exc
        else:
            raise SandboxError(f"overlay source is not a file or directory: {relative}")
        applied.append(relative)
    return {
        "paths": list(overlays),
        "from_base": applied,
        "absent_in_base": absent,
        "pyproject_pytest": "not-applied",
    }


def _section(text: str, header: str) -> str | None:
    block: list[str] = []
    active = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if active:
                break
            active = stripped == header
        if active:
            block.append(line)
    return "\n".join(block).rstrip() + "\n" if block else None


def _without_sections(text: str) -> str:
    kept: list[str] = []
    skipping = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            skipping = stripped in PYPROJECT_PYTEST_HEADERS
        if not skipping:
            kept.append(line)
    return "\n".join(kept).rstrip() + "\n"


def _neutralize_pyproject(workspace: Path, base: Path) -> str:
    head = workspace / "pyproject.toml"
    base_file = base / "pyproject.toml"
    if not head.is_file() and not base_file.is_file():
        return "none"
    try:
        head_text = head.read_text(encoding="utf-8-sig") if head.is_file() else ""
    except (OSError, UnicodeError) as exc:
        raise SandboxError("the head pyproject.toml could not be read") from exc
    merged = _without_sections(head_text)
    source = "head-stripped"
    if base_file.is_file():
        try:
            base_text = base_file.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            raise SandboxError("the base pyproject.toml could not be read") from exc
        for header in PYPROJECT_PYTEST_HEADERS:
            block = _section(base_text, header)
            if block is not None:
                merged = merged.rstrip() + "\n\n" + block
                source = "base"
                break
    try:
        if head.exists():
            head.chmod(stat.S_IMODE(head.stat().st_mode) | stat.S_IWUSR)
        head.write_text(merged, encoding="utf-8")
    except OSError as exc:
        raise SandboxError("the workspace pyproject.toml could not be written") from exc
    return source


def _make_read_only(workspace: Path, overlays: Sequence[str]) -> None:
    if os.name != "posix":
        return
    targets = [workspace / path for path in overlays]
    targets.append(workspace / "pyproject.toml")
    for target in targets:
        if not _entry_exists(target):
            continue
        if target.is_symlink():
            raise SandboxError("the trusted overlay must not contain a symlink")
        try:
            if target.is_file():
                mode = stat.S_IMODE(target.stat().st_mode)
                target.chmod(mode & ~0o222)
                continue
            for dirpath, dirnames, filenames in os.walk(target, topdown=False):
                for name in filenames:
                    path = Path(dirpath) / name
                    path.chmod(stat.S_IMODE(path.stat().st_mode) & ~0o222)
                for name in dirnames:
                    path = Path(dirpath) / name
                    path.chmod(stat.S_IMODE(path.stat().st_mode) & ~0o222)
            target.chmod(stat.S_IMODE(target.stat().st_mode) & ~0o222)
        except OSError as exc:
            raise SandboxError("the trusted overlay could not be made read-only") from exc


def _command_env(
    workspace: Path,
    temp_root: Path,
    base: Mapping[str, str],
    head: Mapping[str, str],
) -> dict[str, str]:
    home = temp_root / "home"
    tmp = temp_root / "tmp"
    cache = temp_root / "cache"
    config = temp_root / "config"
    pip_cache = temp_root / "pip-cache"
    for directory in (home, tmp, cache, config, pip_cache):
        directory.mkdir(parents=True, exist_ok=True)

    bin_dir = Path(sys.executable).resolve().parent
    path_parts = [str(bin_dir), "/usr/local/bin", "/usr/bin", "/bin"]
    path = os.pathsep.join(
        dict.fromkeys(part for part in path_parts + [os.defpath] if part)
    )
    env = {
        "PATH": path,
        "HOME": str(home),
        "TMPDIR": str(tmp),
        "TEMP": str(tmp),
        "TMP": str(tmp),
        "XDG_CACHE_HOME": str(cache),
        "XDG_CONFIG_HOME": str(config),
        "PIP_CACHE_DIR": str(pip_cache),
        "PIP_NO_INDEX": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "UV_OFFLINE": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_TERMINAL_PROMPT": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
        "PYTHONNOUSERSITE": "1",
        "PYTHONPATH": os.pathsep.join(
            [str(workspace), str(workspace / "src")]
        ),
        "PYTHONUTF8": "1",
        "PYTEST_ADDOPTS": "",
        "BASE_REF": base.get("sha") or base["digest"],
        "HEAD_SHA": head.get("sha") or head["digest"],
        "LANG": "C",
        "LC_ALL": "C",
        "TZ": "UTC",
        "TERM": "dumb",
        "NO_COLOR": "1",
    }
    if os.name == "nt":
        for key in ("SYSTEMROOT", "COMSPEC", "PATHEXT"):
            if key in os.environ:
                env[key] = os.environ[key]
    return env


def _environment_evidence(
    env: Mapping[str, str], temp_root: Path, workspace: Path
) -> dict[str, Any]:
    replacements: list[tuple[str, str]] = []
    for path, token in (
        (workspace, "<workspace>"),
        (temp_root, "<sandbox-tmp>"),
        (Path(sys.executable).resolve().parent, "<python-bin>"),
    ):
        replacements.append((str(path), token))
        try:
            replacements.append((str(path.resolve()), token))
        except OSError:
            continue
    replacements = sorted(set(replacements), key=lambda item: len(item[0]), reverse=True)

    normalized: dict[str, str] = {}
    for key in sorted(env):
        value = env[key]
        for needle, token in replacements:
            if needle:
                value = value.replace(needle, token)
        normalized[key] = value

    return {
        "digest": _sha256_hex(_canonical_json(normalized)),
        "variables": sorted(env),
        "normalization": "sandbox roots replaced",
    }


def _trusted_inputs_evidence(
    workspace: Path, overlays: Sequence[str]
) -> dict[str, Any]:
    paths = list(dict.fromkeys([*overlays, "pyproject.toml"]))
    records: list[dict[str, Any]] = []
    present: list[str] = []
    absent: list[str] = []
    for relative in paths:
        target = workspace / relative
        if not _entry_exists(target):
            absent.append(relative)
            continue
        if target.is_symlink():
            raise SandboxError(f"trusted input is a symlink: {relative}")
        present.append(relative)
        if target.is_file():
            records.append(_file_record(target, workspace, relative, "trusted input"))
            continue
        if not target.is_dir():
            raise SandboxError(f"trusted input is not a file or directory: {relative}")
        for path in _iter_files(target, "trusted input"):
            records.append(
                _file_record(path, workspace, _relative(path, workspace), "trusted input")
            )
    records.sort(key=lambda item: item["path"])
    payload = {
        "paths": paths,
        "present": present,
        "absent": absent,
        "files": records,
    }
    return {
        "digest": _sha256_hex(_canonical_json(payload)),
        **payload,
    }


def _terminate(process: subprocess.Popen[bytes]) -> None:
    if os.name == "posix":
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            return
        except (OSError, ProcessLookupError):
            pass
    try:
        process.kill()
    except OSError:
        pass


def _run_command(
    command: str,
    workspace: Path,
    env: Mapping[str, str],
    timeout: int,
) -> tuple[int | None, bool, bytes, bytes]:
    bash = shutil.which("bash")
    shell_command = True
    if bash is not None:
        argv: str | Sequence[str] = [bash, "-euo", "pipefail", "-c", command]
        shell_command = False
    elif os.name == "posix":
        argv = [shutil.which("sh") or "/bin/sh", "-eu", "-c", command]
        shell_command = False
    else:
        argv = command
    kwargs: dict[str, Any] = {}
    if os.name == "posix":
        kwargs["start_new_session"] = True
    try:
        process = subprocess.Popen(
            argv,
            shell=shell_command,
            cwd=str(workspace),
            env=dict(env),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **kwargs,
        )
    except OSError as exc:
        raise SandboxError("the test command could not be started") from exc
    timed_out = False
    exit_code: int | None = None
    try:
        stdout, stderr = process.communicate(timeout=timeout)
        exit_code = process.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        _terminate(process)
        stdout, stderr = process.communicate()
    return exit_code, timed_out, stdout, stderr


def _output_summary(stdout: bytes, stderr: bytes) -> dict[str, Any]:
    combined = hashlib.sha256()
    for data in (stdout, stderr):
        combined.update(len(data).to_bytes(8, "big"))
        combined.update(data)
    return {
        "stdout_sha256": _sha256_hex(stdout),
        "stderr_sha256": _sha256_hex(stderr),
        "sha256": combined.hexdigest(),
        "stdout_bytes": len(stdout),
        "stderr_bytes": len(stderr),
    }


def _force_rmtree(root: Path) -> None:
    try:
        shutil.rmtree(root)
        return
    except OSError:
        pass
    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        for name in dirnames + filenames:
            path = Path(dirpath) / name
            try:
                if path.is_symlink() or path.is_file():
                    path.unlink()
                else:
                    path.chmod(stat.S_IRWXU)
            except OSError:
                pass
        try:
            Path(dirpath).chmod(stat.S_IRWXU)
        except OSError:
            pass
    shutil.rmtree(root, ignore_errors=True)


def _evidence_payload(report: Mapping[str, Any]) -> dict[str, Any]:
    output = report.get("output")
    output_digest = report.get("output_digest")
    if output_digest is None and isinstance(output, Mapping):
        output_digest = output.get("sha256")
    test_files = report.get("test_files")
    test_digest = report.get("test_digest")
    if test_digest is None and isinstance(test_files, Mapping):
        test_digest = test_files.get("digest")
    environment = report.get("environment")
    environment_digest = report.get("environment_digest")
    if environment_digest is None and isinstance(environment, Mapping):
        environment_digest = environment.get("digest")
    policy = report.get("policy")
    policy_sha256 = report.get("policy_sha256")
    if policy_sha256 is None and isinstance(policy, Mapping):
        policy_sha256 = policy.get("sha256")
    return {
        "schema": report.get("schema"),
        "base_digest": report.get("base_digest"),
        "head_digest": report.get("head_digest"),
        "command": report.get("command", report.get("test_command")),
        "exit_code": report.get("exit_code"),
        "timed_out": bool(report.get("timed_out", False)),
        "output_digest": output_digest,
        "test_digest": test_digest,
        "environment_digest": environment_digest,
        "policy_sha256": policy_sha256,
    }


def result_digest(report: Mapping[str, Any]) -> str:
    """Return the deterministic digest binding one sandbox run's evidence."""

    return _sha256_hex(_canonical_json(_evidence_payload(report)))


def _load_replay_result(value: str | Path | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(value, Mapping):
        document: Any = dict(value)
    else:
        if not isinstance(value, (str, Path)):
            raise SandboxError("the replay result must be a path or a JSON object")
        path = Path(value).expanduser()
        if path.is_symlink():
            raise SandboxError("the replay result must not be a symlink")
        if not path.is_file():
            raise SandboxError("the replay result does not exist")
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise SandboxError("the replay result could not be read") from exc
        if size > MAX_REPLAY_RESULT_BYTES:
            raise SandboxError("the replay result is too large")
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise SandboxError("the replay result could not be read") from exc
        try:
            document = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeError, ValueError) as exc:
            raise SandboxError("the replay result is not valid JSON") from exc
    if not isinstance(document, dict):
        raise SandboxError("the replay result must be a JSON object")
    schema = document.get("schema")
    if not isinstance(schema, str) or not schema.startswith(
        "change-harness/base-ref-sandbox/"
    ):
        raise SandboxError("the replay result has an unknown schema")
    for key in ("base_digest", "head_digest", "command", "output_digest"):
        if key not in document:
            raise SandboxError(f"the replay result is missing {key}")
    stored = document.get("result_digest")
    if stored is not None and not isinstance(stored, str):
        raise SandboxError("the replay result digest must be a string")
    return document


def _expected_digests(
    expected: Mapping[str, Any] | None,
    explicit: Mapping[str, Any],
) -> dict[str, str]:
    values: dict[str, Any] = {}
    if expected is not None:
        if not isinstance(expected, Mapping):
            raise SandboxError("expected digests must be a mapping")
        for key, value in expected.items():
            normalized_key = str(key)
            if normalized_key in {"base", "head", "test", "environment", "result"}:
                normalized_key = f"{normalized_key}_digest"
            if normalized_key not in EXPECTED_DIGEST_KEYS:
                raise SandboxError(f"unknown expected digest {key}")
            values[normalized_key] = value
    for key, value in explicit.items():
        if value is not None:
            values[key] = value
    return {
        key: _expected_digest(value, key.removesuffix("_digest"))
        for key, value in values.items()
    }


def _replay_input_mismatches(
    prior: Mapping[str, Any], current: Mapping[str, Any]
) -> list[str]:
    prior_payload = _evidence_payload(prior)
    mismatches: list[str] = []
    stored = prior.get("result_digest")
    computed = _sha256_hex(_canonical_json(prior_payload))
    if stored is not None and stored != computed:
        mismatches.append("replayed result digest mismatch")
    for key in EVIDENCE_INPUT_KEYS:
        if prior_payload.get(key) != current.get(key):
            label = "policy digest" if key == "policy_sha256" else key
            mismatches.append(f"replayed result {label} mismatch")
    return mismatches


def _replay_comparison(
    prior: Mapping[str, Any], current: Mapping[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    prior_payload = _evidence_payload(prior)
    current_payload = _evidence_payload(current)
    computed = _sha256_hex(_canonical_json(prior_payload))
    mismatches = _replay_input_mismatches(prior, current_payload)
    duplicate = False
    matched = False
    if not mismatches:
        for key in EVIDENCE_RUN_KEYS:
            if prior_payload.get(key) != current_payload.get(key):
                label = "output digest" if key == "output_digest" else key
                mismatches.append(f"replayed result {label} mismatch")
        if not mismatches:
            duplicate = True
            matched = True
            mismatches.append("duplicate result for the same inputs and outputs")
    info = {
        "provided": True,
        "prior_result_digest": prior.get("result_digest"),
        "computed_prior_result_digest": computed,
        "matched_inputs": not _replay_input_mismatches(prior, current_payload),
        "matched": matched,
        "duplicate": duplicate,
        "mismatches": mismatches,
    }
    return info, mismatches


def run_sandbox(
    base: str | Path,
    head: str | Path,
    test_command: str | None = None,
    *,
    repo: str | Path | None = None,
    policy: str | Path | None = None,
    provider: str | None = None,
    overlay_paths: Sequence[str] | None = None,
    timeout: int = 600,
    expected_digests: Mapping[str, Any] | None = None,
    expected_base_digest: str | None = None,
    expected_base_tree_digest: str | None = None,
    expected_head_digest: str | None = None,
    expected_head_tree_digest: str | None = None,
    expected_test_digest: str | None = None,
    expected_test_file_digest: str | None = None,
    expected_environment_digest: str | None = None,
    expected_env_digest: str | None = None,
    expected_result_digest: str | None = None,
    replay_result: str | Path | Mapping[str, Any] | None = None,
    prior_result: str | Path | Mapping[str, Any] | None = None,
    previous_result: str | Path | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the trusted base overlay against a local head fixture.

    ``base`` and ``head`` may each be a directory or a local commit SHA. A SHA
    is resolved only inside ``repo`` (or the current directory) with local git
    commands; no network verb is used. Expected digests fail the run closed when
    they disagree with what was inspected. ``replay_result`` accepts a previous
    report and refuses a duplicate or unbound result.
    """

    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
        raise SandboxError("timeout must be a positive integer")
    supplied_prior = [
        value
        for value in (replay_result, prior_result, previous_result)
        if value is not None
    ]
    if len(supplied_prior) > 1:
        raise SandboxError("only one replay result may be supplied")
    if supplied_prior:
        replay_result = supplied_prior[0]
    overlays = _overlay_paths(overlay_paths)
    expected = _expected_digests(
        expected_digests,
        {
            "base_digest": (
                expected_base_digest
                if expected_base_digest is not None
                else expected_base_tree_digest
            ),
            "head_digest": (
                expected_head_digest
                if expected_head_digest is not None
                else expected_head_tree_digest
            ),
            "test_digest": (
                expected_test_digest
                if expected_test_digest is not None
                else expected_test_file_digest
            ),
            "environment_digest": (
                expected_environment_digest
                if expected_environment_digest is not None
                else expected_env_digest
            ),
            "result_digest": expected_result_digest,
        },
    )
    prior = _load_replay_result(replay_result) if replay_result is not None else None
    try:
        temp_root = Path(tempfile.mkdtemp(prefix="change-harness-base-ref-sandbox-"))
    except OSError as exc:
        raise SandboxError("the temporary workspace could not be created") from exc
    try:
        base_path, base_meta = _resolve_input(
            base, repo, temp_root / "base", "base"
        )
        head_path, head_meta = _resolve_input(
            head, repo, temp_root / "head", "head"
        )
        base_digest = tree_digest(base_path, "base")
        head_digest = tree_digest(head_path, "head")
        base_info = {
            **base_meta,
            "digest": base_digest,
            "tree_digest": base_digest,
            "digest_kind": "tree",
        }
        head_info = {
            **head_meta,
            "digest": head_digest,
            "tree_digest": head_digest,
            "digest_kind": "tree",
        }
        policy_document, policy_info = _load_policy(policy, base_path)
        provider_name, hidden_suite = _provider_settings(policy_document, provider)
        command = _resolve_command(test_command, policy_document)
        policy_sha256 = policy_info.get("sha256") if policy_info is not None else None

        workspace = temp_root / "workspace"
        _copy_tree(head_path, workspace, "head")
        gap = _base_overlay_gap(base_path, overlays)
        overlay_info = _overlay(base_path, workspace, overlays)
        if gap is None:
            overlay_info["pyproject_pytest"] = _neutralize_pyproject(
                workspace, base_path
            )
        _make_read_only(workspace, overlays)
        test_evidence = _trusted_inputs_evidence(workspace, overlays)
        env = _command_env(workspace, temp_root, base_info, head_info)
        env_evidence = _environment_evidence(env, temp_root, workspace)

        reasons: list[str] = []
        if gap is not None:
            reasons.append(gap)

        expectation_info: dict[str, Any] = {
            "provided": dict(expected),
            "matches": {},
        }
        actual_digests = {
            "base_digest": base_digest,
            "head_digest": head_digest,
            "test_digest": test_evidence["digest"],
            "environment_digest": env_evidence["digest"],
        }
        for key in ("base_digest", "head_digest", "test_digest", "environment_digest"):
            if key not in expected:
                continue
            match = expected[key] == actual_digests[key]
            expectation_info["matches"][key] = match
            if not match:
                reasons.append(
                    f"digest mismatch: expected {key} does not match the inspected {key}"
                )

        replay_info: dict[str, Any] = {"provided": prior is not None}
        current_inputs = {
            "schema": SCHEMA,
            "base_digest": base_digest,
            "head_digest": head_digest,
            "command": command,
            "test_digest": test_evidence["digest"],
            "environment_digest": env_evidence["digest"],
            "policy_sha256": policy_sha256,
        }
        if prior is not None:
            mismatches = _replay_input_mismatches(prior, current_inputs)
            replay_info["prior_result_digest"] = prior.get("result_digest")
            replay_info["computed_prior_result_digest"] = _sha256_hex(
                _canonical_json(_evidence_payload(prior))
            )
            replay_info["matched_inputs"] = not mismatches
            replay_info["duplicate"] = False
            replay_info["matched"] = False
            replay_info["mismatches"] = mismatches
            reasons.extend(mismatches)

        can_run = gap is None and not reasons
        ran = False
        exit_code: int | None = None
        timed_out = False
        stdout = b""
        stderr = b""
        if can_run:
            exit_code, timed_out, stdout, stderr = _run_command(
                command, workspace, env, timeout
            )
            ran = True
            if timed_out:
                reasons.append("timeout: the test command timed out")
            elif exit_code != 0:
                reasons.append(f"the test command exited with code {exit_code}")

        output = _output_summary(stdout, stderr)
        passed = ran and not timed_out and exit_code == 0
        report: dict[str, Any] = {
            "schema": SCHEMA,
            "base": base_info,
            "head": head_info,
            "provider": provider_name,
            "hidden_suite": hidden_suite,
            "policy": (
                {**policy_info, "provider": provider_name, "hidden_suite": hidden_suite}
                if policy_info is not None
                else None
            ),
            "overlay": overlay_info,
            "test_command": command,
            "command": command,
            "ran": ran,
            "exit_code": exit_code,
            "exit": exit_code,
            "timed_out": timed_out,
            "passed": passed,
            "command_passed": passed,
            "ok": False,
            "reasons": reasons,
            "failure_reason": reasons[0] if reasons else None,
            "output": output,
            "stdout_sha256": output["stdout_sha256"],
            "stderr_sha256": output["stderr_sha256"],
            "stdout_digest": output["stdout_sha256"],
            "stderr_digest": output["stderr_sha256"],
            "stdout_bytes": output["stdout_bytes"],
            "stderr_bytes": output["stderr_bytes"],
            "base_digest": base_digest,
            "head_digest": head_digest,
            "base_tree_digest": base_digest,
            "head_tree_digest": head_digest,
            "digest_kind": "tree",
            "test_digest": test_evidence["digest"],
            "test_file_digest": test_evidence["digest"],
            "test_files_digest": test_evidence["digest"],
            "test_files": test_evidence,
            "environment_digest": env_evidence["digest"],
            "environment": env_evidence,
            "output_digest": output["sha256"],
            "digests": {
                "base": base_digest,
                "head": head_digest,
                "test": test_evidence["digest"],
                "test_file": test_evidence["digest"],
                "environment": env_evidence["digest"],
                "stdout": output["stdout_sha256"],
                "stderr": output["stderr_sha256"],
                "output": output["sha256"],
                "result": None,
            },
            "result": "failed",
            "expectations": expectation_info,
            "replay": replay_info,
            "replayed": prior is not None,
            "duplicate": False,
            "network": False,
            "secrets": False,
            "isolation": {
                "harness_network_calls": False,
                "harness_secret_forwarding": False,
                "test_command_network_isolated": False,
                "test_command_os_isolated": False,
                "test_command_env": "allowlist",
                "writes": "temporary workspace only",
                "cleanup": "always",
            },
            "note": (
                "Offline base-ref evidence only; it does not isolate the test "
                "command at the OS level and does not authorize a merge."
            ),
        }

        if prior is not None and ran:
            replay_info, replay_mismatches = _replay_comparison(prior, report)
            reasons.extend(replay_mismatches)
            replay_info["provided"] = True
            report["replay"] = replay_info
            report["duplicate"] = bool(replay_info.get("duplicate"))
            report["replayed"] = True

        report["result_digest"] = result_digest(report)
        report["digests"]["result"] = report["result_digest"]
        if "result_digest" in expected:
            match = expected["result_digest"] == report["result_digest"]
            expectation_info["matches"]["result_digest"] = match
            if not match:
                reasons.append(
                    "digest mismatch: expected result_digest does not match the "
                    "inspected result_digest"
                )

        report["ok"] = passed and not reasons
        report["passed"] = report["ok"]
        report["failure_reason"] = reasons[0] if reasons else None
        report["digest_mismatch"] = any(
            "digest mismatch" in reason for reason in reasons
        )
        report["result"] = "passed" if report["ok"] else "failed"
        return report
    finally:
        _force_rmtree(temp_root)


def _summary(report: Mapping[str, Any]) -> str:
    base = report["base"]
    head = report["head"]
    base_id = base.get("sha") or str(base["digest"])[:12]
    head_id = head.get("sha") or str(head["digest"])[:12]
    lines = [
        f"base-ref sandbox: {'OK' if report['ok'] else 'FAIL'}",
        f"base: {base['kind']} {base_id} digest={base['digest']}",
        f"head: {head['kind']} {head_id} digest={head['digest']}",
        f"provider: {report['provider']} hidden_suite={report['hidden_suite']}",
        f"command: {report['test_command']}",
        f"exit_code: {report['exit_code']} ran={report['ran']}",
        f"test_digest: {report['test_digest']}",
        f"environment_digest: {report['environment_digest']}",
        f"output_sha256: {report['output']['sha256']}",
        f"result_digest: {report['result_digest']}",
    ]
    if report.get("reasons"):
        lines.append("reasons: " + "; ".join(str(item) for item in report["reasons"]))
    else:
        lines.append("reasons: none")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base",
        "--base-ref",
        dest="base",
        required=True,
        help="base directory or local SHA",
    )
    parser.add_argument(
        "--head",
        "--head-sha",
        dest="head",
        required=True,
        help="head directory or local SHA",
    )
    parser.add_argument(
        "--test-command",
        default=None,
        help="trusted test command to run in the overlaid head workspace",
    )
    parser.add_argument(
        "--repo",
        default=None,
        help="local repository used to resolve commit SHAs (never fetched)",
    )
    parser.add_argument(
        "--policy",
        default=None,
        help="verification-provider JSON document; defaults to base root/verification.json",
    )
    parser.add_argument(
        "--provider",
        choices=KNOWN_PROVIDERS,
        default=None,
        help="verification provider (only base-ref is supported here)",
    )
    parser.add_argument(
        "--overlay-path",
        action="append",
        dest="overlay_paths",
        metavar="PATH",
        help="base-owned path to overlay; repeatable; defaults to the adapter set",
    )
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument(
        "--expect-base-digest",
        "--expected-base-digest",
        "--expect-base-tree-digest",
        "--expected-base-tree-digest",
        dest="expected_base_digest",
        default=None,
        help="fail closed unless the base tree digest matches",
    )
    parser.add_argument(
        "--expect-head-digest",
        "--expected-head-digest",
        "--expect-head-tree-digest",
        "--expected-head-tree-digest",
        dest="expected_head_digest",
        default=None,
        help="fail closed unless the head tree digest matches",
    )
    parser.add_argument(
        "--expect-test-digest",
        "--expected-test-digest",
        "--expect-test-file-digest",
        "--expected-test-file-digest",
        dest="expected_test_digest",
        default=None,
        help="fail closed unless the trusted test-input digest matches",
    )
    parser.add_argument(
        "--expect-environment-digest",
        "--expected-environment-digest",
        "--expect-env-digest",
        "--expected-env-digest",
        dest="expected_environment_digest",
        default=None,
        help="fail closed unless the command-environment digest matches",
    )
    parser.add_argument(
        "--expect-result-digest",
        "--expected-result-digest",
        dest="expected_result_digest",
        default=None,
        help="fail closed unless the run-evidence digest matches",
    )
    parser.add_argument(
        "--replay-result",
        "--replay",
        "--prior-result",
        "--previous-result",
        dest="replay_result",
        default=None,
        help="previous JSON report; refuse a duplicate or an unbound result",
    )
    parser.add_argument("--json", action="store_true", help="print the JSON report")
    parser.add_argument(
        "--require-pass",
        action="store_true",
        help="exit 1 unless the result is ok and every evidence check passed",
    )
    args = parser.parse_args(argv)
    try:
        report = run_sandbox(
            args.base,
            args.head,
            args.test_command,
            repo=args.repo,
            policy=args.policy,
            provider=args.provider,
            overlay_paths=args.overlay_paths,
            timeout=args.timeout,
            expected_base_digest=args.expected_base_digest,
            expected_head_digest=args.expected_head_digest,
            expected_test_digest=args.expected_test_digest,
            expected_environment_digest=args.expected_environment_digest,
            expected_result_digest=args.expected_result_digest,
            replay_result=args.replay_result,
        )
    except SandboxError as exc:
        print(f"base-ref sandbox: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_summary(report))
    if args.require_pass and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
