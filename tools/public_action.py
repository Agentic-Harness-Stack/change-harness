"""Fail-closed public-release gate for a staged Change Harness Action bundle.

``stage_public_bundle`` first stages the distribution tree with
:mod:`tools.build_action_bundle` and then scans the staged bytes for material
that must never reach a public Action release:

* ``MECHANISM_TOKEN`` / ``secrets.mechanism_token`` references anywhere in the
  staged public surface;
* private harness repository checkout URLs or references anywhere in the
  staged public surface;
* absolute local paths that identify a developer machine;
* credential-like values and private-key blocks;
* live root key material under ``root/``.

BOM-marked UTF-16/UTF-32 files, and plausible BOM-less UTF-16/UTF-32 views of
NUL-bearing files, are decoded and scanned instead of being treated as opaque
binary.  A recognized BOM with an invalid body is itself a violation.

The gate is offline: it never publishes, pushes, tags, uploads, or opens a
network connection.  It refuses by default.  ``allow_private_token=True`` only
permits the token reference and marks the resulting bundle non-public; every
other rule still applies.  A refusal removes the staged output directory; if
that cleanup fails, the failure is reported and the leftover directory is
marked rejected so it cannot be mistaken for a publishable bundle.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

SCHEMA = "change-harness/public-action-report/v0.1"
REJECTED_MARKER_NAME = "PUBLIC_ACTION_REJECTED.txt"

# The token is a private-source fallback, not part of a public Action path.
TOKEN_REFERENCE_PATTERN = re.compile(rb"mechanism_token", re.IGNORECASE)
# The upstream checkout this repository currently ships from.  The negative
# lookahead keeps a different repository whose name only starts the same way
# (for example ``change-harness-extra``) from matching.
PRIVATE_SOURCE_PATTERN = re.compile(
    rb"\bagentic-harness-stack/change-harness(?:\.git)?(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)
# Values that are credentials even when they are not a private key.
CREDENTIAL_PATTERNS: tuple[tuple[str, re.Pattern[bytes]], ...] = (
    ("github-token", re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{16,}\b")),
    ("github-pat", re.compile(rb"\bgithub_pat_[A-Za-z0-9_]{16,}\b")),
    ("aws-access-key", re.compile(rb"\bAKIA[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(rb"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
)
# Match the marker anywhere (not only at line start) and require an actual or
# escaped newline.  That catches one-line ``KEY = "-----BEGIN ...\n..."``
# forms without flagging prose that merely names the marker.
PRIVATE_KEY_BLOCK_PATTERN = re.compile(
    rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----[ \t]*"
    rb"(?:\r?\n|\\+(?:[rn]|u000[aA]|u000[dD]|x0[aAdD]|0(?:12|15)))"
)
# Only machine-identifying paths: system paths such as /usr or /tmp are normal
# workflow content, while a home directory or a Windows profile is not.  A
# placeholder such as ``<root>/root/policy.json`` is not an absolute path.
LOCAL_PATH_PATTERN = re.compile(
    rb"(?<![\w.<>-])(?:"
    rb"/(?:home|Users|root|private|var/folders|mnt|media)/[^\s\"'`<>{}|]+"
    rb"|[A-Za-z]:[\\/](?:Users|Documents and Settings)[\\/][^\s\"'`<>{}|]+"
    rb"|\\\\[A-Za-z0-9_.-]+\\[^\s\"'`<>{}|]+"
    rb")"
)
KEY_FILE_SUFFIXES = (
    ".der",
    ".jks",
    ".jwk",
    ".keystore",
    ".key",
    ".p8",
    ".pem",
    ".p12",
    ".pfx",
    ".ppk",
)
KEY_FILE_PREFIXES = ("id_dsa", "id_ecdsa", "id_ed25519", "id_rsa")


class PublicBundleError(Exception):
    """A fail-closed refusal that leaves no staged public bundle behind."""

    def __init__(self, message: str, report: dict[str, Any]) -> None:
        super().__init__(message)
        self.report = report


def _load_build_action_bundle() -> Any:
    """Load the sibling stager whether this file is imported or run directly."""

    try:
        from tools import build_action_bundle as module
    except ImportError:
        path = Path(__file__).resolve().with_name("build_action_bundle.py")
        spec = importlib.util.spec_from_file_location(
            "change_harness_public_action_build_bundle", path
        )
        if spec is None or spec.loader is None:
            raise
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return module


build_action_bundle = _load_build_action_bundle()


def _line_number(data: bytes, offset: int) -> int:
    return data.count(b"\n", 0, offset) + 1


def _record(
    code: str,
    relative: str,
    data: bytes,
    matches: list[re.Match[bytes]],
    detail: str,
) -> dict[str, Any]:
    return {
        "code": code,
        "path": relative,
        "line": _line_number(data, matches[0].start()),
        "count": len(matches),
        "detail": detail,
    }


def _simple_record(
    code: str, relative: str, line: int, detail: str
) -> dict[str, Any]:
    return {"code": code, "path": relative, "line": line, "count": 1, "detail": detail}


def _is_example_name(lower_name: str) -> bool:
    return ".example." in lower_name or lower_name.endswith(".example")


def _is_live_root_key(relative: str, data: bytes) -> bool:
    """Whether a staged ``root/`` file is live key material rather than a template."""

    parts = Path(relative).parts
    if not parts or parts[0] != "root":
        return False
    lower = parts[-1].casefold()
    if _is_example_name(lower) or lower.endswith(".pub") or "public" in lower:
        return False
    if lower.endswith(KEY_FILE_SUFFIXES) or lower.startswith(KEY_FILE_PREFIXES):
        return True
    return PRIVATE_KEY_BLOCK_PATTERN.search(data) is not None


def _scan_blob(
    relative: str, data: bytes, *, allow_private_token: bool
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    violations: list[dict[str, Any]] = []
    allowed: list[dict[str, Any]] = []

    matches = list(TOKEN_REFERENCE_PATTERN.finditer(data))
    if matches:
        record = _record(
            "mechanism-token",
            relative,
            data,
            matches,
            "MECHANISM_TOKEN / secrets.mechanism_token reference in the staged public surface",
        )
        if allow_private_token:
            allowed.append(record)
        else:
            violations.append(record)
    matches = list(PRIVATE_SOURCE_PATTERN.finditer(data))
    if matches:
        violations.append(
            _record(
                "private-source",
                relative,
                data,
                matches,
                "private change-harness source repository reference",
            )
        )

    matches = list(LOCAL_PATH_PATTERN.finditer(data))
    if matches:
        violations.append(
            _record(
                "absolute-path",
                relative,
                data,
                matches,
                "absolute local path",
            )
        )

    for name, pattern in CREDENTIAL_PATTERNS:
        matches = list(pattern.finditer(data))
        if matches:
            violations.append(
                _record("credential", relative, data, matches, f"{name} value")
            )

    block = PRIVATE_KEY_BLOCK_PATTERN.search(data)
    if _is_live_root_key(relative, data):
        line = _line_number(data, block.start()) if block is not None else 1
        violations.append(
            _simple_record(
                "live-root-key",
                relative,
                line,
                "live root key material",
            )
        )
    elif block is not None:
        violations.append(
            _simple_record(
                "private-key",
                relative,
                _line_number(data, block.start()),
                "private key block",
            )
        )

    return violations, allowed


def _merge_file_records(
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Collapse the same rule hit from several text views of one file."""

    merged: dict[tuple[str, str, str], dict[str, Any]] = {}
    order: list[tuple[str, str, str]] = []
    for record in records:
        key = (record["code"], record["path"], record["detail"])
        existing = merged.get(key)
        if existing is None:
            merged[key] = dict(record)
            order.append(key)
            continue
        existing["count"] = max(existing["count"], record["count"])
        existing["line"] = min(existing["line"], record["line"])
    return [merged[key] for key in order]


