#!/usr/bin/env python3
"""Build the reviewer diff without embedding binary payloads.

The subject-evidence digest still hashes the full binary patch, but the
reviewer prompt only needs text changes plus deterministic metadata for binary
assets. Embedding base64 binary patches in a prompt can exceed provider token
limits and is not reviewable text.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        check=False,
    )


def _binary_paths(repo: Path, base: str, head: str) -> list[str]:
    completed = _git(
        repo, "diff", "--numstat", "-z", "--no-renames", base, head
    )
    if completed.returncode != 0:
        raise SystemExit(
            "git diff --numstat failed: "
            + completed.stderr.decode("utf-8", errors="replace").strip()
        )
    paths: set[str] = set()
    for entry in completed.stdout.split(b"\0"):
        if not entry:
            continue
        parts = entry.split(b"\t", 2)
        if len(parts) == 3 and parts[0] == b"-" and parts[1] == b"-":
            paths.add(parts[2].decode("utf-8", errors="replace"))
    return sorted(paths)


def _blob_size(repo: Path, ref: str, path: str) -> int | None:
    completed = _git(repo, "cat-file", "-s", f"{ref}:{path}")
    if completed.returncode != 0:
        return None
    try:
        return int(completed.stdout.strip())
    except ValueError:
        return None


def build_reviewer_diff(repo: Path, base: str, head: str) -> bytes:
    """Return text diff (no binary payload) plus binary file metadata markers."""

    completed = _git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        base,
        head,
    )
    if completed.returncode != 0:
        raise SystemExit(
            "git diff failed: "
            + completed.stderr.decode("utf-8", errors="replace").strip()
        )
    text = completed.stdout.decode("utf-8", errors="replace").rstrip("\n")
    binary = _binary_paths(repo, base, head)
    if binary:
        metadata = ["", "Binary files changed (payload omitted from reviewer input):"]
        for path in binary:
            old_size = _blob_size(repo, base, path)
            new_size = _blob_size(repo, head, path)
            old_text = f"{old_size} bytes" if old_size is not None else "absent"
            new_text = f"{new_size} bytes" if new_size is not None else "absent"
            metadata.append(f"- {path}: old={old_text}, new={new_text}")
        text = (text + "\n" if text else "") + "\n".join(metadata)
    return (text.rstrip("\n") + "\n").encode("utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        payload = build_reviewer_diff(args.repo, args.base, args.head)
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
