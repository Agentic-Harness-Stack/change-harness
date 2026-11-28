"""Report which change-harness worktrees are safe to drop.

A worktree is kept when it has uncommitted changes or commits not on any remote
branch, because dropping it would lose work. Everything else is a finished
task's leftover and can be pruned.

Dry by default: prints the plan. Pass --apply to actually remove.
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path


def git(*args: str, cwd: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )


def worktrees() -> list[tuple[str, str]]:
    out = git("worktree", "list", "--porcelain").stdout
    entries: list[tuple[str, str]] = []
    path = ""
    for line in out.splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree ") :]
        elif line.startswith("branch "):
            entries.append((path, line[len("branch ") :]))
        elif line.strip() == "detached":
            entries.append((path, "detached"))
    return entries


def unpushed_commits(path: str, head: str) -> int | None:
    """Commits reachable from HEAD and from no remote branch.

    `git branch -r --contains` is unusable here: for a detached HEAD git falls
    back to symbolic refs like `origin/HEAD -> origin/main`, so the output is
    never empty and a detached worktree with unpushed commits looks pushed.
    """
    result = git("rev-list", "--count", head, "--not", "--remotes", cwd=path)
    if result.returncode != 0:
        return None
    try:
        return int(result.stdout.strip())
    except ValueError:
        return None


def classify(path: str) -> tuple[str, str]:
    if not Path(path).exists():
        return "missing", "directory is gone; only the record remains"
    status = git("status", "--porcelain", cwd=path)
    if status.returncode != 0:
        return "unknown", status.stderr.strip()[:120]
    dirty = [line for line in status.stdout.splitlines() if line.strip()]
    if dirty:
        return "keep", f"{len(dirty)} uncommitted change(s)"
    head = git("rev-parse", "HEAD", cwd=path).stdout.strip()
    if not head:
        return "unknown", "cannot read HEAD"
    count = unpushed_commits(path, head)
    if count is None:
        return "unknown", "cannot count unpushed commits"
    if count:
        return "keep", f"{count} commit(s) on no remote branch"
    return "drop", "clean and fully pushed"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    plan = {"drop": [], "keep": [], "missing": [], "unknown": []}
    for path, branch in worktrees():
        verdict, reason = classify(path)
        plan[verdict].append((path, branch, reason))

    for key in ("keep", "unknown", "missing", "drop"):
        if not plan[key]:
            continue
        print(f"\n== {key.upper()} ({len(plan[key])}) ==")
        for path, branch, reason in plan[key]:
            print(f"  {path}\n      {branch} - {reason}")

    if args.apply:
        removed = 0
        skipped = 0
        for path, _branch, _reason in plan["drop"] + plan["missing"]:
            # Re-check immediately before acting. The plan may be minutes old,
            # and the whole point of this tool is that it must not delete work.
            verdict, reason = classify(path)
            if verdict not in ("drop", "missing"):
                print(f"  skipped {path}: re-check says {verdict} ({reason})")
                skipped += 1
                continue
            if verdict == "missing":
                # The directory is already gone; prune the stale record rather
                # than forcing a removal of a path that does not exist.
                result = git("worktree", "prune")
            else:
                # No --force: a worktree that turned dirty stays put.
                result = git("worktree", "remove", path)
            if result.returncode == 0:
                removed += 1
            else:
                print(f"  failed to remove {path}: {result.stderr.strip()[:160]}")
                skipped += 1
        print(f"\nremoved {removed}, skipped {skipped}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
