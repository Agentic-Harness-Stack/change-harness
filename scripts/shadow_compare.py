from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
from collections import Counter
from pathlib import Path

from change_harness.policy import classify, load_policy


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout


def load_legacy(path: Path):
    spec = importlib.util.spec_from_file_location("legacy_gate", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def legacy_risk(legacy, paths: list[str]) -> str:
    result = legacy.classify(paths)
    if result.get("hard"):
        return "C0"
    return {"R0": "R0", "R1": "R1", "R2a": "R2", "R2b": "R2"}.get(result.get("risk"), "R2")


def main() -> int:
    parser = argparse.ArgumentParser(prog="shadow-compare")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--legacy", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=12)
    args = parser.parse_args()

    policy = load_policy(args.policy)
    legacy = load_legacy(args.legacy)
    commits = [line for line in git(args.repo, "log", "--no-merges", "--format=%H", f"-n{args.limit}").splitlines() if line]
    records = []
    for commit in commits:
        try:
            paths = [line for line in git(args.repo, "diff", "--name-only", f"{commit}^", commit).splitlines() if line]
        except RuntimeError:
            continue
        new = classify(paths, policy)
        old = legacy_risk(legacy, paths)
        records.append(
            {
                "commit": commit,
                "subject": git(args.repo, "show", "-s", "--format=%s", commit).strip(),
                "paths": len(paths),
                "new_risk": new["risk"],
                "legacy_risk": old,
                "match": new["risk"] == old,
                "c0": new["c0"],
            }
        )
    summary = {
        "repo": str(args.repo),
        "policy": str(args.policy),
        "commits": len(records),
        "new_risk_counts": dict(Counter(record["new_risk"] for record in records)),
        "legacy_risk_counts": dict(Counter(record["legacy_risk"] for record in records)),
        "differences": sum(1 for record in records if not record["match"]),
        "c0_count": sum(1 for record in records if record["c0"]),
    }
    print(json.dumps({"summary": summary, "records": records}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
