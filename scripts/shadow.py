from __future__ import annotations

import argparse
import json
from pathlib import Path

from change_harness.policy import evaluate_git, load_policy


def main() -> int:
    parser = argparse.ArgumentParser(prog="shadow")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--policy", required=True, type=Path)
    args = parser.parse_args()
    report = evaluate_git(args.repo, args.base, args.head, load_policy(args.policy))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
