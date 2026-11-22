from __future__ import annotations

import argparse
import json
import os
import urllib.request
from pathlib import Path


def api(url: str, method: str, token: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url,
        method=method,
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "change-harness-policy-shadow",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def main() -> int:
    parser = argparse.ArgumentParser(prog="publish-check")
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--name", default="change-harness/shadow")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8-sig"))
    if report.get("authorizes_merge") is not False:
        raise SystemExit("report must not authorize merge")
    if report.get("conclusion") != "action_required":
        raise SystemExit("policy shadow must publish action_required, not a passing conclusion")
    repo = report["repo"]
    head = report["head"]
    body = {
        "name": args.name,
        "head_sha": head,
        "status": "completed",
        "conclusion": "action_required",
        "external_id": report["external_id"],
        "output": {
            "title": "Change Harness policy shadow",
            "summary": "Policy-only shadow. Not a merge decision.",
            "text": json.dumps(
                {
                    "report_digest": report["report_digest"],
                    "risk": report["risk"],
                    "c0": report["c0"],
                    "decision": report["decision"],
                },
                sort_keys=True,
            ),
        },
    }
    if args.dry_run:
        print(json.dumps({"method": "POST", "path": f"/repos/{repo}/check-runs", "body": body}, indent=2))
        return 0
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("GITHUB_TOKEN is required")
    base = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    existing = api(
        f"{base}/repos/{repo}/commits/{head}/check-runs?check_name={args.name}&filter=all&per_page=100",
        "GET",
        token,
    )
    matches = [run for run in existing.get("check_runs", []) if run.get("name") == args.name and run.get("head_sha") == head]
    if len(matches) > 1:
        raise SystemExit("multiple matching shadow checks; refusing to create another")
    if matches:
        patch = {key: value for key, value in body.items() if key != "head_sha"}
        result = api(f"{base}/repos/{repo}/check-runs/{matches[0]['id']}", "PATCH", token, patch)
        state = "UPDATED"
    else:
        result = api(f"{base}/repos/{repo}/check-runs", "POST", token, body)
        state = "CREATED"
    print(json.dumps({"state": state, "id": result.get("id"), "name": result.get("name"), "conclusion": result.get("conclusion")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
