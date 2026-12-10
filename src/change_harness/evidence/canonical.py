"""Canonical JSON bytes and SHA-256 digests.

This module is the single pure home for the canonical serialization used by
policy, ledger, root approval, and verification. Keeping it below `verify`
breaks the import cycle without weakening the approval or ledger checks.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def digest(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()