def _scan_file(
    relative: str, data: bytes, *, allow_private_token: bool
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Scan raw bytes and every plausible BOM-aware decoded text view."""

    try:
        variants = build_action_bundle.decode_text_variants(data)
    except UnicodeDecodeError:
        return (
            [
                _simple_record(
                    "encoding",
                    relative,
                    1,
                    "file has a recognized byte-order mark but is not valid text",
                )
            ],
            [],
        )

    views = [data]
    for text, _bom, _encoding in variants:
        encoded = text.encode("utf-8")
        if encoded != data:
            views.append(encoded)

    violations: list[dict[str, Any]] = []
    allowed: list[dict[str, Any]] = []
    for view in views:
        file_violations, file_allowed = _scan_blob(
            relative, view, allow_private_token=allow_private_token
        )
        violations.extend(file_violations)
        allowed.extend(file_allowed)
    return _merge_file_records(violations), _merge_file_records(allowed)


def _raise_walk_error(error: OSError) -> None:
    raise error


def _staged_entries(root: Path) -> tuple[list[Path], list[Path]]:
    """Regular files and symlinks under ``root`` without following links."""

    files: list[Path] = []
    symlinks: list[Path] = []
    for directory, dirnames, filenames in os.walk(
        root, followlinks=False, onerror=_raise_walk_error
    ):
        current = Path(directory)
        kept: list[str] = []
        for name in sorted(dirnames):
            child = current / name
            if child.is_symlink():
                symlinks.append(child)
            else:
                kept.append(name)
        dirnames[:] = kept
        for name in sorted(filenames):
            child = current / name
            if child.is_symlink():
                symlinks.append(child)
            elif child.is_file():
                files.append(child)
    return files, symlinks


def _sort_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        records,
        key=lambda item: (
            item["path"],
            item["code"],
            item["line"],
            item["detail"],
        ),
    )


def _build_report(
    *,
    allow_private_token: bool,
    checked_files: list[str],
    violations: list[dict[str, Any]],
    allowed: list[dict[str, Any]],
) -> dict[str, Any]:
    reasons: list[str] = []
    if violations:
        reasons.append("public release gate found violations")
    if allowed:
        reasons.append(
            "mechanism_token reference permitted by allow_private_token=True; "
            "the bundle is not public"
        )
    return {
        "schema": SCHEMA,
        "public": not reasons,
        "allow_private_token": allow_private_token,
        "non_public_reasons": reasons,
        "rejected": False,
        "output_removed": False,
        "cleanup_error": None,
        "checked_files": sorted(checked_files),
        "checked_count": len(checked_files),
        "violations": _sort_records(violations),
        "allowed_private_token_references": _sort_records(allowed),
        "manifest_digest": None,
        "source_commit": None,
        "file_count": 0,
    }


def scan_public_bundle(
    output: Path | str, *, allow_private_token: bool = False
) -> dict[str, Any]:
    """Scan an already staged bundle and return a deterministic report.

    The report never copies a matched secret value; it names the file, line,
    rule and match count instead.
    """

    root = Path(output)
    if root.is_symlink():
        report = _build_report(
            allow_private_token=allow_private_token,
            checked_files=[],
            violations=[
                _simple_record(
                    "symlink", ".", 1, "bundle path is a symlink"
                )
            ],
            allowed=[],
        )
        report["rejected"] = True
        raise PublicBundleError("bundle path is a symlink; refusing to scan it", report)
    if not root.is_dir():
        report = _build_report(
            allow_private_token=allow_private_token,
            checked_files=[],
            violations=[
                _simple_record(
                    "missing-bundle", ".", 1, "bundle path is not a directory"
                )
            ],
            allowed=[],
        )
        report["rejected"] = True
        raise PublicBundleError(
            "bundle path is not a directory; refusing to scan it", report
        )

    files, symlinks = _staged_entries(root)
    checked_files: list[str] = []
    violations: list[dict[str, Any]] = []
    allowed: list[dict[str, Any]] = []

    for path in symlinks:
        relative = path.relative_to(root).as_posix()
        violations.append(
            _simple_record(
                "symlink", relative, 1, "staged bundle contains a symlink"
            )
        )

    for path in files:
        relative = path.relative_to(root).as_posix()
        checked_files.append(relative)
        try:
            data = path.read_bytes()
        except OSError:
            violations.append(
                _simple_record("unreadable", relative, 1, "cannot read staged file")
            )
            continue
        file_violations, file_allowed = _scan_file(
            relative, data, allow_private_token=allow_private_token
        )
        violations.extend(file_violations)
        allowed.extend(file_allowed)

    return _build_report(
        allow_private_token=allow_private_token,
        checked_files=checked_files,
        violations=violations,
        allowed=allowed,
    )


def _refusal_message(report: dict[str, Any]) -> str:
    violations = report["violations"]
    summaries = [
        f"{item['code']}:{item['path']}" for item in violations[:5]
    ]
    extra = len(violations) - len(summaries)
    suffix = f" (+{extra} more)" if extra > 0 else ""
    message = (
        f"public bundle refused: {len(violations)} violation(s): "
        + ", ".join(summaries)
        + suffix
    )
    cleanup_error = report.get("cleanup_error")
    if cleanup_error:
        message += f"; cleanup failed: {cleanup_error}"
    return message


def _discard_staged(output: Path) -> str | None:
    """Remove a rejected bundle and return a cleanup failure, if any.

    A cleanup failure is reported to the caller instead of being swallowed.
    When the directory cannot be removed, a marker file is written inside it
    so the leftover tree is visibly rejected instead of looking publishable.
    """

    if output.is_symlink() or not output.exists():
        return None
    try:
        if output.is_dir():
            shutil.rmtree(output)
        else:
            output.unlink()
        return None
    except OSError as exc:
        detail = f"could not remove rejected output {output}: {exc}"
        try:
            if output.is_dir():
                (output / REJECTED_MARKER_NAME).write_text(
                    "REJECTED by the public Action release gate. "
                    "Do not publish, push, or upload this directory.\n"
                    f"Cleanup failure: {exc}\n",
                    encoding="utf-8",
                    newline="\n",
                )
                detail += f"; wrote {REJECTED_MARKER_NAME}"
        except OSError as marker_exc:
            detail += f"; could not write {REJECTED_MARKER_NAME}: {marker_exc}"
        return detail


def stage_public_bundle(
    source: Path | str,
    output: Path | str,
    *,
    allow_private_token: bool = False,
) -> dict[str, Any]:
    """Stage a public Action bundle and refuse it unless it passes every rule.

    Staging happens through :func:`build_action_bundle.stage_bundle`, which
    already enforces that ``output`` is outside the source checkout and is not
    a symlink.  The staged tree is then scanned; a refusal removes it.  The
    returned report is deterministic for the same source content and contains
    no timestamps, absolute paths, or matched secret values.
    """

    source_path = Path(source)
    output_path = Path(output)
    try:
        manifest = build_action_bundle.stage_bundle(source_path, output_path)
    except build_action_bundle.BundleError as exc:
        report = _build_report(
            allow_private_token=allow_private_token,
            checked_files=[],
            violations=[],
            allowed=[],
        )
        report["rejected"] = True
        report["non_public_reasons"].insert(0, f"staging refused: {exc}")
        raise PublicBundleError(f"staging refused: {exc}", report) from exc

    try:
        report = scan_public_bundle(
            output_path, allow_private_token=allow_private_token
        )
    except BaseException as exc:
        cleanup_error = _discard_staged(output_path)
        if cleanup_error is None or not isinstance(exc, Exception):
            raise
        if isinstance(exc, PublicBundleError):
            report = exc.report
        else:
            report = _build_report(
                allow_private_token=allow_private_token,
                checked_files=[],
                violations=[],
                allowed=[],
            )
            report["non_public_reasons"].insert(0, f"scan failed: {exc}")
        report["rejected"] = True
        report["output_removed"] = False
        report["cleanup_error"] = cleanup_error
        report["non_public_reasons"].append(f"cleanup failed: {cleanup_error}")
        raise PublicBundleError(
            f"{exc}; cleanup failed: {cleanup_error}", report
        ) from exc

    report["manifest_digest"] = manifest["manifest_digest"]
    report["source_commit"] = manifest["source_commit"]
    report["file_count"] = manifest["file_count"]

    if report["violations"]:
        cleanup_error = _discard_staged(output_path)
        report["rejected"] = True
        report["output_removed"] = cleanup_error is None
        report["cleanup_error"] = cleanup_error
        if cleanup_error is not None:
            report["non_public_reasons"].append(
                f"cleanup failed: {cleanup_error}"
            )
        raise PublicBundleError(_refusal_message(report), report)

    return report
