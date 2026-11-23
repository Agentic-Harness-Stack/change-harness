"""Standing C0 grants for delegated agent execution."""

from __future__ import annotations

import fnmatch
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class GrantError(ValueError):
    pass


def _under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix.rstrip("/") + "/")


def _match(path: str, pattern: str) -> bool:
    if pattern.endswith("/**"):
        return _under(path, pattern[:-3])
    if pattern.startswith("**/"):
        return path == pattern[3:] or path.endswith("/" + pattern[3:])
    return fnmatch.fnmatchcase(path, pattern)


def load_grants(path: Path | str) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if data.get("schema") != "change-harness/standing-grant/v0.1":
        raise GrantError("unexpected grant schema")
    if not data.get("grant_id") or not data.get("valid_until"):
        raise GrantError("grant_id and valid_until are required")
    if not data.get("scopes"):
        raise GrantError("grant scopes are required")
    return data


def authorize_c0(grants: dict[str, Any], paths: list[str], now: datetime | None = None) -> tuple[bool, str]:
    current = now or datetime.now(UTC)
    try:
        valid_until = datetime.fromisoformat(str(grants["valid_until"]).replace("Z", "+00:00"))
        valid_from = datetime.fromisoformat(str(grants.get("valid_from", "1970-01-01T00:00:00Z")).replace("Z", "+00:00"))
    except ValueError as exc:
        raise GrantError("invalid grant validity") from exc
    if current < valid_from or current >= valid_until:
        return False, "grant is outside its validity window"
    forbidden = grants.get("forbidden_paths", [])
    for path in paths:
        if any(_match(path, pattern) for pattern in forbidden):
            return False, f"forbidden C0 path: {path}"
    for path in paths:
        if not any(
            _match(path, pattern)
            for scope in grants["scopes"]
            for pattern in scope.get("paths", [])
        ):
            return False, f"path is not covered by a standing grant: {path}"
    return True, "authorized by standing grant"
