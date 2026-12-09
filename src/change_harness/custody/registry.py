"""Load and verify a root-owned seat registry document.

The document schema is ``change-harness/seat-registry/v0.1``. It binds a
``(seat, principal)`` pair to the vendor, model family, framework, and context
the seat is allowed to occupy, together with a positive ``version`` and a
non-negative ``epoch``. An optional ``key_id`` names the key that root associates
with each binding.

A signed document carries one ``signature`` envelope::

    "signature": {
      "key_id": "<root or verifier key id>",
      "payload": "<base64 of the canonical registry bytes>",
      "digest": "sha256:<hex of the canonical registry bytes>",
      "value": "<opaque signature returned by the injected signer>"
    }

The canonical bytes are compact, sorted JSON of the whole document with the
``signature`` field removed. This module performs no cryptography: signing and
verification are injected ports, so no private key material is handled here.
Callers that load a signed document must supply a verifier; a load without one is
metadata-only and is never marked verified.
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
from pathlib import Path
from types import MappingProxyType
from typing import Any

from ..verification.attestation import SeatBinding, SeatRegistry

SEAT_REGISTRY_SCHEMA = "change-harness/seat-registry/v0.1"
DEFAULT_VERSION = 1
DEFAULT_EPOCH = 0
SIGNATURE_FIELD = "signature"

_BINDING_FIELDS = ("seat", "principal", "vendor", "model_family", "framework", "context")
_OPTIONAL_BINDING_FIELDS = ("key_id", "identity")
_TOP_LEVEL_FIELDS = frozenset(
    {"schema", "version", "epoch", "bindings", "description", SIGNATURE_FIELD}
)
_SIGNATURE_FIELDS = frozenset({"key_id", "payload", "digest", "value"})
_DIGEST_PATTERN = re.compile(r"(?:sha256:)?([0-9a-fA-F]{64})\Z")


class SeatRegistryError(ValueError):
    """A seat registry document is empty, malformed, or inconsistent."""


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SeatRegistryError(f"{name} must be a non-empty string")
    return value


def _bounded_int(value: object, name: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise SeatRegistryError(f"{name} must be an integer >= {minimum}")
    return value


def validate_version(value: object) -> int:
    """Return ``value`` as a valid registry version (an integer >= 1)."""

    return _bounded_int(value, "version", minimum=1)


def validate_epoch(value: object) -> int:
    """Return ``value`` as a valid registry epoch (an integer >= 0)."""

    return _bounded_int(value, "epoch", minimum=0)


def _digest_hex(value: str) -> str:
    match = _DIGEST_PATTERN.fullmatch(value)
    if match is None:
        raise SeatRegistryError("signature digest must be sha256:<64 hex characters>")
    return match.group(1).lower()


def _reject_private_material(value: str, name: str) -> None:
    upper = value.upper()
    if "PRIVATE" in upper or "BEGIN " in upper:
        raise SeatRegistryError(f"{name} must not contain private key material")


@dataclass(frozen=True)
class LoadedSeatRegistry(SeatRegistry):
    """A :class:`SeatRegistry` plus read-only registry metadata.

    ``key_ids`` maps ``(seat, principal)`` to the key identifier from the
    document. Bindings without ``key_id`` are absent from the map. ``version``
    and ``epoch`` come from the document. ``signature_key_id`` is the key id of
    the signature envelope, if any, and ``signature_verified`` is true only when
    :func:`verify_registry` accepted the envelope with an injected verifier.
    """

    key_ids: Mapping[tuple[str, str], str] = field(default_factory=dict)
    identities: Mapping[tuple[str, str], str] = field(default_factory=dict)
    version: int = DEFAULT_VERSION
    epoch: int = DEFAULT_EPOCH
    signature_key_id: str | None = None
    signature_verified: bool = False

    def __post_init__(self) -> None:
        super().__post_init__()
        derived = {
            key: binding.key_id
            for key, binding in self.bindings.items()
            if binding.key_id is not None
        }
        supplied = dict(self.key_ids)
        if supplied and supplied != derived:
            raise ValueError("key_ids do not match bindings")
        object.__setattr__(self, "key_ids", MappingProxyType(derived))
        derived_identities = {
            key: binding.identity
            for key, binding in self.bindings.items()
            if binding.identity is not None
        }
        object.__setattr__(
            self, "identities", MappingProxyType(derived_identities)
        )


def _binding(raw: object, index: int) -> tuple[SeatBinding, str | None]:
    if not isinstance(raw, dict):
        raise SeatRegistryError(f"binding {index} must be an object")
    unknown = set(raw) - set(_BINDING_FIELDS) - set(_OPTIONAL_BINDING_FIELDS)
    if unknown:
        raise SeatRegistryError(
            f"binding {index} has unknown fields: {', '.join(sorted(unknown))}"
        )
    required_values = {
        name: _text(raw.get(name), f"binding {index} {name}")
        for name in _BINDING_FIELDS
    }
    key_id = None
    if "key_id" in raw:
        key_id = _text(raw["key_id"], f"binding {index} key_id")
    identity = None
    if "identity" in raw:
        identity = _text(raw["identity"], f"binding {index} identity")
    if (key_id is None) == (identity is None):
        raise SeatRegistryError(
            f"binding {index} must declare exactly one of key_id or identity"
        )
    return (
        SeatBinding(
            seat=required_values["seat"],
            principal=required_values["principal"],
            vendor=required_values["vendor"],
            model_family=required_values["model_family"],
            framework=required_values["framework"],
            context=required_values["context"],
            key_id=key_id,
            identity=identity,
        ),
        key_id,
    )


def _signature_envelope(raw: object) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise SeatRegistryError("signature must be an object")
    unknown = set(raw) - _SIGNATURE_FIELDS
    if unknown:
        raise SeatRegistryError(
            f"signature has unknown fields: {', '.join(sorted(unknown))}"
        )
    missing = _SIGNATURE_FIELDS - set(raw)
    if missing:
        raise SeatRegistryError(
            f"signature is missing fields: {', '.join(sorted(missing))}"
        )
    envelope = {
        name: _text(raw[name], f"signature {name}")
        for name in ("key_id", "payload", "digest", "value")
    }
    _reject_private_material(envelope["key_id"], "signature key_id")
    _reject_private_material(envelope["value"], "signature value")
    _digest_hex(envelope["digest"])
    try:
        payload = base64.b64decode(envelope["payload"], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SeatRegistryError("signature payload must be valid base64") from exc
    if not payload:
        raise SeatRegistryError("signature payload must not be empty")
    return envelope


def _parse(
    data: object,
) -> tuple[
    list[SeatBinding],
    dict[tuple[str, str], str],
    dict[tuple[str, str], str],
    int,
    int,
    dict[str, str] | None,
]:
    if not isinstance(data, dict):
        raise SeatRegistryError("seat registry must be a JSON object")
    unknown = set(data) - _TOP_LEVEL_FIELDS
    if unknown:
        raise SeatRegistryError(
            f"seat registry has unknown fields: {', '.join(sorted(unknown))}"
        )
    if data.get("schema") != SEAT_REGISTRY_SCHEMA:
        raise SeatRegistryError("unexpected seat registry schema")
    if "description" in data:
        _text(data["description"], "description")
    if "version" not in data:
        raise SeatRegistryError("seat registry requires a version")
    if "epoch" not in data:
        raise SeatRegistryError("seat registry requires an epoch")
    version = validate_version(data["version"])
    epoch = validate_epoch(data["epoch"])

    envelope = None
    if SIGNATURE_FIELD in data:
        envelope = _signature_envelope(data[SIGNATURE_FIELD])

    raw_bindings = data.get("bindings")
    if not isinstance(raw_bindings, list):
        raise SeatRegistryError("seat registry requires a bindings list")
    if not raw_bindings:
        raise SeatRegistryError("seat registry requires at least one binding")

    bindings: list[SeatBinding] = []
    key_ids: dict[tuple[str, str], str] = {}
    identities: dict[tuple[str, str], str] = {}
    seen: set[tuple[str, str]] = set()
    seen_key_ids: set[str] = set()
    seen_identities: set[str] = set()
    for index, raw in enumerate(raw_bindings):
        binding, key_id = _binding(raw, index)
        key = (binding.seat, binding.principal)
        if key in seen:
            raise SeatRegistryError("duplicate seat/principal binding")
        seen.add(key)
        bindings.append(binding)
        if key_id is not None:
            if key_id in seen_key_ids:
                raise SeatRegistryError(f"duplicate key_id: {key_id}")
            seen_key_ids.add(key_id)
            key_ids[key] = key_id
        if binding.identity is not None:
            if binding.identity in seen_identities:
                raise SeatRegistryError(f"duplicate identity: {binding.identity}")
            seen_identities.add(binding.identity)
            identities[key] = binding.identity
    return bindings, key_ids, identities, version, epoch, envelope


def _payload_object(document: object) -> dict[str, Any]:
    if not isinstance(document, dict):
        raise SeatRegistryError("seat registry must be a JSON object")
    return {key: value for key, value in document.items() if key != SIGNATURE_FIELD}


def canonical_registry_bytes(document: object) -> bytes:
    """Return the canonical bytes that a registry signature covers.

    The signature field is excluded. Everything else, including ``version`` and
    ``epoch``, is serialized as compact, key-sorted, ASCII JSON so independent
    producers and verifiers derive identical bytes.
    """

    payload = _payload_object(document)
    try:
        return json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise SeatRegistryError("seat registry is not JSON-serializable") from exc


def registry_digest(document: object) -> str:
    """Return ``sha256:<hex>`` over :func:`canonical_registry_bytes`."""

    return "sha256:" + hashlib.sha256(canonical_registry_bytes(document)).hexdigest()


def _signer_value(signer: object, payload: bytes) -> str:
    if hasattr(signer, "sign") and callable(signer.sign):  # type: ignore[attr-defined]
        result = signer.sign(payload)  # type: ignore[attr-defined]
    elif callable(signer):
        result = signer(payload)
    else:
        raise SeatRegistryError("signer must be callable or expose sign(payload)")
    if hasattr(result, "signature"):
        result = result.signature
    if not isinstance(result, str) or not result.strip():
        raise SeatRegistryError("signer must return a non-empty signature string")
    _reject_private_material(result, "signature value")
    return result


def sign_registry(
    document: object,
    *,
    key_id: str,
    signer: Callable[[bytes], object],
    version: int | None = None,
    epoch: int | None = None,
) -> dict[str, Any]:
    """Return a copy of ``document`` with one signature envelope attached.

    Signing is injected: ``signer`` receives the canonical bytes and returns an
    opaque non-empty signature string (or an object with a ``signature``
    attribute). No private key is read, stored, or emitted here. ``version`` and
    ``epoch`` default to the document values, then to the schema defaults, and
    are always bound by the signed bytes. An existing signature is replaced, so
    the output never contains duplicate envelopes.
    """

    if not isinstance(document, dict):
        raise SeatRegistryError("seat registry must be a JSON object")
    base = _payload_object(document)
    if version is None:
        version = base.get("version", DEFAULT_VERSION)
    if epoch is None:
        epoch = base.get("epoch", DEFAULT_EPOCH)
    base["version"] = validate_version(version)
    base["epoch"] = validate_epoch(epoch)
    key_id = _text(key_id, "signature key_id")
    _reject_private_material(key_id, "signature key_id")

    _parse(base)
    payload = canonical_registry_bytes(base)
    value = _signer_value(signer, payload)

    ordered: dict[str, Any] = {
        name: base[name]
        for name in ("schema", "version", "epoch", "description", "bindings")
        if name in base
    }
    ordered[SIGNATURE_FIELD] = {
        "key_id": key_id,
        "payload": base64.b64encode(payload).decode("ascii"),
        "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
        "value": value,
    }
    return ordered


def _known_key_ids(known_key_ids: object) -> set[str] | None:
    if known_key_ids is None:
        return None
    if isinstance(known_key_ids, str):
        return {known_key_ids}
    if isinstance(known_key_ids, Mapping):
        return {str(key) for key in known_key_ids}
    if isinstance(known_key_ids, Iterable):
        return {str(key) for key in known_key_ids}
    raise SeatRegistryError("known_key_ids must be a string, mapping, or iterable")


def _resolve_verifier(verifier: object, key_id: str) -> object:
    if isinstance(verifier, Mapping):
        if key_id not in verifier:
            raise SeatRegistryError(f"unknown signature key_id: {key_id}")
        return verifier[key_id]
    return verifier


def _call_verifier(verifier: object, payload: bytes, signature: str, key_id: str) -> bool:
    if hasattr(verifier, "verify") and callable(verifier.verify):  # type: ignore[attr-defined]
        function = verifier.verify  # type: ignore[attr-defined]
    else:
        function = verifier
    if not callable(function):
        raise SeatRegistryError("signature verifier must be callable")
    try:
        result = function(payload, signature)
    except TypeError as exc:
        try:
            result = function(payload, signature, key_id)
        except TypeError:
            raise exc
    if hasattr(result, "ok"):
        result = result.ok
    return result is True


def verify_registry(
    document: object,
    verifier: object,
    *,
    known_key_ids: object = None,
    expected_version: int | None = None,
    expected_epoch: int | None = None,
) -> LoadedSeatRegistry:
    """Verify a signed registry and return it as a :class:`LoadedSeatRegistry`.

    Verification fails closed on a missing or malformed envelope, an unknown
    ``key_id``, a canonical digest or embedded payload mismatch, a version or
    epoch mismatch, or a verifier that does not return ``True``. ``verifier`` may
    be a callable ``(payload, signature) -> bool``, an object with
    ``verify(payload, signature)``, or a mapping from ``key_id`` to such a
    verifier. When ``known_key_ids`` is supplied, the envelope key must be in it.
    """

    bindings, key_ids, identities, version, epoch, envelope = _parse(document)
    if envelope is None:
        raise SeatRegistryError("seat registry signature is missing")
    key_id = envelope["key_id"]

    known = _known_key_ids(known_key_ids)
    if known is not None and key_id not in known:
        raise SeatRegistryError(f"unknown signature key_id: {key_id}")
    if expected_version is not None:
        expected = validate_version(expected_version)
        if version != expected:
            raise SeatRegistryError("seat registry version mismatch")
    if expected_epoch is not None:
        expected = validate_epoch(expected_epoch)
        if epoch != expected:
            raise SeatRegistryError("seat registry epoch mismatch")

    payload = canonical_registry_bytes(document)
    digest_hex = hashlib.sha256(payload).hexdigest()
    if not hmac.compare_digest(digest_hex, _digest_hex(envelope["digest"])):
        raise SeatRegistryError("seat registry digest mismatch")
    try:
        embedded = base64.b64decode(envelope["payload"], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SeatRegistryError("signature payload must be valid base64") from exc
    if not hmac.compare_digest(embedded, payload):
        raise SeatRegistryError("signature payload does not match the registry")

    function = _resolve_verifier(verifier, key_id)
    if not _call_verifier(function, payload, envelope["value"], key_id):
        raise SeatRegistryError("seat registry signature is invalid")

    return LoadedSeatRegistry(
        {(binding.seat, binding.principal): binding for binding in bindings},
        key_ids,
        identities,
        version=version,
        epoch=epoch,
        signature_key_id=key_id,
        signature_verified=True,
    )


def load_seat_registry(
    path: Path | str,
    verifier: object = None,
    *,
    known_key_ids: object = None,
    expected_version: int | None = None,
    expected_epoch: int | None = None,
    require_signature: bool = False,
) -> LoadedSeatRegistry:
    """Load and validate a seat registry document from ``path``.

    Without ``verifier`` the document is parsed as metadata only, even when it
    carries a signature. With ``verifier`` the signature is mandatory and
    :func:`verify_registry` must accept it; the returned registry then has
    ``signature_verified`` set to ``True``. ``require_signature`` without a
    verifier fails closed because an unverified envelope is not trust evidence.
    """

    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SeatRegistryError(f"cannot read seat registry: {path}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SeatRegistryError(f"seat registry is not valid JSON: {path}") from exc

    if verifier is not None:
        return verify_registry(
            data,
            verifier,
            known_key_ids=known_key_ids,
            expected_version=expected_version,
            expected_epoch=expected_epoch,
        )

    bindings, key_ids, identities, version, epoch, envelope = _parse(data)
    if require_signature:
        if envelope is None:
            raise SeatRegistryError("seat registry signature is missing")
        raise SeatRegistryError("a signature verifier is required to verify a seat registry")
    return LoadedSeatRegistry(
        {(binding.seat, binding.principal): binding for binding in bindings},
        key_ids,
        identities,
        version=version,
        epoch=epoch,
        signature_key_id=envelope["key_id"] if envelope is not None else None,
    )
