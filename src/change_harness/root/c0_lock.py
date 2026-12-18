"""Read-only dual-lock validation for the target C0-C / R2 split.

A missing root/c0.lock is the legacy mode: root/gates.lock remains authoritative.
A present root/c0.lock must validate as a C0-C manifest, and gate/r2.lock must
not overlap the C0-C paths. No function here writes a lock or grants authority.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from .c0_manifest import (
    SignatureVerifier,
    canonical_payload,
    load_c0_manifest,
    verify_c0_manifest,
)

R2_LOCK_SCHEMA = "change-harness/r2-lock/v0.1"


def load_r2_lock(path: Path) -> tuple[dict[str, Any] | None, list[str]]:
    if not path.is_file():
        return None, [f"R2 lock not found: {path}"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, [f"R2 lock is unreadable: {exc}"]
    if not isinstance(data, dict) or data.get("schema") != R2_LOCK_SCHEMA:
        return None, [f"R2 lock schema must be {R2_LOCK_SCHEMA}"]
    paths = data.get("paths")
    if not isinstance(paths, list) or not all(isinstance(item, str) for item in paths):
        return None, ["R2 lock paths must be a list of strings"]
    return data, []


def verify_split_locks(
    repo: Path,
    verify_signature: SignatureVerifier,
    *,
    expected_repo: str | None = None,
    expected_epoch: int | None = None,
    expected_policy_digest: str | None = None,
    expected_root_fingerprint: str | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    c0_lock = repo / "root" / "c0.lock"
    if not c0_lock.is_file():
        return {"mode": "legacy", "c0": None, "r2": None}, []
    manifest, errors = load_c0_manifest(c0_lock)
    if errors or manifest is None:
        return None, errors
    errors = verify_c0_manifest(
        manifest,
        repo,
        verify_signature,
        expected_repo=expected_repo,
        expected_epoch=expected_epoch,
        expected_policy_digest=expected_policy_digest,
        expected_root_fingerprint=expected_root_fingerprint,
    )
    if errors:
        return None, errors
    r2, errors = load_r2_lock(repo / "gate" / "r2.lock")
    if errors or r2 is None:
        return None, errors
    c0_paths = {entry["path"] for entry in manifest.get("c0_paths", [])}
    overlap = sorted(c0_paths & set(r2.get("paths", [])))
    if overlap:
        return None, [f"C0-C path present in R2 lock: {path}" for path in overlap]
    return {
        "mode": "split",
        "c0": manifest,
        "r2": r2,
        "c0_payload_digest": "sha256:" + __import__("hashlib").sha256(canonical_payload(manifest)).hexdigest(),
    }, []
