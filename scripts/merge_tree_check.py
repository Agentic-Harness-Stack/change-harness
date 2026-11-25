"""Predict the tree a squash merge will land and compare it to the permit.

The permit authorizes one tree. Between verification and merge, main can move,
so the predicted merge tree is recomputed here from the current base and the
authorized head. A mismatch means the authorization no longer describes what
would land, and the merge is refused before it happens.

Uses ``git merge-tree --write-tree`` (git >= 2.38). A conflict is a refusal, not
a resolution.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

Runner = Callable[..., object]

_SHA1 = re.compile(r"^[0-9a-f]{40}$")


class MergeTreeError(RuntimeError):
    """The permit, the repository, or the merge result is unusable."""


def load_permit(path: Path | str) -> tuple[str, str]:
    try:
        permit = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise MergeTreeError(f"cannot read permit: {path}") from exc
    except json.JSONDecodeError as exc:
        raise MergeTreeError(f"permit is not valid JSON: {path}") from exc
    if not isinstance(permit, dict):
        raise MergeTreeError("permit must be a JSON object")
    head = permit.get("head_sha")
    expected = permit.get("result_tree_sha")
    for name, value in (("head_sha", head), ("result_tree_sha", expected)):
        if not isinstance(value, str) or not _SHA1.fullmatch(value):
            raise MergeTreeError(f"permit {name} must be a 40-character hex object id")
    return head, expected


def _git(git: str, *args: str, runner: Runner) -> subprocess.CompletedProcess:
    return runner([git, *args], capture_output=True, text=True, check=False)


def ensure_commit(
    git: str,
    sha: str,
    remote: str,
    runner: Runner,
    label: str,
) -> None:
    exists = _git(git, "cat-file", "-e", f"{sha}^{{commit}}", runner=runner)
    if getattr(exists, "returncode", 1) == 0:
        return
    fetched = _git(
        git,
        "fetch",
        "--no-tags",
        "--depth=1",
        remote,
        sha,
        runner=runner,
    )
    if getattr(fetched, "returncode", 1) != 0:
        raise MergeTreeError(f"cannot fetch the {label} commit")


def ensure_head(git: str, head: str, remote: str, runner: Runner) -> None:
    ensure_commit(git, head, remote, runner, "authorized head")


def predict_tree(git: str, base: str, head: str, runner: Runner) -> str:
    result = _git(
        git,
        "merge-tree",
        "--write-tree",
        "--no-messages",
        base,
        head,
        runner=runner,
    )
    stdout = getattr(result, "stdout", "") or ""
    first = stdout.strip().splitlines()[0].strip() if stdout.strip() else ""
    if getattr(result, "returncode", 1) != 0 or not _SHA1.fullmatch(first):
        raise MergeTreeError("merge would conflict or produced no tree")
    return first


def check(
    *,
    permit: Path | str,
    base: str,
    git: str = "git",
    remote: str = "origin",
    fetch: bool = False,
    runner: Runner | None = None,
) -> dict:
    if not _SHA1.fullmatch(base):
        raise MergeTreeError("base must be a 40-character hex object id")
    run = runner or subprocess.run
    head, expected = load_permit(permit)
    if fetch:
        ensure_commit(git, head, remote, run, "head")
        ensure_commit(git, base, remote, run, "base")
    else:
        for label, sha in (("head", head), ("base", base)):
            exists = _git(git, "cat-file", "-e", f"{sha}^{{commit}}", runner=run)
            if getattr(exists, "returncode", 1) != 0:
                raise MergeTreeError(f"{label} commit is absent; run with --fetch")
    predicted = predict_tree(git, base, head, run)
    return {
        "ok": predicted == expected,
        "base": base,
        "head": head,
        "predicted_tree": predicted,
        "authorized_tree": expected,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="merge-tree-check")
    parser.add_argument("--permit", required=True, type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--git", default="git")
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = check(
            permit=args.permit,
            base=args.base,
            git=args.git,
            remote=args.remote,
            fetch=args.fetch,
        )
    except MergeTreeError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    if result["ok"]:
        return 0
    print(
        "authorized tree no longer matches the merge result; re-run verification",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
