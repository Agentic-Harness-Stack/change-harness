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

from change_harness.verification.ledger import (  # noqa: E402
    check_ledger_text,
    load_signing_key,
    parse_events,
    sign_ledger_record,
)
from change_harness.verification.ledger_trust import (  # noqa: E402
    resolve_ledger_trusted_keys,
)

SCHEMA = "change-harness/ledger-event/v0.1"
_SHA1 = re.compile(r"^[0-9a-f]{40}$")
_MERGE_STYLES = frozenset({"squash", "rebase", "merge"})


class RecordError(RuntimeError):
    """The ledger cannot accept this entry."""


def _prev(lines: list[str]) -> str:
    return "sha256:" + hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def _event(lines: list[str], payload: dict, signing_key=None) -> str:
    event = {"schema": SCHEMA, "seq": len(lines) + 1, "prev": _prev(lines)}
    event.update(payload)
    if signing_key is not None:
        event = sign_ledger_record(event, signing_key)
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
    signing_key=None,
    trusted_keys=None,
) -> tuple[str, list[int]]:
    if not all(_SHA1.fullmatch(value) for value in (merge_commit, result_tree, head_sha)):
        raise RecordError("merge_commit, result_tree and head_sha must be 40-character hex ids")
    if merge_style not in _MERGE_STYLES:
        raise RecordError("merge_style must be one of: " + ", ".join(sorted(_MERGE_STYLES)))
    errors, _legacy = check_ledger_text(text, trusted_keys=trusted_keys)
    if errors:
        raise RecordError("refusing to append to a ledger that does not validate: " + "; ".join(errors[:3]))
    events = parse_events(text)
    if trusted_keys is not None and signing_key is None:
        raise RecordError("a trusted ledger requires --ledger-key-file to sign new events")
    if any("signature" in event for _index, event, _line in events) and signing_key is None:
        raise RecordError("ledger is signed; a signing key is required to append")
    if (
        signing_key is not None
        and trusted_keys is not None
        and signing_key.key_id not in trusted_keys
    ):
        raise RecordError("ledger signing key is not in the trusted key set")
    for _index, event, _line in events:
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
            "head_sha": head_sha,
            "result_tree_sha": result_tree,
        },
        signing_key,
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
        signing_key,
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
    parser.add_argument(
        "--ledger-key-file",
        type=Path,
        help="passphrase-encrypted Ed25519 ledger key used to sign the new events",
    )
    parser.add_argument(
        "--ledger-passphrase-env",
        default="CHANGE_HARNESS_LEDGER_PASSPHRASE",
        help="environment variable holding the ledger key passphrase",
    )
    parser.add_argument(
        "--ledger-trusted-key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="verify existing events and the signing key against this anchor",
    )
    parser.add_argument(
        "--trust-policy",
        type=Path,
        help="trust-policy.json carrying a root-pinned ledger public key",
    )
    parser.add_argument(
        "--root-dir",
        type=Path,
        default=Path("."),
        help="deployment root used to resolve the policy's public_key paths",
    )
    args = parser.parse_args(argv)
    try:
        text = args.events.read_bytes().decode("utf-8")
    except OSError as exc:
        print(json.dumps({"ok": False, "error": f"cannot read ledger: {exc}"}, indent=2), file=sys.stderr)
        return 2
    signing_key = None
    trusted_keys = None
    try:
        if args.ledger_trusted_key or args.trust_policy is not None:
            trusted_keys = resolve_ledger_trusted_keys(
                args.ledger_trusted_key,
                policy_path=args.trust_policy,
                root_dir=args.root_dir,
                require_policy_anchor=args.trust_policy is not None,
            )
        if args.ledger_key_file is not None:
            passphrase = os.environ.get(args.ledger_passphrase_env, "")
            if not passphrase:
                raise ValueError(
                    f"ledger passphrase environment variable "
                    f"{args.ledger_passphrase_env} is not set or empty"
                )
            signing_key = load_signing_key(args.ledger_key_file, passphrase)
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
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
            signing_key=signing_key,
            trusted_keys=trusted_keys,
        )
    except RecordError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1
    errors, _legacy = check_ledger_text(updated, trusted_keys=trusted_keys)
    if errors:
        print(json.dumps({"ok": False, "error": "recorded entry failed validation", "errors": errors}, indent=2), file=sys.stderr)
        return 1
    _atomic_write(args.events, updated)
    print(json.dumps({"ok": True, "appended_sequences": sequences}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
