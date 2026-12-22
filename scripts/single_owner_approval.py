#!/usr/bin/env python3
"""Check single-owner C0 approval from GitHub reviews.

The single-owner profile keeps human approval outside the agent's approval
scope. An approving review counts only when it is submitted by a human trustee
listed in root/trustees.yaml and is not the PR author. Review requests and
agent/bot accounts do not count.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from change_harness.hosts.consumer_config import parse_yaml


def human_trustees(path: Path) -> set[str]:
    raw = parse_yaml(path.read_text(encoding="utf-8-sig"))
    trustees = raw.get("trustees") if isinstance(raw, dict) else None
    if not isinstance(trustees, list):
        return set()
    result: set[str] = set()
    for item in trustees:
        if not isinstance(item, dict):
            continue
        if str(item.get("kind", "human")).strip().lower() != "human":
            continue
        ident = str(item.get("id", "")).strip()
        if ident:
            result.add(ident)
    return result


def flatten_reviews(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    reviews: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, list):
            reviews.extend(flatten_reviews(item))
        elif isinstance(item, dict):
            reviews.append(item)
    return reviews


def approved_human_trustees(
    reviews_raw: Any, *, author: str, humans: set[str]
) -> list[str]:
    approvers: set[str] = set()
    for review in flatten_reviews(reviews_raw):
        state = str(review.get("state", "")).upper()
        if state != "APPROVED":
            continue
        user = review.get("user")
        if not isinstance(user, dict):
            continue
        login = str(user.get("login", "")).strip()
        user_type = str(user.get("type", "User")).strip()
        if user_type and user_type != "User":
            continue
        if login and login == author:
            continue
        if login in humans:
            approvers.add(login)
    return sorted(approvers)


def main() -> int:
    parser = argparse.ArgumentParser(prog="single-owner-approval")
    parser.add_argument("--trustees", required=True, type=Path)
    parser.add_argument("--reviews", required=True, type=Path)
    parser.add_argument("--author", required=True)
    args = parser.parse_args()
    try:
        humans = human_trustees(args.trustees)
        raw = json.loads(args.reviews.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        print(json.dumps({"approved": False, "error": str(exc)}, sort_keys=True))
        return 1
    approvers = approved_human_trustees(raw, author=args.author, humans=humans)
    print(json.dumps({"approved": bool(approvers), "approvers": approvers}, sort_keys=True))
    return 0 if approvers else 1


if __name__ == "__main__":
    sys.exit(main())
