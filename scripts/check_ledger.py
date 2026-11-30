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
        if not isinstance(head, str) or not head:
            # head_sha is a required schema field; a MERGED event whose anchor does
            # not name the reviewed commit cannot be tied to anything.
            errors.append(f"line {index} has no head_sha to bind to the merge")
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
        errors.extend(
            _head_binding_errors(
                index, event, git=git, repo=repo, runner=runner
            )
        )
    return errors


def _head_binding_errors(index, event, *, git, repo, runner):
    """Tie ``head_sha`` to the merge commit it is recorded against.

    A MERGED event asserts that a specific reviewed commit became a specific commit on
    the branch. Recording both shas is not the same as proving they are related: before
    this check, an event could name any ``head_sha`` at all and still pass, because only
    the merge commit and its tree were verified.

    The verifiable relation depends on how the forge merged:

    * A merge commit has two parents, and the second one is the head that was reviewed.
      That is checkable, and it is what this requires.
    * A squash or rebase produces a commit whose parent is the old branch tip; the
      reviewed head is not reachable from it except through the PR's own records. No
      local git fact can prove the relation, so the event must say so rather than be
      silently accepted.

    So the rule is: two-parent commits must name their second parent as ``head_sha``;
    a single-parent commit must carry ``merge_style`` naming the non-merge style, which
    records that the binding is unverifiable here instead of pretending it held.
    """
    commit = event["merge_commit_sha"]
    head = event["head_sha"]
    style = event.get("merge_style")

    parents_out = _git(git, repo, "rev-list", "--parents", "-n", "1", commit,
                      runner=runner)
    if getattr(parents_out, "returncode", 1) != 0:
        return [f"line {index} cannot read the parents of its merge commit"]
    parents = (getattr(parents_out, "stdout", "") or "").split()[1:]

    if len(parents) == 2:
        if parents[1] != head:
            return [
                f"line {index} names head_sha {head[:12]}, but the merge commit's "
                f"second parent is {parents[1][:12]}"
            ]
        return []

    if style in ("squash", "rebase"):
        head_exists = _git(git, repo, "cat-file", "-e", f"{head}^{{commit}}",
                           runner=runner)
        if getattr(head_exists, "returncode", 1) != 0:
            return [
                f"line {index} declares a {style} merge but head_sha {head[:12]} "
                "is not a commit in the repository"
            ]
        return []

    return [
        f"line {index} has {len(parents)} parent(s), so head_sha cannot be checked "
        "against them; a non-merge commit must name merge_style as squash or rebase"
    ]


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
