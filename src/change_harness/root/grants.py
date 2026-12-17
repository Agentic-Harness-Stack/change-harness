"""Standing R3 grants for delegated agent execution."""

# Standing grants are R3-only. C0 changes always require per-change root
# approval; any grant document that claims a C0/C0-scoped/C0-critical scope is
# rejected.

from __future__ import annotations

import fnmatch
import json
import posixpath
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class GrantError(ValueError):
    pass


#: Paths no standing grant may ever cover. A grant that lists one of these in
#: ``scopes`` still cannot delegate it: admission authority must flow from a
#: root signature, and a delegated quorum must not be able to widen its own
#: terms, rewrite the verifier that checks it, or rewrite the policy that
#: decides what C0 even means. This is a code constant, not a policy field,
#: so a compromised or careless grant cannot opt itself in.
#:
#: Each entry is ``(label, regex)`` exactly. The list is deliberately flat and
#: uniform -- one arity, one shape -- because a mixed list of ``(name, pattern)``
#: and ``(pattern,)`` tuples unpacks the shorter entry as the *name*, silently
#: leaving a path unprotected. :func:`_assert_protected_table` makes that
#: mistake impossible to ship.
PROTECTED_PATH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("root/", re.compile(r"^root(?:/|$)")),
    (".github/", re.compile(r"^\.github(?:/|$)")),
    ("spec/", re.compile(r"^spec(?:/|$)")),
    # Every policy lives under ``policies/``; a ``*.policy.json`` outside it
    # is caught by the basename rule in :func:`hard_protected_reason`.
    ("policies/", re.compile(r"^policies(?:/|$)")),
    ("gate/", re.compile(r"^gate(?:/|$)")),
    (
        "src/change_harness/verify.py",
        re.compile(r"^src/change_harness/verify\.py$"),
    ),
    (
        "src/change_harness/verification/verify.py",
        re.compile(r"^src/change_harness/verification/verify\.py$"),
    ),
    (
        "src/change_harness/grants.py",
        re.compile(r"^src/change_harness/grants\.py$"),
    ),
    (
        "src/change_harness/root/grants.py",
        re.compile(r"^src/change_harness/root/grants\.py$"),
    ),
    (
        "src/change_harness/r3_seats.py",
        re.compile(r"^src/change_harness/r3_seats\.py$"),
    ),
    (
        "src/change_harness/review/r3_seats.py",
        re.compile(r"^src/change_harness/review/r3_seats\.py$"),
    ),
    (
        "src/change_harness/hidden_tests.py",
        re.compile(r"^src/change_harness/hidden_tests\.py$"),
    ),
    (
        "src/change_harness/verification/hidden_tests.py",
        re.compile(r"^src/change_harness/verification/hidden_tests\.py$"),
    ),
    (
        "src/change_harness/review_policy.py",
        re.compile(r"^src/change_harness/review_policy\.py$"),
    ),
    (
        "src/change_harness/review/review_policy.py",
        re.compile(r"^src/change_harness/review/review_policy\.py$"),
    ),
    (
        "scripts/ops/build_action_bundle.py",
        re.compile(r"^scripts/ops/build_action_bundle\.py$"),
    ),
)

#: A policy file may live anywhere in a consumer tree; its name is the
#: invariant. Matched against the full path in :func:`hard_protected_reason`.
_POLICY_FILE_RE = re.compile(r"\.policy\.json$")


def _assert_protected_table() -> None:
    """Fail at import if the protected-table shape regresses.

    A wrong shape here is worse than a wrong pattern: it removes an entire
    barrier without any test necessarily noticing which one. Import-time
    failure is louder than a runtime miss.
    """

    for entry in PROTECTED_PATH_PATTERNS:
        if not (
            isinstance(entry, tuple)
            and len(entry) == 2
            and isinstance(entry[0], str)
            and hasattr(entry[1], "match")
        ):
            raise GrantError(f"protected path table entry is malformed: {entry!r}")


_assert_protected_table()


def _normalize(path: str) -> str:
    """Resolve ``..`` and ``.`` before any barrier looks at the string.

    Every check below compares a path against a *name*, and a name is only
    meaningful once the path is resolved. ``adapters/../root/x`` does not start
    with ``root/`` yet resolves to a protected file; ``docs/design/../../.github/w``
    is covered by the scope ``docs/design/**`` by prefix while landing on a
    workflow. Normalising here means each barrier tests the destination, not
    the spelling that reached it.
    """

    cleaned = path.replace("\\", "/")
    # ``lstrip("./")`` would also eat the leading dot of ``.github/``, turning
    # a protected path into a seemingly harmless ``github/...``. Strip only a
    # leading ``./`` segment, and only when it is actually there.
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.lstrip("/")
    if not cleaned:
        return cleaned
    return posixpath.normpath(cleaned)


