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


def authorize_c0(
    grants: dict[str, Any],
    paths: list[str],
    now: datetime | None = None,
    *,
    signature_verified: bool | None = None,
    quorum_ok: bool | None = None,
) -> tuple[bool, str]:
    if not grants.get("signature"):
        return False, "standing grant signature is missing"
    if signature_verified is not True:
        return False, "standing grant signature is not verified"
    required_seats = grants.get("required_seats", [])
    for scope in grants.get("scopes", []):
        required_seats = required_seats or scope.get("required_seats", [])
    if not required_seats:
        return False, "standing grant has no agent quorum requirement"
    if quorum_ok is not True:
        return False, "standing grant requires an agent quorum"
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


def verify_grant(
    grants: dict[str, Any],
    paths: list[str],
    signature_verifier,
    now: datetime | None = None,
    *,
    quorum_ok: bool | None = None,
) -> tuple[bool, str]:
    try:
        verified = signature_verifier(grants) is True
    except Exception:
        verified = False
    if not verified:
        return False, "standing grant signature failed"
    return authorize_c0(grants, paths, now=now, signature_verified=True, quorum_ok=quorum_ok)
