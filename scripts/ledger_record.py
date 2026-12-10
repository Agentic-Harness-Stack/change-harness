"""Append a labelled root-bypass merge to a ledger events file.

Gate merges are recorded by the merger App. A merge made with a root bypass
leaves no event, so the ledger understates what happened and the coverage report
cannot tell an authorized bypass from history that predates the gate.

This tool appends the two events that describe such a merge, labelled with a
``root-bypass-`` permit id and a reason, after validating that the existing chain
is intact. It refuses to touch a broken chain and refuses to record a merge twice.

The ``MERGED`` event names the reviewed ``head_sha`` and the ``merge_style`` the
forge used. ``scripts/check_ledger.py --repo`` ties every ``MERGED`` event to the
commit it names, and a single-parent commit can only be tied by declaring the
style; an event without those fields is refused by that check.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from change_harness.verification.ledger import check_ledger_text, parse_events  # noqa: E402

SCHEMA = "change-harness/ledger-event/v0.1"
_SHA1 = re.compile(r"^[0-9a-f]{40}$")
_MERGE_STYLES = frozenset({"squash", "rebase", "merge"})


class RecordError(RuntimeError):
    """The ledger cannot accept this entry."""


def _prev(lines: list[str]) -> str:
    return "sha256:" + hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def _event(lines: list[str], payload: dict) -> str:
    event = {"schema": SCHEMA, "seq": len(lines) + 1, "prev": _prev(lines)}
    event.update(payload)
    return json.dumps(event) + "\n"


def record(
    text: str,
    *,
    repo: str,
    pr: int,
    merge_commit: str,
    result_tree: str,
    reason: str,
    at: str,
    head_sha: str,
    merge_style: str,
) -> tuple[str, list[int]]:
    if not all(_SHA1.fullmatch(value) for value in (merge_commit, result_tree, head_sha)):
        raise RecordError("merge_commit, result_tree and head_sha must be 40-character hex ids")
    if merge_style not in _MERGE_STYLES:
        raise RecordError("merge_style must be one of: " + ", ".join(sorted(_MERGE_STYLES)))
    errors, _legacy = check_ledger_text(text)
    if errors:
        raise RecordError("refusing to append to a ledger that does not validate: " + "; ".join(errors[:3]))
    for _index, event, _line in parse_events(text):
        if event.get("type") == "MERGED" and event.get("merge_commit_sha") == merge_commit:
            raise RecordError("this merge commit is already recorded")
    lines = [line for line in text.splitlines(keepends=True)]
    if lines and not lines[-1].endswith("\n"):
        lines[-1] = lines[-1] + "\n"
    permit_id = f"root-bypass-{pr}-{merge_commit[:12]}"
    consumed = _event(
        lines,
        {
            "type": "CONSUMED",
            "repo": repo,
            "pr": pr,
            "permit_id": permit_id,
            "reason": reason,
            "at": at,
        },
    )
    lines.append(consumed)
    merged = _event(
        lines,
        {
            "type": "MERGED",
            "repo": repo,
            "pr": pr,
            "permit_id": permit_id,
            "reason": reason,
            "at": at,
            "consumed_seq": len(lines),
            "merge_commit_sha": merge_commit,
            "result_tree_sha": result_tree,
            "head_sha": head_sha,
            "merge_style": merge_style,
        },
    )
    lines.append(merged)
    return "".join(lines), [len(lines) - 1, len(lines)]


def _atomic_write(path: Path, text: str) -> None:
    handle, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".ledger-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ledger-record")
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True, type=int)
    parser.add_argument("--merge-commit", required=True)
    parser.add_argument("--result-tree", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--at", required=True)
    parser.add_argument("--head-sha", required=True,
                        help="the reviewed PR head commit, as the forge recorded it")
    parser.add_argument("--merge-style", required=True, choices=sorted(_MERGE_STYLES),
                        help="how the forge merged the pull request")
    args = parser.parse_args(argv)
    try:
        text = args.events.read_bytes().decode("utf-8")
    except OSError as exc:
        print(json.dumps({"ok": False, "error": f"cannot read ledger: {exc}"}, indent=2), file=sys.stderr)
        return 2
    try:
        updated, sequences = record(
            text,
            repo=args.repo,
            pr=args.pr,
            merge_commit=args.merge_commit,
            result_tree=args.result_tree,
            reason=args.reason,
            at=args.at,
            head_sha=args.head_sha,
            merge_style=args.merge_style,
        )
    except RecordError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1
    errors, _legacy = check_ledger_text(updated)
    if errors:
        print(json.dumps({"ok": False, "error": "recorded entry failed validation", "errors": errors}, indent=2), file=sys.stderr)
        return 1
    _atomic_write(args.events, updated)
    print(json.dumps({"ok": True, "appended_sequences": sequences}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
