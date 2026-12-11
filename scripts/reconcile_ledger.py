"""Compare first-parent main history with the ledger's MERGED events.

Gate merges land through the merger App and append a MERGED event. Merges made
with a bypass (an operator unblocking the factory, for example) land in main with
no ledger entry. That difference is the honest measure of how much of main the
gate actually authorized, so it should be visible rather than inferred.

Read-only: it inspects a repository and an events file and prints a JSON report.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from change_harness.verification.ledger import (  # noqa: E402
    check_ledger_text,
    parse_events,
    parse_trusted_keys,
)

Runner = Callable[..., object]
_SQUASH_SUBJECT = re.compile(r"\(#(?P<pr>\d+)\)$")


def _git(git: str, repo: Path, *args: str, runner: Runner | None = None):
    run = runner or subprocess.run
    return run(
        [git, "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def squash_merges(
    *, repo: Path, branch: str, git: str = "git", limit: int | None = None
) -> list[dict[str, str]]:
    args = ["log", "--first-parent", "--format=%H\t%s", branch]
    if limit is not None:
        args.insert(1, f"-n{limit}")
    result = _git(git, repo, *args)
    if getattr(result, "returncode", 1) != 0:
        raise RuntimeError(f"cannot read history for {branch}")
    merges = []
    for line in (getattr(result, "stdout", "") or "").splitlines():
        sha, _, subject = line.partition("\t")
        if not _SQUASH_SUBJECT.search(subject):
            continue
        merges.append({"sha": sha, "subject": subject})
    return merges


def reconcile(
    *,
    repo: Path,
    branch: str,
    events_text: str,
    git: str = "git",
    limit: int | None = None,
    trusted_keys: dict[str, str] | None = None,
) -> dict[str, object]:
    # A coverage ratio computed from a ledger that fails its own chain or
    # signature check is not coverage. Refuse before counting anything.
    errors, _legacy = check_ledger_text(events_text, trusted_keys=trusted_keys)
    if errors:
        raise ValueError(
            "ledger does not validate: " + "; ".join(errors[:3])
        )
    merged: dict[str, str] = {}
    for _index, event, _line in parse_events(events_text):
        if event.get("type") != "MERGED":
            continue
        sha = event.get("merge_commit_sha")
        permit_id = event.get("permit_id")
        if isinstance(sha, str):
            authority = "bypass" if str(permit_id).startswith("root-bypass-") else "gate"
            merged[sha] = authority
    merges = squash_merges(repo=repo, branch=branch, git=git, limit=limit)
    gate = [item for item in merges if merged.get(item["sha"]) == "gate"]
    bypass = [item for item in merges if merged.get(item["sha"]) == "bypass"]
    unrecorded = [item for item in merges if item["sha"] not in merged]
    total = len(merges)
    return {
        "schema": "change-harness/ledger-reconcile/v0.2",
        "branch": branch,
        "squash_merges": total,
        "recorded": len(gate) + len(bypass),
        "gate_authorized": len(gate),
        "bypass_recorded": len(bypass),
        "unrecorded": len(unrecorded),
        "gate_authorized_ratio": round(len(gate) / total, 4) if total else None,
        "bypass_ratio": round(len(bypass) / total, 4) if total else None,
        "unrecorded_commits": unrecorded[:20],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reconcile-ledger")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--branch", default="origin/main")
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--git", default="git")
    parser.add_argument(
        "--ledger-trusted-key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="verify every ledger event signature before counting coverage",
    )
    parser.add_argument(
        "--fail-on-unrecorded",
        action="store_true",
        help="exit 1 when a squash merge has no ledger event",
    )
    args = parser.parse_args(argv)
    try:
        text = args.events.read_bytes().decode("utf-8")
    except OSError as exc:
        print(json.dumps({"ok": False, "error": f"cannot read ledger: {exc}"}, indent=2), file=sys.stderr)
        return 2
    try:
        trusted_keys = (
            parse_trusted_keys(args.ledger_trusted_key)
            if args.ledger_trusted_key
            else None
        )
        report = reconcile(
            repo=args.repo,
            branch=args.branch,
            events_text=text,
            git=args.git,
            limit=args.limit,
            trusted_keys=trusted_keys,
        )
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1
    except RuntimeError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 2
    report["ok"] = True
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.fail_on_unrecorded and report["unrecorded"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
