"""Host-neutral trusted-publisher verification core.

This module answers one question for a publication surface: do the evidence
bundle, merge permit, and gate-signature evidence all describe the exact
repository, base, head, result tree, and policy digest the host is about to
publish? It is deliberately a verifier only. It never decides policy, never
authorizes or performs a merge, and never performs network I/O.

Signature trust is kept honest. The evidence formats in this repository carry
either an empty embedded-signature array (permit/evidence schema) or a detached
signature shape (DSSE envelope, sigstore bundle, or a detached signature
descriptor). Those shapes are validated structurally. Cryptographic trust is
opt-in: the caller injects a :class:`PublisherVerifier` (or a callable with the
same ``verify_signature(payload, signature, public_key)`` shape) and a public
key. Without them the result reports ``signature_verification: "unavailable"``
and ``cryptographic_trust: false``; a caller must not upgrade that structural
result into cryptographic trust.

When a verifier is supplied, a nonempty gate signature must verify over the
exact gate payload before the result can be ``success``:

* a DSSE envelope is verified over its exact DSSE PAE bytes, and its statement
  must still digest to the evidence bundle;
* every other signature shape is verified over
  :func:`gate_signing_payload`, the canonical document that commits to the
  exact permit digest and evidence digest.

This module never handles private keys, never invokes a network, and never
copies key material or paths into a result.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

from . import dsse
from .dsse import envelope_statement
from .verify import canonical_bytes, digest

PUBLISHER_SCHEMA = "change-harness/publisher-verification/v0.1"
PERMIT_SCHEMA = "change-harness/merge-permit/v0.1"
EVIDENCE_SCHEMA = "change-harness/evidence-bundle/v0.1"
GATE_SIGNATURE_SCHEMA = "change-harness/publisher-gate-signature/v0.1"
TRUST_POLICY_SCHEMA = "change-harness/publisher-trust-policy/v0.1"

_TRUST_POLICY_SCHEMAS = frozenset(
    {TRUST_POLICY_SCHEMA, "change-harness/trust-policy/v0.1"}
)
_TRUST_POLICY_SECTIONS = ("publisher", "gate", "signing")
_TRUST_KEY_FIELDS = {
    "public_key": ("public_key", "publicKey", "key"),
    "key_id": ("key_id", "keyid", "keyId"),
    "epoch": ("epoch",),
    "valid_from": ("valid_from", "validFrom", "not_before"),
    "valid_until": ("valid_until", "validUntil", "not_after", "expires_at"),
    "revoked": ("revoked",),
    "repo": ("repo", "repository"),
    "tenant": ("tenant", "tenant_id"),
}

STATUS_SUCCESS = "success"
STATUS_ACTION_REQUIRED = "action_required"
STATUS_BLOCKING = "blocking"
_STATUSES = frozenset({STATUS_SUCCESS, STATUS_ACTION_REQUIRED, STATUS_BLOCKING})

SIGNATURE_UNAVAILABLE = "unavailable"
SIGNATURE_VERIFIED = "verified"
SIGNATURE_FAILED = "failed"
_SIGNATURE_STATES = frozenset(
    {SIGNATURE_UNAVAILABLE, SIGNATURE_VERIFIED, SIGNATURE_FAILED}
)

#: A public key is text (base64 Ed25519 material or a PEM public key). The
#: verifier decides its encoding; this module only refuses private material.
_PRIVATE_KEY_VALUE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")


@runtime_checkable
class PublisherVerifier(Protocol):
    """Public-key-only signature verification injected by the publisher host.

    Implementations must be pure local checks. They receive the exact bytes the
    gate signed, the signature text, and the caller-supplied public key, and
    return ``True`` only when that exact combination verifies.
    """

    def verify_signature(
        self, payload: bytes, signature: str, public_key: str
    ) -> bool: ...


SignatureVerifier = Callable[[bytes, str, str], bool]
VerifierPort = PublisherVerifier | SignatureVerifier

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_SHA1_RE = re.compile(r"^[0-9a-f]{40}$")
_REPO_RE = re.compile(r"^[^/\s]+/[^/\s]+$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_CHECK_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
#: Trust-policy key ids are opaque strings (fingerprints, ceremony names). They
#: only have to be non-empty and free of whitespace; the format is the policy's.
_KEY_ID_RE = re.compile(r"^[^\s]{1,200}$")

_RISKS = frozenset({"R0", "R1", "R2", "R3", "C0"})
_VERDICTS = frozenset({"PASS", "FAIL", "INCOMPLETE"})

_PERMIT_REQUIRED = (
    "schema",
    "permit_id",
    "phase",
    "nonce",
    "repo",
    "change_id",
    "contract_digest",
    "base_sha",
    "head_sha",
    "head_tree_sha",
    "result_tree_sha",
    "merge_group_ref",
    "policy_digest",
    "gate_digest",
    "evidence_bundle_digest",
    "authority_set_hash",
    "risk_class",
    "epoch",
    "revocation_digest",
    "ledger_seq",
    "issued_at",
    "expires_at",
    "consumption_slot",
    "app_id",
    "installation_id",
    "check_run_id",
    "ci_oidc",
    "signatures",
)

_BUNDLE_REQUIRED = (
    "schema",
    "bundle_id",
    "repo",
    "change_id",
    "contract_digest",
    "subject",
    "policy",
    "producer",
    "verifier",
    "execution",
    "tests",
    "ci_oidc",
    "gate_verdict",
    "verdict",
    "signatures",
    "created_at",
)

_BINDING_KEYS = (
    "evidence_bundle_digest",
    "bundle_digest",
    "subject_digest",
    "document_digest",
    "payload_digest",
)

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
_PATHISH_KEY_TOKENS = (
    "path",
    "file",
    "dir",
    "log",
    "workflow",
)


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_digest(value: object) -> bool:
    return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None


def _is_sha(value: object) -> bool:
    return isinstance(value, str) and _SHA1_RE.fullmatch(value) is not None


def _is_repo(value: object) -> bool:
    return isinstance(value, str) and _REPO_RE.fullmatch(value) is not None


def _is_id(value: object) -> bool:
    return isinstance(value, str) and _ID_RE.fullmatch(value) is not None


def _is_check_name(value: object) -> bool:
    return isinstance(value, str) and _CHECK_RE.fullmatch(value) is not None


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _scope_text(value: object, validator: Callable[[object], bool]) -> str:
    if isinstance(value, str) and validator(value):
        return value
    return ""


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


def _safe_digest(value: object) -> str:
    try:
        return digest(value)
    except (TypeError, ValueError):
        return ""


def _string_tuple(value: object) -> tuple[str, ...] | None:
    if value is None:
        return ()
    if isinstance(value, (str, bytes)):
        return None
    if not isinstance(value, Iterable):
        return None
    items = tuple(value)
    if not all(isinstance(item, str) for item in items):
        return None
    return items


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
        if pathish:
            if _POSIX_ABSOLUTE.match(item) or _WINDOWS_ABSOLUTE.match(item):
                errors.add(f"{label} contains an absolute path")
            if item.startswith("file://"):
                errors.add(f"{label} contains an absolute path")
            if _PATH_TRAVERSAL.search(item):
                errors.add(f"{label} contains a path traversal")

    walk(value, False)
    return sorted(errors)


def _signature_text(value: object) -> bool:
    return _is_text(value)


def _signature_entry_errors(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        return (f"{label} are malformed",)
    if not value:
        return (f"{label} are empty",)
    for entry in value:
        if isinstance(entry, str):
            if not entry.strip():
                return (f"{label} are malformed",)
            continue
        if not isinstance(entry, dict):
            return (f"{label} are malformed",)
        if not any(
            _signature_text(entry.get(name)) for name in ("sig", "signature")
        ):
            return (f"{label} are malformed",)
    return ()


def _detached_signature_valid(value: object) -> bool:
    if _signature_text(value):
        return True
    if not isinstance(value, dict):
        return False
    return any(
        _signature_text(value.get(name)) for name in ("sig", "signature")
    )


def _entry_key_id(value: object) -> str:
    if not isinstance(value, dict):
        return ""
    key_id = value.get("keyid", value.get("key_id"))
    return key_id if isinstance(key_id, str) and key_id.strip() else ""


def _entry_signature(value: object) -> str:
    if isinstance(value, str):
        return value if value.strip() else ""
    if not isinstance(value, dict):
        return ""
    for name in ("sig", "signature"):
        candidate = value.get(name)
        if isinstance(candidate, str) and candidate.strip():
            return candidate
    return ""


def _top_key_id(value: Mapping[str, Any]) -> str:
    for name in ("key_id", "keyid"):
        candidate = value.get(name)
        if isinstance(candidate, str) and candidate.strip():
            return candidate
    return ""


def _signature_entries(value: object) -> tuple[tuple[str, str], ...]:
    """Return ``(key_id, signature)`` pairs from a signature list."""

    if not isinstance(value, list):
        return ()
    entries: list[tuple[str, str]] = []
    for entry in value:
        signature = _entry_signature(entry)
        if signature:
            entries.append((_entry_key_id(entry), signature))
    return tuple(entries)


def _dsse_payload(envelope: dict[str, Any]) -> bytes | None:
    """Return the exact DSSE PAE bytes, or ``None`` if they cannot be built."""

    payload_type = envelope.get("payloadType")
    payload = envelope.get("payload")
    if not isinstance(payload_type, str) or not isinstance(payload, str):
        return None
    try:
        decoded = base64.b64decode(payload, validate=True)
        return dsse.pae(payload_type, decoded)
    except (TypeError, ValueError, binascii.Error):
        return None


def gate_signing_payload(
    permit_digest: str,
    evidence_bundle_digest: str,
) -> bytes:
    """Return the canonical bytes a non-DSSE gate signature must cover.

    The document commits to the exact permit and evidence digests. A detached
    signature, sigstore message signature, permit signature list, or bundle
    signature list is accepted only when the injected verifier accepts these
    bytes with the caller-supplied public key.
    """

    if not _is_digest(permit_digest):
        raise ValueError("permit_digest must be sha256:<64 lowercase hex>")
    if not _is_digest(evidence_bundle_digest):
        raise ValueError(
            "evidence_bundle_digest must be sha256:<64 lowercase hex>"
        )
    return canonical_bytes(
        {
            "schema": GATE_SIGNATURE_SCHEMA,
            "permit_digest": permit_digest,
            "evidence_bundle_digest": evidence_bundle_digest,
        }
    )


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


def _verifier_supported(value: object) -> bool:
    return callable(getattr(value, "verify_signature", None)) or callable(value)


def _default_verify_signature(
    payload: bytes, signature: str, public_key: str
) -> bool:
    """Verify base64 Ed25519 material with the existing custody primitive."""

    try:
        from .root_custody import verify_payload

        return verify_payload(public_key, payload, signature) is True
    except Exception:
        return False


def _call_verifier(
    verifier: VerifierPort,
    payload: bytes,
    signature: str,
    public_key: str,
) -> bool:
    method = getattr(verifier, "verify_signature", None)
    try:
        if callable(method):
            return method(payload, signature, public_key) is True
        if callable(verifier):
            return verifier(payload, signature, public_key) is True
    except Exception:
        return False
    return False


class TrustAnchorError(ValueError):
    """A trusted policy cannot yield exactly one usable publisher anchor."""


TrustPolicyLoader = Callable[[object], object]


@dataclass(frozen=True)
class TrustAnchor:
    """Exactly one active publisher key selected from a trusted policy.

    The anchor is the publisher's whole key decision: a public key, the key id
    the gate signature must name (when it names one), the key epoch, the
    key's expiry, the revocation set and epoch floor it was selected under, and
    the repository/tenant scope the policy bounds it to. It never carries
    private material or a path.
    """

    public_key: str
    key_id: str
    epoch: int
    valid_until: datetime | str
    epoch_floor: int = 0
    revoked_key_ids: frozenset[str] = frozenset()
    repo: str = ""
    tenant: str = ""

    def __post_init__(self) -> None:
        public_key = _anchor_public_key(self.public_key)
        if public_key is None:
            raise ValueError(
                "trust anchor public key must be public, non-secret material"
            )
        object.__setattr__(self, "public_key", public_key)
        if not isinstance(self.key_id, str) or not _KEY_ID_RE.fullmatch(self.key_id):
            raise ValueError("trust anchor key_id must be a non-empty identifier")
        if not _is_int(self.epoch) or self.epoch < 0:
            raise ValueError("trust anchor epoch must be a non-negative integer")
        if not _is_int(self.epoch_floor) or self.epoch_floor < 0:
            raise ValueError(
                "trust anchor epoch_floor must be a non-negative integer"
            )
        raw_until = self.valid_until
        parsed_until = (
            _parse_timestamp(raw_until)
            if isinstance(raw_until, str)
            else raw_until
        )
        if (
            not isinstance(parsed_until, datetime)
            or parsed_until.tzinfo is None
            or parsed_until.utcoffset() is None
        ):
            raise ValueError(
                "trust anchor valid_until must be a timezone-aware timestamp"
            )
        object.__setattr__(
            self, "valid_until", parsed_until.astimezone(UTC)
        )
        if isinstance(self.revoked_key_ids, (str, bytes)):
            raise ValueError("trust anchor revoked_key_ids must be a collection")
        try:
            revoked = frozenset(str(item) for item in self.revoked_key_ids)
        except TypeError as exc:
            raise ValueError(
                "trust anchor revoked_key_ids must be a collection"
            ) from exc
        object.__setattr__(self, "revoked_key_ids", revoked)
        if self.repo and not _is_repo(self.repo):
            raise ValueError("trust anchor repo is malformed")
        if self.tenant and not _KEY_ID_RE.fullmatch(self.tenant):
            raise ValueError("trust anchor tenant is malformed")


@dataclass(frozen=True)
class _PolicyKey:
    public_key: str
    key_id: str
    epoch: int
    valid_from: datetime | None
    valid_until: datetime
    revoked: bool
    repo: str
    tenant: str


_UNSET = object()
_BASE64_KEY_RE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")


def _looks_like_base64_key(value: str) -> bool:
    """True for raw key material that happens to start with ``/``.

    A base64 Ed25519 public key is 44 characters and may legitimately begin
    with ``/``. Those bytes are key material, not a filesystem path, so the
    absolute-path refusal must not reject them.
    """

    text = value.strip()
    if not _BASE64_KEY_RE.fullmatch(text):
        return False
    try:
        decoded = base64.b64decode(text, validate=True)
    except (TypeError, ValueError, binascii.Error):
        return False
    return len(decoded) >= 32


def _anchor_public_key(value: object) -> str | None:
    """Return public key text, refusing private, secret, or path material."""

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


def _trust_policy_view(document: Mapping[str, Any]) -> dict[str, Any]:
    schema = document.get("schema")
    if schema is not None and schema not in _TRUST_POLICY_SCHEMAS:
        raise TrustAnchorError("trust policy schema is not supported")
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
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise TrustAnchorError("trust policy epoch floor is malformed")
    return value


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
            raise TrustAnchorError("trust policy revocation list is malformed")
        for entry in candidate:
            if isinstance(entry, str) and entry.strip():
                revoked.add(entry)
            elif isinstance(entry, Mapping):
                key_id = entry.get("key_id", entry.get("keyid"))
                if not isinstance(key_id, str) or not key_id.strip():
                    raise TrustAnchorError(
                        "trust policy revocation entry is malformed"
                    )
                revoked.add(key_id)
            else:
                raise TrustAnchorError(
                    "trust policy revocation entry is malformed"
                )
    return frozenset(revoked)


def _trust_policy_time(
    view: Mapping[str, Any], name: str
) -> datetime | None:
    if name not in view:
        return None
    parsed = _parse_timestamp(view.get(name))
    if parsed is None:
        raise TrustAnchorError(f"trust policy {name} is malformed")
    return parsed


def _trust_policy_entries(view: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    raw = view.get("keys")
    if raw is None:
        if _trust_field(view, "public_key") is not _UNSET:
            return [view]
        raise TrustAnchorError("trust policy has no publisher keys")
    if not isinstance(raw, list):
        raise TrustAnchorError("trust policy keys are malformed")
    if not raw:
        raise TrustAnchorError("trust policy has no publisher keys")
    entries: list[Mapping[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, Mapping):
            raise TrustAnchorError("trust policy key entry is malformed")
        entries.append(entry)
    return entries


def _derived_key_id(public_key: str) -> str:
    try:
        from .root_custody import key_id_for_public_key

        return key_id_for_public_key(public_key)
    except Exception:
        return ""


def _trust_key_time(value: object, name: str) -> datetime | None:
    parsed = _parse_timestamp(value)
    if parsed is None:
        raise TrustAnchorError(f"{name} is malformed")
    return parsed


def _parse_policy_key(
    entry: Mapping[str, Any],
    view: Mapping[str, Any],
    revoked_ids: frozenset[str],
    policy_from: datetime | None,
    policy_until: datetime | None,
    default_epoch: int,
) -> _PolicyKey:
    public_key = _anchor_public_key(_trust_field(entry, "public_key"))
    if public_key is None:
        raise TrustAnchorError("trust anchor public key is missing or malformed")

    raw_key_id = _trust_field(entry, "key_id")
    if raw_key_id is _UNSET:
        key_id = _derived_key_id(public_key)
    elif isinstance(raw_key_id, str) and _KEY_ID_RE.fullmatch(raw_key_id):
        key_id = raw_key_id
    else:
        raise TrustAnchorError("trust anchor key_id is malformed")
    if not key_id:
        raise TrustAnchorError("trust anchor key_id is missing")

    raw_epoch = _trust_field(entry, "epoch")
    epoch = default_epoch if raw_epoch is _UNSET else raw_epoch
    if not isinstance(epoch, int) or isinstance(epoch, bool) or epoch < 0:
        raise TrustAnchorError("trust anchor epoch is malformed")

    raw_from = _trust_field(entry, "valid_from")
    valid_from = (
        policy_from
        if raw_from is _UNSET or raw_from is None
        else _trust_key_time(raw_from, "trust anchor valid_from")
    )
    raw_until = _trust_field(entry, "valid_until")
    valid_until = (
        policy_until
        if raw_until is _UNSET or raw_until is None
        else _trust_key_time(raw_until, "trust anchor valid_until")
    )
    if valid_until is None:
        raise TrustAnchorError("trust anchor valid_until is missing")
    if policy_until is not None and valid_until > policy_until:
        valid_until = policy_until

    raw_revoked = _trust_field(entry, "revoked")
    if raw_revoked is _UNSET:
        revoked = key_id in revoked_ids
    elif isinstance(raw_revoked, bool):
        revoked = raw_revoked or key_id in revoked_ids
    else:
        raise TrustAnchorError("trust anchor revoked flag is malformed")

    raw_repo = _trust_field(entry, "repo")
    repo = view.get("repo", "") if raw_repo is _UNSET else raw_repo
    if repo is None:
        repo = ""
    if not isinstance(repo, str) or (repo and not _is_repo(repo)):
        raise TrustAnchorError("trust anchor repo is malformed")

    raw_tenant = _trust_field(entry, "tenant")
    tenant = view.get("tenant", "") if raw_tenant is _UNSET else raw_tenant
    if tenant is None:
        tenant = ""
    if not isinstance(tenant, str) or (
        tenant and not _KEY_ID_RE.fullmatch(tenant)
    ):
        raise TrustAnchorError("trust anchor tenant is malformed")

    return _PolicyKey(
        public_key=public_key,
        key_id=key_id,
        epoch=epoch,
        valid_from=valid_from,
        valid_until=valid_until,
        revoked=revoked,
        repo=repo,
        tenant=tenant,
    )


def _anchor_inactive_reason(
    key: _PolicyKey,
    floor: int,
    current: datetime,
    repo: str,
    tenant: str,
) -> str | None:
    if key.revoked:
        return "trust anchor key is revoked"
    if key.epoch < floor:
        return "trust anchor epoch is below the epoch floor"
    if key.valid_from is not None and current < key.valid_from:
        return "trust anchor is not yet valid"
    if current >= key.valid_until:
        return "trust anchor is expired"
    if key.repo and key.repo != repo:
        return "trust anchor repo does not match the event"
    if key.tenant and key.tenant != tenant:
        return "trust anchor tenant does not match the event"
    return None


def select_trust_anchor(
    policy: object,
    *,
    key_id: str = "",
    repo: str = "",
    tenant: str = "",
    now: datetime | str | None = None,
    loader: TrustPolicyLoader | None = None,
) -> TrustAnchor:
    """Select exactly one active publisher key from a trusted policy.

    ``policy`` is either an already-trusted policy document or an opaque
    reference resolved by ``loader``. The loader is the root-signature/trust
    boundary: the publisher assumes its return value is the verified document,
    and never checks a root signature or reads a path itself. Selection fails
    closed on a missing/malformed/unsupported policy, zero keys, multiple
    active keys, an unknown signing key id, revocation, expiry, epoch below the
    policy floor, or a repository/tenant scope mismatch.
    """

    current = _coerce_now(now)
    if current is None:
        raise TrustAnchorError("evaluation time is malformed")

    document = policy
    if loader is not None:
        if not callable(loader):
            raise TrustAnchorError("trust policy loader is malformed")
        try:
            document = loader(policy)
        except Exception:
            raise TrustAnchorError("trust policy loader failed") from None
    elif not isinstance(policy, Mapping):
        raise TrustAnchorError("trust policy is missing or malformed")
    if not isinstance(document, Mapping):
        raise TrustAnchorError("trust policy is missing or malformed")

    unsafe = _unsafe_errors(document, "trust policy")
    if unsafe:
        raise TrustAnchorError(unsafe[0])

    view = _trust_policy_view(document)
    floor = _trust_policy_floor(view)

    policy_epoch: int | None = None
    if "epoch" in view:
        raw_epoch = view.get("epoch")
        if (
            not isinstance(raw_epoch, int)
            or isinstance(raw_epoch, bool)
            or raw_epoch < 0
        ):
            raise TrustAnchorError("trust policy epoch is malformed")
        if raw_epoch < floor:
            raise TrustAnchorError(
                "trust policy epoch is below the epoch floor"
            )
        policy_epoch = raw_epoch
    default_epoch = policy_epoch if policy_epoch is not None else 0

    revoked_ids = _trust_policy_revoked(view)
    policy_from = _trust_policy_time(view, "valid_from")
    policy_until = _trust_policy_time(view, "valid_until")
    if policy_from is not None and current < policy_from:
        raise TrustAnchorError("trust anchor is not yet valid")
    if policy_until is not None and current >= policy_until:
        raise TrustAnchorError("trust anchor is expired")

    keys = [
        _parse_policy_key(
            entry, view, revoked_ids, policy_from, policy_until, default_epoch
        )
        for entry in _trust_policy_entries(view)
    ]

    if key_id:
        matches = [key for key in keys if key.key_id == key_id]
        if not matches:
            raise TrustAnchorError(
                "gate signature key is not trusted by the trust policy"
            )
        if len(matches) > 1:
            raise TrustAnchorError(
                "trust policy has multiple active keys; selection is ambiguous"
            )
        selected = matches[0]
        reason = _anchor_inactive_reason(selected, floor, current, repo, tenant)
        if reason is not None:
            raise TrustAnchorError(reason)
    else:
        reasons = [
            _anchor_inactive_reason(key, floor, current, repo, tenant)
            for key in keys
        ]
        active = [key for key, reason in zip(keys, reasons) if reason is None]
        if len(active) > 1:
            raise TrustAnchorError(
                "trust policy has multiple active keys; selection is ambiguous"
            )
        if not active:
            if len(keys) == 1:
                raise TrustAnchorError(reasons[0] or "trust anchor is unusable")
            raise TrustAnchorError("trust policy has no active keys")
        selected = active[0]

    if selected.epoch < floor:
        raise TrustAnchorError("trust anchor epoch is below the epoch floor")
    return TrustAnchor(
        public_key=selected.public_key,
        key_id=selected.key_id,
        epoch=selected.epoch,
        valid_until=selected.valid_until,
        epoch_floor=floor,
        revoked_key_ids=revoked_ids,
        repo=selected.repo,
        tenant=selected.tenant,
    )


def _declared_bindings(value: dict[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    bindings: list[str] = []
    errors: list[str] = []
    containers: list[dict[str, Any]] = [value]
    for name in ("messageSignature", "gate_signature"):
        nested = value.get(name)
        if isinstance(nested, dict):
            containers.append(nested)
    for container in containers:
        for key in _BINDING_KEYS:
            if key not in container:
                continue
            candidate = container[key]
            if not _is_digest(candidate):
                errors.append("publisher evidence digest is malformed")
            elif candidate not in bindings:
                bindings.append(candidate)
    return tuple(bindings), tuple(sorted(set(errors)))


@dataclass(frozen=True)
class _SignatureInfo:
    kind: str = "none"
    digest: str = ""
    bindings: tuple[str, ...] = ()
    statement: dict[str, Any] | None = None
    errors: tuple[str, ...] = ()
    signatures: tuple[tuple[str, str], ...] = ()
    payload: bytes | None = None


def _signature_from_mapping(value: dict[str, Any]) -> _SignatureInfo | None:
    keys = set(value)
    if "payloadType" in keys or "payload" in keys:
        expected = {"payloadType", "payload", "signatures"}
        if keys != expected:
            return _SignatureInfo(errors=("gate signature envelope is malformed",))
        signatures = value.get("signatures")
        if not isinstance(signatures, list) or not signatures:
            return _SignatureInfo(errors=("gate signature is missing",))
        try:
            statement = envelope_statement(value)
        except (TypeError, ValueError):
            return _SignatureInfo(errors=("gate signature envelope is malformed",))
        payload = _dsse_payload(value)
        if payload is None:
            return _SignatureInfo(errors=("gate signature envelope is malformed",))
        return _SignatureInfo(
            kind="dsse",
            digest=_safe_digest(value),
            bindings=(_safe_digest(statement),),
            statement=statement,
            signatures=_signature_entries(signatures),
            payload=payload,
        )

    if "messageSignature" in keys:
        message = value.get("messageSignature")
        if not isinstance(message, dict):
            return _SignatureInfo(errors=("gate signature is malformed",))
        if not _signature_text(message.get("signature")):
            return _SignatureInfo(errors=("gate signature is missing",))
        bindings, errors = _declared_bindings(value)
        return _SignatureInfo(
            kind="sigstore",
            digest=_safe_digest(value),
            bindings=bindings,
            errors=errors,
            signatures=(
                (
                    _entry_key_id(message) or _top_key_id(value),
                    _entry_signature(message),
                ),
            ),
        )

    for name in ("signature", "gate_signature"):
        if name not in keys:
            continue
        candidate = value.get(name)
        if not _detached_signature_valid(candidate):
            return _SignatureInfo(errors=("gate signature is malformed",))
        bindings, errors = _declared_bindings(value)
        return _SignatureInfo(
            kind="detached",
            digest=_safe_digest(value),
            bindings=bindings,
            errors=errors,
            signatures=(
                (
                    _entry_key_id(candidate) or _top_key_id(value),
                    _entry_signature(candidate),
                ),
            ),
        )

    if "signatures" in keys:
        signatures = value.get("signatures")
        if not isinstance(signatures, list):
            return _SignatureInfo(errors=("gate signature is malformed",))
        if not signatures:
            return None
        errors = _signature_entry_errors(signatures, "gate signatures")
        if errors:
            return _SignatureInfo(errors=errors)
        bindings, binding_errors = _declared_bindings(value)
        return _SignatureInfo(
            kind="detached",
            digest=_safe_digest(value),
            bindings=bindings,
            errors=binding_errors,
            signatures=_signature_entries(signatures),
        )
    return None


def _locate_signature(
    evidence: object, permit: object, bundle: object
) -> _SignatureInfo:
    extra_errors: list[str] = []
    if isinstance(evidence, dict):
        info = _signature_from_mapping(evidence)
        if info is not None:
            return info
    elif evidence is not None:
        extra_errors.append("publisher evidence must be a JSON object")

    if isinstance(permit, dict):
        signatures = permit.get("signatures")
        if isinstance(signatures, list) and signatures:
            errors = _signature_entry_errors(signatures, "permit signatures")
            return _SignatureInfo(
                kind="permit-signatures",
                digest=_safe_digest(signatures),
                errors=errors,
                signatures=_signature_entries(signatures),
            )
        if signatures is not None and not isinstance(signatures, list):
            extra_errors.append("permit signatures are malformed")

    if isinstance(bundle, dict):
        signatures = bundle.get("signatures")
        if isinstance(signatures, list) and signatures:
            errors = _signature_entry_errors(signatures, "evidence bundle signatures")
            return _SignatureInfo(
                kind="bundle-signatures",
                digest=_safe_digest(signatures),
                errors=errors,
                signatures=_signature_entries(signatures),
            )
        if signatures is not None and not isinstance(signatures, list):
            extra_errors.append("evidence bundle signatures are malformed")

    return _SignatureInfo(errors=tuple(sorted(set(extra_errors))))


def _bundle_structure_errors(bundle: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    missing = sorted(name for name in _BUNDLE_REQUIRED if name not in bundle)
    if missing:
        errors.append(
            "evidence bundle is missing required fields: " + ", ".join(missing)
        )
    if "schema" in bundle and bundle.get("schema") != EVIDENCE_SCHEMA:
        errors.append("evidence bundle schema is not supported")
    for name in ("bundle_id", "change_id"):
        if name in bundle and not _is_text(bundle.get(name)):
            errors.append(f"evidence bundle {name} is malformed")
    if "repo" in bundle and not _is_repo(bundle.get("repo")):
        errors.append("evidence bundle repo is malformed")
    if "contract_digest" in bundle and not _is_digest(bundle.get("contract_digest")):
        errors.append("evidence bundle contract_digest is malformed")

    subject = bundle.get("subject")
    if "subject" in bundle:
        if not isinstance(subject, dict):
            errors.append("evidence bundle subject is malformed")
        else:
            for name in ("base_sha", "head_sha", "tree_sha"):
                if not _is_sha(subject.get(name)):
                    errors.append(f"evidence bundle subject {name} is malformed")
            if "patch_digest" in subject and not _is_digest(
                subject.get("patch_digest")
            ):
                errors.append("evidence bundle subject patch_digest is malformed")

    policy = bundle.get("policy")
    if "policy" in bundle:
        if not isinstance(policy, dict):
            errors.append("evidence bundle policy is malformed")
        else:
            if not _is_digest(policy.get("bundle_digest")):
                errors.append("evidence bundle policy digest is malformed")
            risk = policy.get("risk_class")
            if risk is not None and risk not in _RISKS:
                errors.append("evidence bundle policy risk_class is malformed")

    for name in ("producer", "verifier", "execution", "tests", "ci_oidc"):
        if name in bundle and not isinstance(bundle.get(name), dict):
            errors.append(f"evidence bundle {name} is malformed")

    gate = bundle.get("gate_verdict")
    if "gate_verdict" in bundle:
        if not isinstance(gate, dict):
            errors.append("evidence bundle gate_verdict is malformed")
        elif gate.get("verdict") not in _VERDICTS:
            errors.append("evidence bundle gate verdict is malformed")

    if "verdict" in bundle and bundle.get("verdict") not in _VERDICTS:
        errors.append("evidence bundle verdict is malformed")
    if "created_at" in bundle and _parse_timestamp(bundle.get("created_at")) is None:
        errors.append("evidence bundle created_at is malformed")
    if "nonce" in bundle and not _is_text(bundle.get("nonce")):
        errors.append("evidence bundle nonce is malformed")

    signatures = bundle.get("signatures")
    if "signatures" in bundle:
        if not isinstance(signatures, list):
            errors.append("evidence bundle signatures are malformed")
        elif signatures:
            errors.extend(_signature_entry_errors(signatures, "evidence bundle signatures"))
    return errors


def _permit_structure_errors(permit: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    missing = sorted(name for name in _PERMIT_REQUIRED if name not in permit)
    if missing:
        errors.append("permit is missing required fields: " + ", ".join(missing))
    if "schema" in permit and permit.get("schema") != PERMIT_SCHEMA:
        errors.append("permit schema is not supported")
    if "phase" in permit and permit.get("phase") not in {"admission", "consumption"}:
        errors.append("permit phase is malformed")
    for name in ("permit_id", "change_id", "merge_group_ref", "consumption_slot"):
        if name in permit and not _is_text(permit.get(name)):
            errors.append(f"permit {name} is malformed")
    nonce = permit.get("nonce")
    if "nonce" in permit and (not isinstance(nonce, str) or len(nonce) < 16):
        errors.append("permit nonce is malformed")
    if "repo" in permit and not _is_repo(permit.get("repo")):
        errors.append("permit repo is malformed")
    for name in (
        "contract_digest",
        "policy_digest",
        "gate_digest",
        "evidence_bundle_digest",
        "authority_set_hash",
        "revocation_digest",
    ):
        if name in permit and not _is_digest(permit.get(name)):
            errors.append(f"permit {name} is malformed")
    for name in ("base_sha", "head_sha", "head_tree_sha", "result_tree_sha"):
        if name in permit and not _is_sha(permit.get(name)):
            errors.append(f"permit {name} is malformed")
    if "risk_class" in permit and permit.get("risk_class") not in _RISKS:
        errors.append("permit risk_class is malformed")
    for name in ("epoch", "ledger_seq"):
        value = permit.get(name)
        if name in permit and (
            not isinstance(value, int) or isinstance(value, bool) or value < 0
        ):
            errors.append(f"permit {name} is malformed")
    for name in ("app_id", "installation_id", "check_run_id"):
        if name in permit and not _is_int(permit.get(name)):
            errors.append(f"permit {name} is malformed")
    for name in ("issued_at", "expires_at"):
        if name in permit and _parse_timestamp(permit.get(name)) is None:
            errors.append(f"permit {name} is malformed")
    if "ci_oidc" in permit and not isinstance(permit.get("ci_oidc"), dict):
        errors.append("permit ci_oidc is malformed")
    root_key_id = permit.get("root_key_id")
    if "root_key_id" in permit and root_key_id is not None and not isinstance(
        root_key_id, str
    ):
        errors.append("permit root_key_id is malformed")
    for name in ("verification_digest", "artifact_digest", "test_set_digest"):
        if name in permit and not isinstance(permit.get(name), str):
            errors.append(f"permit {name} is malformed")
    for name in ("admission_digest", "admission_quorum_digest"):
        if name in permit and not _is_digest(permit.get(name)):
            errors.append(f"permit {name} is malformed")
    if "admission_ok" in permit and not isinstance(permit.get("admission_ok"), bool):
        errors.append("permit admission_ok is malformed")
    signatures = permit.get("signatures")
    if "signatures" in permit:
        if not isinstance(signatures, list):
            errors.append("permit signatures are malformed")
        elif signatures:
            errors.extend(_signature_entry_errors(signatures, "permit signatures"))
    return errors


def _verdict_errors(bundle: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    gate = bundle.get("gate_verdict")
    if isinstance(gate, dict) and gate.get("verdict") in _VERDICTS:
        if gate.get("verdict") != "PASS":
            errors.append("evidence bundle gate verdict is not PASS")
    verdict = bundle.get("verdict")
    if verdict in _VERDICTS and verdict != "PASS":
        errors.append("evidence bundle verdict is not PASS")
    return errors


def _replay_errors(
    evidence: object,
    permit: object,
    bundle: object,
    delivery_id: object,
    seen_delivery_ids: object,
    seen_nonces: object,
) -> tuple[list[str], list[str]]:
    blocking: list[str] = []
    action: list[str] = []

    valid_delivery_id = ""
    if delivery_id is not None:
        if not isinstance(delivery_id, str) or not _is_id(delivery_id):
            blocking.append("delivery id is malformed")
        else:
            valid_delivery_id = delivery_id

    deliveries = _string_tuple(seen_delivery_ids)
    if deliveries is None:
        blocking.append("seen delivery ids are malformed")
    elif valid_delivery_id and valid_delivery_id in deliveries:
        action.append("replay or duplicate signal")

    nonces = _string_tuple(seen_nonces)
    if nonces is None:
        blocking.append("seen nonces are malformed")
    else:
        known_nonces = {
            value
            for value in (
                bundle.get("nonce") if isinstance(bundle, dict) else None,
                permit.get("nonce") if isinstance(permit, dict) else None,
            )
            if isinstance(value, str) and value
        }
        if known_nonces & set(nonces):
            action.append("replay or duplicate signal")

    if isinstance(evidence, dict):
        for name in ("replay", "replayed", "duplicate", "nonce_seen", "delivery_duplicate"):
            if name not in evidence:
                continue
            value = evidence.get(name)
            if value is True:
                action.append("replay or duplicate signal")
            elif isinstance(value, str) and value.strip().lower() in {
                "true",
                "yes",
                "duplicate",
                "replayed",
            }:
                action.append("replay or duplicate signal")
            elif value not in (False, None):
                blocking.append("replay signal is malformed")
        top_delivery_id = evidence.get("delivery_id")
        top_prior_ids = (
            _string_tuple(evidence.get("seen_delivery_ids"))
            if "seen_delivery_ids" in evidence
            else ()
        )
        if top_prior_ids is None:
            blocking.append("seen delivery ids are malformed")
        elif isinstance(top_delivery_id, str) and top_delivery_id in top_prior_ids:
            action.append("replay or duplicate signal")
        top_nonce = evidence.get("nonce")
        top_seen_nonces = (
            _string_tuple(evidence.get("seen_nonces"))
            if "seen_nonces" in evidence
            else ()
        )
        if top_seen_nonces is None:
            blocking.append("seen nonces are malformed")
        elif isinstance(top_nonce, str) and top_nonce in top_seen_nonces:
            action.append("replay or duplicate signal")
        for container_name in ("replay", "delivery"):
            container = evidence.get(container_name)
            if not isinstance(container, dict):
                continue
            for name in ("duplicate", "replayed", "nonce_seen", "delivery_duplicate"):
                value = container.get(name)
                if value is True:
                    action.append("replay or duplicate signal")
                elif isinstance(value, str) and value.strip().lower() in {
                    "true",
                    "yes",
                    "duplicate",
                    "replayed",
                }:
                    action.append("replay or duplicate signal")
                elif value not in (None, False) and name in container:
                    blocking.append("replay signal is malformed")
            current_id = container.get("delivery_id")
            prior_ids = container.get("seen_delivery_ids")
            prior = _string_tuple(prior_ids)
            if prior is None:
                blocking.append("seen delivery ids are malformed")
            elif isinstance(current_id, str) and current_id in prior:
                action.append("replay or duplicate signal")
    return blocking, action


@dataclass(frozen=True)
class PublisherRequest:
    """A host-neutral request to verify what a publisher may report.

    ``bundle`` is the change-harness evidence bundle, ``permit`` is the merge
    permit, and ``evidence`` is the gate-signature evidence (a DSSE envelope, a
    sigstore bundle, or a detached signature descriptor). The request carries no
    forge-specific change label. ``verifier`` and ``public_key`` are optional:
    supplying either opts into cryptographic signature verification, and the
    publisher never asks for, accepts, or stores private key material.

    ``trust_policy`` (with an optional ``trust_policy_loader``) instead opts
    into anchor selection: the policy must yield exactly one active key for the
    signing key id, and that key is used whether or not the caller also supplied
    ``public_key``. ``tenant`` is the event tenant the anchor is scoped to.
    """

    bundle: object
    permit: object
    evidence: object
    repo: object
    base_sha: object
    head_sha: object
    tree_sha: object
    policy_digest: object
    check_name: object
    now: datetime | str | None = None
    delivery_id: str | None = None
    seen_delivery_ids: tuple[str, ...] = ()
    seen_nonces: tuple[str, ...] = ()
    verifier: VerifierPort | None = None
    public_key: object = None
    trust_policy: object = None
    trust_policy_loader: TrustPolicyLoader | None = None
    tenant: object = None


@dataclass(frozen=True)
class PublisherResult:
    """A fail-closed publication verdict. It never authorizes a merge."""

    ok: bool
    status: str
    reasons: tuple[str, ...]
    check_name: str
    repo: str
    base_sha: str
    head_sha: str
    tree_sha: str
    policy_digest: str
    permit_id: str = ""
    permit_digest: str = ""
    evidence_bundle_digest: str = ""
    gate_signature_digest: str = ""
    idempotency_key: str = ""
    signature_verification: str = SIGNATURE_UNAVAILABLE
    signature_format: str = "none"
    authorizes_merge: bool = False
    policy_decision: str = "not_evaluated"
    merge: str = "not_performed"

    def __post_init__(self) -> None:
        if not isinstance(self.ok, bool):
            raise ValueError("ok must be a bool")
        if self.status not in _STATUSES:
            raise ValueError("status must be success, action_required, or blocking")
        if self.ok != (self.status == STATUS_SUCCESS):
            raise ValueError("ok must be true exactly when status is success")
        if self.signature_verification not in _SIGNATURE_STATES:
            raise ValueError(
                "signature_verification must be unavailable, verified, or failed"
            )
        if (
            self.signature_verification == SIGNATURE_VERIFIED
            and self.signature_format == "none"
        ):
            raise ValueError("a verified signature must have a signature format")
        if self.authorizes_merge:
            raise ValueError("publisher results never authorize merge")
        if isinstance(self.reasons, (str, bytes)) or not isinstance(
            self.reasons, Iterable
        ):
            raise ValueError("reasons must be an iterable of strings")
        reasons = tuple(self.reasons)
        if not all(isinstance(reason, str) and reason for reason in reasons):
            raise ValueError("reasons must contain non-empty strings")
        object.__setattr__(self, "reasons", reasons)

    @property
    def success(self) -> bool:
        return self.ok

    @property
    def evidence_digest(self) -> str:
        return self.evidence_bundle_digest

    @property
    def cryptographic_trust(self) -> bool:
        return self.ok and self.signature_verification == SIGNATURE_VERIFIED

    def to_dict(self) -> dict[str, Any]:
        """A deterministic, secret-free result document."""

        return {
            "schema": PUBLISHER_SCHEMA,
            "ok": self.ok,
            "status": self.status,
            "reasons": list(self.reasons),
            "check_name": self.check_name,
            "repo": self.repo,
            "base_sha": self.base_sha,
            "head_sha": self.head_sha,
            "tree_sha": self.tree_sha,
            "policy_digest": self.policy_digest,
            "permit_id": self.permit_id,
            "permit_digest": self.permit_digest,
            "evidence_bundle_digest": self.evidence_bundle_digest,
            "evidence_digest": self.evidence_bundle_digest,
            "gate_signature_digest": self.gate_signature_digest,
            "idempotency_key": self.idempotency_key,
            "signature_verification": self.signature_verification,
            "signature_format": self.signature_format,
            "cryptographic_trust": self.cryptographic_trust,
            "authorizes_merge": False,
            "policy_decision": self.policy_decision,
            "merge": self.merge,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))


def verify_publisher_input(
    bundle: object,
    permit: object,
    evidence: object,
    *,
    repo: object,
    base_sha: object,
    head_sha: object,
    tree_sha: object,
    policy_digest: object,
    check_name: object,
    now: datetime | str | None = None,
    delivery_id: str | None = None,
    seen_delivery_ids: Iterable[str] = (),
    seen_nonces: Iterable[str] = (),
    verifier: VerifierPort | None = None,
    public_key: object = None,
    trust_policy: object = None,
    trust_policy_loader: TrustPolicyLoader | None = None,
    tenant: object = None,
) -> PublisherResult:
    """Verify that a publisher may report success for the exact change.

    The result can be ``success`` only when the evidence bundle, permit, and
    gate-signature evidence agree on repository, base, head, result tree, policy
    digest, and evidence digest. Missing, malformed, expired, mismatched, or
    replayed input becomes ``blocking`` or ``action_required``.

    Supplying ``verifier`` and/or ``public_key`` opts into cryptographic
    verification. A verifier without a public key is blocking; a public key
    without a verifier uses the local Ed25519 custody primitive. Supplying
    ``trust_policy`` (or a ``trust_policy_loader``) selects the key from a
    root-trusted policy instead: exactly one active, unrevoked, unexpired key
    at or above the policy epoch floor, scoped to the event repo/tenant, must
    exist. Without any of these, the structural result is returned with
    ``signature_verification: "unavailable"`` and ``cryptographic_trust:
    false``. This function never decides policy, never merges, never handles a
    private key, and never calls the network.
    """

    request = PublisherRequest(
        bundle=bundle,
        permit=permit,
        evidence=evidence,
        repo=repo,
        base_sha=base_sha,
        head_sha=head_sha,
        tree_sha=tree_sha,
        policy_digest=policy_digest,
        check_name=check_name,
        now=now,
        delivery_id=delivery_id,
        seen_delivery_ids=tuple(seen_delivery_ids),
        seen_nonces=tuple(seen_nonces),
        verifier=verifier,
        public_key=public_key,
        trust_policy=trust_policy,
        trust_policy_loader=trust_policy_loader,
        tenant=tenant,
    )
    return verify_publisher_request(request)


def verify_publisher_request(request: PublisherRequest) -> PublisherResult:
    if not isinstance(request, PublisherRequest):
        raise TypeError("request must be a PublisherRequest")

    blocking: list[str] = []
    action: list[str] = []

    repo = _scope_text(request.repo, _is_repo)
    if not repo:
        blocking.append("event repo is malformed")
    base = _scope_text(request.base_sha, _is_sha)
    if not base:
        blocking.append("event base_sha is malformed")
    head = _scope_text(request.head_sha, _is_sha)
    if not head:
        blocking.append("event head_sha is malformed")
    tree = _scope_text(request.tree_sha, _is_sha)
    if not tree:
        blocking.append("event tree_sha is malformed")
    policy = _scope_text(request.policy_digest, _is_digest)
    if not policy:
        blocking.append("event policy_digest is malformed")
    check_name = _scope_text(request.check_name, _is_check_name)
    if not check_name:
        blocking.append("event check_name is malformed")
    tenant = ""
    if request.tenant is not None:
        tenant = _scope_text(request.tenant, _is_id)
        if not tenant:
            blocking.append("event tenant is malformed")

    current = _coerce_now(request.now)
    if current is None:
        blocking.append("evaluation time is malformed")

    bundle = request.bundle
    permit = request.permit
    evidence = request.evidence

    if bundle is None:
        blocking.append("evidence bundle is missing")
    elif not isinstance(bundle, dict):
        blocking.append("evidence bundle must be a JSON object")
    else:
        blocking.extend(_bundle_structure_errors(bundle))
        action.extend(_verdict_errors(bundle))
    if isinstance(bundle, dict):
        blocking.extend(_unsafe_errors(bundle, "evidence bundle"))

    if permit is None:
        blocking.append("permit is missing")
    elif not isinstance(permit, dict):
        blocking.append("permit must be a JSON object")
    else:
        blocking.extend(_permit_structure_errors(permit))

    if evidence is None:
        blocking.append("publisher evidence is missing")
    elif not isinstance(evidence, dict):
        blocking.append("publisher evidence must be a JSON object")
    elif not evidence:
        blocking.append("publisher evidence is missing")
    if isinstance(evidence, dict):
        blocking.extend(_unsafe_errors(evidence, "publisher evidence"))

    bundle_digest = _safe_digest(bundle) if isinstance(bundle, dict) else ""
    permit_digest = _safe_digest(permit) if isinstance(permit, dict) else ""

    signature = _locate_signature(evidence, permit, bundle)
    if signature.kind == "none":
        blocking.extend(signature.errors)
        blocking.append("gate signature is missing")
    else:
        blocking.extend(signature.errors)

    if signature.statement is not None and bundle_digest:
        statement_digest = _safe_digest(signature.statement)
        if statement_digest != bundle_digest:
            action.append("publisher evidence does not match the evidence bundle")
    if bundle_digest:
        for binding in signature.bindings:
            if binding and binding != bundle_digest:
                action.append("publisher evidence does not match the evidence bundle")
                break

    anchor: TrustAnchor | None = None
    anchor_requested = (
        request.trust_policy is not None
        or request.trust_policy_loader is not None
    )
    if anchor_requested:
        if request.trust_policy_loader is not None and not callable(
            request.trust_policy_loader
        ):
            blocking.append("trust policy loader is malformed")
        elif current is not None:
            signature_key_ids = sorted(
                {
                    key_id
                    for key_id, _value in signature.signatures
                    if key_id
                }
            )
            if len(signature_key_ids) > 1:
                blocking.append(
                    "gate signature names multiple keys; trust anchor selection "
                    "is ambiguous"
                )
            else:
                try:
                    anchor = select_trust_anchor(
                        request.trust_policy,
                        key_id=signature_key_ids[0] if signature_key_ids else "",
                        repo=repo,
                        tenant=tenant,
                        now=current,
                        loader=request.trust_policy_loader,
                    )
                except (TrustAnchorError, ValueError) as exc:
                    blocking.append(str(exc))

    verification_requested = (
        anchor_requested
        or request.verifier is not None
        or request.public_key is not None
    )
    signature_verification = SIGNATURE_UNAVAILABLE
    if verification_requested:
        signature_verification = SIGNATURE_FAILED
        if anchor_requested and anchor is None:
            # Anchor selection already failed closed; never fall back to a
            # caller-supplied key when a trusted policy was requested.
            pass
        else:
            verifier: VerifierPort | None = request.verifier
            key_mismatch = False
            public_key: str | None
            if anchor is not None:
                public_key = anchor.public_key
                if request.public_key is not None:
                    supplied = _public_key_text(request.public_key)
                    if supplied != public_key:
                        blocking.append(
                            "publisher public key does not match the trust anchor"
                        )
                        key_mismatch = True
            else:
                public_key = _public_key_text(request.public_key)
            if public_key is None:
                blocking.append("publisher public key is missing or malformed")
            if verifier is None:
                verifier = _default_verify_signature
            elif not _verifier_supported(verifier):
                blocking.append("publisher signature verifier is malformed")
                verifier = None
            if not key_mismatch and public_key is not None and verifier is not None:
                payload = signature.payload
                if payload is None and permit_digest and bundle_digest:
                    payload = gate_signing_payload(permit_digest, bundle_digest)
                if not signature.signatures:
                    blocking.append("gate signature is missing")
                elif payload is None:
                    blocking.append("gate signature payload is unavailable")
                elif any(
                    _call_verifier(verifier, payload, value, public_key)
                    for _key_id, value in signature.signatures
                ):
                    signature_verification = SIGNATURE_VERIFIED
                else:
                    blocking.append("gate signature verification failed")

    if isinstance(bundle, dict) and isinstance(permit, dict):
        bundle_subject = bundle.get("subject")
        bundle_policy = bundle.get("policy")
        permit_checks = (
            ("repo", permit.get("repo"), bundle.get("repo"), repo),
            (
                "base_sha",
                permit.get("base_sha"),
                bundle_subject.get("base_sha")
                if isinstance(bundle_subject, dict)
                else None,
                base,
            ),
            (
                "head_sha",
                permit.get("head_sha"),
                bundle_subject.get("head_sha")
                if isinstance(bundle_subject, dict)
                else None,
                head,
            ),
            (
                "result tree",
                permit.get("result_tree_sha"),
                bundle_subject.get("tree_sha")
                if isinstance(bundle_subject, dict)
                else None,
                tree,
            ),
            (
                "policy_digest",
                permit.get("policy_digest"),
                bundle_policy.get("bundle_digest")
                if isinstance(bundle_policy, dict)
                else None,
                policy,
            ),
        )
        for name, permit_value, bundle_value, expected in permit_checks:
            if isinstance(permit_value, str) and expected and permit_value != expected:
                action.append(f"permit {name} does not match the event")
            if isinstance(bundle_value, str) and expected and bundle_value != expected:
                action.append(f"evidence bundle {name} does not match the event")

        if (
            isinstance(permit.get("head_tree_sha"), str)
            and isinstance(bundle_subject, dict)
            and isinstance(bundle_subject.get("tree_sha"), str)
            and permit.get("head_tree_sha") != bundle_subject.get("tree_sha")
        ):
            action.append("permit head_tree_sha does not match the evidence bundle")
        if (
            isinstance(permit.get("change_id"), str)
            and isinstance(bundle.get("change_id"), str)
            and permit.get("change_id") != bundle.get("change_id")
        ):
            action.append("permit change_id does not match the evidence bundle")
        if (
            isinstance(permit.get("contract_digest"), str)
            and isinstance(bundle.get("contract_digest"), str)
            and permit.get("contract_digest") != bundle.get("contract_digest")
        ):
            action.append("permit contract_digest does not match the evidence bundle")
        if bundle_digest and isinstance(permit.get("evidence_bundle_digest"), str):
            if permit.get("evidence_bundle_digest") != bundle_digest:
                action.append(
                    "permit evidence_bundle_digest does not match the evidence bundle"
                )
        if permit.get("admission_ok") is False:
            action.append("permit admission is not ok")

    if isinstance(permit, dict) and current is not None:
        issued = _parse_timestamp(permit.get("issued_at"))
        expires = _parse_timestamp(permit.get("expires_at"))
        if issued is not None and expires is not None:
            if expires <= issued:
                blocking.append("permit validity window is inverted")
            elif current < issued:
                action.append("permit is not yet valid")
            elif current >= expires:
                action.append("permit is expired")

    replay_blocking, replay_action = _replay_errors(
        evidence,
        permit,
        bundle,
        request.delivery_id,
        request.seen_delivery_ids,
        request.seen_nonces,
    )
    blocking.extend(replay_blocking)
    action.extend(replay_action)

    if isinstance(evidence, dict) and isinstance(evidence.get("signatures"), list):
        key_ids = [
            entry.get("keyid", entry.get("key_id"))
            for entry in evidence["signatures"]
            if isinstance(entry, dict)
        ]
        if len(key_ids) != len(set(key_ids)):
            action.append("replay or duplicate signal")

    permit_id = ""
    if isinstance(permit, dict):
        candidate = permit.get("permit_id")
        if isinstance(candidate, str) and _is_id(candidate):
            permit_id = candidate

    idempotency_key = ""
    if repo and base and head and tree and policy and check_name:
        idempotency_key = _safe_digest(
            {
                "schema": "change-harness/publisher-idempotency/v0.1",
                "tenant": tenant,
                "repo": repo,
                "base_sha": base,
                "head_sha": head,
                "tree_sha": tree,
                "policy_digest": policy,
                "check_name": check_name,
                "delivery_id": request.delivery_id if _is_id(request.delivery_id) else "",
            }
        )

    # Anchor mode reports "verified" only when the anchor, the signature, and
    # every evidence/permit/event binding all agree. A valid signature over
    # mismatched evidence is not cryptographic trust.
    if (
        anchor is not None
        and signature_verification == SIGNATURE_VERIFIED
        and any("does not match" in reason for reason in action)
    ):
        signature_verification = SIGNATURE_FAILED

    reasons = tuple(sorted(set(blocking + action)))
    if blocking:
        status = STATUS_BLOCKING
    elif action:
        status = STATUS_ACTION_REQUIRED
    else:
        status = STATUS_SUCCESS

    return PublisherResult(
        ok=status == STATUS_SUCCESS,
        status=status,
        reasons=reasons,
        check_name=check_name,
        repo=repo,
        base_sha=base,
        head_sha=head,
        tree_sha=tree,
        policy_digest=policy,
        permit_id=permit_id,
        permit_digest=permit_digest,
        evidence_bundle_digest=bundle_digest,
        gate_signature_digest=signature.digest,
        idempotency_key=idempotency_key,
        signature_verification=signature_verification,
        signature_format=signature.kind,
    )


__all__ = [
    "GATE_SIGNATURE_SCHEMA",
    "PUBLISHER_SCHEMA",
    "TRUST_POLICY_SCHEMA",
    "PublisherRequest",
    "PublisherResult",
    "PublisherVerifier",
    "SIGNATURE_FAILED",
    "SIGNATURE_UNAVAILABLE",
    "SIGNATURE_VERIFIED",
    "TrustAnchor",
    "TrustAnchorError",
    "TrustPolicyLoader",
    "gate_signing_payload",
    "select_trust_anchor",
    "verify_publisher_input",
    "verify_publisher_request",
]
