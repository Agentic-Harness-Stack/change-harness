from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 3:
        raise SystemExit("usage: diff_paths.py NUL_FILE OUT_JSON")
    data = Path(sys.argv[1]).read_bytes()
    paths = []
    for raw in data.split(b"\0"):
        if not raw:
            continue
        try:
            paths.append(raw.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise SystemExit(f"non-UTF-8 path: {exc}") from exc
    Path(sys.argv[2]).write_text(
        json.dumps([{"filename": path} for path in paths], indent=2),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
