#!/usr/bin/env python3
"""Publish a GitHub-native awaiting-root-approval signal (advisory, best effort).

The verdict/enforce workflows keep authority: this script only creates or
completes the non-required ``change-harness/root-approval`` check so the owner
sees pending C0 work in normal GitHub checks/notifications. Network failures
are reported on stderr but never mask the workflow's fail-closed judgment.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Mapping, Sequence

CHECK_NAME = "change-harness/root-approval"


class SignalError(RuntimeError):
    pass


class GitHubClient:
    def __init__(self, *, repo: str, token: str, api_url: str | None = None) -> None:
        if not repo or "/" not in repo:
            raise SignalError(f"invalid repo: {repo!r}")
        if not token:
            raise SignalError("GH_TOKEN/GITHUB_TOKEN is required")
        self.repo = repo
        self.token = token
        self.api_url = (api_url or os.environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")

    def request(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Any:
        data = None
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.api_url}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            raise SignalError(f"GitHub API {exc.code} for {method} {path}") from exc
        except urllib.error.URLError as exc:
            raise SignalError(f"GitHub API request failed: {exc.reason}") from exc
        return json.loads(payload) if payload else None


def awaiting_body(*, pr: int, head_sha: str) -> dict[str, Any]:
    command = f"ch root approve {pr}"
    return {
        "name": CHECK_NAME,
        "head_sha": head_sha,
        "status": "completed",
        "conclusion": "action_required",
        "output": {
            "title": "Awaiting root approval",
            "summary": (
                f"PR #{pr} touches C0 paths and is waiting for a signed root approval.\n\n"
                f"Next action: `{command}` (offline root ceremony in a terminal)."
            ),
        },
    }


def present_body() -> dict[str, Any]:
    return {
        "status": "completed",
        "conclusion": "neutral",
        "output": {
            "title": "Root approval artifact found",
            "summary": "A signed root-approval artifact was found; verification continues in the verdict job.",
        },
    }


def signal_awaiting(client: Any, *, pr: int, head_sha: str) -> dict[str, Any]:
    result = client.request("POST", f"/repos/{client.repo}/check-runs", awaiting_body(pr=pr, head_sha=head_sha))
    return {"state": "awaiting", "check_run_id": (result or {}).get("id")}


def signal_present(client: Any, *, head_sha: str) -> dict[str, Any]:
    query = urllib.parse.urlencode({"check_name": CHECK_NAME, "per_page": 20})
    data = client.request("GET", f"/repos/{client.repo}/commits/{head_sha}/check-runs?{query}") or {}
    updated: list[int] = []
    for run in data.get("check_runs", []) if isinstance(data, dict) else []:
        if not isinstance(run, dict) or run.get("name") != CHECK_NAME:
            continue
        if run.get("status") == "completed" and run.get("conclusion") in {"success", "neutral"}:
            continue
        run_id = run.get("id")
        if isinstance(run_id, int):
            client.request("PATCH", f"/repos/{client.repo}/check-runs/{run_id}", present_body())
            updated.append(run_id)
    return {"state": "present", "updated": updated}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Signal root-approval state as a GitHub check run")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--head-sha", required=True)
    parser.add_argument("--state", choices=("awaiting", "present"), required=True)
    parser.add_argument("--api-url", default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    try:
        client = GitHubClient(repo=args.repo, token=token, api_url=args.api_url)
        if args.state == "awaiting":
            result = signal_awaiting(client, pr=args.pr, head_sha=args.head_sha)
        else:
            result = signal_present(client, head_sha=args.head_sha)
    except SignalError as exc:
        print(f"signal_root_approval: warning: {exc}", file=sys.stderr)
        return 0
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
