#!/usr/bin/env python3
"""Build and verify an immutable publisher trust-policy pin (preview only).

The publisher trust boundary in :mod:`change_harness.verification.trust_policy` accepts a
root-signed policy plus a caller-pinned :class:`TrustPolicySource`. This tool
prepares that pin from a local policy file and verifies a candidate policy
against an existing pin. It is deliberately a preparation/review tool:

* :func:`build_pin` reads a policy file, validates its scope, epoch floor,
  validity window, keys, revocation list, and root anchor, and returns a frozen
  :class:`TrustPolicyPin`. The pin commits to the canonical policy bytes (the
  same bytes a root signer signs) and to the root public key/fingerprint,
  expected epoch, repository, and tenant. It never signs and never writes a pin.
* :func:`verify_pin` checks a pin against a policy: the pin's own canonical
  digest, the policy digest/source digest, repository/tenant scope, the pinned
  root key/fingerprint, the expected epoch and epoch floor, policy/key expiry,
  revocation, and one unambiguous active key. A root signature is verified when
  one is present (or required); an embedded policy/envelope key is never trusted
  unless it matches the pin. Private, secret, and path values are refused.
* :func:`build_rotation_pin`/:func:`verify_rotation_pin` preview a two-policy
  rotation/revocation batch. The rotation pin commits to the canonical digest
  of **both** the current and next policy (both are required) plus the
  deterministic rotation digest, root key/fingerprint, epoch transition,
  expiry, and added/revoked key ids. Verification fails closed on an epoch
  rollback or mismatch, reused/revoked key material, ambiguous active keys,
  missing overlap/extension, incomplete revocation, and private/secret/path
  values; both root signatures can be delegated to the trust-policy loader.

The CLI is preview-only: it prints the pin/verification JSON to stdout and
never writes a file. No network is used. Root signing, HSM/KMS custody, the
root-owned pin/allowlist update, and the rotation/revocation signing and
distribution step remain external operator obligations.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import hmac
import json
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# The tool is read-only; do not leave bytecode caches behind for its imports.
sys.dont_write_bytecode = True

try:
    from change_harness.verification.trust_policy import (
        TRUST_POLICY_SCHEMAS,
        TrustPolicyError,
        TrustPolicyKey,
        TrustPolicyRotation,
        TrustPolicyRotationState,
        TrustPolicySource,
        canonical_trust_policy_bytes,
        load_trust_policy,
        load_trust_policy_rotation,
        trust_policy_rotation_digest,
    )
except ModuleNotFoundError:  # pragma: no cover - source-tree fallback
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from change_harness.verification.trust_policy import (  # noqa: E402
        TRUST_POLICY_SCHEMAS,
        TrustPolicyError,
        TrustPolicyKey,
        TrustPolicyRotation,
        TrustPolicyRotationState,
        TrustPolicySource,
        canonical_trust_policy_bytes,
        load_trust_policy,
        load_trust_policy_rotation,
        trust_policy_rotation_digest,
    )

PIN_SCHEMA = "change-harness/trust-policy-pin/v0.1"
ROTATION_PIN_SCHEMA = "change-harness/trust-policy-rotation-pin/v0.1"

_TRUST_POLICY_SECTIONS = ("publisher", "gate", "signing")
_TRUST_KEY_FIELDS = {
    "public_key": ("public_key", "publicKey", "key"),
    "key_id": ("key_id", "keyid", "keyId"),
    "epoch": ("epoch",),
    "issued_at": ("issued_at", "issuedAt", "valid_from", "validFrom", "not_before"),
    "expires_at": (
        "expires_at",
        "expiresAt",
        "valid_until",
        "validUntil",
        "not_after",
    ),
    "revoked": ("revoked",),
    "repo": ("repo", "repository"),
    "tenant": ("tenant", "tenant_id"),
}
_ROOT_KEY_FIELDS = (
    "root_public_key",
    "rootPublicKey",
    "rootKey",
    "trusted_root",
)
_ROOT_KEY_ID_FIELDS = ("root_key_id", "rootKeyId", "root_keyid")
_ROOT_FINGERPRINT_FIELDS = (
    "root_fingerprint",
    "rootFingerprint",
    "root_key_fingerprint",
    "rootKeyFingerprint",
)
_SIGNATURE_FIELDS = (
    "root_signature",
    "rootSignature",
    "root_signature_envelope",
    "signature_envelope",
    "signature",
)
_KEY_FINGERPRINT_FIELDS = (
    "root_fingerprint",
    "rootFingerprint",
    "key_fingerprint",
    "keyFingerprint",
)

_REPO_RE = re.compile(r"^[^/\s]+/[^/\s]+$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_KEY_ID_RE = re.compile(r"^[^\s]{1,200}$")
_PRIVATE_KEY_VALUE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_BASE64_KEY_RE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")

_SECRET_KEY_TOKENS = (
    "privatekey",
    "secret",
    "password",
    "passwd",
    "credential",
    "apikey",
    "accesskey",
    "authorization",
    "cookie",
    "token",
)
_SECRET_VALUE_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{16,}"),
)
_POSIX_ABSOLUTE = re.compile(r"^/(?:[^/\s]+/)*[^/\s]*$")
_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
_PATH_TRAVERSAL = re.compile(r"(?:^|[\\/])\.\.(?:[\\/]|$)")
_PATHISH_KEY_TOKENS = ("path", "file", "dir", "log", "workflow")

_PIN_FIELDS = (
    "schema",
    "policy_digest",
    "source_digest",
    "root_public_key",
    "root_fingerprint",
    "expected_epoch",
    "repo",
    "tenant",
    "digest",
)
_PIN_HASH_FIELDS = tuple(name for name in _PIN_FIELDS if name != "digest")

_ROTATION_PIN_FIELDS = (
    "schema",
    "current_policy_digest",
    "next_policy_digest",
    "rotation_digest",
    "root_public_key",
    "root_fingerprint",
    "current_epoch",
    "next_epoch",
    "repo",
    "tenant",
    "expires_at",
    "added_key_ids",
    "revoked_key_ids",
    "current_source_digest",
    "next_source_digest",
    "digest",
)
_ROTATION_PIN_HASH_FIELDS = tuple(
    name for name in _ROTATION_PIN_FIELDS if name != "digest"
)

_UNSET = object()


class TrustPolicyPinError(TrustPolicyError):
    """A trust-policy pin cannot be built or verified; nothing was written."""


@dataclass(frozen=True)
class TrustPolicyPin:
    """An immutable, unsigned pin over a root-signed publisher trust policy.

    ``policy_digest`` is the SHA-256 digest of the canonical policy bytes (the
    exact bytes a root signer signs; embedded signature fields are removed).
    ``source_digest`` optionally pins the raw source bytes instead. ``digest``
    is the canonical digest of the pin record itself. The pin carries only
    public material and never a path or private key.
    """

    policy_digest: str
    root_public_key: str
    root_fingerprint: str
    expected_epoch: int
    repo: str
    tenant: str
    source_digest: str = ""
    schema: str = PIN_SCHEMA
    digest: str = ""

    def __post_init__(self) -> None:
        if self.schema != PIN_SCHEMA:
            raise TrustPolicyPinError("trust policy pin schema is not supported")
        policy_digest = _normalise_digest(self.policy_digest, "pin policy digest")
        root_public_key = _anchor_public_key(self.root_public_key)
        if root_public_key is None:
            raise TrustPolicyPinError("trust policy pin root public key is malformed")
        root_fingerprint = _normalise_fingerprint(self.root_fingerprint)
        if not root_fingerprint:
            raise TrustPolicyPinError("trust policy pin root fingerprint is malformed")
        if not _fingerprint_matches(root_public_key, root_fingerprint):
            raise TrustPolicyPinError(
                "trust policy pin root public key does not match the fingerprint"
            )
        if not _is_int(self.expected_epoch) or self.expected_epoch < 0:
            raise TrustPolicyPinError("trust policy pin expected epoch is malformed")
        if not _is_repo(self.repo):
            raise TrustPolicyPinError("trust policy pin repo is malformed")
        if not _is_id(self.tenant):
            raise TrustPolicyPinError("trust policy pin tenant is malformed")
        source_digest = (
            _normalise_digest(self.source_digest, "pin source digest")
            if self.source_digest
            else ""
        )
        digest = (
            _normalise_digest(self.digest, "pin digest") if self.digest else ""
        )
        object.__setattr__(self, "policy_digest", policy_digest)
        object.__setattr__(self, "root_public_key", root_public_key)
        object.__setattr__(self, "root_fingerprint", root_fingerprint)
        object.__setattr__(self, "source_digest", source_digest)
        object.__setattr__(self, "digest", digest)

    @property
    def pin_digest(self) -> str:
        """Alias for the canonical pin digest."""

        return self.digest

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": self.schema,
            "policy_digest": self.policy_digest,
            "source_digest": self.source_digest,
            "root_public_key": self.root_public_key,
            "root_fingerprint": self.root_fingerprint,
            "expected_epoch": self.expected_epoch,
            "repo": self.repo,
            "tenant": self.tenant,
            "digest": self.digest,
            "pin_digest": self.digest,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))

    def __getitem__(self, name: str) -> object:
        return self.to_dict()[name]

    def get(self, name: str, default: object = None) -> object:
        return self.to_dict().get(name, default)

    @classmethod
    def from_mapping(cls, value: object) -> TrustPolicyPin:
        if isinstance(value, cls):
            return value
        if isinstance(value, (str, bytes, bytearray)):
            try:
                value = json.loads(value)
            except (TypeError, ValueError):
                raise TrustPolicyPinError("trust policy pin is malformed") from None
        if not isinstance(value, Mapping):
            raise TrustPolicyPinError("trust policy pin is malformed")
        _reject_unsafe(value, "trust policy pin")
        unknown = sorted(
            str(name)
            for name in value
            if name not in _PIN_FIELDS and name != "pin_digest"
        )
        if unknown:
            raise TrustPolicyPinError("trust policy pin has unsupported fields")
        fields: dict[str, object] = {}
        for name in _PIN_FIELDS:
            if name in value:
                fields[name] = value[name]
        if "pin_digest" in value and "digest" not in value:
            fields["digest"] = value["pin_digest"]
        try:
            return cls(**fields)  # type: ignore[arg-type]
        except TypeError:
            raise TrustPolicyPinError("trust policy pin is malformed") from None


@dataclass(frozen=True)
class PinVerification:
    """The successful result of :func:`verify_pin` (public data only)."""

    pin_digest: str
    policy_digest: str
    root_fingerprint: str
    epoch: int
    epoch_floor: int
    repo: str
    tenant: str
    key_id: str
    expires_at: datetime
    signature_verified: bool
    revoked_key_ids: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return True

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": True,
            "pin_digest": self.pin_digest,
            "digest": self.pin_digest,
            "policy_digest": self.policy_digest,
            "root_fingerprint": self.root_fingerprint,
            "epoch": self.epoch,
            "epoch_floor": self.epoch_floor,
            "repo": self.repo,
            "tenant": self.tenant,
            "key_id": self.key_id,
            "expires_at": _isoformat(self.expires_at),
            "signature_verified": self.signature_verified,
            "revoked_key_ids": list(self.revoked_key_ids),
        }

    def __bool__(self) -> bool:
        return True

    def __getitem__(self, name: str) -> object:
        return self.to_dict()[name]

    def get(self, name: str, default: object = None) -> object:
        return self.to_dict().get(name, default)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class TrustPolicyRotationPin:
    """An immutable, unsigned preview pin over a two-policy rotation batch.

    Both the current and the next policy are bound by their canonical policy
    digests (signature fields removed), and the rotation batch is bound by its
    own canonical digest. The pin also records the epoch transition, the
    root key/fingerprint, repository/tenant scope, batch expiry, and the added
    and revoked key ids. It carries only public data and never a path or private
    key; it is not a signed or distributed artifact.
    """

    current_policy_digest: str
    next_policy_digest: str
    rotation_digest: str
    root_public_key: str
    root_fingerprint: str
    current_epoch: int
    next_epoch: int
    repo: str
    tenant: str
    expires_at: datetime
    added_key_ids: tuple[str, ...] = ()
    revoked_key_ids: tuple[str, ...] = ()
    current_source_digest: str = ""
    next_source_digest: str = ""
    schema: str = ROTATION_PIN_SCHEMA
    digest: str = ""

    def __post_init__(self) -> None:
        if self.schema != ROTATION_PIN_SCHEMA:
            raise TrustPolicyPinError(
                "trust policy rotation pin schema is not supported"
            )
        current_digest = _normalise_digest(
            self.current_policy_digest, "rotation pin current policy digest"
        )
        next_digest = _normalise_digest(
            self.next_policy_digest, "rotation pin next policy digest"
        )
        rotation_digest = _normalise_digest(
            self.rotation_digest, "rotation pin rotation digest"
        )
        root_public_key = _anchor_public_key(self.root_public_key)
        if root_public_key is None:
            raise TrustPolicyPinError(
                "trust policy rotation pin root public key is malformed"
            )
        root_fingerprint = _normalise_fingerprint(self.root_fingerprint)
        if not root_fingerprint:
            raise TrustPolicyPinError(
                "trust policy rotation pin root fingerprint is malformed"
            )
        if not _fingerprint_matches(root_public_key, root_fingerprint):
            raise TrustPolicyPinError(
                "trust policy rotation pin root public key does not match the fingerprint"
            )
        if not _is_int(self.current_epoch) or self.current_epoch < 0:
            raise TrustPolicyPinError(
                "trust policy rotation pin current epoch is malformed"
            )
        if not _is_int(self.next_epoch) or self.next_epoch < 0:
            raise TrustPolicyPinError(
                "trust policy rotation pin next epoch is malformed"
            )
        if self.next_epoch <= self.current_epoch:
            raise TrustPolicyPinError(
                "trust policy rotation pin next epoch must be greater than "
                "the current epoch"
            )
        if not _is_repo(self.repo):
            raise TrustPolicyPinError("trust policy rotation pin repo is malformed")
        if not _is_id(self.tenant):
            raise TrustPolicyPinError(
                "trust policy rotation pin tenant is malformed"
            )
        expires_at = _coerce_time(self.expires_at, "rotation pin expiry")
        added = _key_id_tuple(self.added_key_ids, "rotation pin added key ids")
        revoked = _key_id_tuple(
            self.revoked_key_ids, "rotation pin revoked key ids"
        )
        current_source = (
            _normalise_digest(
                self.current_source_digest, "rotation pin current source digest"
            )
            if self.current_source_digest
            else ""
        )
        next_source = (
            _normalise_digest(
                self.next_source_digest, "rotation pin next source digest"
            )
            if self.next_source_digest
            else ""
        )
        digest = (
            _normalise_digest(self.digest, "rotation pin digest")
            if self.digest
            else ""
        )
        object.__setattr__(self, "current_policy_digest", current_digest)
        object.__setattr__(self, "next_policy_digest", next_digest)
        object.__setattr__(self, "rotation_digest", rotation_digest)
        object.__setattr__(self, "root_public_key", root_public_key)
        object.__setattr__(self, "root_fingerprint", root_fingerprint)
        object.__setattr__(self, "expires_at", expires_at)
        object.__setattr__(self, "added_key_ids", added)
        object.__setattr__(self, "revoked_key_ids", revoked)
        object.__setattr__(self, "current_source_digest", current_source)
        object.__setattr__(self, "next_source_digest", next_source)
        object.__setattr__(self, "digest", digest)

    @property
    def pin_digest(self) -> str:
        return self.digest

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": self.schema,
            "current_policy_digest": self.current_policy_digest,
            "next_policy_digest": self.next_policy_digest,
            "rotation_digest": self.rotation_digest,
            "root_public_key": self.root_public_key,
            "root_fingerprint": self.root_fingerprint,
            "current_epoch": self.current_epoch,
            "next_epoch": self.next_epoch,
            "repo": self.repo,
            "tenant": self.tenant,
            "expires_at": _isoformat(self.expires_at),
            "added_key_ids": list(self.added_key_ids),
            "revoked_key_ids": list(self.revoked_key_ids),
            "current_source_digest": self.current_source_digest,
            "next_source_digest": self.next_source_digest,
            "digest": self.digest,
            "pin_digest": self.digest,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))

    def __getitem__(self, name: str) -> object:
        return self.to_dict()[name]

    def get(self, name: str, default: object = None) -> object:
        return self.to_dict().get(name, default)

    @classmethod
    def from_mapping(cls, value: object) -> TrustPolicyRotationPin:
        if isinstance(value, cls):
            return value
        if isinstance(value, (str, bytes, bytearray)):
            try:
                value = json.loads(value)
            except (TypeError, ValueError):
                raise TrustPolicyPinError(
                    "trust policy rotation pin is malformed"
                ) from None
        if not isinstance(value, Mapping):
            raise TrustPolicyPinError("trust policy rotation pin is malformed")
        _reject_unsafe(value, "trust policy rotation pin")
        unknown = sorted(
            str(name)
            for name in value
            if name not in _ROTATION_PIN_FIELDS and name != "pin_digest"
        )
        if unknown:
            raise TrustPolicyPinError(
                "trust policy rotation pin has unsupported fields"
            )
        fields: dict[str, object] = {}
        for name in _ROTATION_PIN_FIELDS:
            if name in value:
                fields[name] = value[name]
        if "pin_digest" in value and "digest" not in value:
            fields["digest"] = value["pin_digest"]
        for name in (
            "current_policy_digest",
            "next_policy_digest",
            "rotation_digest",
        ):
            if not fields.get(name):
                raise TrustPolicyPinError(
                    f"trust policy rotation pin {name} is missing"
                )
        try:
            return cls(**fields)  # type: ignore[arg-type]
        except TypeError:
            raise TrustPolicyPinError(
                "trust policy rotation pin is malformed"
            ) from None


@dataclass(frozen=True)
class RotationPinVerification:
    """The successful result of :func:`verify_rotation_pin` (public data only)."""

    pin_digest: str
    current_policy_digest: str
    next_policy_digest: str
    rotation_digest: str
    root_fingerprint: str
    current_epoch: int
    next_epoch: int
    repo: str
    tenant: str
    expires_at: datetime
    added_key_ids: tuple[str, ...] = ()
    revoked_key_ids: tuple[str, ...] = ()
    signature_verified: bool = False

    @property
    def ok(self) -> bool:
        return True

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": True,
            "rotation": True,
            "pin_digest": self.pin_digest,
            "digest": self.pin_digest,
            "current_policy_digest": self.current_policy_digest,
            "next_policy_digest": self.next_policy_digest,
            "rotation_digest": self.rotation_digest,
            "root_fingerprint": self.root_fingerprint,
            "current_epoch": self.current_epoch,
            "next_epoch": self.next_epoch,
            "repo": self.repo,
            "tenant": self.tenant,
            "expires_at": _isoformat(self.expires_at),
            "added_key_ids": list(self.added_key_ids),
            "revoked_key_ids": list(self.revoked_key_ids),
            "signature_verified": self.signature_verified,
        }

    def __bool__(self) -> bool:
        return True

    def __getitem__(self, name: str) -> object:
        return self.to_dict()[name]

    def get(self, name: str, default: object = None) -> object:
        return self.to_dict().get(name, default)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class _PolicyKey:
    public_key: str
    key_id: str
    epoch: int
    issued_at: datetime | None
    expires_at: datetime
    revoked: bool = False
    repo: str = ""
    tenant: str = ""


@dataclass(frozen=True)
class _PolicyFacts:
    keys: tuple[_PolicyKey, ...]
    epoch: int
    epoch_floor: int
    issued_at: datetime | None
    expires_at: datetime | None
    revoked_key_ids: frozenset[str]
    repo: str
    tenant: str


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_repo(value: object) -> bool:
    return isinstance(value, str) and _REPO_RE.fullmatch(value) is not None


def _is_id(value: object) -> bool:
    return isinstance(value, str) and _ID_RE.fullmatch(value) is not None


def _normalise_digest(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TrustPolicyPinError(f"{label} is malformed")
    text = value.strip()
    if text.lower().startswith("sha256:"):
        text = text[7:]
    if re.fullmatch(r"[0-9a-fA-F]{64}", text) is None:
        raise TrustPolicyPinError(f"{label} is malformed")
    return "sha256:" + text.lower()


def _normalise_fingerprint(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    text = value.strip()
    if text.lower().startswith("sha256:"):
        text = text[7:]
    if ":" in text:
        parts = text.split(":")
        if all(re.fullmatch(r"[0-9a-fA-F]{2}", part) for part in parts):
            text = "".join(parts)
    if re.fullmatch(r"[0-9a-fA-F]{64}", text) is None:
        return ""
    return text.lower()


def _fingerprint_matches(public_key: str, fingerprint: str) -> bool:
    text = public_key.strip()
    candidates = {hashlib.sha256(text.encode("utf-8")).hexdigest()}
    try:
        decoded = base64.b64decode(text, validate=True)
    except (TypeError, ValueError, binascii.Error):
        decoded = b""
    if len(decoded) >= 32:
        candidates.add(hashlib.sha256(decoded).hexdigest())
    return fingerprint in candidates


def _looks_like_base64_key(value: str) -> bool:
    text = value.strip()
    if not _BASE64_KEY_RE.fullmatch(text):
        return False
    try:
        decoded = base64.b64decode(text, validate=True)
    except (TypeError, ValueError, binascii.Error):
        return False
    return len(decoded) >= 32


def _anchor_public_key(value: object) -> str | None:
    if isinstance(value, bytes):
        try:
            text = value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    elif isinstance(value, str):
        text = value
    else:
        return None
    if not text.strip() or _PRIVATE_KEY_VALUE.search(text):
        return None
    if any(pattern.search(text) for pattern in _SECRET_VALUE_PATTERNS):
        return None
    pem_public = text.lstrip().startswith("-----BEGIN PUBLIC KEY-----")
    if not pem_public and not _looks_like_base64_key(text):
        if "/" in text or "\\" in text:
            return None
    if (_POSIX_ABSOLUTE.match(text) or _WINDOWS_ABSOLUTE.match(text)) and not (
        _looks_like_base64_key(text)
    ):
        return None
    if text.startswith("file://") or _PATH_TRAVERSAL.search(text):
        return None
    return text


def _normalise_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _secret_key(value: str) -> bool:
    normalised = _normalise_key(value)
    return any(token in normalised for token in _SECRET_KEY_TOKENS)


def _reject_unsafe(value: object, label: str) -> None:
    errors: set[str] = set()

    def walk(item: object, pathish: bool) -> None:
        if isinstance(item, Mapping):
            for key, child in item.items():
                key_text = key if isinstance(key, str) else ""
                if key_text and _secret_key(key_text):
                    errors.add(f"{label} contains a secret-bearing field")
                child_pathish = pathish or any(
                    token in _normalise_key(key_text)
                    for token in _PATHISH_KEY_TOKENS
                )
                walk(child, child_pathish)
            return
        if isinstance(item, (list, tuple, set, frozenset)):
            for child in item:
                walk(child, pathish)
            return
        if not isinstance(item, str):
            return
        for pattern in _SECRET_VALUE_PATTERNS:
            if pattern.search(item):
                errors.add(f"{label} contains secret material")
        if pathish or not _looks_like_base64_key(item):
            if _POSIX_ABSOLUTE.match(item) or _WINDOWS_ABSOLUTE.match(item):
                errors.add(f"{label} contains an absolute path")
            if item.startswith("file://"):
                errors.add(f"{label} contains an absolute path")
            if _PATH_TRAVERSAL.search(item):
                errors.add(f"{label} contains a path traversal")

    walk(value, False)
    if errors:
        raise TrustPolicyPinError(sorted(errors)[0])


def _canonical_json(value: object) -> bytes:
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        raise TrustPolicyPinError("trust policy pin is not canonical JSON") from None


def _digest_bytes(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def _isoformat(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(UTC)


def _coerce_now(value: object) -> datetime | None:
    if value is None:
        return datetime.now(UTC)
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            return None
        return value.astimezone(UTC)
    return _parse_timestamp(value)


def _pin_body(pin: TrustPolicyPin) -> dict[str, object]:
    return {name: getattr(pin, name) for name in _PIN_HASH_FIELDS}


def canonical_pin_digest(pin: TrustPolicyPin) -> str:
    """Return the canonical digest over every pin field except ``digest``."""

    return _digest_bytes(_canonical_json(_pin_body(pin)))


def _pin_with_digest(pin: TrustPolicyPin) -> TrustPolicyPin:
    return replace(pin, digest=canonical_pin_digest(pin))


def _verify_pin_digest(pin: TrustPolicyPin) -> None:
    if not pin.digest:
        raise TrustPolicyPinError("trust policy pin digest is missing")
    expected = canonical_pin_digest(pin)
    if not hmac.compare_digest(pin.digest, expected):
        raise TrustPolicyPinError("trust policy pin digest does not match the pin")


def _coerce_time(value: object, label: str) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise TrustPolicyPinError(f"trust policy {label} is malformed")
        return value.astimezone(UTC)
    parsed = _parse_timestamp(value)
    if parsed is None:
        raise TrustPolicyPinError(f"trust policy {label} is malformed")
    return parsed


def _key_id_tuple(value: object, label: str) -> tuple[str, ...]:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(
        value, Iterable
    ):
        raise TrustPolicyPinError(f"trust policy {label} are malformed")
    items = tuple(value)
    if not all(
        isinstance(item, str) and _KEY_ID_RE.fullmatch(item) for item in items
    ):
        raise TrustPolicyPinError(f"trust policy {label} are malformed")
    if len(set(items)) != len(items):
        raise TrustPolicyPinError(f"trust policy {label} have duplicates")
    return tuple(sorted(items))


def _rotation_pin_body(pin: TrustPolicyRotationPin) -> dict[str, object]:
    return {
        "schema": pin.schema,
        "current_policy_digest": pin.current_policy_digest,
        "next_policy_digest": pin.next_policy_digest,
        "rotation_digest": pin.rotation_digest,
        "root_public_key": pin.root_public_key,
        "root_fingerprint": pin.root_fingerprint,
        "current_epoch": pin.current_epoch,
        "next_epoch": pin.next_epoch,
        "repo": pin.repo,
        "tenant": pin.tenant,
        "expires_at": _isoformat(pin.expires_at),
        "added_key_ids": list(pin.added_key_ids),
        "revoked_key_ids": list(pin.revoked_key_ids),
        "current_source_digest": pin.current_source_digest,
        "next_source_digest": pin.next_source_digest,
    }


def canonical_rotation_pin_digest(pin: TrustPolicyRotationPin) -> str:
    """Return the canonical digest over every rotation pin field but ``digest``."""

    return _digest_bytes(_canonical_json(_rotation_pin_body(pin)))


def _rotation_pin_with_digest(
    pin: TrustPolicyRotationPin,
) -> TrustPolicyRotationPin:
    return replace(pin, digest=canonical_rotation_pin_digest(pin))


def _verify_rotation_pin_digest(pin: TrustPolicyRotationPin) -> None:
    if not pin.digest:
        raise TrustPolicyPinError("trust policy rotation pin digest is missing")
    expected = canonical_rotation_pin_digest(pin)
    if not hmac.compare_digest(pin.digest, expected):
        raise TrustPolicyPinError(
            "trust policy rotation pin digest does not match the pin"
        )


def _coerce_rotation_pin(value: object) -> TrustPolicyRotationPin:
    if isinstance(value, TrustPolicyRotationPin):
        return value
    return TrustPolicyRotationPin.from_mapping(value)


def _coerce_pin(value: object) -> TrustPolicyPin:
    if isinstance(value, TrustPolicyPin):
        return value
    return TrustPolicyPin.from_mapping(value)


def _read_policy_bytes(policy_path: object) -> bytes:
    if not isinstance(policy_path, (str, Path)):
        raise TrustPolicyPinError("trust policy path is malformed")
    path = Path(policy_path)
    try:
        if not path.is_file():
            raise TrustPolicyPinError("trust policy file cannot be read")
        return path.read_bytes()
    except OSError:
        raise TrustPolicyPinError("trust policy file cannot be read") from None


def _decode_policy(raw: bytes) -> Mapping[str, Any]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise TrustPolicyPinError("trust policy is not valid UTF-8") from None
    try:
        document = json.loads(text)
    except ValueError:
        raise TrustPolicyPinError("trust policy is not valid JSON") from None
    if not isinstance(document, Mapping):
        raise TrustPolicyPinError("trust policy must be a JSON object")
    return document


def _coerce_policy(value: object) -> tuple[Mapping[str, Any], bytes | None]:
    if isinstance(value, Mapping):
        return value, None
    if hasattr(value, "document"):
        document = getattr(value, "document", None)
        if isinstance(document, Mapping):
            return document, None
    if isinstance(value, (bytes, bytearray)):
        raw = bytes(value)
        return _decode_policy(raw), raw
    if isinstance(value, Path):
        raw = _read_policy_bytes(value)
        return _decode_policy(raw), raw
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("{"):
            raw = value.encode("utf-8")
            return _decode_policy(raw), raw
        raw = _read_policy_bytes(value)
        return _decode_policy(raw), raw
    raise TrustPolicyPinError("trust policy is missing or malformed")


def _trust_field(mapping: Mapping[str, Any], name: str) -> object:
    for alias in _TRUST_KEY_FIELDS[name]:
        if alias in mapping:
            return mapping[alias]
    return _UNSET


def _first_text(mapping: Mapping[str, Any], names: Iterable[str]) -> str:
    for name in names:
        value = mapping.get(name)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _first_time(mapping: Mapping[str, Any], names: Iterable[str]) -> datetime | None:
    for name in names:
        if name not in mapping:
            continue
        value = mapping.get(name)
        if value is None:
            continue
        parsed = _parse_timestamp(value)
        if parsed is None:
            raise TrustPolicyPinError(f"trust policy {name} is malformed")
        return parsed
    return None


def _policy_view(document: Mapping[str, Any]) -> Mapping[str, Any]:
    for name in _TRUST_POLICY_SECTIONS:
        section = document.get(name)
        if isinstance(section, Mapping) and (
            "keys" in section or _trust_field(section, "public_key") is not _UNSET
        ):
            merged = {
                key: value for key, value in document.items() if key != name
            }
            merged.update(section)
            return merged
    return document


def _policy_floor(view: Mapping[str, Any]) -> int:
    value: object = _UNSET
    for name in ("epoch_floor", "minimum_epoch", "min_epoch", "epochFloor"):
        if name in view:
            value = view[name]
            break
    revocation = view.get("revocation")
    if value is _UNSET and isinstance(revocation, Mapping):
        for name in ("epoch_floor", "minimum_epoch", "min_epoch"):
            if name in revocation:
                value = revocation[name]
                break
    if value is _UNSET:
        return 0
    if not _is_int(value) or value < 0:  # type: ignore[operator]
        raise TrustPolicyPinError("trust policy epoch floor is malformed")
    return value  # type: ignore[return-value]


def _policy_revoked(view: Mapping[str, Any]) -> frozenset[str]:
    candidates: list[object] = []
    for name in ("revoked_key_ids", "revoked_keys", "revoked"):
        if name in view:
            candidates.append(view[name])
    revocation = view.get("revocation")
    if isinstance(revocation, Mapping):
        for name in ("revoked_key_ids", "revoked_keys", "revoked"):
            if name in revocation:
                candidates.append(revocation[name])
    revoked: set[str] = set()
    for candidate in candidates:
        if isinstance(candidate, Mapping):
            candidate = list(candidate)
        if not isinstance(candidate, (list, tuple, set, frozenset)):
            raise TrustPolicyPinError("trust policy revocation list is malformed")
        for entry in candidate:
            if isinstance(entry, str) and entry.strip():
                revoked.add(entry)
            elif isinstance(entry, Mapping):
                key_id = entry.get("key_id", entry.get("keyid"))
                if not isinstance(key_id, str) or not key_id.strip():
                    raise TrustPolicyPinError(
                        "trust policy revocation entry is malformed"
                    )
                revoked.add(key_id)
            else:
                raise TrustPolicyPinError("trust policy revocation entry is malformed")
    return frozenset(revoked)


def _scope_value(
    view: Mapping[str, Any],
    name: str,
    validator: Callable[[object], bool],
    label: str,
) -> str:
    raw = _trust_field(view, name)
    if raw is _UNSET or raw is None:
        return ""
    if not isinstance(raw, str) or (raw and not validator(raw)):
        raise TrustPolicyPinError(f"{label} is malformed")
    return raw


def _key_scope(
    entry: Mapping[str, Any],
    view: Mapping[str, Any],
    name: str,
    validator: Callable[[object], bool],
    label: str,
) -> str:
    raw = _trust_field(entry, name)
    value = view.get(name, "") if raw is _UNSET else raw
    if value is None:
        return ""
    if not isinstance(value, str) or (value and not validator(value)):
        raise TrustPolicyPinError(f"{label} is malformed")
    return value


def _derived_key_id(public_key: str) -> str:
    try:
        from change_harness.root_custody import key_id_for_public_key

        return key_id_for_public_key(public_key)
    except Exception:
        return ""


def _parse_key_time(value: object, name: str) -> datetime:
    parsed = _parse_timestamp(value)
    if parsed is None:
        raise TrustPolicyPinError(f"{name} is malformed")
    return parsed


def _parse_policy_keys(
    view: Mapping[str, Any],
    *,
    revoked_ids: frozenset[str],
    policy_issued: datetime | None,
    policy_expires: datetime | None,
    default_epoch: int,
) -> tuple[_PolicyKey, ...]:
    raw = view.get("keys")
    if raw is None:
        if _trust_field(view, "public_key") is not _UNSET:
            entries: list[Mapping[str, Any]] = [view]
        else:
            raise TrustPolicyPinError("trust policy has no publisher keys")
    elif not isinstance(raw, (list, tuple)):
        raise TrustPolicyPinError("trust policy keys are malformed")
    elif not raw:
        raise TrustPolicyPinError("trust policy has no publisher keys")
    else:
        entries = []
        for entry in raw:
            if not isinstance(entry, Mapping):
                raise TrustPolicyPinError("trust policy key entry is malformed")
            entries.append(entry)

    keys: list[_PolicyKey] = []
    for entry in entries:
        public_key = _anchor_public_key(_trust_field(entry, "public_key"))
        if public_key is None:
            raise TrustPolicyPinError("trust anchor public key is missing or malformed")

        raw_key_id = _trust_field(entry, "key_id")
        if raw_key_id is _UNSET:
            key_id = _derived_key_id(public_key)
        elif isinstance(raw_key_id, str) and _KEY_ID_RE.fullmatch(raw_key_id):
            key_id = raw_key_id
        else:
            raise TrustPolicyPinError("trust anchor key_id is malformed")
        if not key_id:
            raise TrustPolicyPinError("trust anchor key_id is missing")

        raw_epoch = _trust_field(entry, "epoch")
        epoch = default_epoch if raw_epoch is _UNSET else raw_epoch
        if not _is_int(epoch) or epoch < 0:  # type: ignore[operator]
            raise TrustPolicyPinError("trust anchor epoch is malformed")

        raw_issued = _trust_field(entry, "issued_at")
        issued_at = (
            policy_issued
            if raw_issued is _UNSET or raw_issued is None
            else _parse_key_time(raw_issued, "trust anchor issued_at")
        )
        raw_expires = _trust_field(entry, "expires_at")
        expires_at = (
            policy_expires
            if raw_expires is _UNSET or raw_expires is None
            else _parse_key_time(raw_expires, "trust anchor valid_until")
        )
        if expires_at is None:
            raise TrustPolicyPinError("trust anchor valid_until is missing")
        if policy_expires is not None and expires_at > policy_expires:
            expires_at = policy_expires
        if issued_at is not None and issued_at >= expires_at:
            raise TrustPolicyPinError("trust anchor validity window is inverted")

        raw_revoked = _trust_field(entry, "revoked")
        if raw_revoked is _UNSET:
            revoked = key_id in revoked_ids
        elif isinstance(raw_revoked, bool):
            revoked = raw_revoked or key_id in revoked_ids
        else:
            raise TrustPolicyPinError("trust anchor revoked flag is malformed")

        repo = _key_scope(entry, view, "repo", _is_repo, "trust anchor repo")
        tenant = _key_scope(entry, view, "tenant", _is_id, "trust anchor tenant")

        keys.append(
            _PolicyKey(
                public_key=public_key,
                key_id=key_id,
                epoch=epoch,  # type: ignore[arg-type]
                issued_at=issued_at,
                expires_at=expires_at,
                revoked=revoked,
                repo=repo,
                tenant=tenant,
            )
        )
    return tuple(keys)


def _reject_duplicate_keys(keys: tuple[_PolicyKey, ...]) -> None:
    key_ids = [key.key_id for key in keys]
    if len(set(key_ids)) != len(key_ids):
        raise TrustPolicyPinError("trust policy has duplicate publisher key ids")
    public_keys = [key.public_key for key in keys]
    if len(set(public_keys)) != len(public_keys):
        raise TrustPolicyPinError("trust policy has duplicate publisher public keys")


def _policy_facts(document: Mapping[str, Any]) -> _PolicyFacts:
    schema = document.get("schema")
    if not isinstance(schema, str) or schema not in TRUST_POLICY_SCHEMAS:
        raise TrustPolicyPinError("trust policy schema is not supported")
    view = _policy_view(document)
    floor = _policy_floor(view)
    raw_epoch = view.get("epoch")
    if not _is_int(raw_epoch) or raw_epoch < 0:  # type: ignore[operator]
        raise TrustPolicyPinError("trust policy epoch is malformed")
    epoch = raw_epoch
    revoked = _policy_revoked(view)
    issued_at = _first_time(
        view, ("issued_at", "issuedAt", "valid_from", "validFrom", "not_before")
    )
    expires_at = _first_time(
        view,
        ("expires_at", "expiresAt", "valid_until", "validUntil", "not_after"),
    )
    repo = _scope_value(view, "repo", _is_repo, "trust policy repo")
    tenant = _scope_value(view, "tenant", _is_id, "trust policy tenant")
    keys = _parse_policy_keys(
        view,
        revoked_ids=revoked,
        policy_issued=issued_at,
        policy_expires=expires_at,
        default_epoch=epoch,  # type: ignore[arg-type]
    )
    _reject_duplicate_keys(keys)
    return _PolicyFacts(
        keys=keys,
        epoch=epoch,  # type: ignore[arg-type]
        epoch_floor=floor,
        issued_at=issued_at,
        expires_at=expires_at,
        revoked_key_ids=revoked,
        repo=repo,
        tenant=tenant,
    )


def _validate_policy_facts(
    facts: _PolicyFacts,
    *,
    expected_epoch: int | None,
    repo: str,
    tenant: str,
    now: datetime | None,
    require_expiry: bool,
) -> None:
    if expected_epoch is not None:
        if facts.epoch < expected_epoch:
            raise TrustPolicyPinError("trust policy epoch is stale")
        if facts.epoch > expected_epoch:
            raise TrustPolicyPinError(
                "trust policy epoch does not match the expected epoch"
            )
    if facts.epoch < facts.epoch_floor:
        raise TrustPolicyPinError("trust policy epoch is below the epoch floor")
    if repo and facts.repo and facts.repo != repo:
        raise TrustPolicyPinError("trust policy repo does not match the pin")
    if tenant and facts.tenant and facts.tenant != tenant:
        raise TrustPolicyPinError("trust policy tenant does not match the pin")
    if facts.repo and not repo:
        raise TrustPolicyPinError("trust policy repo requires a pin repo")
    if facts.tenant and not tenant:
        raise TrustPolicyPinError("trust policy tenant requires a pin tenant")
    if require_expiry and facts.expires_at is None:
        raise TrustPolicyPinError("trust policy requires a bounded policy expiry")
    if (
        facts.issued_at is not None
        and facts.expires_at is not None
        and facts.expires_at <= facts.issued_at
    ):
        raise TrustPolicyPinError("trust policy validity window is inverted")
    if now is not None:
        if facts.issued_at is not None and now < facts.issued_at:
            raise TrustPolicyPinError("trust policy is not yet valid")
        if facts.expires_at is not None and now >= facts.expires_at:
            raise TrustPolicyPinError("trust policy is expired")


def _key_reason(
    key: _PolicyKey,
    policy_epoch: int,
    floor: int,
    current: datetime,
    repo: str,
    tenant: str,
) -> str | None:
    if key.revoked:
        return "trust anchor key is revoked"
    if key.epoch < floor:
        return "trust anchor epoch is below the epoch floor"
    if key.epoch < policy_epoch:
        return "trust anchor epoch is stale"
    if key.issued_at is not None and current < key.issued_at:
        return "trust anchor is not yet valid"
    if current >= key.expires_at:
        return "trust anchor is expired"
    if key.repo and key.repo != repo:
        return "trust anchor repo does not match the event"
    if key.tenant and key.tenant != tenant:
        return "trust anchor tenant does not match the event"
    return None


def _select_policy_key(
    facts: _PolicyFacts,
    *,
    key_id: str,
    now: datetime,
    repo: str,
    tenant: str,
) -> _PolicyKey:
    if key_id:
        matches = [key for key in facts.keys if key.key_id == key_id]
        if not matches:
            raise TrustPolicyPinError("trust policy has no matching publisher key")
        reason = _key_reason(
            matches[0], facts.epoch, facts.epoch_floor, now, repo, tenant
        )
        if reason is not None:
            raise TrustPolicyPinError(reason)
        return matches[0]

    reasons = [
        _key_reason(key, facts.epoch, facts.epoch_floor, now, repo, tenant)
        for key in facts.keys
    ]
    active = [key for key, reason in zip(facts.keys, reasons) if reason is None]
    if len(active) > 1:
        raise TrustPolicyPinError(
            "trust policy has multiple active keys; selection is ambiguous"
        )
    if not active:
        if len(facts.keys) == 1:
            raise TrustPolicyPinError(reasons[0] or "trust anchor is unusable")
        raise TrustPolicyPinError("trust policy has no active keys")
    return active[0]


def _rotation_state_from_facts(facts: _PolicyFacts) -> TrustPolicyRotationState:
    keys = tuple(
        TrustPolicyKey(
            public_key=key.public_key,
            key_id=key.key_id,
            epoch=key.epoch,
            issued_at=key.issued_at,
            expires_at=key.expires_at,
            revoked=key.revoked,
            repo=key.repo,
            tenant=key.tenant,
        )
        for key in facts.keys
    )
    return TrustPolicyRotationState(
        epoch=facts.epoch,
        epoch_floor=facts.epoch_floor,
        keys=keys,
        revoked_key_ids=facts.revoked_key_ids,
        repo=facts.repo,
        tenant=facts.tenant,
        issued_at=facts.issued_at,
        expires_at=facts.expires_at,
    )


def _derive_rotation(
    current: _PolicyFacts,
    next_policy: _PolicyFacts,
    *,
    repo: str,
    tenant: str,
) -> TrustPolicyRotation:
    current_state = _rotation_state_from_facts(current)
    next_state = _rotation_state_from_facts(next_policy)
    current_by_id = {key.key_id: key for key in current_state.keys}
    next_ids = {key.key_id for key in next_state.keys}
    added = [
        key
        for key in next_state.keys
        if key.key_id not in current_by_id
        and key.public_key not in {item.public_key for item in current_state.keys}
    ]
    revoked = set(next_state.revoked_key_ids) - set(current_state.revoked_key_ids)
    for key in current_state.keys:
        if key.key_id not in next_ids:
            revoked.add(key.key_id)
    if next_state.expires_at is None:
        raise TrustPolicyPinError(
            "trust policy rotation next policy requires a bounded expiry"
        )
    return TrustPolicyRotation.build(
        current_epoch=current.epoch,
        next_epoch=next_policy.epoch,
        added_keys=added,
        revoked_key_ids=revoked,
        issued_at=next_state.issued_at,
        expires_at=next_state.expires_at,
        repo=repo,
        tenant=tenant,
    )


def _embedded_root_values(
    document: Mapping[str, Any],
) -> tuple[list[object], list[object]]:
    keys: list[object] = []
    fingerprints: list[object] = []
    for name in _ROOT_KEY_FIELDS:
        value = document.get(name)
        if isinstance(value, Mapping):
            value = value.get("public_key", value.get("key"))
        if isinstance(value, str) and value.strip():
            keys.append(value)
    root = document.get("root")
    if isinstance(root, Mapping):
        for name in ("public_key", "key"):
            value = root.get(name)
            if isinstance(value, str) and value.strip():
                keys.append(value)
        for name in ("fingerprint", "root_fingerprint"):
            value = root.get(name)
            if isinstance(value, str) and value.strip():
                fingerprints.append(value)
    for name in _ROOT_FINGERPRINT_FIELDS:
        value = document.get(name)
        if isinstance(value, str) and value.strip():
            fingerprints.append(value)
    for name in _SIGNATURE_FIELDS:
        envelope = document.get(name)
        if not isinstance(envelope, Mapping):
            continue
        for key_name in ("public_key", "root_public_key", "publicKey"):
            value = envelope.get(key_name)
            if isinstance(value, str) and value.strip():
                keys.append(value)
        for fp_name in _KEY_FINGERPRINT_FIELDS:
            value = envelope.get(fp_name)
            if isinstance(value, str) and value.strip():
                fingerprints.append(value)
    return keys, fingerprints


def _check_embedded_root(
    document: Mapping[str, Any], root_public_key: str, root_fingerprint: str
) -> None:
    keys, fingerprints = _embedded_root_values(document)
    for value in keys:
        candidate = _anchor_public_key(value)
        if candidate is None:
            raise TrustPolicyPinError("trust policy root public key is malformed")
        if candidate != root_public_key:
            raise TrustPolicyPinError(
                "trust policy root public key does not match the pin"
            )
    for value in fingerprints:
        candidate = _normalise_fingerprint(value)
        if not candidate:
            raise TrustPolicyPinError("trust policy root fingerprint is malformed")
        if candidate != root_fingerprint:
            raise TrustPolicyPinError(
                "trust policy root fingerprint does not match the pin"
            )


def build_pin(
    policy_path: object,
    *,
    root_public_key: object,
    root_fingerprint: object,
    expected_epoch: int,
    repo: str,
    tenant: str,
    source_digest: str = "",
) -> TrustPolicyPin:
    """Build an immutable pin for one local policy file without signing it.

    ``root_public_key``/``root_fingerprint`` are the caller's root anchor and
    must identify the same key. ``expected_epoch`` must equal the policy epoch.
    ``repo``/``tenant`` scope the pin and must not conflict with the policy.
    ``source_digest`` may pin the raw policy file bytes (or the canonical policy
    digest); an empty value records the raw source digest. Nothing is written.
    """

    anchor = _anchor_public_key(root_public_key)
    if anchor is None:
        raise TrustPolicyPinError("trust policy pin root public key is malformed")
    fingerprint = _normalise_fingerprint(root_fingerprint)
    if not fingerprint:
        raise TrustPolicyPinError("trust policy pin root fingerprint is malformed")
    if not _fingerprint_matches(anchor, fingerprint):
        raise TrustPolicyPinError(
            "trust policy pin root public key does not match the fingerprint"
        )
    if not _is_int(expected_epoch) or expected_epoch < 0:
        raise TrustPolicyPinError("trust policy pin expected epoch is malformed")
    if not _is_repo(repo):
        raise TrustPolicyPinError("trust policy pin repo is malformed")
    if not _is_id(tenant):
        raise TrustPolicyPinError("trust policy pin tenant is malformed")

    raw = _read_policy_bytes(policy_path)
    document = _decode_policy(raw)
    _reject_unsafe(document, "trust policy")
    _check_embedded_root(document, anchor, fingerprint)
    facts = _policy_facts(document)
    _validate_policy_facts(
        facts,
        expected_epoch=expected_epoch,
        repo=repo,
        tenant=tenant,
        now=None,
        require_expiry=True,
    )

    policy_digest = _digest_bytes(canonical_trust_policy_bytes(document))
    raw_digest = _digest_bytes(raw)
    if source_digest:
        source = _normalise_digest(source_digest, "pin source digest")
        if source not in {policy_digest, raw_digest}:
            raise TrustPolicyPinError(
                "pin source digest does not match the policy document"
            )
    else:
        source = raw_digest

    pin = TrustPolicyPin(
        policy_digest=policy_digest,
        source_digest=source,
        root_public_key=anchor,
        root_fingerprint=fingerprint,
        expected_epoch=expected_epoch,
        repo=repo,
        tenant=tenant,
    )
    return _pin_with_digest(pin)


def verify_pin(
    pin: object,
    policy: object,
    *,
    now: datetime | str | None = None,
    repo: str = "",
    tenant: str = "",
    key_id: str = "",
    verifier: object = None,
    require_signature: bool = False,
) -> PinVerification:
    """Verify a policy against an immutable pin, failing closed on any gap.

    The pin's own canonical digest, the policy digest/source digest,
    repository/tenant scope, embedded root anchor, expected epoch, epoch floor,
    policy/key expiry, revocation set, and exactly one active key are checked.
    With ``require_signature=True`` (or an injected ``verifier``) the root
    signature is also verified and the policy root key must match the pin; an
    embedded key is never trusted on its own. The default structural check
    binds the policy content through the pin digest and reports
    ``signature_verified: false``; cryptographic root verification and the root
    ceremony remain separate, explicit steps.
    """

    pin_obj = _coerce_pin(pin)
    _verify_pin_digest(pin_obj)
    document, raw = _coerce_policy(policy)
    _reject_unsafe(document, "trust policy")
    _check_embedded_root(
        document, pin_obj.root_public_key, pin_obj.root_fingerprint
    )

    current = _coerce_now(now)
    if current is None:
        raise TrustPolicyPinError("evaluation time is malformed")
    event_repo = repo or pin_obj.repo
    event_tenant = tenant or pin_obj.tenant
    if not _is_repo(event_repo):
        raise TrustPolicyPinError("trust policy pin repo is malformed")
    if not _is_id(event_tenant):
        raise TrustPolicyPinError("trust policy pin tenant is malformed")
    if pin_obj.repo != event_repo:
        raise TrustPolicyPinError("trust policy pin repo does not match the event")
    if pin_obj.tenant != event_tenant:
        raise TrustPolicyPinError("trust policy pin tenant does not match the event")

    facts = _policy_facts(document)
    _validate_policy_facts(
        facts,
        expected_epoch=pin_obj.expected_epoch,
        repo=event_repo,
        tenant=event_tenant,
        now=current,
        require_expiry=True,
    )

    policy_digest = _digest_bytes(canonical_trust_policy_bytes(document))
    if not hmac.compare_digest(policy_digest, pin_obj.policy_digest):
        raise TrustPolicyPinError(
            "trust policy pin policy digest does not match the policy document"
        )
    if pin_obj.source_digest and raw is not None:
        candidates = {policy_digest, _digest_bytes(raw)}
        if pin_obj.source_digest not in candidates:
            raise TrustPolicyPinError(
                "trust policy pin source digest does not match the policy document"
            )

    signature_verified = False
    if require_signature or verifier is not None:
        source = TrustPolicySource(
            reference=f"trust-policy-pin://{pin_obj.policy_digest}",
            repo=event_repo,
            tenant=event_tenant,
            digest=pin_obj.policy_digest,
            root_public_key=pin_obj.root_public_key,
            root_fingerprint=pin_obj.root_fingerprint,
            epoch=pin_obj.expected_epoch,
        )
        try:
            trusted = load_trust_policy(
                document,
                verifier=verifier,
                root_public_key=pin_obj.root_public_key,
                now=current,
                repo=event_repo,
                tenant=event_tenant,
                expected_epoch=pin_obj.expected_epoch,
                source=source,
            )
            selected = trusted.select(
                key_id=key_id,
                repo=event_repo,
                tenant=event_tenant,
                now=current,
            )
        except TrustPolicyError as exc:
            raise TrustPolicyPinError(str(exc)) from None
        facts = _policy_facts(document)
        signature_verified = True
    else:
        selected = _select_policy_key(
            facts,
            key_id=key_id,
            now=current,
            repo=event_repo,
            tenant=event_tenant,
        )

    if facts.expires_at is None:
        raise TrustPolicyPinError("trust policy requires a bounded policy expiry")

    return PinVerification(
        pin_digest=pin_obj.digest,
        policy_digest=policy_digest,
        root_fingerprint=pin_obj.root_fingerprint,
        epoch=facts.epoch,
        epoch_floor=facts.epoch_floor,
        repo=pin_obj.repo,
        tenant=pin_obj.tenant,
        key_id=selected.key_id,
        expires_at=facts.expires_at,
        signature_verified=signature_verified,
        revoked_key_ids=tuple(sorted(facts.revoked_key_ids)),
    )


def build_rotation_pin(
    current_policy_path: object,
    next_policy_path: object,
    *,
    root_public_key: object,
    root_fingerprint: object,
    repo: str,
    tenant: str,
    rotation: object = None,
    now: datetime | str | None = None,
    expected_current_epoch: int | None = None,
    expected_next_epoch: int | None = None,
    current_policy_digest: str = "",
    next_policy_digest: str = "",
) -> TrustPolicyRotationPin:
    """Build an immutable preview pin for a two-policy rotation batch.

    Both policy files are read and structurally validated, the rotation batch
    is checked against them, and the pin commits to the canonical digest of
    each policy plus the canonical rotation digest. ``current_policy_digest`` /
    ``next_policy_digest``, when supplied, are caller expectations that must
    match. Nothing is signed, written, or fetched; the root-owned distribution
    and HSM ceremony remain external.
    """

    anchor = _anchor_public_key(root_public_key)
    if anchor is None:
        raise TrustPolicyPinError("trust policy pin root public key is malformed")
    fingerprint = _normalise_fingerprint(root_fingerprint)
    if not fingerprint:
        raise TrustPolicyPinError("trust policy pin root fingerprint is malformed")
    if not _fingerprint_matches(anchor, fingerprint):
        raise TrustPolicyPinError(
            "trust policy pin root public key does not match the fingerprint"
        )
    if expected_current_epoch is not None and (
        not _is_int(expected_current_epoch) or expected_current_epoch < 0
    ):
        raise TrustPolicyPinError(
            "trust policy rotation current epoch is malformed"
        )
    if expected_next_epoch is not None and (
        not _is_int(expected_next_epoch) or expected_next_epoch < 0
    ):
        raise TrustPolicyPinError("trust policy rotation next epoch is malformed")
    if not _is_repo(repo):
        raise TrustPolicyPinError("trust policy pin repo is malformed")
    if not _is_id(tenant):
        raise TrustPolicyPinError("trust policy pin tenant is malformed")
    current_time = _coerce_now(now)
    if current_time is None:
        raise TrustPolicyPinError("evaluation time is malformed")

    raw_current = _read_policy_bytes(current_policy_path)
    raw_next = _read_policy_bytes(next_policy_path)
    current_document = _decode_policy(raw_current)
    next_document = _decode_policy(raw_next)
    _reject_unsafe(current_document, "trust policy")
    _reject_unsafe(next_document, "trust policy")
    _check_embedded_root(current_document, anchor, fingerprint)
    _check_embedded_root(next_document, anchor, fingerprint)

    current_facts = _policy_facts(current_document)
    next_facts = _policy_facts(next_document)
    _validate_policy_facts(
        current_facts,
        expected_epoch=expected_current_epoch,
        repo=repo,
        tenant=tenant,
        now=current_time,
        require_expiry=True,
    )
    _validate_policy_facts(
        next_facts,
        expected_epoch=expected_next_epoch,
        repo=repo,
        tenant=tenant,
        now=None,
        require_expiry=True,
    )

    current_state = _rotation_state_from_facts(current_facts)
    next_state = _rotation_state_from_facts(next_facts)
    if rotation is not None:
        try:
            rotation_obj = load_trust_policy_rotation(rotation)
        except TrustPolicyError as exc:
            raise TrustPolicyPinError(str(exc)) from None
    else:
        try:
            rotation_obj = _derive_rotation(
                current_facts, next_facts, repo=repo, tenant=tenant
            )
        except TrustPolicyError as exc:
            raise TrustPolicyPinError(str(exc)) from None
    try:
        rotation_obj.validate(
            current=current_state, next_policy=next_state, now=current_time
        )
    except TrustPolicyError as exc:
        raise TrustPolicyPinError(str(exc)) from None

    computed_current = _digest_bytes(
        canonical_trust_policy_bytes(current_document)
    )
    computed_next = _digest_bytes(canonical_trust_policy_bytes(next_document))
    if current_policy_digest:
        expected_current = _normalise_digest(
            current_policy_digest, "rotation pin current policy digest"
        )
        if expected_current != computed_current:
            raise TrustPolicyPinError(
                "rotation pin current policy digest does not match the policy document"
            )
    if next_policy_digest:
        expected_next = _normalise_digest(
            next_policy_digest, "rotation pin next policy digest"
        )
        if expected_next != computed_next:
            raise TrustPolicyPinError(
                "rotation pin next policy digest does not match the policy document"
            )

    pin = TrustPolicyRotationPin(
        current_policy_digest=computed_current,
        next_policy_digest=computed_next,
        rotation_digest=trust_policy_rotation_digest(rotation_obj),
        root_public_key=anchor,
        root_fingerprint=fingerprint,
        current_epoch=rotation_obj.current_epoch,
        next_epoch=rotation_obj.next_epoch,
        repo=repo,
        tenant=tenant,
        expires_at=rotation_obj.expires_at,
        added_key_ids=tuple(
            sorted(key.key_id for key in rotation_obj.added_keys)
        ),
        revoked_key_ids=tuple(sorted(rotation_obj.revoked_key_ids)),
        current_source_digest=_digest_bytes(raw_current),
        next_source_digest=_digest_bytes(raw_next),
    )
    return _rotation_pin_with_digest(pin)


def verify_rotation_pin(
    pin: object,
    current_policy: object,
    next_policy: object,
    *,
    now: datetime | str | None = None,
    repo: str = "",
    tenant: str = "",
    rotation: object = None,
    verifier: object = None,
    require_signature: bool = False,
) -> RotationPinVerification:
    """Verify a two-policy rotation against a rotation pin, failing closed.

    The pin digest, both policy digests, optional raw source digests, rotation
    digest, epoch transition, scope, expiry, key reuse/ambiguity, and revocation
    completeness are checked. With ``require_signature=True`` (or an injected
    verifier) each policy root signature is also verified against the pinned
    root key; otherwise the structural preview binds the content by digest and
    reports ``signature_verified: false``.
    """

    pin_obj = _coerce_rotation_pin(pin)
    _verify_rotation_pin_digest(pin_obj)
    current_document, current_raw = _coerce_policy(current_policy)
    next_document, next_raw = _coerce_policy(next_policy)
    _reject_unsafe(current_document, "trust policy")
    _reject_unsafe(next_document, "trust policy")
    _check_embedded_root(
        current_document, pin_obj.root_public_key, pin_obj.root_fingerprint
    )
    _check_embedded_root(
        next_document, pin_obj.root_public_key, pin_obj.root_fingerprint
    )

    current = _coerce_now(now)
    if current is None:
        raise TrustPolicyPinError("evaluation time is malformed")
    event_repo = repo or pin_obj.repo
    event_tenant = tenant or pin_obj.tenant
    if not _is_repo(event_repo):
        raise TrustPolicyPinError("trust policy pin repo is malformed")
    if not _is_id(event_tenant):
        raise TrustPolicyPinError("trust policy pin tenant is malformed")
    if pin_obj.repo != event_repo:
        raise TrustPolicyPinError("trust policy pin repo does not match the event")
    if pin_obj.tenant != event_tenant:
        raise TrustPolicyPinError("trust policy pin tenant does not match the event")

    current_facts = _policy_facts(current_document)
    next_facts = _policy_facts(next_document)
    _validate_policy_facts(
        current_facts,
        expected_epoch=pin_obj.current_epoch,
        repo=event_repo,
        tenant=event_tenant,
        now=current,
        require_expiry=True,
    )
    _validate_policy_facts(
        next_facts,
        expected_epoch=pin_obj.next_epoch,
        repo=event_repo,
        tenant=event_tenant,
        now=None,
        require_expiry=True,
    )

    current_digest = _digest_bytes(canonical_trust_policy_bytes(current_document))
    next_digest = _digest_bytes(canonical_trust_policy_bytes(next_document))
    if not hmac.compare_digest(current_digest, pin_obj.current_policy_digest):
        raise TrustPolicyPinError(
            "rotation pin current policy digest does not match the policy document"
        )
    if not hmac.compare_digest(next_digest, pin_obj.next_policy_digest):
        raise TrustPolicyPinError(
            "rotation pin next policy digest does not match the policy document"
        )
    if pin_obj.current_source_digest and current_raw is not None:
        if pin_obj.current_source_digest not in {
            current_digest,
            _digest_bytes(current_raw),
        }:
            raise TrustPolicyPinError(
                "rotation pin current source digest does not match the policy document"
            )
    if pin_obj.next_source_digest and next_raw is not None:
        if pin_obj.next_source_digest not in {
            next_digest,
            _digest_bytes(next_raw),
        }:
            raise TrustPolicyPinError(
                "rotation pin next source digest does not match the policy document"
            )

    if rotation is not None:
        try:
            rotation_obj = load_trust_policy_rotation(rotation)
        except TrustPolicyError as exc:
            raise TrustPolicyPinError(str(exc)) from None
    else:
        try:
            rotation_obj = _derive_rotation(
                current_facts, next_facts, repo=event_repo, tenant=event_tenant
            )
        except TrustPolicyError as exc:
            raise TrustPolicyPinError(str(exc)) from None
    if not hmac.compare_digest(
        trust_policy_rotation_digest(rotation_obj), pin_obj.rotation_digest
    ):
        raise TrustPolicyPinError(
            "rotation pin rotation digest does not match the rotation batch"
        )
    if (
        rotation_obj.current_epoch != pin_obj.current_epoch
        or rotation_obj.next_epoch != pin_obj.next_epoch
    ):
        raise TrustPolicyPinError(
            "rotation pin epoch transition does not match the rotation batch"
        )
    if tuple(sorted(key.key_id for key in rotation_obj.added_keys)) != (
        pin_obj.added_key_ids
    ):
        raise TrustPolicyPinError(
            "rotation pin added key ids do not match the rotation batch"
        )
    if tuple(sorted(rotation_obj.revoked_key_ids)) != pin_obj.revoked_key_ids:
        raise TrustPolicyPinError(
            "rotation pin revoked key ids do not match the rotation batch"
        )
    if rotation_obj.expires_at != pin_obj.expires_at:
        raise TrustPolicyPinError(
            "rotation pin expiry does not match the rotation batch"
        )

    current_state = _rotation_state_from_facts(current_facts)
    next_state = _rotation_state_from_facts(next_facts)
    try:
        rotation_obj.validate(
            current=current_state, next_policy=next_state, now=current
        )
    except TrustPolicyError as exc:
        raise TrustPolicyPinError(str(exc)) from None

    signature_verified = False
    if require_signature or verifier is not None:
        current_source = TrustPolicySource(
            reference=f"trust-policy-rotation-pin://{pin_obj.current_policy_digest}",
            repo=event_repo,
            tenant=event_tenant,
            digest=pin_obj.current_policy_digest,
            root_public_key=pin_obj.root_public_key,
            root_fingerprint=pin_obj.root_fingerprint,
            epoch=pin_obj.current_epoch,
        )
        next_source = TrustPolicySource(
            reference=f"trust-policy-rotation-pin://{pin_obj.next_policy_digest}",
            repo=event_repo,
            tenant=event_tenant,
            digest=pin_obj.next_policy_digest,
            root_public_key=pin_obj.root_public_key,
            root_fingerprint=pin_obj.root_fingerprint,
            epoch=pin_obj.next_epoch,
        )
        next_time = current
        if next_facts.issued_at is not None and next_time < next_facts.issued_at:
            next_time = next_facts.issued_at
        try:
            trusted_current = load_trust_policy(
                current_document,
                verifier=verifier,
                root_public_key=pin_obj.root_public_key,
                now=current,
                repo=event_repo,
                tenant=event_tenant,
                expected_epoch=pin_obj.current_epoch,
                source=current_source,
            )
            trusted_next = load_trust_policy(
                next_document,
                verifier=verifier,
                root_public_key=pin_obj.root_public_key,
                now=next_time,
                repo=event_repo,
                tenant=event_tenant,
                expected_epoch=pin_obj.next_epoch,
                source=next_source,
            )
            rotation_obj.validate(
                current=trusted_current,
                next_policy=trusted_next,
                now=current,
            )
        except TrustPolicyError as exc:
            raise TrustPolicyPinError(str(exc)) from None
        signature_verified = True

    return RotationPinVerification(
        pin_digest=pin_obj.digest,
        current_policy_digest=current_digest,
        next_policy_digest=next_digest,
        rotation_digest=trust_policy_rotation_digest(rotation_obj),
        root_fingerprint=pin_obj.root_fingerprint,
        current_epoch=current_facts.epoch,
        next_epoch=next_facts.epoch,
        repo=pin_obj.repo,
        tenant=pin_obj.tenant,
        expires_at=rotation_obj.expires_at,
        added_key_ids=tuple(sorted(key.key_id for key in rotation_obj.added_keys)),
        revoked_key_ids=tuple(sorted(rotation_obj.revoked_key_ids)),
        signature_verified=signature_verified,
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Build and preview an immutable publisher trust-policy pin. "
            "Preview only: no file is written, no root signature is produced, "
            "and no network is used."
        )
    )
    parser.add_argument("--policy", required=True, help="local trust-policy JSON file")
    parser.add_argument("--root-public-key", required=True)
    parser.add_argument("--root-fingerprint", required=True)
    parser.add_argument("--expected-epoch", required=True, type=int)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--tenant", required=True)
    parser.add_argument(
        "--next-policy",
        default="",
        help="next trust-policy JSON file; enables the rotation pin preview",
    )
    parser.add_argument(
        "--rotation",
        default="",
        help="optional rotation-batch JSON file for the rotation preview",
    )
    parser.add_argument("--next-expected-epoch", type=int, default=None)
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit one deterministic JSON document on stdout",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        rotation_obj = None
        if args.rotation:
            rotation_obj = load_trust_policy_rotation(
                Path(args.rotation).read_text(encoding="utf-8")
            )
        if args.next_policy:
            pin = build_rotation_pin(
                args.policy,
                args.next_policy,
                root_public_key=args.root_public_key,
                root_fingerprint=args.root_fingerprint,
                repo=args.repo,
                tenant=args.tenant,
                rotation=rotation_obj,
                expected_current_epoch=args.expected_epoch,
                expected_next_epoch=args.next_expected_epoch,
            )
            verification = verify_rotation_pin(
                pin,
                args.policy,
                args.next_policy,
                repo=args.repo,
                tenant=args.tenant,
                rotation=rotation_obj,
                require_signature=False,
            )
        else:
            if rotation_obj is not None:
                raise TrustPolicyPinError(
                    "--rotation requires --next-policy"
                )
            pin = build_pin(
                args.policy,
                root_public_key=args.root_public_key,
                root_fingerprint=args.root_fingerprint,
                expected_epoch=args.expected_epoch,
                repo=args.repo,
                tenant=args.tenant,
                source_digest="",
            )
            verification = verify_pin(
                pin,
                args.policy,
                repo=args.repo,
                tenant=args.tenant,
                require_signature=False,
            )
    except (TrustPolicyError, TrustPolicyPinError, OSError, ValueError) as exc:
        if args.json:
            sys.stdout.write(
                json.dumps(
                    {
                        "ok": False,
                        "preview": True,
                        "writes": False,
                        "errors": [str(exc)],
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                )
                + "\n"
            )
        else:
            sys.stderr.write(f"trust-policy-pin: {exc}\n")
        return 2

    if args.json:
        payload: dict[str, object] = dict(pin.to_dict())
        payload.update(
            {
                "ok": True,
                "preview": True,
                "writes": False,
                "pin": pin.to_dict(),
                "verification": verification.to_dict(),
            }
        )
        if isinstance(pin, TrustPolicyRotationPin):
            payload["rotation"] = True
        sys.stdout.write(
            json.dumps(
                payload,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        )
    elif isinstance(pin, TrustPolicyRotationPin):
        sys.stdout.write(f"rotation pin: {pin.digest}\n")
        sys.stdout.write(f"current policy digest: {pin.current_policy_digest}\n")
        sys.stdout.write(f"next policy digest: {pin.next_policy_digest}\n")
        sys.stdout.write(f"rotation digest: {pin.rotation_digest}\n")
        sys.stdout.write(f"root fingerprint: {pin.root_fingerprint}\n")
        sys.stdout.write(f"repo/tenant: {pin.repo} {pin.tenant}\n")
        sys.stdout.write(f"epochs: {pin.current_epoch} -> {pin.next_epoch}\n")
        sys.stdout.write(f"added keys: {len(pin.added_key_ids)}\n")
        sys.stdout.write(f"revoked keys: {len(pin.revoked_key_ids)}\n")
        sys.stdout.write(f"expires: {_isoformat(pin.expires_at)}\n")
        sys.stdout.write("preview only: no files written; root signing is external\n")
    else:
        sys.stdout.write(f"pin: {pin.digest}\n")
        sys.stdout.write(f"policy digest: {pin.policy_digest}\n")
        sys.stdout.write(f"root fingerprint: {pin.root_fingerprint}\n")
        sys.stdout.write(f"repo/tenant: {pin.repo} {pin.tenant}\n")
        sys.stdout.write(f"epoch: {pin.expected_epoch}\n")
        sys.stdout.write(f"active key: {verification.key_id}\n")
        sys.stdout.write(f"expires: {_isoformat(verification.expires_at)}\n")
        sys.stdout.write("preview only: no files written; root signing is external\n")
    return 0


__all__ = [
    "PIN_SCHEMA",
    "ROTATION_PIN_SCHEMA",
    "PinVerification",
    "RotationPinVerification",
    "TrustPolicyPin",
    "TrustPolicyPinError",
    "TrustPolicyRotationPin",
    "build_pin",
    "build_rotation_pin",
    "canonical_pin_digest",
    "canonical_rotation_pin_digest",
    "main",
    "verify_pin",
    "verify_rotation_pin",
]


if __name__ == "__main__":
    raise SystemExit(main())
