"""In-toto DSSE envelope primitives with injected signature ports.

The module models the DSSE envelope shape, its canonical serialization, and the
DSSE pre-authentication encoding (PAE). It performs no cryptography: signing and
verification are supplied by callers.

The bytes that are signed and verified are always
``PAE(payloadType, payload)``. The envelope ``payload`` is the base64 encoding of
the canonical payload bytes, and each envelope ``sig`` is the base64 encoding of
the raw signature bytes returned by the injected signer.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable
from typing import Any, Final

PAYLOAD_TYPE: Final = "application/vnd.in-toto+json"
_DSSE_PREFIX: Final = b"DSSEv1"

_ENVELOPE_FIELDS: Final = frozenset({"payloadType", "payload", "signatures"})
_SIGNATURE_FIELDS: Final = frozenset({"keyid", "sig"})


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _mapping(value: object, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    return value


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _no_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _decode_base64(value: str, name: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except ValueError as exc:
        raise ValueError(f"{name} must be valid base64") from exc


def _decode_payload(payload: str) -> bytes:
    return _decode_base64(payload, "payload")


def pae(payload_type: str, payload: bytes) -> bytes:
    """Return the DSSE pre-authentication encoding of ``payload``.

    The format is exactly::

        "DSSEv1 " + len(payloadType) + " " + payloadType + " " +
        len(payload) + " " + payload

    Both lengths are decimal ASCII byte counts, and ``payloadType`` is UTF-8
    encoded. A verifier must reconstruct these exact bytes before checking a
    signature; it must never verify the raw payload alone.
    """
    if not isinstance(payload_type, str) or not payload_type:
        raise ValueError("payload_type must be a non-empty string")
    if not isinstance(payload, (bytes, bytearray, memoryview)):
        raise TypeError("payload must be bytes")
    payload_bytes = bytes(payload)
    payload_type_bytes = payload_type.encode("utf-8")
    return b"".join(
        (
            _DSSE_PREFIX,
            b" ",
            str(len(payload_type_bytes)).encode("ascii"),
            b" ",
            payload_type_bytes,
            b" ",
            str(len(payload_bytes)).encode("ascii"),
            b" ",
            payload_bytes,
        )
    )


def _signature(value: object, index: int) -> dict[str, str]:
    mapping = _mapping(value, f"signatures[{index}]")
    if set(mapping) != _SIGNATURE_FIELDS:
        raise ValueError(f"signatures[{index}] must contain keyid and sig")
    keyid = _text(mapping["keyid"], f"signatures[{index}].keyid")
    sig = _text(mapping["sig"], f"signatures[{index}].sig")
    _decode_base64(sig, f"signatures[{index}].sig")
    return {"keyid": keyid, "sig": sig}


def _validate_envelope(envelope: object) -> tuple[dict[str, Any], bytes]:
    mapping = _mapping(envelope, "envelope")
    if set(mapping) != _ENVELOPE_FIELDS:
        raise ValueError("envelope must contain payloadType, payload, and signatures")
    payload_type = _text(mapping["payloadType"], "payloadType")
    if payload_type != PAYLOAD_TYPE:
        raise ValueError(f"payloadType must be {PAYLOAD_TYPE}")
    payload = _text(mapping["payload"], "payload")
    signatures = mapping["signatures"]
    if not isinstance(signatures, list) or not signatures:
        raise ValueError("signatures must be a non-empty list")
    normalized = {
        "payloadType": payload_type,
        "payload": payload,
        "signatures": [_signature(item, index) for index, item in enumerate(signatures)],
    }
    return normalized, _decode_payload(payload)


def create_envelope(
    statement: dict[str, Any],
    signer: Callable[[bytes], tuple[str, bytes | bytearray | memoryview | str]],
) -> dict[str, Any]:
    """Build a DSSE envelope over the canonical JSON bytes of a statement.

    The injected ``signer`` receives the exact PAE bytes and returns
    ``(keyid, signature)``. ``signature`` may be raw signature bytes or an
    already base64-encoded string; the envelope always stores the canonical
    base64 form.
    """
    _mapping(statement, "statement")
    if not callable(signer):
        raise TypeError("signer must be callable")
    try:
        payload_bytes = _canonical_json(statement).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("statement must be canonical JSON") from exc
    signed = signer(pae(PAYLOAD_TYPE, payload_bytes))
    if not isinstance(signed, tuple) or len(signed) != 2:
        raise ValueError("signer must return a (keyid, sig) tuple")
    keyid = _text(signed[0], "keyid")
    raw_sig = signed[1]
    if isinstance(raw_sig, str):
        signature_bytes = _decode_base64(raw_sig, "sig")
    elif isinstance(raw_sig, (bytes, bytearray, memoryview)):
        signature_bytes = bytes(raw_sig)
    else:
        raise ValueError("signature must be bytes or a base64 string")
    if not signature_bytes:
        raise ValueError("signature must not be empty")
    return {
        "payloadType": PAYLOAD_TYPE,
        "payload": base64.b64encode(payload_bytes).decode("ascii"),
        "signatures": [
            {
                "keyid": keyid,
                "sig": base64.b64encode(signature_bytes).decode("ascii"),
            }
        ],
    }


def envelope_statement(envelope: dict[str, Any]) -> dict[str, Any]:
    """Return the JSON object statement from a strictly validated envelope."""
    _, payload_bytes = _validate_envelope(envelope)
    try:
        statement = json.loads(
            payload_bytes.decode("utf-8"),
            object_pairs_hook=_no_duplicate_pairs,
        )
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("payload must decode to a UTF-8 JSON object") from exc
    if not isinstance(statement, dict):
        raise ValueError("payload must decode to a JSON object")
    return statement


def verify_envelope(
    envelope: dict[str, Any],
    verifier: Callable[[bytes, str, bytes], bool],
) -> bool:
    """Return True only when every signature verifies over the exact PAE bytes.

    ``verifier`` receives ``(pae_bytes, keyid, raw_signature_bytes)``. Malformed
    envelopes, verifier exceptions, and any result other than the singleton True
    reject the envelope.
    """
    if not callable(verifier):
        raise TypeError("verifier must be callable")
    try:
        normalized, payload_bytes = _validate_envelope(envelope)
        authentication = pae(normalized["payloadType"], payload_bytes)
    except ValueError:
        return False
    for signature in normalized["signatures"]:
        try:
            raw_sig = _decode_base64(signature["sig"], "sig")
            if verifier(authentication, signature["keyid"], raw_sig) is not True:
                return False
        except Exception:
            return False
    return True


def envelope_digest(envelope: dict[str, Any]) -> str:
    """Return the canonical sha256 digest of a validated envelope."""
    normalized, _ = _validate_envelope(envelope)
    digest = hashlib.sha256(_canonical_json(normalized).encode("utf-8")).hexdigest()
    return "sha256:" + digest