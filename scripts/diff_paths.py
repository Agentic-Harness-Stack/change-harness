from __future__ import annotations

import json
import sys
from pathlib import Path

_KNOWN_STATUS = frozenset("ACDMRTUXB")
_TWO_PATH_STATUS = frozenset("RC")


def _decode(raw: bytes, what: str) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SystemExit(f"non-UTF-8 {what}: {exc}") from exc


def parse_paths(data: bytes) -> list[dict[str, str]]:
    return [{"filename": _decode(raw, "path")} for raw in data.split(b"\0") if raw]


def parse_name_status(data: bytes) -> list[dict[str, str]]:
    fields = data.split(b"\0")
    if fields and fields[-1] == b"":
        fields.pop()
    entries: list[dict[str, str]] = []
    index = 0
    while index < len(fields):
        token = _decode(fields[index], "status token")
        index += 1
        if not token or token[0] not in _KNOWN_STATUS or (token[1:] and not token[1:].isdigit()):
            raise SystemExit(f"unexpected name-status token: {token!r}")
        path_count = 2 if token[0] in _TWO_PATH_STATUS else 1
        if index + path_count > len(fields):
            raise SystemExit(f"truncated name-status record for status {token!r}")
        names = []
        for _ in range(path_count):
            raw = fields[index]
            index += 1
            if not raw:
                raise SystemExit(f"empty path in name-status record for status {token!r}")
            names.append(_decode(raw, "path"))
        entry = {"filename": names[-1], "status": token}
        if path_count == 2:
            entry["previous_filename"] = names[0]
        entries.append(entry)
    return entries


def main() -> int:
    args = sys.argv[1:]
    name_status = False
    if args and args[0] == "--name-status":
        name_status = True
        args = args[1:]
    if len(args) != 2:
        raise SystemExit("usage: diff_paths.py [--name-status] NUL_FILE OUT_JSON")
    data = Path(args[0]).read_bytes()
    entries = parse_name_status(data) if name_status else parse_paths(data)
    Path(args[1]).write_text(json.dumps(entries, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
