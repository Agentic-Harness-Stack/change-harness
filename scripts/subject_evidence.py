#!/usr/bin/env python3
"""Compute deterministic subject evidence without checking out PR code.

This script runs only read-only git plumbing commands (``rev-parse``,
``diff``). It never checks out, resets, fetches, or mutates the working tree, so
a keyless job can compute the PR subject while a secret-bearing verify job only
consumes the resulting JSON artifact.

The output is deliberately free of timestamps, environment values, absolute
paths, and credentials so identical commits produce byte-identical evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

SCHEMA = "change-harness/subject-evidence/v0.1"
TOOL = "subject-evidence"
VERSION = "0.2"

_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_STATUS_RE = re.compile(r"^[ACDMRTUXB](?:\d+)?$")
_TWO_PATH_STATUSES = frozenset("RC")


class SubjectEvidenceError(RuntimeError):
    """Raised when git cannot produce trustworthy subject evidence."""


def _decode(raw: bytes, what: str) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SubjectEvidenceError(f"non-UTF-8 {what}: {exc}") from exc


def _git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        reason = detail or f"exit {result.returncode}"
        raise SubjectEvidenceError(f"git {' '.join(args)} failed: {reason}")
    return result.stdout


def resolve_commit(repo: Path | str, ref: str) -> str:
    """Resolve ``ref`` to a full commit id or fail closed."""

    raw = _git(Path(repo), "rev-parse", "--verify", f"{ref}^{{commit}}")
    value = raw.decode("ascii", "replace").strip()
    if not _SHA_RE.fullmatch(value):
        raise SubjectEvidenceError(f"not a commit: {ref!r}")
    return value


def resolve_tree(repo: Path | str, commit: str) -> str:
    """Resolve ``commit`` to its tree id or fail closed."""

    raw = _git(Path(repo), "rev-parse", "--verify", f"{commit}^{{tree}}")
    value = raw.decode("ascii", "replace").strip()
    if not _SHA_RE.fullmatch(value):
        raise SubjectEvidenceError(f"not a tree: {commit!r}")
    return value


def parse_name_status(data: bytes) -> list[dict[str, str]]:
    """Parse NUL-delimited ``git diff --name-status -z`` output.

    Each entry exposes ``path`` and ``status``; rename/copy entries also expose
    ``previous_filename`` so callers can account for removed paths. NUL
    delimiters keep spaces, tabs, newlines, and non-ASCII names intact.
    """

    fields = data.split(b"\0")
    if fields and fields[-1] == b"":
        fields.pop()
    entries: list[dict[str, str]] = []
    index = 0
    while index < len(fields):
        token = _decode(fields[index], "status token")
        index += 1
        if not _STATUS_RE.fullmatch(token):
            raise SubjectEvidenceError(f"unexpected name-status token: {token!r}")
        path_count = 2 if token[0] in _TWO_PATH_STATUSES else 1
        if index + path_count > len(fields):
            raise SubjectEvidenceError(f"truncated name-status record for status {token!r}")
        names: list[str] = []
        for _ in range(path_count):
            raw = fields[index]
            index += 1
            if not raw:
                raise SubjectEvidenceError(f"empty path in name-status record for status {token!r}")
            names.append(_decode(raw, "path"))
        entry = {"path": names[-1], "status": token}
        if path_count == 2:
            entry["previous_filename"] = names[0]
        entries.append(entry)
    return entries


def _name_status(repo: Path, base: str, head: str) -> bytes:
    return _git(
        repo,
        "diff",
        "--name-status",
        "-z",
        "--find-renames",
        "--no-ext-diff",
        base,
        head,
    )


def _patch(repo: Path, base: str, head: str) -> bytes:
    return _git(repo, "diff", "--binary", "--no-ext-diff", base, head)


def resolve_merge_base(repo: Path | str, base: str, head: str) -> str:
    """Return the merge base of ``base`` and ``head``, or fail closed.

    A pull request's diff belongs to ``merge_base(base, head)..head``, not to
    ``base..head``. ``base`` keeps moving as other pull requests land; diffing
    against the current base tip drags every one of those later commits into
    the subject and audits code this pull request never touched. The merge base
    is the newest commit reachable from both sides, so the diff holds only this
    pull request's own changes -- the same scope GitHub's ``changed_files``
    reports.

    There is no fallback: an absent merge base (unrelated histories, or a clone
    without enough history) raises. Quietly diffing against the wrong commit
    would widen the audited scope while looking successful.
    """

    raw = _git(Path(repo), "merge-base", base, head)
    value = raw.decode("ascii", "replace").strip()
    if not _SHA_RE.fullmatch(value):
        raise SubjectEvidenceError(f"no merge base for {base!r} and {head!r}")
    return value


def build_subject_evidence(repo: Path | str, base: str, head: str) -> dict:
    """Return deterministic subject evidence for the pull request ``base``..``head``.

    ``base_sha`` is the caller's base commit (the pull request's base, which the
    permit records). The file list and patch digest are taken over
    ``merge_base(base_sha, head_sha)..head_sha`` so they describe only the pull
    request's own changes; ``diff_base_sha`` records that commit explicitly so
    the artifact stays self-describing.

    The returned mapping contains only commit/tree ids, the binary patch digest,
    NUL-safe file records, and command metadata. It carries no secrets and does
    not depend on the machine running the computation.
    """

    repo_path = Path(repo)
    base_sha = resolve_commit(repo_path, base)
    head_sha = resolve_commit(repo_path, head)
    tree_sha = resolve_tree(repo_path, head_sha)
    diff_base = resolve_merge_base(repo_path, base_sha, head_sha)
    files = parse_name_status(_name_status(repo_path, diff_base, head_sha))
    patch_digest = "sha256:" + hashlib.sha256(
        _patch(repo_path, diff_base, head_sha)
    ).hexdigest()
    return {
        "schema": SCHEMA,
        "base_sha": base_sha,
        "diff_base_sha": diff_base,
        "head_sha": head_sha,
        "tree_sha": tree_sha,
        "patch_digest": patch_digest,
        "files": files,
        "command": {
            "tool": TOOL,
            "version": VERSION,
            "patch": [
                "git",
                "diff",
                "--binary",
                "--no-ext-diff",
                diff_base,
                head_sha,
            ],
            "name_status": [
                "git",
                "diff",
                "--name-status",
                "-z",
                "--find-renames",
                "--no-ext-diff",
                diff_base,
                head_sha,
            ],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="subject-evidence")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        evidence = build_subject_evidence(args.repo, args.base, args.head)
        payload = (json.dumps(evidence, indent=2, sort_keys=True) + "\n").encode("utf-8")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(payload)
    except (OSError, SubjectEvidenceError) as exc:
        print(f"subject-evidence: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "out": str(args.out),
                "base_sha": evidence["base_sha"],
                "diff_base_sha": evidence["diff_base_sha"],
                "head_sha": evidence["head_sha"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())