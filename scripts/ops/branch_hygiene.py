#!/usr/bin/env python3
"""Reclaim stale or closed-PR branches with fail-closed protections.

Keeps ``main``, ``ledger``, any GitHub-protected branch, and every branch that
is the head of an open pull request. A branch is a candidate when it is not in
that keep set and either:

* ``--branch`` names a just-closed PR head (closed-PR event), or
* its head commit is older than ``--max-age-days`` (scheduled sweep).

The default mode is dry-run; ``--apply`` performs DELETE on each candidate.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

DEFAULT_KEEP = ("main", "ledger")


def parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp has no timezone")
    return parsed.astimezone(UTC)


def cleanup_candidates(
    branches: list[dict[str, Any]],
    *,
    open_heads: set[str],
    keep: set[str],
    now: datetime,
    max_age_days: int,
    explicit_branch: str | None = None,
) -> list[dict[str, str]]:
    candidates: list[dict[str, str]] = []
    cutoff = now - timedelta(days=max_age_days)
    for branch in branches:
        name = str(branch.get("name") or "").strip()
        if not name or branch.get("protected") is True:
            continue
        if name in keep or name in open_heads:
            continue
        if explicit_branch is not None:
            if name != explicit_branch:
                continue
            candidates.append(
                {"name": name, "reason": "closed-pull-request", "committed_at": str(branch.get("committed_at", ""))}
            )
            continue
        raw_time = branch.get("committed_at")
        if not isinstance(raw_time, str) or not raw_time:
            continue
        try:
            committed = parse_time(raw_time)
        except ValueError:
            continue
        if committed < cutoff:
            candidates.append(
                {"name": name, "reason": "stale", "committed_at": raw_time}
            )
    return candidates


class GitHubApi:
    def __init__(self, repo: str, token: str, api_url: str | None = None) -> None:
        self.repo = repo
        self.token = token
        self.api_url = (api_url or os.environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")

    def request(self, method: str, path: str, *, data: Any = None) -> Any:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.api_url + path, data=body, headers=headers, method=method)
        with urllib.request.urlopen(req) as response:
            raw = response.read()
            return json.loads(raw) if raw else None

    def paginated(self, path: str, *, params: dict[str, str] | None = None) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        page = 1
        query = dict(params or {})
        query["per_page"] = "100"
        while True:
            query["page"] = str(page)
            url = path + "?" + urllib.parse.urlencode(query)
            batch = self.request("GET", url)
            if not isinstance(batch, list) or not batch:
                break
            results.extend(item for item in batch if isinstance(item, dict))
            if len(batch) < 100:
                break
            page += 1
        return results

    def branches(self) -> list[dict[str, Any]]:
        raw = self.paginated(f"/repos/{self.repo}/branches")
        result: list[dict[str, Any]] = []
        for item in raw:
            name = item.get("name")
            if not isinstance(name, str):
                continue
            commit = item.get("commit") if isinstance(item.get("commit"), dict) else {}
            result.append(
                {
                    "name": name,
                    "protected": bool(item.get("protected")),
                    "sha": commit.get("sha"),
                }
            )
        return result

    def open_pr_heads(self) -> set[str]:
        pulls = self.paginated(f"/repos/{self.repo}/pulls", params={"state": "open"})
        heads: set[str] = set()
        for pull in pulls:
            head = pull.get("head") if isinstance(pull.get("head"), dict) else {}
            ref = head.get("ref")
            if isinstance(ref, str) and ref:
                heads.add(ref)
        return heads

    def head_commit_time(self, sha: str) -> str | None:
        try:
            commit = self.request("GET", f"/repos/{self.repo}/commits/{urllib.parse.quote(sha, safe='')}")
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError):
            return None
        if not isinstance(commit, dict):
            return None
        committed = commit.get("commit", {}) if isinstance(commit.get("commit"), dict) else {}
        committer = committed.get("committer", {}) if isinstance(committed.get("committer"), dict) else {}
        date = committer.get("date")
        return date if isinstance(date, str) else None

    def delete_branch(self, name: str) -> None:
        encoded = urllib.parse.quote(name, safe="/")
        self.request("DELETE", f"/repos/{self.repo}/git/refs/heads/{encoded}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="branch-hygiene")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--max-age-days", type=int, default=7)
    parser.add_argument("--keep", action="append", default=[])
    parser.add_argument("--branch", help="just-closed PR head branch to remove immediately")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--api-url", default=None)
    args = parser.parse_args(argv)
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN", "")
    if not token:
        print("GH_TOKEN or GITHUB_TOKEN is required", file=sys.stderr)
        return 2
    if args.max_age_days < 1:
        print("--max-age-days must be >= 1", file=sys.stderr)
        return 2
    api = GitHubApi(args.repo, token, args.api_url)
    branches = api.branches()
    open_heads = api.open_pr_heads()
    keep = set(DEFAULT_KEEP) | set(args.keep)
    for branch in branches:
        if not branch.get("committed_at") and branch.get("name") not in keep | open_heads:
            sha = branch.get("sha")
            if isinstance(sha, str) and sha:
                branch["committed_at"] = api.head_commit_time(sha)
    candidates = cleanup_candidates(
        branches,
        open_heads=open_heads,
        keep=keep,
        now=datetime.now(UTC),
        max_age_days=args.max_age_days,
        explicit_branch=args.branch,
    )
    deleted: list[str] = []
    for candidate in candidates:
        if args.apply:
            api.delete_branch(candidate["name"])
            deleted.append(candidate["name"])
    print(json.dumps({"dry_run": not args.apply, "candidates": candidates, "deleted": deleted}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
