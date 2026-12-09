"""Root-signed publisher trust-policy loading.

This module is the trust boundary between an opaque trust-policy document and
the publisher's key decision. It answers one question: *did a root key the
caller trusts sign this policy, and does the signed policy yield exactly one
active publisher key for this event?* It is deliberately not a policy engine,
not a path reader, and not a network client.

The loader is injectable, in both directions:

* ``loader`` resolves an opaque reference (a service record id, a document
  store handle, ...) to a document or to ``(document, signature_envelope)``.
  This module never opens a path or performs I/O itself.
* ``verifier`` is the cryptographic port. It receives the exact canonical
  policy bytes, the signature, and the root public key (when known), and
  returns ``True`` only for that exact combination. Without an injected
  verifier the module falls back to the local public-key-only Ed25519
  primitive (:func:`change_harness.root_custody.verify_payload`); it never
  reads or accepts private key material.

A trust policy is a JSON object with a supported ``schema``, an ``epoch`` and
``epoch_floor``, an ``issued_at``/``expires_at`` window, a revocation list, and
one or more publisher ``keys``. Each key carries ``key_id``, an inline public
key, ``epoch``, validity window, and optional ``repo``/``tenant`` bindings.

The root signature lives either in the document under one of
``root_signature``/``signature_envelope``/``signature`` or in a sidecar
envelope returned by the loader. Both the repository's
``change-harness/root-signature/v0.1`` envelope and the registry-style
``{key_id, payload, digest, value}`` envelope are accepted. The signed bytes
are the canonical JSON of the document with the signature field removed, so a
policy cannot change after signing. An envelope may carry an explicit
``payload`` (which must equal those canonical bytes) and a ``fingerprint``
(``sha256:<hex>`` over those bytes); either mismatch fails closed.

Selection fails closed on a missing or invalid root signature, an unsupported
or malformed schema, a missing/invalid epoch, an epoch below the floor or a
caller-supplied minimum, an expired or not-yet-valid policy or key, a revoked
or unknown signing key, duplicate key ids/material, multiple active keys, a
wrong repository/tenant binding, and private, path, or secret values. No
absolute path, secret value, or private key is ever copied into an error or a
result.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol, cast, runtime_checkable

TRUST_POLICY_SCHEMA = "change-harness/publisher-trust-policy/v0.1"
TRUST_POLICY_SCHEMAS = frozenset(
    {TRUST_POLICY_SCHEMA, "change-harness/trust-policy/v0.1"}
)
ROOT_SIGNATURE_SCHEMA = "change-harness/root-signature/v0.1"
_ROOT_SIGNATURE_SCHEMAS = frozenset(
    {
        ROOT_SIGNATURE_SCHEMA,
        "change-harness/publisher-trust-policy-signature/v0.1",
    }
)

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
_SIGNATURE_FIELDS = (
    "root_signature",
    "rootSignature",
    "root_signature_envelope",
    "signature_envelope",
    "signature",
)

_REPO_RE = re.compile(r"^[^/\s]+/[^/\s]+$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_KEY_ID_RE = re.compile(r"^[^\s]{1,200}$")
_PRIVATE_KEY_VALUE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_SHA256_RE = re.compile(r"^(?:sha256:)?([0-9a-fA-F]{64})$")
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


class TrustPolicyError(ValueError):
    """A trust policy cannot be loaded, verified, or selected from."""


TrustPolicyLoader = Callable[[object], object]
SignatureVerifier = Callable[[bytes, str, str], bool]


@runtime_checkable
class TrustPolicyVerifier(Protocol):
    """Public-key-only root-signature verification injected by the host.

    Implementations must be pure local checks. They receive the exact
    canonical policy bytes, the signature text, and the root public key (when
    one is known), and return ``True`` only when that exact combination
    verifies.
    """

    def verify_signature(
        self, payload: bytes, signature: str, public_key: str
    ) -> bool: ...


VerifierPort = TrustPolicyVerifier | SignatureVerifier


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_repo(value: object) -> bool:
    return isinstance(value, str) and _REPO_RE.fullmatch(value) is not None


def _is_id(value: object) -> bool:
    return isinstance(value, str) and _ID_RE.fullmatch(value) is not None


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


def canonical_trust_policy_bytes(document: object) -> bytes:
    """Return the canonical signed bytes of a trust-policy document.

    Root-signature fields are removed first, so a document that carries its
    own signature is not signed over itself. The removal is by field name and
    applies only at the top level; the rest of the document is canonical JSON
    with sorted keys and no insignificant whitespace.
    """

    if isinstance(document, TrustPolicy):
        document = document.document
    if not isinstance(document, Mapping):
        raise TrustPolicyError("trust policy must be a JSON object")
    body = {
        key: value for key, value in document.items() if key not in _SIGNATURE_FIELDS
    }
    if _root_mapping_has_signature(body.get("root")):
        body.pop("root", None)
    return json.dumps(
        body,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _root_mapping_has_signature(value: object) -> bool:
    return isinstance(value, Mapping) and any(
        _is_text(value.get(name)) for name in ("signature", "sig", "value")
    )


def _normalise_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _secret_key(value: str) -> bool:
    normalised = _normalise_key(value)
    return any(token in normalised for token in _SECRET_KEY_TOKENS)


def _unsafe_errors(value: object, label: str) -> list[str]:
    errors: set[str] = set()

    def walk(item: object, pathish: bool) -> None:
        if isinstance(item, Mapping):
            for key, child in item.items():
                key_text = key if isinstance(key, str) else ""
                if key_text and _secret_key(key_text):
                    errors.add(f"{label} contains a secret-bearing field")
                normalised = _normalise_key(key_text)
                child_pathish = pathish or any(
                    token in normalised for token in _PATHISH_KEY_TOKENS
                )
                walk(child, child_pathish)
            return
        if isinstance(item, (list, tuple)):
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
    return sorted(errors)


def _looks_like_base64_key(value: str) -> bool:
    text = value.strip()
    if not _BASE64_KEY_RE.fullmatch(text):
        return False
    try:
        decoded = base64.b64decode(text, validate=True)
    except (TypeError, ValueError, binascii.Error):
        return False
    return len(decoded) >= 32


def _public_key_text(value: object) -> str | None:
    if isinstance(value, str):
        text = value
    elif isinstance(value, bytes):
        try:
            text = value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    else:
        return None
    if not text.strip() or _PRIVATE_KEY_VALUE.search(text):
        return None
    if any(pattern.search(text) for pattern in _SECRET_VALUE_PATTERNS):
        return None
    return text


def _anchor_public_key(value: object) -> str | None:
    text = _public_key_text(value)
    if text is None:
        return None
    absolute = _POSIX_ABSOLUTE.match(text) or _WINDOWS_ABSOLUTE.match(text)
    if absolute and not _looks_like_base64_key(text):
        return None
    if text.startswith("file://") or _PATH_TRAVERSAL.search(text):
        return None
    return text


def _trust_field(mapping: Mapping[str, Any], name: str) -> object:
    for alias in _TRUST_KEY_FIELDS[name]:
        if alias in mapping:
            return mapping[alias]
    return _UNSET


_UNSET = object()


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
            raise TrustPolicyError(f"trust policy {name} is malformed")
        return parsed
    return None


def _trust_policy_view(document: Mapping[str, Any]) -> dict[str, Any]:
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
    return dict(document)


def _trust_policy_floor(view: Mapping[str, Any]) -> int:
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
        raise TrustPolicyError("trust policy epoch floor is malformed")
    return value  # type: ignore[return-value]


def _trust_policy_revoked(view: Mapping[str, Any]) -> frozenset[str]:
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
            raise TrustPolicyError("trust policy revocation list is malformed")
        for entry in candidate:
            if isinstance(entry, str) and entry.strip():
                revoked.add(entry)
            elif isinstance(entry, Mapping):
                key_id = entry.get("key_id", entry.get("keyid"))
                if not isinstance(key_id, str) or not key_id.strip():
                    raise TrustPolicyError(
                        "trust policy revocation entry is malformed"
                    )
                revoked.add(key_id)
            else:
                raise TrustPolicyError("trust policy revocation entry is malformed")
    return frozenset(revoked)


def _derived_key_id(public_key: str) -> str:
    try:
        from .root_custody import key_id_for_public_key

        return key_id_for_public_key(public_key)
    except Exception:
        return ""


def _default_verify_signature(
    payload: bytes, signature: str, public_key: str
) -> bool:
    try:
        from .root_custody import verify_payload

        return verify_payload(public_key, payload, signature) is True
    except Exception:
        return False


def _verifier_supported(value: object) -> bool:
    return callable(getattr(value, "verify_signature", None)) or callable(
        getattr(value, "verify", None)
    ) or callable(value)


def _call_verifier(
    verifier: VerifierPort,
    payload: bytes,
    signature: str,
    public_key: str,
) -> bool:
    method = getattr(verifier, "verify_signature", None)
    if not callable(method):
        method = getattr(verifier, "verify", None)
    function = cast(Callable[..., object], method if callable(method) else verifier)
    if not callable(function):
        return False
    try:
        if public_key:
            try:
                result = function(payload, signature, public_key)
            except TypeError:
                result = function(payload, signature)
        else:
            result = function(payload, signature)
    except Exception:
        return False
    if hasattr(result, "ok"):
        result = result.ok
    return result is True


@dataclass(frozen=True)
class RootSignature:
    """A parsed root-signature envelope, never key material or a path."""

    signature: str
    key_id: str = ""
    public_key: str = ""
    fingerprint: str = ""
    payload: bytes | None = None


@dataclass(frozen=True)
class TrustPolicyKey:
    """One publisher key admitted by a root-signed trust policy."""

    public_key: str
    key_id: str
    epoch: int
    issued_at: datetime | None
    expires_at: datetime
    revoked: bool = False
    repo: str = ""
    tenant: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.public_key, str) or not self.public_key.strip():
            raise TrustPolicyError("trust anchor public key is missing")
        if not isinstance(self.key_id, str) or not _KEY_ID_RE.fullmatch(self.key_id):
            raise TrustPolicyError("trust anchor key_id is malformed")
        if not _is_int(self.epoch) or self.epoch < 0:
            raise TrustPolicyError("trust anchor epoch is malformed")
        if not isinstance(self.expires_at, datetime) or self.expires_at.tzinfo is None:
            raise TrustPolicyError("trust anchor valid_until is malformed")
        if self.repo and not _is_repo(self.repo):
            raise TrustPolicyError("trust anchor repo is malformed")
        if self.tenant and not _is_id(self.tenant):
            raise TrustPolicyError("trust anchor tenant is malformed")


@dataclass(frozen=True)
class TrustPolicy:
    """A verified root-signed policy and its publisher keys."""

    keys: tuple[TrustPolicyKey, ...]
    epoch: int
    epoch_floor: int
    issued_at: datetime | None
    expires_at: datetime | None
    revoked_key_ids: frozenset[str]
    repo: str
    tenant: str
    root_key_id: str
    root_public_key: str
    signature_verified: bool = True
    document: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.signature_verified:
            raise TrustPolicyError("trust policy root signature is not verified")
        if not isinstance(self.keys, tuple) or not self.keys:
            raise TrustPolicyError("trust policy has no publisher keys")

    @classmethod
    def load(
        cls,
        policy: object,
        *,
        verifier: VerifierPort | None = None,
        root_public_key: object = None,
        loader: TrustPolicyLoader | None = None,
        now: datetime | str | None = None,
        repo: str = "",
        tenant: str = "",
        minimum_epoch: int | None = None,
        expected_epoch: int | None = None,
    ) -> TrustPolicy:
        """Load, root-verify, and validate a trust-policy document."""

        if minimum_epoch is not None and expected_epoch is not None:
            if minimum_epoch != expected_epoch:
                raise TrustPolicyError(
                    "trust policy minimum_epoch and expected_epoch disagree"
                )
        if minimum_epoch is None:
            minimum_epoch = expected_epoch
        if minimum_epoch is not None and (
            not _is_int(minimum_epoch) or minimum_epoch < 0
        ):
            raise TrustPolicyError("trust policy minimum_epoch is malformed")

        current = _coerce_now(now)
        if current is None:
            raise TrustPolicyError("evaluation time is malformed")

        document, envelope = _resolve_policy(policy, loader)
        if isinstance(document, TrustPolicy):
            return document
        document = _coerce_document(document)
        if not isinstance(document, Mapping):
            raise TrustPolicyError("trust policy is missing or malformed")

        unsafe = _unsafe_errors(document, "trust policy")
        if unsafe:
            raise TrustPolicyError(unsafe[0])

        signature_fields: tuple[str, ...]
        if envelope is not None:
            signature = _parse_root_envelope(envelope)
            signature_fields = _SIGNATURE_FIELDS
        else:
            signature, signature_fields = _extract_root_signature(document)

        root_key_id, verified_root_key = _verify_root_signature(
            document,
            signature,
            signature_fields,
            verifier=verifier,
            root_public_key=root_public_key,
        )

        schema = document.get("schema")
        if not isinstance(schema, str) or schema not in TRUST_POLICY_SCHEMAS:
            raise TrustPolicyError("trust policy schema is not supported")

        view = _trust_policy_view(document)
        floor = _trust_policy_floor(view)

        raw_epoch = view.get("epoch")
        if (
            not isinstance(raw_epoch, int)
            or isinstance(raw_epoch, bool)
            or raw_epoch < 0
        ):
            raise TrustPolicyError("trust policy epoch is malformed")
        epoch = raw_epoch
        if epoch < floor:
            raise TrustPolicyError("trust policy epoch is below the epoch floor")
        if minimum_epoch is not None and epoch < minimum_epoch:
            raise TrustPolicyError("trust policy epoch is stale")

        revoked_ids = _trust_policy_revoked(view)
        issued_at = _first_time(
            view, ("issued_at", "issuedAt", "valid_from", "validFrom", "not_before")
        )
        expires_at = _first_time(
            view,
            ("expires_at", "expiresAt", "valid_until", "validUntil", "not_after"),
        )
        if issued_at is not None and expires_at is not None:
            if expires_at <= issued_at:
                raise TrustPolicyError("trust policy validity window is inverted")
            if current < issued_at:
                raise TrustPolicyError("trust policy is not yet valid")
            if current >= expires_at:
                raise TrustPolicyError("trust policy is expired")
        elif issued_at is not None and current < issued_at:
            raise TrustPolicyError("trust policy is not yet valid")
        elif expires_at is not None and current >= expires_at:
            raise TrustPolicyError("trust policy is expired")

        policy_repo = _scope_value(view, "repo", _is_repo, "trust policy repo")
        policy_tenant = _scope_value(
            view, "tenant", _is_id, "trust policy tenant"
        )

        keys = _parse_keys(
            view,
            revoked_ids=revoked_ids,
            policy_issued=issued_at,
            policy_expires=expires_at,
            default_epoch=epoch,
        )
        _reject_duplicate_keys(keys)

        if repo and not any(not key.repo or key.repo == repo for key in keys):
            raise TrustPolicyError("trust anchor repo does not match the event")
        if tenant and not any(
            not key.tenant or key.tenant == tenant for key in keys
        ):
            raise TrustPolicyError("trust anchor tenant does not match the event")

        return cls(
            keys=keys,
            epoch=epoch,
            epoch_floor=floor,
            issued_at=issued_at,
            expires_at=expires_at,
            revoked_key_ids=revoked_ids,
            repo=policy_repo,
            tenant=policy_tenant,
            root_key_id=root_key_id,
            root_public_key=verified_root_key,
            signature_verified=True,
            document=dict(document),
        )

    def active_keys(
        self,
        *,
        now: datetime | str | None = None,
        repo: str = "",
        tenant: str = "",
    ) -> tuple[TrustPolicyKey, ...]:
        """Return every key active for the event at ``now``."""

        current = _coerce_now(now)
        if current is None:
            raise TrustPolicyError("evaluation time is malformed")
        if self.issued_at is not None and current < self.issued_at:
            raise TrustPolicyError("trust policy is not yet valid")
        if self.expires_at is not None and current >= self.expires_at:
            raise TrustPolicyError("trust policy is expired")
        return tuple(
            key
            for key in self.keys
            if _key_reason(key, self.epoch_floor, current, repo, tenant) is None
        )

    def select(
        self,
        *,
        key_id: str = "",
        repo: str = "",
        tenant: str = "",
        now: datetime | str | None = None,
    ) -> TrustPolicyKey:
        """Return exactly one active key, failing closed on ambiguity."""

        current = _coerce_now(now)
        if current is None:
            raise TrustPolicyError("evaluation time is malformed")
        if self.issued_at is not None and current < self.issued_at:
            raise TrustPolicyError("trust policy is not yet valid")
        if self.expires_at is not None and current >= self.expires_at:
            raise TrustPolicyError("trust policy is expired")

        if key_id:
            matches = [key for key in self.keys if key.key_id == key_id]
            if not matches:
                raise TrustPolicyError(
                    "gate signature key is not trusted by the trust policy"
                )
            if len(matches) > 1:
                raise TrustPolicyError(
                    "trust policy has multiple active keys; selection is ambiguous"
                )
            reason = _key_reason(
                matches[0], self.epoch_floor, current, repo, tenant
            )
            if reason is not None:
                raise TrustPolicyError(reason)
            return matches[0]

        reasons = [
            _key_reason(key, self.epoch_floor, current, repo, tenant)
            for key in self.keys
        ]
        active = [key for key, reason in zip(self.keys, reasons) if reason is None]
        if len(active) > 1:
            raise TrustPolicyError(
                "trust policy has multiple active keys; selection is ambiguous"
            )
        if not active:
            if len(self.keys) == 1:
                raise TrustPolicyError(reasons[0] or "trust anchor is unusable")
            raise TrustPolicyError("trust policy has no active keys")
        return active[0]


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
        raise TrustPolicyError(f"{label} is malformed")
    return raw


def _key_reason(
    key: TrustPolicyKey,
    floor: int,
    current: datetime,
    repo: str,
    tenant: str,
) -> str | None:
    if key.revoked:
        return "trust anchor key is revoked"
    if key.epoch < floor:
        return "trust anchor epoch is below the epoch floor"
    if key.issued_at is not None and current < key.issued_at:
        return "trust anchor is not yet valid"
    if current >= key.expires_at:
        return "trust anchor is expired"
    if key.repo and key.repo != repo:
        return "trust anchor repo does not match the event"
    if key.tenant and key.tenant != tenant:
        return "trust anchor tenant does not match the event"
    return None


def _parse_keys(
    view: Mapping[str, Any],
    *,
    revoked_ids: frozenset[str],
    policy_issued: datetime | None,
    policy_expires: datetime | None,
    default_epoch: int,
) -> tuple[TrustPolicyKey, ...]:
    raw = view.get("keys")
    if raw is None:
        if _trust_field(view, "public_key") is not _UNSET:
            entries: list[Mapping[str, Any]] = [view]
        else:
            raise TrustPolicyError("trust policy has no publisher keys")
    elif not isinstance(raw, (list, tuple)):
        raise TrustPolicyError("trust policy keys are malformed")
    elif not raw:
        raise TrustPolicyError("trust policy has no publisher keys")
    else:
        entries = []
        for entry in raw:
            if not isinstance(entry, Mapping):
                raise TrustPolicyError("trust policy key entry is malformed")
            entries.append(entry)

    keys: list[TrustPolicyKey] = []
    for entry in entries:
        public_key = _anchor_public_key(_trust_field(entry, "public_key"))
        if public_key is None:
            raise TrustPolicyError(
                "trust anchor public key is missing or malformed"
            )

        raw_key_id = _trust_field(entry, "key_id")
        if raw_key_id is _UNSET:
            key_id = _derived_key_id(public_key)
        elif isinstance(raw_key_id, str) and _KEY_ID_RE.fullmatch(raw_key_id):
            key_id = raw_key_id
        else:
            raise TrustPolicyError("trust anchor key_id is malformed")
        if not key_id:
            raise TrustPolicyError("trust anchor key_id is missing")

        raw_epoch = _trust_field(entry, "epoch")
        epoch = default_epoch if raw_epoch is _UNSET else raw_epoch
        if not _is_int(epoch) or epoch < 0:  # type: ignore[operator]
            raise TrustPolicyError("trust anchor epoch is malformed")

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
            raise TrustPolicyError("trust anchor valid_until is missing")
        if policy_expires is not None and expires_at > policy_expires:
            expires_at = policy_expires
        if issued_at is not None and issued_at >= expires_at:
            raise TrustPolicyError("trust anchor validity window is inverted")

        raw_revoked = _trust_field(entry, "revoked")
        if raw_revoked is _UNSET:
            revoked = key_id in revoked_ids
        elif isinstance(raw_revoked, bool):
            revoked = raw_revoked or key_id in revoked_ids
        else:
            raise TrustPolicyError("trust anchor revoked flag is malformed")

        repo = _key_scope(entry, view, "repo", _is_repo, "trust anchor repo")
        tenant = _key_scope(
            entry, view, "tenant", _is_id, "trust anchor tenant"
        )

        keys.append(
            TrustPolicyKey(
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
        raise TrustPolicyError(f"{label} is malformed")
    return value


def _parse_key_time(value: object, name: str) -> datetime:
    parsed = _parse_timestamp(value)
    if parsed is None:
        raise TrustPolicyError(f"{name} is malformed")
    return parsed


def _reject_duplicate_keys(keys: tuple[TrustPolicyKey, ...]) -> None:
    key_ids = [key.key_id for key in keys]
    if len(set(key_ids)) != len(key_ids):
        raise TrustPolicyError("trust policy has duplicate publisher key ids")
    public_keys = [key.public_key for key in keys]
    if len(set(public_keys)) != len(public_keys):
        raise TrustPolicyError(
            "trust policy has duplicate publisher public keys"
        )


def _resolve_policy(
    policy: object, loader: TrustPolicyLoader | None
) -> tuple[object, object | None]:
    if isinstance(policy, TrustPolicy):
        return policy, None
    if loader is not None:
        if not callable(loader):
            raise TrustPolicyError("trust policy loader is malformed")
        try:
            loaded = loader(policy)
        except Exception:
            raise TrustPolicyError("trust policy loader failed") from None
        return _unpack_loaded(loaded)
    return _unpack_loaded(policy)


def _unpack_loaded(loaded: object) -> tuple[object, object | None]:
    if isinstance(loaded, TrustPolicy):
        return loaded, None
    if isinstance(loaded, Mapping):
        policy_section = loaded.get("policy")
        document_section = loaded.get("document")
        if isinstance(policy_section, Mapping) and any(
            name in loaded for name in _SIGNATURE_FIELDS
        ):
            envelope = next(
                (loaded[name] for name in _SIGNATURE_FIELDS if name in loaded),
                None,
            )
            return policy_section, envelope
        if isinstance(document_section, Mapping) and any(
            name in loaded for name in _SIGNATURE_FIELDS
        ):
            envelope = next(
                (loaded[name] for name in _SIGNATURE_FIELDS if name in loaded),
                None,
            )
            return document_section, envelope
        return loaded, None
    if isinstance(loaded, (tuple, list)) and len(loaded) == 2:
        return loaded[0], loaded[1]
    if hasattr(loaded, "document") or hasattr(loaded, "policy"):
        document = getattr(loaded, "document", None)
        if document is None:
            document = getattr(loaded, "policy", None)
        envelope = None
        for name in _SIGNATURE_FIELDS + ("bundle", "envelope"):
            candidate = getattr(loaded, name, None)
            if candidate is not None:
                envelope = candidate
                break
        return document, envelope
    return loaded, None


def _coerce_document(document: object) -> object:
    if isinstance(document, Mapping):
        return document
    if isinstance(document, str):
        text = document.strip()
        if not text.startswith("{"):
            raise TrustPolicyError("trust policy is missing or malformed")
        try:
            return json.loads(text)
        except ValueError:
            raise TrustPolicyError("trust policy is not valid JSON") from None
    if isinstance(document, (bytes, bytearray)):
        try:
            return json.loads(bytes(document).decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            raise TrustPolicyError("trust policy is not valid JSON") from None
    raise TrustPolicyError("trust policy is missing or malformed")


def _extract_root_signature(
    document: Mapping[str, Any],
) -> tuple[RootSignature, tuple[str, ...]]:
    candidates: list[tuple[RootSignature, tuple[str, ...]]] = []
    for name in _SIGNATURE_FIELDS:
        if name not in document:
            continue
        value = document[name]
        if value is None:
            continue
        candidates.append((_parse_root_envelope(value), (name,)))
    root = document.get("root")
    if isinstance(root, Mapping) and _root_mapping_has_signature(root):
        candidates.append((_parse_root_envelope(root), ("root",)))
    if not candidates:
        raise TrustPolicyError("trust policy root signature is missing")
    if len(candidates) > 1:
        raise TrustPolicyError("trust policy has multiple root signatures")
    return candidates[0]


def _parse_root_envelope(value: object) -> RootSignature:
    if isinstance(value, str):
        if not value.strip():
            raise TrustPolicyError("trust policy root signature is malformed")
        if _PRIVATE_KEY_VALUE.search(value):
            raise TrustPolicyError("trust policy contains secret material")
        return RootSignature(signature=value)
    if not isinstance(value, Mapping):
        raise TrustPolicyError("trust policy root signature is malformed")
    schema = value.get("schema")
    if schema is not None and schema not in _ROOT_SIGNATURE_SCHEMAS:
        raise TrustPolicyError("trust policy root signature schema is not supported")
    signature = _first_text(value, ("signature", "sig", "value"))
    if not signature:
        raise TrustPolicyError("trust policy root signature is malformed")
    if _PRIVATE_KEY_VALUE.search(signature):
        raise TrustPolicyError("trust policy contains secret material")
    public_key = _first_text(
        value, ("public_key", "publicKey", "root_public_key")
    )
    if public_key:
        if _anchor_public_key(public_key) is None:
            raise TrustPolicyError("trust policy root public key is malformed")
    fingerprint = _first_text(
        value, ("fingerprint", "document_digest", "digest")
    )
    payload: bytes | None = None
    raw_payload = value.get("payload")
    if raw_payload is not None:
        if not isinstance(raw_payload, str) or not raw_payload.strip():
            raise TrustPolicyError("trust policy root signature payload is malformed")
        try:
            payload = base64.b64decode(raw_payload, validate=True)
        except (TypeError, ValueError, binascii.Error):
            raise TrustPolicyError(
                "trust policy root signature payload is malformed"
            ) from None
    return RootSignature(
        signature=signature,
        key_id=_first_text(value, ("key_id", "keyid", "root_key_id")),
        public_key=public_key,
        fingerprint=fingerprint,
        payload=payload,
    )


def _document_root_key(document: Mapping[str, Any]) -> str:
    for name in _ROOT_KEY_FIELDS:
        value = document.get(name)
        if isinstance(value, Mapping):
            value = value.get("public_key", value.get("key"))
        if isinstance(value, str) and value.strip():
            return value
    root = document.get("root")
    if isinstance(root, Mapping):
        for name in ("public_key", "key"):
            value = root.get(name)
            if isinstance(value, str) and value.strip():
                return value
    return ""


def _document_root_key_id(document: Mapping[str, Any]) -> str:
    for name in _ROOT_KEY_ID_FIELDS:
        value = document.get(name)
        if isinstance(value, str) and value.strip():
            return value
    root = document.get("root")
    if isinstance(root, Mapping):
        for name in ("key_id", "keyid"):
            value = root.get(name)
            if isinstance(value, str) and value.strip():
                return value
    return ""


def _verify_root_signature(
    document: Mapping[str, Any],
    signature: RootSignature,
    signature_fields: Iterable[str],
    *,
    verifier: VerifierPort | None,
    root_public_key: object,
) -> tuple[str, str]:
    body = canonical_trust_policy_bytes(
        {key: value for key, value in document.items() if key not in signature_fields}
    )
    if signature.payload is not None and not hmac.compare_digest(
        signature.payload, body
    ):
        raise TrustPolicyError(
            "trust policy root signature payload does not match the document"
        )
    if signature.fingerprint:
        match = _SHA256_RE.fullmatch(signature.fingerprint.strip())
        if match is None:
            raise TrustPolicyError("trust policy root signature fingerprint is malformed")
        expected = match.group(1).lower()
        actual = _sha256_hex(body)
        if not hmac.compare_digest(expected, actual):
            raise TrustPolicyError(
                "trust policy root signature fingerprint does not match the document"
            )

    envelope_key = _anchor_public_key(signature.public_key) if signature.public_key else ""
    pinned_key = _anchor_public_key(root_public_key) if root_public_key is not None else ""
    if root_public_key is not None and pinned_key is None:
        raise TrustPolicyError("trust policy root public key is missing or malformed")
    if pinned_key and envelope_key and pinned_key != envelope_key:
        raise TrustPolicyError(
            "trust policy root public key does not match the signature envelope"
        )
    document_key = _anchor_public_key(_document_root_key(document)) or ""
    public_key = pinned_key or envelope_key or document_key
    if not public_key and verifier is None:
        raise TrustPolicyError("trust policy root public key is missing")

    root_key_id = signature.key_id or _document_root_key_id(document)
    function: VerifierPort
    if verifier is None:
        function = _default_verify_signature
    elif not _verifier_supported(verifier):
        raise TrustPolicyError("trust policy root signature verifier is malformed")
    else:
        function = verifier
    if not _call_verifier(function, body, signature.signature, public_key):
        raise TrustPolicyError("trust policy root signature is invalid")
    return root_key_id, public_key


def _sha256_hex(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def load_trust_policy(
    policy: object,
    *,
    verifier: VerifierPort | None = None,
    root_public_key: object = None,
    loader: TrustPolicyLoader | None = None,
    now: datetime | str | None = None,
    repo: str = "",
    tenant: str = "",
    minimum_epoch: int | None = None,
    expected_epoch: int | None = None,
) -> TrustPolicy:
    """Load, root-verify, and validate a trust-policy document."""

    return TrustPolicy.load(
        policy,
        verifier=verifier,
        root_public_key=root_public_key,
        loader=loader,
        now=now,
        repo=repo,
        tenant=tenant,
        minimum_epoch=minimum_epoch,
        expected_epoch=expected_epoch,
    )


__all__ = [
    "ROOT_SIGNATURE_SCHEMA",
    "TRUST_POLICY_SCHEMA",
    "TRUST_POLICY_SCHEMAS",
    "RootSignature",
    "SignatureVerifier",
    "TrustPolicy",
    "TrustPolicyError",
    "TrustPolicyKey",
    "TrustPolicyLoader",
    "TrustPolicyVerifier",
    "canonical_trust_policy_bytes",
    "load_trust_policy",
]
