"""Protection snapshot read/derive model for the local console.

This is the read half of the protection snapshot boundary. The browser never
reads a GitHub token, so it cannot claim a repository is protected from
configuration alone. An operator runs ``ch protection refresh``, which lives in
:mod:`change_harness.cli.protection`; this module owns the bounded snapshot
format, its atomic read path, and the four user states the console derives from
it.

Keeping the read/derive half in ``hosts`` lets the review domain read the same
snapshot without importing ``cli``. It contains observations and public
identifiers only; it never contains tokens, App private keys, signing keys,
passphrases, or root material.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Mapping

from .. import resources

SCHEMA = "change-harness/protection-snapshot/v0.1"
STATE_SCHEMA = "change-harness/protection-state/v0.1"
STATE_UNCONFIGURED = "unconfigured"
STATE_IN_PROGRESS = "in_progress"
STATE_PROTECTED = "protected"
STATE_ATTENTION = "attention"
STATE_PENDING_VERIFICATION = "pending_verification"
REQUIRED_CHECKS = (
    "config",
    "apps",
    "environment",
    "root",
    "rules",
    "canary_positive",
    "canary_negative",
)


class ProtectionError(RuntimeError):
    """A protection snapshot could not be read or written."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def state_root(environ: Mapping[str, str] | None = None) -> Path:
    """Per-user state root; XDG on Linux, ``%LOCALAPPDATA%`` on Windows.

    ``CHANGE_HARNESS_STATE`` still wins so an operator can pin the location.
    The default moved into :mod:`change_harness.resources` so the native
    packages and the local console answer this question the same way.
    """

    return resources.state_home(environ)


def snapshot_path(repo_id: str, environ: Mapping[str, str] | None = None) -> Path:
    return state_root(environ) / "repos" / repo_id / "protection.json"


def _canonical(document: Mapping[str, Any]) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _digest(document: Mapping[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(_canonical(document)).hexdigest()


def read_snapshot(
    repo_id: str, environ: Mapping[str, str] | None = None
) -> dict[str, Any] | None:
    path = snapshot_path(repo_id, environ)
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_000_000:
            return None
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        return None
    if not isinstance(document.get("checks"), list):
        return None
    return document


def check_map(snapshot: Mapping[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not snapshot:
        return {}
    checks: dict[str, dict[str, Any]] = {}
    for check in snapshot.get("checks", []):
        if isinstance(check, dict) and isinstance(check.get("id"), str):
            checks[check["id"]] = check
    return checks


def is_fresh(snapshot: Mapping[str, Any] | None, now: datetime | None = None) -> bool:
    if not snapshot:
        return False
    expires = _parse_time(snapshot.get("expires_at"))
    if expires is None:
        return False
    return (now or datetime.now(UTC)) < expires


def derive_state(
    config_present: bool, snapshot: Mapping[str, Any] | None
) -> tuple[str, str]:
    """Return ``(state, reason)``; a snapshot is the only basis for protected."""

    if not config_present:
        return STATE_UNCONFIGURED, "no change-harness.yaml"
    if not snapshot:
        return STATE_IN_PROGRESS, "no protection snapshot"
    if not is_fresh(snapshot):
        return STATE_ATTENTION, "protection snapshot expired"
    checks = check_map(snapshot)
    required = [checks.get(name) for name in REQUIRED_CHECKS]
    if any(check is None for check in required):
        return STATE_IN_PROGRESS, "protection snapshot is incomplete"
    failed = [
        name
        for name in REQUIRED_CHECKS
        if checks.get(name, {}).get("status") == "fail"
    ]
    if failed:
        setup_skips = all(
            checks.get(name, {}).get("status") == "skip"
            for name in ("apps", "root", "canary_positive", "canary_negative")
        )
        # A fresh repository with only remote setup gaps is still "in progress",
        # not "needs attention". Attention is for root/canary failures or a
        # partially configured deployment.
        if not setup_skips or any(
            name in {"root", "canary_positive", "canary_negative"} for name in failed
        ):
            return STATE_ATTENTION, "failed checks: " + ", ".join(failed)
        return STATE_IN_PROGRESS, "setup checks still pending: " + ", ".join(failed)
    if any((check or {}).get("status") != "pass" for check in required):
        missing = [
            name
            for name in REQUIRED_CHECKS
            if checks.get(name, {}).get("status") != "pass"
        ]
        return STATE_IN_PROGRESS, "unverified checks: " + ", ".join(missing)
    return STATE_PROTECTED, "all required checks passed"


def _check(
    identifier: str,
    status: str,
    source: str,
    detail: str,
    **extra: Any,
) -> dict[str, Any]:
    document = {
        "id": identifier,
        "status": status,
        "observed_at": _now(),
        "source": source,
        "detail": detail,
    }
    document.update(extra)
    return document


def repo_key(root: Path, repo: str) -> str:
    digest = hashlib.sha256(f"{root}\0{repo}".encode("utf-8")).hexdigest()
    return f"r-{digest[:12]}"


def state_for(
    config_present: bool,
    snapshot: Mapping[str, Any] | None,
    *,
    setup_ready: bool = False,
) -> dict[str, Any]:
    state, reason = derive_state(config_present, snapshot)
    display_state = state
    if state == STATE_IN_PROGRESS and setup_ready:
        display_state = STATE_PENDING_VERIFICATION
        reason = "local setup is present; protection snapshot is missing or incomplete"
    return {
        "schema": STATE_SCHEMA,
        "state": state,
        "display_state": display_state,
        "reason": reason,
        "snapshot": snapshot,
        "checks": check_map(snapshot),
        "fresh": is_fresh(snapshot),
    }
