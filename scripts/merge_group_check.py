#!/usr/bin/env python3
"""Verify that a GitHub merge-queue candidate tree is the tested tree.

GitHub's ``merge_group`` event carries a synthetic merge commit (``head_sha``)
and the queue base (``base_sha``). This tool reconstructs the expected merge tree
from the PR head and the queue base with a three-way ``git read-tree`` and
requires the synthetic commit's tree to match exactly.

It is a gate check for the merge-group workflow: a mismatch, a conflict, a
malformed event, or a stale queue ref fails closed. It does not merge anything.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

_SHA = re.compile(r"^[0-9a-f]{40}$")
_QUEUE_REF = re.compile(
    r"^(?:refs/heads/)?gh-readonly-queue/(?P<base>.+)/"
    r"pr-(?P<number>[1-9][0-9]*)(?:-(?P<head>[0-9a-f]{40}))?$"
)


class MergeGroupError(RuntimeError):
    """The event or the repository cannot be checked safely."""


@dataclass(frozen=True)
class MergeGroup:
    repo: str
    pr: int
    base_branch: str
    base_sha: str
    head_sha: str
    head_ref: str
    base_ref: str


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    reason: str
    merge_group: MergeGroup | None = None
    pr_head_sha: str = ""
    expected_tree_sha: str = ""
    observed_tree_sha: str = ""

    def as_dict(self) -> dict[str, Any]:
        group = self.merge_group
        return {
            "ok": self.ok,
            "reason": self.reason,
            "repo": group.repo if group else "",
            "pr": group.pr if group else None,
            "base_sha": group.base_sha if group else "",
            "head_sha": group.head_sha if group else "",
            "pr_head_sha": self.pr_head_sha,
            "expected_tree_sha": self.expected_tree_sha,
            "observed_tree_sha": self.observed_tree_sha,
        }


def _require_str(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise MergeGroupError(f"{name} must be a non-empty string")
    return value.strip()


def _require_sha(value: object, name: str) -> str:
    text = _require_str(value, name)
    if _SHA.fullmatch(text) is None:
        raise MergeGroupError(f"{name} must be a 40-character hexadecimal SHA")
    return text


def parse_event(document: Mapping[str, Any]) -> MergeGroup:
    group = document.get("merge_group")
    if not isinstance(group, Mapping):
        raise MergeGroupError("event has no merge_group object")
    repository = document.get("repository")
    if not isinstance(repository, Mapping):
        raise MergeGroupError("event has no repository object")
    repo = _require_str(repository.get("full_name"), "repository.full_name")
    head_ref = _require_str(group.get("head_ref"), "merge_group.head_ref")
    base_ref = _require_str(group.get("base_ref"), "merge_group.base_ref")
    match = _QUEUE_REF.fullmatch(head_ref)
    if match is None:
        raise MergeGroupError(
            "merge_group.head_ref is not a "
            "gh-readonly-queue/<base>/pr-<n>[-<sha>] ref"
        )
    base_branch = match.group("base")
    if any(
        part in {"", ".", ".."} for part in base_branch.split("/")
    ):
        raise MergeGroupError(
            "merge_group.head_ref has an invalid queue base ref"
        )
    pr = int(match.group("number"))
    if base_ref not in (
        f"refs/heads/{base_branch}",
        base_branch,
    ):
        raise MergeGroupError(
            f"merge_group.base_ref {base_ref!r} does not match queue base {base_branch!r}"
        )
    return MergeGroup(
        repo=repo,
        pr=pr,
        base_branch=base_branch,
        base_sha=_require_sha(group.get("base_sha"), "merge_group.base_sha"),
        head_sha=_require_sha(group.get("head_sha"), "merge_group.head_sha"),
        head_ref=head_ref,
        base_ref=base_ref,
    )


def _git(repo: Path, args: Sequence[str], env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
        env=merged_env,
    )
    return completed


def _rev_parse(repo: Path, rev: str, suffix: str = "^{commit}") -> str:
    completed = _git(repo, ["rev-parse", "--verify", rev + suffix])
    if completed.returncode != 0:
        raise MergeGroupError(
            f"cannot resolve {rev}{suffix}: {(completed.stderr or completed.stdout).strip()[:300]}"
        )
    return completed.stdout.strip()


def _merge_base(repo: Path, base_sha: str, pr_head: str) -> str:
    completed = _git(repo, ["merge-base", base_sha, pr_head])
    if completed.returncode != 0 or not completed.stdout.strip():
        raise MergeGroupError("base and PR head have no common ancestor")
    return completed.stdout.strip()


def expected_tree(repo: Path, base_sha: str, pr_head: str) -> str:
    """Return the clean three-way merge tree, or fail closed on conflicts.

    Modern Git's ``merge-tree --write-tree`` uses ort semantics (including
    renames). Older Git only has the read-tree path; it is kept as a fallback
    for the local 2.27 environment and is still fail-closed.
    """

    completed = _git(repo, ["merge-tree", "--write-tree", base_sha, pr_head])
    if completed.returncode == 0 and completed.stdout.strip():
        return completed.stdout.splitlines()[0].strip()
    if completed.returncode == 1:
        message = (completed.stdout or completed.stderr or "merge-tree conflict").strip()
        raise MergeGroupError(f"candidate merge is not clean: {message.splitlines()[0][:300]}")
    if completed.returncode not in (128, 129):
        message = (completed.stderr or completed.stdout or "merge-tree failed").strip()
        raise MergeGroupError(f"candidate merge failed: {message.splitlines()[0][:300]}")

    common = _merge_base(repo, base_sha, pr_head)
    with tempfile.TemporaryDirectory(prefix="change-harness-merge-group-") as tmp:
        index = Path(tmp) / "index"
        env = {"GIT_INDEX_FILE": str(index)}
        completed = _git(repo, ["read-tree", "-m", common, base_sha, pr_head], env)
        if completed.returncode != 0:
            message = (completed.stderr or completed.stdout or "read-tree failed").strip()
            raise MergeGroupError(f"candidate merge is not clean: {message.splitlines()[0][:300]}")
        completed = _git(repo, ["write-tree"], env)
        if completed.returncode != 0 or not completed.stdout.strip():
            message = (completed.stderr or completed.stdout or "write-tree failed").strip()
            raise MergeGroupError(f"candidate merge is not clean: unmerged entries: {message.splitlines()[0][:300]}")
        return completed.stdout.strip()


def fetch_pr_head(repo: Path, pr: int) -> str:
    completed = _git(repo, ["fetch", "--no-tags", "origin", f"refs/pull/{pr}/head"])
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout or "git fetch failed").strip()
        raise MergeGroupError(f"cannot fetch refs/pull/{pr}/head: {message.splitlines()[0][:300]}")
    return _rev_parse(repo, "FETCH_HEAD")


def check(
    event: Mapping[str, Any],
    repo: Path,
    pr_head: str = "",
    fetch: bool = False,
) -> CheckResult:
    try:
        group = parse_event(event)
    except MergeGroupError as exc:
        return CheckResult(False, str(exc))
    try:
        _rev_parse(repo, group.base_sha)
        _rev_parse(repo, group.head_sha)
        if pr_head:
            head = _require_sha(pr_head, "pr_head")
            _rev_parse(repo, head)
        elif fetch:
            head = fetch_pr_head(repo, group.pr)
        else:
            return CheckResult(
                False,
                "PR head is required (pass --pr-head or --fetch-pr-head)",
                merge_group=group,
            )
        expected = expected_tree(repo, group.base_sha, head)
        observed = _rev_parse(repo, group.head_sha, "^{tree}")
    except MergeGroupError as exc:
        return CheckResult(False, str(exc), merge_group=group, pr_head_sha=pr_head)
    if expected != observed:
        return CheckResult(
            False,
            "candidate tree does not match the tested merge tree",
            merge_group=group,
            pr_head_sha=head,
            expected_tree_sha=expected,
            observed_tree_sha=observed,
        )
    return CheckResult(
        True,
        "candidate tree matches the tested merge tree",
        merge_group=group,
        pr_head_sha=head,
        expected_tree_sha=expected,
        observed_tree_sha=observed,
    )


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def render(result: CheckResult) -> str:
    lines = [
        "# merge-group exact tree",
        "",
        f"- OK: {result.ok}",
        f"- Reason: {result.reason}",
        f"- Repo: {result.merge_group.repo if result.merge_group else '-'}",
        f"- PR: {result.merge_group.pr if result.merge_group else '-'}",
        f"- Base: `{result.merge_group.base_sha if result.merge_group else '-'}`",
        f"- Candidate head: `{result.merge_group.head_sha if result.merge_group else '-'}`",
        f"- Expected tree: `{result.expected_tree_sha or '-'}`",
        f"- Observed tree: `{result.observed_tree_sha or '-'}`",
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", type=Path, required=True, help="GitHub merge_group event JSON")
    parser.add_argument("--repo-dir", type=Path, default=Path("."))
    parser.add_argument("--pr-head", default="")
    parser.add_argument("--fetch-pr-head", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        event = json.loads(args.event.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"merge-group check: cannot read event: {exc}\n")
        return 2
    if not isinstance(event, Mapping):
        sys.stderr.write("merge-group check: event must be a JSON object\n")
        return 2
    result = check(event, args.repo_dir, args.pr_head, args.fetch_pr_head)
    output = json.dumps(result.as_dict(), indent=2, sort_keys=True) + "\n" if args.json else render(result)
    sys.stdout.write(output)
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
