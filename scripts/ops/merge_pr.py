"""Merge a change-harness PR only when every check has actually finished green.

Written after a real mistake: a script treated "zero pending checks" as "all
green", merged while five checks were still `in_progress`, and only afterwards
confirmed they happened to pass. Luck is not a gate. This refuses to merge when
no checks have been reported yet, when any check is unfinished, and when any
check concluded anything other than success/skipped/neutral.

Usage:
    python scripts/ops/merge_pr.py 382
    python scripts/ops/merge_pr.py 382 --dry-run
    python scripts/ops/merge_pr.py 382 --method squash --timeout 1800
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = "Agentic-Harness-Stack/change-harness"
API = "https://api.github.com/repos/" + REPO
PASSING = {"success", "skipped", "neutral"}
VERDICT_CHECK = "change-harness/verdict"


def verdict_provenance_error(run: dict, expected_app_id: int | None) -> str | None:
    """Refuse a verdict check that is only a matching context name.

    The check-runs API exposes the authoring App. An operator merge must not
    accept `change-harness/verdict` merely because that string is present; the
    App id and a non-empty external binding are the minimum provenance a client
    can see without the signed report/permit pairing used by the gate merger.
    """

    if run.get("name") != VERDICT_CHECK:
        return None
    app = run.get("app")
    if not isinstance(app, dict):
        return "verdict check has no adjudicator App identity"
    app_id = app.get("id")
    if isinstance(app_id, bool) or not isinstance(app_id, int) or app_id <= 0:
        return "verdict check has no valid adjudicator App id"
    if expected_app_id is None:
        return (
            "CHANGE_HARNESS_ADJUDICATOR_APP_ID is required when a "
            "change-harness/verdict check is present"
        )
    if app_id != expected_app_id:
        return (
            "verdict check was authored by App %s, not the configured "
            "adjudicator App %s" % (app_id, expected_app_id)
        )
    external_id = run.get("external_id")
    if not isinstance(external_id, str) or not external_id.strip():
        return "verdict check has no external_id binding to a signed report/permit"
    return None


def _token() -> str:
    completed = subprocess.run(
        ["git", "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        capture_output=True,
        text=True,
    )
    for line in completed.stdout.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1]
    raise SystemExit("no GitHub credential available from the git credential helper")


def _request(url: str, token: str, method: str = "GET", payload: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": "token " + token,
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise SystemExit("%s %s -> %s: %s" % (method, url, exc.code, exc.read().decode()[:400]))


def _checks(token: str, sha: str):
    payload = _request(API + "/commits/%s/check-runs?per_page=100" % sha, token)
    return payload.get("check_runs", [])


def _job_step_count(token: str, run: dict) -> int | None:
    """Steps executed by the job behind a check run, or None if it cannot be found.

    The check-runs API reports `failure` both for a job that never started and for a
    job whose test genuinely failed. Only the actions jobs API distinguishes them: a
    job the account refused to start has an empty `steps` list. Returning None means
    "cannot tell", which must never be treated as "ran nothing".
    """

    details = run.get("details_url") or ""
    parts = [part for part in details.rstrip("/").split("/") if part]
    try:
        run_id = parts[parts.index("runs") + 1]
        job_id = parts[parts.index("job") + 1]
    except (ValueError, IndexError):
        return None
    base = API.rsplit("/commits", 1)[0] if "/commits" in API else API
    try:
        payload = _request("%s/actions/runs/%s/jobs?per_page=100" % (base, run_id), token)
    except Exception:  # noqa: BLE001 - a failed lookup must not pass a check
        return None
    for entry in payload.get("jobs", []):
        if str(entry.get("id")) == job_id:
            return len(entry.get("steps") or [])
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=int)
    parser.add_argument("--method", default="squash", choices=("squash", "merge", "rebase"))
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--expected-verdict-app-id",
        type=int,
        default=(
            int(os.environ["CHANGE_HARNESS_ADJUDICATOR_APP_ID"])
            if os.environ.get("CHANGE_HARNESS_ADJUDICATOR_APP_ID", "").isdigit()
            else None
        ),
        help=(
            "App id allowed to author change-harness/verdict; defaults to "
            "CHANGE_HARNESS_ADJUDICATOR_APP_ID"
        ),
    )
    parser.add_argument(
        "--accept-unstarted",
        action="store_true",
        help=(
            "treat a failed check that executed zero steps as infrastructure "
            "rather than code, and print each one accepted. A check that ran "
            "and failed still refuses the merge."
        ),
    )
    args = parser.parse_args(argv)

    token = _token()
    deadline = time.time() + args.timeout
    pr = None
    runs: list[dict] = []

    while time.time() < deadline:
        pr = _request(API + "/pulls/%d" % args.pr, token)
        if pr.get("state") != "open":
            print("PR #%d is %s, nothing to merge" % (args.pr, pr.get("state")))
            return 0
        runs = _checks(token, pr["head"]["sha"])
        unfinished = [r for r in runs if r.get("status") != "completed"]
        failed = [r for r in runs if r.get("conclusion") not in PASSING]
        if not unfinished:
            break
        print("waiting: %d/%d checks unfinished" % (len(unfinished), len(runs)), flush=True)
        time.sleep(20)

    if not runs:
        print("REFUSING: no check runs reported for %s" % pr["head"]["sha"][:8])
        return 1

    for run in runs:
        print("  %-34s %-10s %s" % (run.get("name"), run.get("status"), run.get("conclusion")))

    for run in runs:
        reason = verdict_provenance_error(run, args.expected_verdict_app_id)
        if reason is not None:
            print("REFUSING: %s" % reason)
            return 1

    unfinished = [r["name"] for r in runs if r.get("status") != "completed"]
    if unfinished:
        print("REFUSING: still unfinished after %ds: %s" % (args.timeout, ", ".join(unfinished)))
        return 1

    failed_runs = [r for r in runs if r.get("conclusion") not in PASSING]
    if failed_runs:
        if not args.accept_unstarted:
            print("REFUSING: failing checks: %s" % ", ".join(r["name"] for r in failed_runs))
            return 1
        unstarted, real = [], []
        for run in failed_runs:
            steps = _job_step_count(token, run)
            (unstarted if steps == 0 else real).append((run["name"], steps))
        for name, steps in unstarted:
            print("  ACCEPTED (no steps ran): %-24s steps=0" % name)
        for name, steps in real:
            print("  STILL FAILING:           %-24s steps=%s" % (name, steps))
        if real:
            print("REFUSING: %d check(s) executed steps and failed" % len(real))
            return 1
        if not unstarted:
            print("REFUSING: failures could not be attributed to infrastructure")
            return 1
        print("  accepted %d unstarted check(s); every one ran zero steps" % len(unstarted))

    if pr.get("mergeable") is not True:
        print("REFUSING: mergeable=%r" % pr.get("mergeable"))
        return 1

    if args.dry_run:
        print("DRY RUN: all %d checks green, would merge" % len(runs))
        return 0

    result = _request(
        API + "/pulls/%d/merge" % args.pr,
        token,
        method="PUT",
        payload={"merge_method": args.method},
    )
    print("MERGED %s %s" % (result.get("merged"), (result.get("sha") or "")[:12]))
    return 0 if result.get("merged") else 1


if __name__ == "__main__":
    raise SystemExit(main())
