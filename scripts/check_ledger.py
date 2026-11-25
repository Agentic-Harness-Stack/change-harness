"""Verify a ledger events file.

Checks the hash chain (each event's ``prev`` is the sha256 of the text before it),
sequence numbering, and CONSUMED/MERGED/FAILED linkage. With ``--repo`` it also
anchors every merge event to git history: the named merge commit must exist, be an
ancestor of the branch, and have the recorded result tree.

It reads files; it never writes to the ledger or the repository.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Callable

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from change_harness.ledger import check_ledger_text  # noqa: E402

Runner = Callable[..., object]


def _git(git: str, repo: Path, *args: str, runner: Runner | None = None):
    run = runner or subprocess.run
    return run(
        [git, "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def verify_anchors(
    text: str,
    *,
    repo: Path,
    branch: str,
    git: str = "git",
    runner: Runner | None = None,
) -> list[str]:
    """Anchor merge events to commits that exist, are reachable, and match the tree."""

    errors: list[str] = []
    present = _git(git, repo, "rev-parse", "--verify", f"{branch}^{{commit}}", runner=runner)
    if getattr(present, "returncode", 1) != 0:
        return [f"branch {branch} is not available in the repository"]
    for index, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or event.get("type") != "MERGED":
            continue
        commit = event.get("merge_commit_sha")
        tree = event.get("result_tree_sha")
        if not commit and not tree:
            continue
        if not isinstance(commit, str) or not isinstance(tree, str):
            errors.append(f"line {index} has an incomplete merge anchor")
            continue
        exists = _git(git, repo, "cat-file", "-e", f"{commit}^{{commit}}", runner=runner)
        if getattr(exists, "returncode", 1) != 0:
            errors.append(f"line {index} names a merge commit that is not in the repository")
            continue
        actual = _git(git, repo, "rev-parse", f"{commit}^{{tree}}", runner=runner)
        actual_tree = (getattr(actual, "stdout", "") or "").strip()
        if actual_tree != tree:
            errors.append(f"line {index} records a result tree that the commit does not have")
        reachable = _git(
            git, repo, "merge-base", "--is-ancestor", commit, branch, runner=runner
        )
        if getattr(reachable, "returncode", 1) != 0:
            errors.append(f"line {index} names a merge commit that is not on {branch}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check-ledger")
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument("--repo", type=Path, help="repository to anchor merge events against")
    parser.add_argument("--branch", default="origin/main")
    parser.add_argument("--git", default="git")
    args = parser.parse_args(argv)
    try:
        text = args.events.read_bytes().decode("utf-8")
    except OSError as exc:
        print(json.dumps({"ok": False, "error": f"cannot read ledger: {exc}"}, indent=2), file=sys.stderr)
        return 2
    errors, legacy = check_ledger_text(text)
    anchors = "skipped"
    if args.repo is not None:
        anchors = "checked"
        errors.extend(
            verify_anchors(text, repo=args.repo, branch=args.branch, git=args.git)
        )
    events = len([line for line in text.splitlines() if line.strip()])
    print(
        json.dumps(
            {
                "ok": not errors,
                "events": events,
                "legacy_events": legacy,
                "anchors": anchors,
                "errors": errors,
            },
            indent=2,
        )
    )
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
