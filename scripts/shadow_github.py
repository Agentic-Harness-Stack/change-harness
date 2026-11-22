from __future__ import annotations

import argparse
import json
import os
import urllib.request
from pathlib import Path
from typing import Any

from change_harness.policy import classify, load_policy


def get(url: str) -> Any:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("GITHUB_TOKEN is required")
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "change-harness-shadow",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def main() -> int:
    parser = argparse.ArgumentParser(prog="shadow-github")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--pr", action="append", type=int, default=[])
    parser.add_argument("--all-open", action="store_true")
    parser.add_argument("--api", default="https://api.github.com")
    args = parser.parse_args()
    policy = load_policy(args.policy)
    numbers = list(args.pr)
    if args.all_open:
        pulls = get(f"{args.api}/repos/{args.repo}/pulls?state=open&per_page=100")
        numbers.extend(pull["number"] for pull in pulls)
    reports = []
    for number in sorted(set(numbers)):
        pull = get(f"{args.api}/repos/{args.repo}/pulls/{number}")
        files = get(f"{args.api}/repos/{args.repo}/pulls/{number}/files?per_page=100")
        paths = [item["filename"] for item in files]
        decision = classify(paths, policy)
        reports.append(
            {
                "number": number,
                "title": pull["title"],
                "base": pull["base"]["sha"],
                "head": pull["head"]["sha"],
                "risk": decision["risk"],
                "c0": decision["c0"],
                "decision": decision["decision"],
                "paths": paths,
            }
        )
    print(json.dumps({"repo": args.repo, "policy": str(args.policy), "prs": reports}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
