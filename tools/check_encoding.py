#!/usr/bin/env python3
"""Fail-closed UTF-8 BOM guard for the change-harness worktree.

Why this exists
---------------
Gate-critical inputs are pinned by SHA-256 digest in ``root/gates.lock``. A
stray UTF-8 BOM is not cosmetic: it silently changes those bytes, makes
``ast.parse`` fail under both Python 3.11 and 3.12, and can desynchronise a
digest pin from the file it is supposed to protect. Eight files shipped with a
BOM; six are cleaned in the PR that introduces this tool, and the remaining two
are declared below because fixing them needs authority this PR does not have.

Acknowledged exceptions are technical debt, not an allowlist to grow. Each
entry records its blocker and how to remove it. When a blocker clears, delete
the entry and strip the BOM in the same change.

Usage
-----
    python3 tools/check_encoding.py --root .
    python3 tools/check_encoding.py --root . --json

Exit codes: 0 = no unacknowledged BOM, 1 = violations, 2 = bad arguments.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

UTF8_BOM = b"\xef\xbb\xbf"
UTF16_LE_BOM = b"\xff\xfe"
UTF16_BE_BOM = b"\xfe\xff"

# Declared BOM exceptions ----------------------------------------------------
# 'src/change_harness/evidence/test_manifest.py' is listed in
# GATE_SCRIPT_FILES. Its bytes feed gate_scripts_digest in root/gates.lock, so
# stripping the BOM needs a root principal to regenerate that C0 file. Track in
# #319.
#
# '.github/workflows/change-harness-verdict.yml' lives under .github/workflows
# and cannot be pushed without the 'workflow' OAuth scope. Track in #319.
KNOWN_BOM_EXCEPTIONS: frozenset[str] = frozenset({
    "src/change_harness/evidence/test_manifest.py",
    ".github/workflows/change-harness-verdict.yml",
})

SKIP_DIRS = frozenset({
    ".git", "__pycache__", "node_modules", ".venv", "venv",
    ".mypy_cache", ".ruff_cache", ".pytest_cache", ".tox",
})


def iter_candidate_files(root: Path):
    """Yield (absolute_path, posix_relative_path) for scannable files."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name not in SKIP_DIRS]
        for name in sorted(filenames):
            path = Path(dirpath) / name
            yield path, path.relative_to(root).as_posix()


def detect_bom(head: bytes) -> str | None:
    """Return the BOM kind for the first four bytes, or None.

    UTF-32 BOMs start with the same two bytes as UTF-16 ones, so they must be
    checked first.
    """
    if head.startswith(UTF8_BOM):
        return "utf-8-bom"
    if head.startswith(b"\xff\xfe\x00\x00"):
        return "utf-32-le-bom"
    if head.startswith(b"\x00\x00\xfe\xff"):
        return "utf-32-be-bom"
    if head.startswith(UTF16_LE_BOM):
        return "utf-16-le-bom"
    if head.startswith(UTF16_BE_BOM):
        return "utf-16-be-bom"
    return None


def scan(root: Path) -> tuple[list[dict[str, str]], int]:
    """Return (bom_findings, scanned_text_file_count)."""
    findings: list[dict[str, str]] = []
    scanned = 0
    for path, relative in iter_candidate_files(root):
        with path.open("rb") as handle:
            head = handle.read(4096)
        # BOM detection takes priority over the binary heuristic: UTF-16/UTF-32
        # encoded text legitimately contains NUL bytes, so checking for NUL
        # first would silently mask every non-UTF-8 BOM.
        kind = detect_bom(head[:4])
        if kind is not None:
            scanned += 1
            findings.append({"path": relative, "bom": kind})
            continue
        # Binary artefacts (including stray .pyc) are out of scope.
        if b"\x00" in head:
            continue
        scanned += 1
    return findings, scanned


def check(root: Path) -> dict:
    """Build a machine-readable report for a worktree."""
    findings, scanned = scan(root)
    unexpected = [item for item in findings if item["path"] not in KNOWN_BOM_EXCEPTIONS]
    acknowledged = [item for item in findings if item["path"] in KNOWN_BOM_EXCEPTIONS]
    return {
        "ok": not unexpected,
        "root": str(root),
        "scanned": scanned,
        "unexpected": unexpected,
        "acknowledged": acknowledged,
        "exceptions": sorted(KNOWN_BOM_EXCEPTIONS),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail-closed UTF-8 BOM guard for the change-harness worktree."
    )
    parser.add_argument(
        "--root", type=Path, default=Path("."),
        help="worktree root to scan (default: .)",
    )
    parser.add_argument(
        "--json", action="store_true", dest="as_json",
        help="emit a machine-readable report",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    if not root.is_dir():
        print(f"error: --root is not a directory: {root}", file=sys.stderr)
        return 2

    result = check(root)
    if args.as_json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for item in result["acknowledged"]:
            print(
                f"ACK  {item['path']} ({item['bom']}) -- declared exception",
                file=sys.stderr,
            )
        for item in result["unexpected"]:
            print(
                f"FAIL {item['path']} ({item['bom']}) -- BOM forbidden by .editorconfig",
                file=sys.stderr,
            )
        if result["ok"]:
            print(
                f"encoding baseline ok: {result['scanned']} files scanned, "
                f"{len(result['acknowledged'])} declared exception(s), 0 violations"
            )
        else:
            print(
                f"encoding baseline FAILED: {len(result['unexpected'])} "
                "unacknowledged BOM file(s)",
                file=sys.stderr,
            )
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
