#!/usr/bin/env python3
"""Compute deterministic subject evidence without checking out PR code.

This script runs only read-only git plumbing commands (``rev-parse``,
``diff``, ``merge-base``). It never checks out, resets, fetches, or mutates the
working tree, so a keyless job can compute the PR subject while a secret-bearing
verify job only consumes the resulting JSON artifact.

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
VERSION = "0.1"

_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_STATUS_RE = re.compile(r"^[ACDMRTUXB](?:\d+)?$")
_TWO_PATH_STATUSES = frozenset("RC")

# How ``--base`` is interpreted before the diff is computed:
#
# ``given``      diff ``base head`` -- use the base commit exactly as passed.
# ``merge-base`` diff ``merge-base(base, head) head``. This matches what GitHub
#                reports as ``pulls/N.changed_files`` (``base...head``) and what
#                the PR actually changes, regardless of how far ``base`` has
#                moved since the PR was opened.
BASELINE_MODES = ("given", "merge-base")
DEFAULT_BASELINE = "given"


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


def build_patch(repo: Path, base: str, head: str) -> bytes:
    """Return the deterministic binary patch for ``base..head``.

    This is the single source of the patch bytes shared by subject evidence
    and the raw CI evidence, so the two measurements cannot drift to a
    different ``git diff`` invocation.
    """
    return _git(repo, "diff", "--binary", "--no-ext-diff", base, head)


def resolve_baseline(
    repo: Path | str, base: str, head: str, mode: str, base_sha: str | None = None
) -> str:
    """Return the commit the diff must be taken against, or fail closed.

    ``mode="given"`` returns ``base`` itself (legacy behaviour).
    ``mode="merge-base"`` returns ``git merge-base base head`` so only the PR's
    own commits count.

    ``base_sha`` is the already-resolved commit id for ``base``. Callers that
    have just run :func:`resolve_commit` pass it so this function does not
    resolve ``base`` a second time; callers that have not may omit it.

    A merge-base that cannot be resolved is an error, never a silent fallback to
    ``base``: falling back would silently reintroduce the stale-base over-count
    this mode exists to remove.
    """

    if mode not in BASELINE_MODES:
        raise SubjectEvidenceError(f"unknown baseline mode: {mode!r}")
    repo_path = Path(repo)
    if base_sha is None:
        base_sha = resolve_commit(repo_path, base)
    elif not _SHA_RE.fullmatch(base_sha):
        raise SubjectEvidenceError(f"not a commit: {base_sha!r}")
    if mode == "given":
        return base_sha
    head_sha = resolve_commit(repo_path, head)
    raw = _git(repo_path, "merge-base", base_sha, head_sha)
    value = raw.decode("ascii", "replace").strip()
    if not _SHA_RE.fullmatch(value):
        raise SubjectEvidenceError(
            f"no merge-base for {base_sha} and {head_sha}: {value!r}"
        )
    kind = _git(repo_path, "cat-file", "-t", value).decode("ascii", "replace").strip()
    if kind != "commit":
        raise SubjectEvidenceError(f"merge-base is not a commit: {value}")
    return value


def build_subject_evidence(
    repo: Path | str, base: str, head: str, baseline: str = DEFAULT_BASELINE
) -> dict:
    """Return deterministic subject evidence for ``base..head``.

    ``baseline`` selects the diff baseline (see :func:`resolve_baseline`). The
    returned ``base_sha`` is the resolved baseline commit and ``base_input_sha``
    records the commit that was asked for, so a consumer can check both facts
    separately.

    The returned mapping contains only commit/tree ids, the binary patch digest,
    NUL-safe file records, and command metadata. It carries no secrets and does
    not depend on the machine running the computation.
    """

    repo_path = Path(repo)
    base_input_sha = resolve_commit(repo_path, base)
    # ``base`` was just resolved; reuse it instead of resolving it twice.
    base_sha = resolve_baseline(repo_path, base, head, baseline, base_sha=base_input_sha)
    head_sha = resolve_commit(repo_path, head)
    tree_sha = resolve_tree(repo_path, head_sha)
    files = parse_name_status(_name_status(repo_path, base_sha, head_sha))
    patch_digest = "sha256:" + hashlib.sha256(
        build_patch(repo_path, base_sha, head_sha)
    ).hexdigest()
    return {
        "schema": SCHEMA,
        "baseline": baseline,
        "base_input_sha": base_input_sha,
        "base_sha": base_sha,
        "head_sha": head_sha,
        "tree_sha": tree_sha,
        "patch_digest": patch_digest,
        "files": files,
        "command": {
            "tool": TOOL,
            "version": VERSION,
            "baseline": baseline,
            "patch": [
                "git",
                "diff",
                "--binary",
                "--no-ext-diff",
                base_sha,
                head_sha,
            ],
            "name_status": [
                "git",
                "diff",
                "--name-status",
                "-z",
                "--find-renames",
                "--no-ext-diff",
                base_sha,
                head_sha,
            ],
        },
    }


def reviewer_binding_payload(
    *,
    repo: str,
    change_id: str,
    base_sha: str,
    head_sha: str,
    subject: dict,
) -> dict:
    """The canonical subject binding that reviewer attestations quote.

    Mirrors the ``EVIDENCE_BUNDLE_DIGEST`` binding in the enforce workflow:
    the changed paths (including rename sources) come from the subject evidence
    computed against the merge-base, while the base/head commit ids are the
    requested PR commits.
    """

    paths: list[str] = []
    for item in subject.get("files", []):
        if not isinstance(item, dict):
            continue
        for key in ("path", "previous_filename"):
            value = item.get(key)
            if isinstance(value, str) and value:
                paths.append(value)
    return {
        "repo": repo,
        "change_id": str(change_id),
        "base_sha": base_sha,
        "head_sha": head_sha,
        "tree_sha": subject.get("tree_sha"),
        "paths": paths,
    }


def reviewer_evidence_digest(
    *,
    repo: str,
    change_id: str,
    base_sha: str,
    head_sha: str,
    subject: dict,
) -> str:
    binding = reviewer_binding_payload(
        repo=repo,
        change_id=change_id,
        base_sha=base_sha,
        head_sha=head_sha,
        subject=subject,
    )
    raw = json.dumps(
        binding, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="subject-evidence")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--baseline",
        choices=BASELINE_MODES,
        default=DEFAULT_BASELINE,
        help=(
            "diff baseline: 'given' uses --base as-is (legacy); 'merge-base' "
            "diffs merge-base(base, head)..head, matching the GitHub API's "
            "base...head changed_files count"
        ),
    )
    parser.add_argument("--reviewer-binding-out", type=Path)
    parser.add_argument("--binding-repo")
    parser.add_argument("--binding-change-id")
    parser.add_argument("--binding-base-sha")
    parser.add_argument("--binding-head-sha")
    args = parser.parse_args(argv)

    try:
        evidence = build_subject_evidence(
            args.repo, args.base, args.head, args.baseline
        )
        payload = (json.dumps(evidence, indent=2, sort_keys=True) + "\n").encode("utf-8")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(payload)
        if args.reviewer_binding_out is not None:
            if not args.binding_repo or not args.binding_change_id:
                raise SubjectEvidenceError(
                    "--reviewer-binding-out requires --binding-repo and --binding-change-id"
                )
            base_ref = args.binding_base_sha or evidence["base_input_sha"]
            head_ref = args.binding_head_sha or evidence["head_sha"]
            binding = reviewer_binding_payload(
                repo=args.binding_repo,
                change_id=args.binding_change_id,
                base_sha=base_ref,
                head_sha=head_ref,
                subject=evidence,
            )
            args.reviewer_binding_out.parent.mkdir(parents=True, exist_ok=True)
            args.reviewer_binding_out.write_text(
                json.dumps(
                    {
                        "schema": "change-harness/reviewer-binding/v0.1",
                        "binding": binding,
                        "evidence_bundle_digest": reviewer_evidence_digest(
                            repo=args.binding_repo,
                            change_id=args.binding_change_id,
                            base_sha=base_ref,
                            head_sha=head_ref,
                            subject=evidence,
                        ),
                    },
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
    except (OSError, SubjectEvidenceError) as exc:
        print(f"subject-evidence: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "out": str(args.out),
                "base_sha": evidence["base_sha"],
                "head_sha": evidence["head_sha"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())