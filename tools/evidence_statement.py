#!/usr/bin/env python3
"""Emit the in-toto Statement v1 envelope for a Change Harness evidence bundle.

The statement is the format other in-toto-aware tools can inspect; the
Change Harness admission predicate remains the source of truth for the gate.
This tool is read-only and does not sign or authorise a merge.

Examples::

    python3 tools/evidence_statement.py --bundle examples/offline-receipt/evidence.bundle.json
    python3 tools/evidence_statement.py --bundle ... --digest
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

try:
    from change_harness.evidence import intoto
except ModuleNotFoundError:  # pragma: no cover - source-tree fallback
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from change_harness.evidence import intoto


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--subject-name", default=None)
    parser.add_argument("--digest", action="store_true", help="print the statement digest only")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
        statement = intoto.to_statement(bundle, args.subject_name)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        sys.stderr.write(f"evidence statement: {exc}\n")
        return 2
    if args.digest:
        text = intoto.statement_digest(statement) + "\n"
    else:
        text = json.dumps(statement, indent=2, sort_keys=True) + "\n"
    if args.out is not None:
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
