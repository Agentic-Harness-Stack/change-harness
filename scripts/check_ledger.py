"""Verify a ledger events file.

Checks the hash chain (each event's ``prev`` is the sha256 of the text before it),
sequence numbering, and CONSUMED/MERGED/FAILED linkage. It reads a file and prints
a verdict; it never writes to the ledger.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from change_harness.ledger import check_ledger_text  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check-ledger")
    parser.add_argument("--events", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        text = args.events.read_bytes().decode("utf-8")
    except OSError as exc:
        print(json.dumps({"ok": False, "error": f"cannot read ledger: {exc}"}, indent=2), file=sys.stderr)
        return 2
    errors, legacy = check_ledger_text(text)
    events = len([line for line in text.splitlines() if line.strip()])
    print(
        json.dumps(
            {"ok": not errors, "events": events, "legacy_events": legacy, "errors": errors},
            indent=2,
        )
    )
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