def hard_protected_reason(path: str) -> str | None:
    """Return the protected prefix that pins ``path`` outside any grant.

    ``None`` means the path is delegable. This runs independent of the
    grant's own ``forbidden_paths`` list, so a grant that claims ``spec/**``
    in its scopes is still refused.
    """

    cleaned = _normalize(path)
    for label, pattern in PROTECTED_PATH_PATTERNS:
        if pattern.match(cleaned):
            return label
    if _POLICY_FILE_RE.search(cleaned):
        return "*.policy.json"
    return None


def _under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix.rstrip("/") + "/")


def _match(path: str, pattern: str) -> bool:
    pattern = _normalize(pattern)
    if pattern.endswith("/**"):
        return _under(path, pattern[:-3])
    if pattern.startswith("**/"):
        return path == pattern[3:] or path.endswith("/" + pattern[3:])
    return fnmatch.fnmatchcase(path, pattern)


def _reject_c0_scope_risks(grants: dict[str, Any]) -> None:
    for scope in grants.get("scopes", []):
        risk = scope.get("risk") if isinstance(scope, dict) else None
        if isinstance(risk, str) and risk.upper() in {"C0", "C0-SCOPED", "C0-CRITICAL"}:
            raise GrantError("standing grants cover R3 only; C0 scope is rejected")


def load_grants(path: Path | str) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if data.get("schema") != "change-harness/standing-grant/v0.1":
        raise GrantError("unexpected grant schema")
    if not data.get("grant_id") or not data.get("valid_until"):
        raise GrantError("grant_id and valid_until are required")
    if not data.get("scopes"):
        raise GrantError("grant scopes are required")
    _reject_c0_scope_risks(data)
    return data


def authorize_r3_grant(
    grants: dict[str, Any],
    paths: list[str],
    now: datetime | None = None,
    *,
    signature_verified: bool | None = None,
    quorum_ok: bool | None = None,
    seats: list[dict[str, Any]] | None = None,
) -> tuple[bool, str]:
    """Decide whether a standing R3 grant covers this change.

    C0 scopes are never delegable through a standing grant.

    ``seats`` is the attested quorum the caller extracted: one record per
    required seat, each carrying ``seat``, ``principal`` and ``key_id``.
    Every seat must be present, and no two seats may share a principal or a
    key id -- otherwise one agent could occupy the whole quorum by itself.
    """

    try:
        _reject_c0_scope_risks(grants)
    except GrantError as exc:
        return False, str(exc)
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
    # Hard-coded first: a grant cannot reach these even when its own scopes
    # name them. Checked before the grant-supplied forbidden list so the
    # refusal reason always names the structural barrier. Every comparison
    # below runs on the resolved path: a spelling with ``..`` in it describes
    # the same file as its resolved form, and only one of the two is safe to
    # check by name.
    paths = [_normalize(path) for path in paths]
    for path in paths:
        protected = hard_protected_reason(path)
        if protected is not None:
            return False, f"protected C0 path is not delegable: {path} ({protected})"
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
    seat_error = _seat_independence_error(required_seats, seats)
    if seat_error is not None:
        return False, seat_error
    return True, "authorized by standing grant"


def _seat_independence_error(
    required_seats: list[str],
    seats: list[dict[str, Any]] | None,
) -> str | None:
    if not seats:
        return "standing grant quorum has no attested seats"
    by_seat: dict[str, dict[str, Any]] = {}
    for record in seats:
        if not isinstance(record, dict):
            return "standing grant quorum contains a malformed seat"
        seat = record.get("seat")
        principal = record.get("principal")
        key_id = record.get("key_id")
        if not (isinstance(seat, str) and seat.strip()):
            return "standing grant quorum contains a seat with no name"
        if not (isinstance(principal, str) and principal.strip()):
            return f"standing grant seat {seat} has no principal"
        if not (isinstance(key_id, str) and key_id.strip()):
            return f"standing grant seat {seat} has no key id"
        if seat in by_seat:
            return f"standing grant seat {seat} is attested more than once"
        by_seat[seat] = record
    for required in required_seats:
        if required not in by_seat:
            return f"standing grant required seat {required} has no attestation"
    principals = {record["principal"] for record in by_seat.values()}
    if len(principals) != len(by_seat):
        return "standing grant seats are not held by distinct principals"
    key_ids = {record["key_id"] for record in by_seat.values()}
    if len(key_ids) != len(by_seat):
        return "standing grant seats are not held by distinct key ids"
    return None


def verify_grant(
    grants: dict[str, Any],
    paths: list[str],
    signature_verifier,
    now: datetime | None = None,
    *,
    quorum_ok: bool | None = None,
    seats: list[dict[str, Any]] | None = None,
) -> tuple[bool, str]:
    try:
        verified = signature_verifier(grants) is True
    except Exception:
        verified = False
    if not verified:
        return False, "standing grant signature failed"
    return authorize_r3_grant(
        grants,
        paths,
        now=now,
        signature_verified=True,
        quorum_ok=quorum_ok,
        seats=seats,
    )
