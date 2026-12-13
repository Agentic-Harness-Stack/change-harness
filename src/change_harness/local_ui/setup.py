"""Server-side policy and atomic writer for the local setup action.

The browser form already rejects secret-like values, but the HTTP action is a
public loopback endpoint and must enforce the same policy itself.  This module
wraps :mod:`change_harness.setup` so preview and write share one normalized
plan, synchronize ``base_ref_check`` with ``required_checks``, and replace the
candidate files with rollback instead of leaving a half-written tree.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .. import setup as _core
from ..setup import PLAN_SCHEMA, SETUP_SCHEMA, SetupError

_SECRET_PATTERNS = (
    re.compile(r"PRIVATE KEY", re.IGNORECASE),
    re.compile(r"-----BEGIN ", re.IGNORECASE),
    re.compile(r"\bGHP_[A-Z0-9]+", re.IGNORECASE),
    re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,})\b"),
    re.compile(
        r"\b(?:xox[baprs]-[A-Za-z0-9-]{10,}|"
        r"sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b"
    ),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{10,}\b"),
    re.compile(
        r"\b(?:password|passwd|token|secret|api[_-]?key)\s*[:=]\s*\S+",
        re.IGNORECASE,
    ),
)
_SECRET_KEY_MARKERS = (
    "private",
    "secret",
    "token",
    "password",
    "credential",
)
_PATH_PATTERN = re.compile(r"(?<![\w.-])(?:[A-Za-z]:[\\/]|\\\\|\.{1,2}[\\/]|/)[^\s'\"`]+")
_QUOTED_PATTERN = re.compile(r"'[^']*'|\"[^\"]*\"")
_replace = os.replace
_TOP_LEVEL_FIELDS = frozenset(
    {
        "schema",
        "repo",
        "root_principal",
        "harness_sha",
        "profile",
        "apps",
        "base_ref_check",
        "required_checks",
        "test_command",
        "target_risk",
        "reviewers",
    }
)
_REVIEWER_FIELDS = frozenset(
    {
        "seat",
        "owner",
        "agent",
        "principal",
        "vendor",
        "model_family",
        "framework",
        "context",
        "execution",
        "signing",
    }
)


class PartialWriteError(SetupError):
    """Some candidate files were replaced and rollback could not be verified."""

    def __init__(self, written: tuple[str, ...]) -> None:
        self.written = tuple(written)
        detail = ", ".join(self.written) if self.written else "rollback could not be verified"
        super().__init__(
            "setup write failed after replacing candidate files: " + detail
        )


def _field_path(segments: tuple[Any, ...]) -> str:
    """Return a field/seat/index label without echoing caller-supplied values."""

    if len(segments) == 1 and segments[0] in _TOP_LEVEL_FIELDS:
        return str(segments[0])
    if (
        len(segments) == 3
        and segments[0] == "reviewers"
        and isinstance(segments[1], int)
        and segments[2] in _REVIEWER_FIELDS
    ):
        return f"reviewers[{segments[1]}].{segments[2]}"
    if (
        len(segments) == 2
        and segments[0] == "required_checks"
        and isinstance(segments[1], int)
    ):
        return f"required_checks[{segments[1]}]"
    return "setup plan"


def _scan_secrets(value: Any, segments: tuple[Any, ...] = ()) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_text = key if isinstance(key, str) else str(key)
            if any(marker in key_text.lower() for marker in _SECRET_KEY_MARKERS):
                raise SetupError(
                    "setup plan contains a field name that looks like secret material"
                )
            _scan_secrets(item, segments + (key_text,))
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _scan_secrets(item, segments + (index,))
        return
    if isinstance(value, str):
        for pattern in _SECRET_PATTERNS:
            if pattern.search(value):
                raise SetupError(
                    "setup plan field "
                    f"{_field_path(segments)} must not contain secret material"
                )


def _clean_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SetupError(f"{name} must be a non-empty string")
    text = value.strip()
    if any(char in text for char in "\r\n\0"):
        raise SetupError(f"{name} must not contain newlines or NUL")
    return text


def normalize_setup_plan(plan: Any) -> dict[str, Any]:
    """Validate a plan and make ``base_ref_check`` part of required checks."""

    if not isinstance(plan, Mapping):
        raise SetupError("setup plan must be a JSON object")
    if plan.get("schema") != PLAN_SCHEMA:
        raise SetupError(f"setup plan schema must be {PLAN_SCHEMA}")
    _scan_secrets(plan)
    normalized = dict(plan)
    base_ref = _clean_text(
        normalized.get("base_ref_check", "base-ref"), "base_ref_check"
    )
    if base_ref != "base-ref":
        raise SetupError("base_ref_check must be base-ref in this version")
    normalized["base_ref_check"] = base_ref
    checks = normalized.get("required_checks")
    if checks is not None:
        if not isinstance(checks, list) or not checks:
            raise SetupError("required_checks must be a non-empty list")
        cleaned = [
            _clean_text(item, f"required_checks[{index}]")
            for index, item in enumerate(checks)
        ]
        deduplicated = list(dict.fromkeys(cleaned))
        if base_ref not in deduplicated:
            deduplicated.insert(0, base_ref)
        normalized["required_checks"] = deduplicated
    return normalized


def _scrub_quoted(match: re.Match[str]) -> str:
    value = match.group(0)
    if _PATH_PATTERN.search(value) or any(
        pattern.search(value) for pattern in _SECRET_PATTERNS
    ):
        return "'<redacted>'"
    return value


def safe_setup_error(exc: Exception) -> str:
    """Scrub caller paths and secret-like values from a setup error message."""

    text = str(exc).strip()
    text = _QUOTED_PATTERN.sub(_scrub_quoted, text)
    text = _PATH_PATTERN.sub("<path>", text)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("<redacted>", text)
    return text or "setup plan is invalid"


def _display_target(base: Path, path: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.name


def _write_temp(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="wb",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        with handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        return temp_path
    except OSError:
        try:
            temp_path.unlink()
        except OSError:
            pass
        raise


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    temp_path = _write_temp(path, data)
    try:
        _replace(temp_path, path)
    finally:
        try:
            temp_path.unlink()
        except OSError:
            pass


def _stage_candidates(base: Path, plan: Mapping[str, Any]) -> dict[str, bytes]:
    try:
        staging = Path(tempfile.mkdtemp(prefix=".ch-setup-", dir=base))
    except OSError as exc:
        raise SetupError("cannot write setup candidates") from exc
    try:
        result = _core.build_setup(plan, root=staging, write=True, force=True)
        contents: dict[str, bytes] = {}
        for relative in result.get("files") or []:
            contents[str(relative)] = (staging / str(relative)).read_bytes()
    except OSError as exc:
        raise SetupError("cannot write setup candidates") from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return contents


def _commit_candidates(
    base: Path,
    targets: list[tuple[Path, str]],
    contents: Mapping[str, bytes],
) -> None:
    original = {
        path: (path.read_bytes() if path.exists() else None) for path, _ in targets
    }
    temps: list[Path] = []
    committed: list[Path] = []
    try:
        for path, relative in targets:
            try:
                data = contents[relative]
            except KeyError as exc:
                raise SetupError("cannot write setup candidates") from exc
            temps.append(_write_temp(path, data))
        for (path, _), temp_path in zip(targets, temps):
            _replace(temp_path, path)
            committed.append(path)
    except BaseException as exc:
        for temp_path in temps:
            try:
                temp_path.unlink()
            except OSError:
                pass
        restore_failures: list[str] = []
        for target in committed:
            try:
                original_data = original[target]
                if original_data is None:
                    target.unlink(missing_ok=True)
                else:
                    _atomic_write_bytes(target, original_data)
            except OSError:
                restore_failures.append(_display_target(base, target))
        changed: list[str] = []
        for path, _ in targets:
            try:
                current = path.read_bytes() if path.exists() else None
            except OSError:
                current = b"<unreadable>"
            if current != original[path]:
                changed.append(_display_target(base, path))
        if changed or restore_failures:
            raise PartialWriteError(
                tuple(changed) if changed else tuple(restore_failures)
            ) from exc
        raise SetupError("setup candidate write failed; no files were changed") from exc


def build_setup(
    plan: Mapping[str, Any],
    *,
    root: Path | str | None = None,
    write: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Validate and optionally replace the non-secret setup candidates."""

    normalized = normalize_setup_plan(plan)
    preview = _core.build_setup(normalized, root=root, write=False)
    if not write:
        return preview
    base = Path(root).expanduser().resolve() if root is not None else Path.cwd()
    targets = [
        (base / str(relative), str(relative))
        for relative in preview.get("files") or []
    ]
    if not targets:
        raise SetupError("setup plan did not produce candidate files")
    if not force:
        existing = [relative for path, relative in targets if path.exists()]
        if existing:
            raise SetupError(
                "refusing to overwrite existing candidate files; "
                "enable force to replace them"
            )
    contents = _stage_candidates(base, normalized)
    _commit_candidates(base, targets, contents)
    result = dict(preview)
    result["written"] = True
    return result


__all__ = [
    "PLAN_SCHEMA",
    "SETUP_SCHEMA",
    "PartialWriteError",
    "SetupError",
    "build_setup",
    "normalize_setup_plan",
    "safe_setup_error",
]
