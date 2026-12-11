"""Build a landing receipt bound to a verified ledger MERGED event.

The receipt is evidence, not authority. This producer reads a permit, validates
the ledger chain (and event signatures when trust anchors are supplied), finds
the MERGED event for that permit, and writes a receipt that names the permit
digest, consumption slot, PR, head, landed tree, merge commit, consumed
sequence, and optional ledger checkpoint records digest.

It never signs and never embeds a signature. The detached permit bundle remains
the trust input, and a receipt created here cannot authorize a merge.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from change_harness.verification.ledger import (  # noqa: E402
    check_ledger_text,
    parse_events,
    parse_trusted_keys,
    verify_ledger_record,
)
from change_harness.verification.receipt import build_receipt  # noqa: E402


class ReceiptError(RuntimeError):
    """The receipt cannot be built from the supplied documents."""


def find_merged_event(
    events_text: str, permit_id: str
) -> dict[str, Any]:
    matches = [
        event
        for _index, event, _line in parse_events(events_text)
        if event.get("type") == "MERGED"
        and str(event.get("permit_id")) == permit_id
    ]
    if not matches:
        raise ReceiptError(f"ledger has no MERGED event for permit {permit_id}")
    if len(matches) > 1:
        raise ReceiptError(
            f"ledger has more than one MERGED event for permit {permit_id}"
        )
    return matches[0]


def load_checkpoint(
    path: Path, trusted_keys: dict[str, str] | None
) -> dict[str, Any] | None:
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ReceiptError(f"checkpoint is unreadable: {exc}") from exc
    if not isinstance(document, dict):
        raise ReceiptError("checkpoint must be a JSON object")
    if trusted_keys is not None:
        errors = verify_ledger_record(document, trusted_keys)
        if errors:
            raise ReceiptError(f"checkpoint does not verify: {errors[0]}")
    return document


def build_from_ledger(
    permit: dict[str, Any],
    events_text: str,
    *,
    merge_commit_sha: str,
    landed_tree_sha: str,
    permit_bundle_digest: str | None,
    signed_payload_digest: str | None = None,
    checkpoint: dict[str, Any] | None = None,
    previous_receipt: str | None = None,
    recorded_at: str | None = None,
) -> dict[str, Any]:
    if not isinstance(permit, dict):
        raise ReceiptError("permit must be a JSON object")
    permit_id = permit.get("permit_id")
    if not isinstance(permit_id, str) or not permit_id:
        raise ReceiptError("permit has no permit_id")
    event = find_merged_event(events_text, permit_id)
    try:
        return build_receipt(
            permit,
            merge_commit_sha=merge_commit_sha,
            landed_tree_sha=landed_tree_sha,
            recorded_at=recorded_at,
            previous_receipt=previous_receipt,
            permit_bundle_digest=permit_bundle_digest,
            signed_payload_digest=signed_payload_digest,
            ledger_event=event,
            ledger_checkpoint=checkpoint,
        )
    except ValueError as exc:
        raise ReceiptError(str(exc)) from exc


def _atomic_write(path: Path, document: dict[str, Any]) -> None:
    payload = json.dumps(document, indent=2, sort_keys=True) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=".receipt-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="receipt-issue")
    parser.add_argument("--permit", required=True, type=Path)
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--merge-commit", required=True)
    parser.add_argument("--landed-tree", required=True)
    parser.add_argument("--permit-bundle-digest")
    parser.add_argument("--signed-payload-digest")
    parser.add_argument("--previous-receipt")
    parser.add_argument("--recorded-at")
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument(
        "--ledger-trusted-key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="verify every ledger event and the checkpoint against this anchor",
    )
    args = parser.parse_args(argv)

    try:
        permit = json.loads(args.permit.read_text(encoding="utf-8-sig"))
        text = args.events.read_bytes().decode("utf-8")
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 2

    try:
        trusted_keys = (
            parse_trusted_keys(args.ledger_trusted_key)
            if args.ledger_trusted_key
            else None
        )
        errors, _legacy = check_ledger_text(text, trusted_keys=trusted_keys)
        if errors:
            raise ReceiptError(
                "ledger does not validate: " + "; ".join(errors[:3])
            )
        checkpoint = (
            load_checkpoint(args.checkpoint, trusted_keys)
            if args.checkpoint is not None
            else None
        )
        receipt = build_from_ledger(
            permit,
            text,
            merge_commit_sha=args.merge_commit,
            landed_tree_sha=args.landed_tree,
            permit_bundle_digest=args.permit_bundle_digest,
            signed_payload_digest=args.signed_payload_digest,
            checkpoint=checkpoint,
            previous_receipt=args.previous_receipt,
            recorded_at=args.recorded_at,
        )
    except (OSError, ValueError, ReceiptError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1

    _atomic_write(args.out, receipt)
    print(
        json.dumps(
            {
                "ok": True,
                "receipt_id": receipt.get("receipt_id"),
                "permit_id": receipt.get("permit_id"),
                "consumed_seq": receipt.get("consumed_seq"),
                "out": str(args.out),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
