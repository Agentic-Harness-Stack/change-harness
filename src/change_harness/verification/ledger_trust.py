"""Root-pinned ledger event trust anchors from a root-signed trust policy.

The trust-policy document is expected to be verified by the caller (through the
root signature or :class:`change_harness.verification.trust_policy.TrustPolicy`)
before its ``ledger`` section is used. This module only validates the section
and the local public-key binding: the key file must live inside the deployment
root, match its pinned digest, and derive its key id from a 32-byte Ed25519
public key. A partial or malformed ledger section fails closed.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .ledger import parse_trusted_keys

LEDGER_TRUST_ROLE = "ledger"
_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_ALLOWED_FIELDS = frozenset({"public_key", "digest", "role", "key_id"})


class LedgerTrustError(ValueError):
    """The ledger trust anchor is missing, partial, or fails its pin."""


def _sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _key_path(root_dir: Path, value: object) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise LedgerTrustError("ledger trust anchor public_key is missing")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise LedgerTrustError("ledger trust anchor public_key must be a relative path")
    root = root_dir.resolve()
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        raise LedgerTrustError(
            "ledger trust anchor public_key escapes the deployment root"
        ) from None
    if not candidate.is_file():
        raise LedgerTrustError("ledger trust anchor public key is missing")
    return candidate


def _validate_public_key(text: str) -> tuple[str, str]:
    from ..root.root_custody import CustodyError, key_id_for_public_key

    compact = text.strip()
    if not compact:
        raise LedgerTrustError("ledger trust anchor public key is empty")
    upper = compact.upper()
    if "PRIVATE KEY" in upper or "BEGIN " in upper:
        raise LedgerTrustError("ledger trust anchor must not contain private key material")
    try:
        key_id = key_id_for_public_key(compact)
    except CustodyError as exc:
        raise LedgerTrustError(f"ledger trust anchor public key is invalid: {exc}") from None
    try:
        parse_trusted_keys([f"{key_id}={compact}"])
    except ValueError as exc:
        raise LedgerTrustError(f"ledger trust anchor public key is invalid: {exc}") from None
    return key_id, compact


def _other_section_digests(document: Mapping[str, Any]) -> set[str]:
    digests: set[str] = set()
    for name in ("evidence", "permit"):
        section = document.get(name)
        if isinstance(section, Mapping):
            digest = section.get("digest")
            if isinstance(digest, str) and digest:
                digests.add(digest)
    return digests


def ledger_trust_anchor_from_document(
    document: object,
    *,
    root_dir: Path | str,
    require: bool = False,
) -> dict[str, str]:
    """Return ``{key_id: public_key}`` from a verified policy document."""

    if not isinstance(document, Mapping):
        raise LedgerTrustError("trust policy document must be an object")
    if "ledger" not in document or document.get("ledger") is None:
        if require:
            raise LedgerTrustError("trust policy has no root-pinned ledger key")
        return {}
    section = document.get("ledger")
    if not isinstance(section, Mapping):
        raise LedgerTrustError("ledger trust anchor must be an object")
    unknown = set(section) - _ALLOWED_FIELDS
    if unknown:
        raise LedgerTrustError(
            "ledger trust anchor has unknown fields: "
            + ", ".join(sorted(str(field) for field in unknown))
        )
    missing = sorted(field for field in ("public_key", "digest", "role") if field not in section)
    if missing:
        raise LedgerTrustError(
            "ledger trust anchor is partial; missing: " + ", ".join(missing)
        )
    if section.get("role") != LEDGER_TRUST_ROLE:
        raise LedgerTrustError("ledger trust anchor role must be ledger")
    expected_digest = section.get("digest")
    if not isinstance(expected_digest, str) or _SHA256_RE.fullmatch(expected_digest) is None:
        raise LedgerTrustError("ledger trust anchor digest is malformed")
    if expected_digest in _other_section_digests(document):
        raise LedgerTrustError("ledger trust anchor must differ from evidence and permit keys")
    key_path = _key_path(Path(root_dir), section.get("public_key"))
    actual_digest = _sha256_file(key_path)
    if actual_digest != expected_digest:
        raise LedgerTrustError("ledger trust anchor digest does not match the public key file")
    try:
        raw = key_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise LedgerTrustError(f"ledger trust anchor public key is unreadable: {exc}") from None
    derived, public_key = _validate_public_key(raw)
    pinned_id = section.get("key_id")
    if pinned_id is not None:
        if not isinstance(pinned_id, str) or not pinned_id.strip():
            raise LedgerTrustError("ledger trust anchor key_id is malformed")
        if pinned_id != derived:
            raise LedgerTrustError("ledger trust anchor key_id does not match the public key")
    return {derived: public_key}


def ledger_trust_anchor_from_policy(
    policy_path: Path | str,
    *,
    root_dir: Path | str,
    require: bool = True,
) -> dict[str, str]:
    """Load a JSON trust-policy document and return its ledger anchor."""

    path = Path(policy_path)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LedgerTrustError(f"trust policy is unreadable: {exc}") from None
    return ledger_trust_anchor_from_document(
        document, root_dir=root_dir, require=require
    )


def resolve_ledger_trusted_keys(
    explicit: Iterable[str] = (),
    *,
    policy_path: Path | str | None = None,
    root_dir: Path | str | None = None,
    require_policy_anchor: bool = False,
) -> dict[str, str]:
    """Merge explicit ``KEY_ID=BASE64`` anchors with a policy ledger anchor."""

    if require_policy_anchor and policy_path is None:
        raise LedgerTrustError("a trust policy path is required")
    if policy_path is not None and root_dir is None:
        raise LedgerTrustError("root_dir is required with a trust policy")
    explicit_keys = parse_trusted_keys(list(explicit))
    policy_keys: dict[str, str] = {}
    if policy_path is not None:
        policy_keys = ledger_trust_anchor_from_policy(
            policy_path, root_dir=root_dir or ".", require=True
        )
    merged = dict(explicit_keys)
    for key_id, public_key in policy_keys.items():
        existing = merged.get(key_id)
        if existing is not None and existing != public_key:
            raise LedgerTrustError("ledger trust anchor conflicts with an explicit key")
        merged[key_id] = public_key
    return merged


__all__ = [
    "LEDGER_TRUST_ROLE",
    "LedgerTrustError",
    "ledger_trust_anchor_from_document",
    "ledger_trust_anchor_from_policy",
    "resolve_ledger_trusted_keys",
]
