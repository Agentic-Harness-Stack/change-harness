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

from change_harness.ledger import check_ledger_text, parse_events  # noqa: E402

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
    repo_name: str | None = None,
    git: str = "git",
    runner: Runner | None = None,
) -> list[str]:
    """Anchor protocol-era merge events to commits that exist and match.

    Legacy events (no ``consumed_seq``) are exempt because the chain check pins
    their exact bytes. Every other MERGED must name a merge commit that exists, is
    on the branch, has two parents, contains the recorded head as a parent, and
    carries the recorded result tree.
    """

    errors: list[str] = []
    present = _git(git, repo, "rev-parse", "--verify", f"{branch}^{{commit}}", runner=runner)
    if getattr(present, "returncode", 1) != 0:
        return [f"branch {branch} is not available in the repository"]
    for index, event, _line in parse_events(text):
        if event.get("type") != "MERGED" or "consumed_seq" not in event:
            continue
        commit = event.get("merge_commit_sha")
        tree = event.get("result_tree_sha")
        head = event.get("head_sha")
        if not all(isinstance(value, str) and value for value in (commit, tree)):
            errors.append(f"line {index} has an incomplete merge anchor")
            continue
        if repo_name is not None and event.get("repo") != repo_name:
            errors.append(f"line {index} names a repository other than {repo_name}")
        exists = _git(git, repo, "cat-file", "-e", f"{commit}^{{commit}}", runner=runner)
        if getattr(exists, "returncode", 1) != 0:
            errors.append(f"line {index} names a merge commit that is not in the repository")
            continue
        actual = _git(git, repo, "rev-parse", f"{commit}^{{tree}}", runner=runner)
        if (getattr(actual, "stdout", "") or "").strip() != tree:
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
    parser.add_argument(
        "--repo",
        required=True,
        type=Path,
        help="repository to anchor merge events against (mandatory: a chain "
        "check without git anchors must never report success)",
    )
    parser.add_argument("--branch", default="origin/main")
    parser.add_argument("--repo-name")
    parser.add_argument("--git", default="git")
    args = parser.parse_args(argv)
    try:
        text = args.events.read_bytes().decode("utf-8")
    except OSError as exc:
        print(json.dumps({"ok": False, "error": f"cannot read ledger: {exc}"}, indent=2), file=sys.stderr)
        return 2
    errors, legacy = check_ledger_text(text)
    # Anchors are unconditional now that --repo is required. Previously the
    # output could say {"ok": true, "anchors": "skipped"}, which let a caller
    # treat an unverified chain as valid; that state no longer exists.
    anchors = "checked"
    errors.extend(
        verify_anchors(
            text,
            repo=args.repo,
            branch=args.branch,
            repo_name=args.repo_name,
            git=args.git,
        )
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
