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


def classify(path: str) -> tuple[str, str]:
    if not Path(path).exists():
        return "missing", "directory is gone; safe to prune"
    status = git("status", "--porcelain", cwd=path)
    if status.returncode != 0:
        return "unknown", status.stderr.strip()[:120]
    dirty = [l for l in status.stdout.splitlines() if l.strip()]
    if dirty:
        return "keep", f"{len(dirty)} uncommitted change(s)"
    head = git("rev-parse", "HEAD", cwd=path).stdout.strip()
    contained = git("branch", "-r", "--contains", head, cwd=path).stdout.strip()
    if not contained:
        return "keep", "HEAD is on no remote branch"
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
        for path, _branch, _reason in plan["drop"] + plan["missing"]:
            result = git("worktree", "remove", path, "--force")
            if result.returncode == 0:
                removed += 1
            else:
                print(f"  failed to remove {path}: {result.stderr.strip()[:120]}")
        print(f"\nremoved {removed}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
