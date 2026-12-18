"""DSSE payload/envelope helpers for DecisionReceipt and LandingReceipt.

This module defines the target wire contract only. It does not issue permits,
consume leases, or decide a landing; callers supply the already-adjudicated
payload fields and signer/verifier ports.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable, Mapping
from typing import Any

DECISION_PAYLOAD_TYPE = "application/vnd.change-harness.decision-receipt.v1+json"
LANDING_PAYLOAD_TYPE = "application/vnd.change-harness.landing-receipt.v1+json"

DECISION_REQUIRED = frozenset(
    {
        "schema",
        "decision_id",
        "landing_object_id",
        "policy_digest",
        "evidence_collection_digest",
        "evidence_summary_digest",
        "verifier_provenance_digest",
        "root_manifest_digest",
        "epoch",
        "root_checkpoint_seq",
        "root_checkpoint_digest",
        "root_checkpoint_state",
        "freeze_seq",
        "freeze_record_digest",
        "ledger_checkpoint_seq",
        "ledger_checkpoint_digest",
        "seat_registry_digest",
        "seat_registry_version",
        "seat_registry_epoch",
        "independence_class",
        "verdict",
        "coverage",
        "issued_at",
        "expires_at",
        "nonce",
    }
)
LANDING_REQUIRED = frozenset(
    {
        "schema",
        "receipt_id",
        "decision_receipt_digest",
        "permit_digest",
        "landing_object_id",
        "landed_tree",
        "landed_members",
        "consumption_seq",
        "ledger_checkpoint_seq",
        "ledger_checkpoint_digest",
        "coverage",
        "issued_at",
        "nonce",
    }
)
_DECISION_FORBIDDEN = frozenset({"permit_id", "permit_digest", "landed_tree", "consumption_seq"})
_VERDICTS = frozenset({"ALLOW", "DENY", "INCOMPLETE"})
_INDEPENDENCE = frozenset({"claimed", "verified"})


class ReceiptError(ValueError):
    """The receipt payload or envelope is invalid."""


def _digest_ok(value: Any) -> bool:
    return (
        isinstance(value, str)
        and value.startswith("sha256:")
        and len(value) == 71
        and all(ch in "0123456789abcdef" for ch in value[7:])
    )


def _canonical(payload: Mapping[str, Any]) -> bytes:
    try:
        return json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ReceiptError(f"payload is not canonical JSON: {exc}") from exc


def _require_digest(payload: Mapping[str, Any], fields: tuple[str, ...]) -> None:
    for field in fields:
        if not _digest_ok(payload.get(field)):
            raise ReceiptError(f"{field} must be sha256:<64 hex>")


def validate_decision_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise ReceiptError("decision receipt payload must be an object")
    missing = DECISION_REQUIRED - set(payload)
    if missing:
        raise ReceiptError("decision receipt missing fields: " + ", ".join(sorted(missing)))
    forbidden = _DECISION_FORBIDDEN & set(payload)
    if forbidden:
        raise ReceiptError(
            "decision receipt must not bind a permit/landing: " + ", ".join(sorted(forbidden))
        )
    if payload.get("schema") != "change-harness/decision-receipt/v1":
        raise ReceiptError("decision receipt schema mismatch")
    if payload.get("verdict") not in _VERDICTS:
        raise ReceiptError("decision receipt verdict must be ALLOW/DENY/INCOMPLETE")
    if payload.get("independence_class") not in _INDEPENDENCE:
        raise ReceiptError("independence_class must be claimed|verified")
    if "c0_approval_digest" in payload and not _digest_ok(
        payload.get("c0_approval_digest")
    ):
        raise ReceiptError("c0_approval_digest must be sha256:<64 hex>")
    _require_digest(
        payload,
        (
            "landing_object_id",
            "policy_digest",
            "evidence_collection_digest",
            "evidence_summary_digest",
            "verifier_provenance_digest",
            "root_manifest_digest",
            "root_checkpoint_digest",
            "freeze_record_digest",
            "ledger_checkpoint_digest",
            "seat_registry_digest",
        ),
    )
    return dict(payload)


def validate_landing_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise ReceiptError("landing receipt payload must be an object")
    missing = LANDING_REQUIRED - set(payload)
    if missing:
        raise ReceiptError("landing receipt missing fields: " + ", ".join(sorted(missing)))
    if payload.get("schema") != "change-harness/landing-receipt/v1":
        raise ReceiptError("landing receipt schema mismatch")
    if not isinstance(payload.get("landed_members"), list) or not payload["landed_members"]:
        raise ReceiptError("landed_members must be a non-empty list")
    if not isinstance(payload.get("consumption_seq"), int) or payload["consumption_seq"] < 1:
        raise ReceiptError("consumption_seq must be a positive integer")
    _require_digest(
        payload,
        (
            "decision_receipt_digest",
            "permit_digest",
            "landing_object_id",
            "ledger_checkpoint_digest",
        ),
    )
    return dict(payload)


def _pae(payload_type: str, payload: bytes) -> bytes:
    type_bytes = payload_type.encode("utf-8")
    return (
        b"DSSEv1 "
        + str(len(type_bytes)).encode("ascii")
        + b" "
        + type_bytes
        + b" "
        + str(len(payload)).encode("ascii")
        + b" "
        + payload
    )


def build_envelope(
    payload_type: str,
    payload: Mapping[str, Any],
    signer: Callable[[bytes], tuple[str, bytes]],
) -> dict[str, Any]:
    """Build a DSSE envelope; ``signer`` receives PAE bytes and returns (keyid, sig)."""

    body = _canonical(payload)
    keyid, signature = signer(_pae(payload_type, body))
    if not isinstance(keyid, str) or not keyid:
        raise ReceiptError("signer returned an empty keyid")
    if not isinstance(signature, (bytes, bytearray)) or not signature:
        raise ReceiptError("signer returned an empty signature")
    return {
        "payloadType": payload_type,
        "payload": base64.b64encode(body).decode("ascii"),
        "signatures": [
            {
                "keyid": keyid,
                "sig": base64.b64encode(bytes(signature)).decode("ascii"),
            }
        ],
    }


def verify_envelope(
    envelope: Mapping[str, Any],
    payload_type: str,
    verifier: Callable[[str, bytes, bytes], bool],
) -> dict[str, Any]:
    """Verify every signature over the exact DSSE PAE bytes and return the payload."""

    if not isinstance(envelope, Mapping) or set(envelope) != {
        "payloadType",
        "payload",
        "signatures",
    }:
        raise ReceiptError("envelope must contain payloadType, payload, signatures")
    if envelope.get("payloadType") != payload_type:
        raise ReceiptError("envelope payloadType mismatch")
    raw = envelope.get("payload")
    signatures = envelope.get("signatures")
    if not isinstance(raw, str) or not isinstance(signatures, list) or not signatures:
        raise ReceiptError("envelope payload/signatures are invalid")
    try:
        body = base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise ReceiptError("envelope payload is not base64") from exc
    authentication = _pae(payload_type, body)
    for item in signatures:
        if not isinstance(item, Mapping):
            raise ReceiptError("signature entry is not an object")
        keyid = item.get("keyid")
        sig_b64 = item.get("sig")
        if not isinstance(keyid, str) or not isinstance(sig_b64, str):
            raise ReceiptError("signature entry needs keyid and sig")
        try:
            signature = base64.b64decode(sig_b64, validate=True)
        except Exception as exc:
            raise ReceiptError("signature is not base64") from exc
        if verifier(keyid, authentication, signature) is not True:
            raise ReceiptError("receipt signature failed")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReceiptError("envelope payload is not JSON") from exc
    if not isinstance(payload, dict):
        raise ReceiptError("envelope payload must be an object")
    return payload


def build_decision_envelope(
    payload: Mapping[str, Any],
    signer: Callable[[bytes], tuple[str, bytes]],
) -> dict[str, Any]:
    return build_envelope(
        DECISION_PAYLOAD_TYPE, validate_decision_payload(payload), signer
    )


def build_landing_envelope(
    payload: Mapping[str, Any],
    signer: Callable[[bytes], tuple[str, bytes]],
) -> dict[str, Any]:
    return build_envelope(
        LANDING_PAYLOAD_TYPE, validate_landing_payload(payload), signer
    )


def payload_digest(payload: Mapping[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(_canonical(payload)).hexdigest()


def envelope_digest(envelope: Mapping[str, Any]) -> str:
    """Return ``sha256:<hex>`` over the JCS canonical DSSE envelope."""

    return "sha256:" + hashlib.sha256(_canonical(envelope)).hexdigest()


def _consume_nonce(nonce_store: Any, nonce: str) -> None:
    if nonce_store is None:
        return
    consume = getattr(nonce_store, "consume", None)
    if not callable(consume):
        raise ReceiptError("nonce_store must expose consume(nonce)")
    if consume(nonce) is not True:
        raise ReceiptError("receipt nonce was already used")


def verify_decision_receipt(
    envelope: Mapping[str, Any],
    verifier: Callable[[str, bytes, bytes], bool],
    *,
    permit: Mapping[str, Any] | None = None,
    nonce_store: Any = None,
) -> dict[str, Any]:
    """Verify a DecisionReceipt DSSE envelope and optionally bind it to a permit."""

    payload = validate_decision_payload(
        verify_envelope(envelope, DECISION_PAYLOAD_TYPE, verifier)
    )
    if payload.get("verdict") != "ALLOW":
        raise ReceiptError("only an ALLOW decision receipt can authorize a permit")
    if permit is not None:
        expected = permit.get("decision_receipt_digest")
        if not isinstance(expected, str) or not expected:
            raise ReceiptError("permit does not bind a decision_receipt_digest")
        if expected != envelope_digest(envelope):
            raise ReceiptError("permit decision_receipt_digest mismatch")
        approval = permit.get("c0_approval")
        if isinstance(approval, Mapping) and approval.get("payload_digest") is not None:
            expected_approval = approval.get("payload_digest")
            if payload.get("c0_approval_digest") != expected_approval:
                raise ReceiptError("decision receipt c0_approval_digest mismatch")
        permit_object = permit.get("landing_object_id")
        if isinstance(permit_object, str) and permit_object != payload.get("landing_object_id"):
            raise ReceiptError("decision receipt landing_object_id mismatch")
    _consume_nonce(nonce_store, str(payload["nonce"]))
    return payload


def verify_landing_receipt(
    envelope: Mapping[str, Any],
    verifier: Callable[[str, bytes, bytes], bool],
    *,
    permit: Mapping[str, Any] | None = None,
    landed_tree: str | None = None,
    nonce_store: Any = None,
) -> dict[str, Any]:
    """Verify a LandingReceipt DSSE envelope and bind it to permit/tree."""

    payload = validate_landing_payload(
        verify_envelope(envelope, LANDING_PAYLOAD_TYPE, verifier)
    )
    if permit is not None:
        from ..evidence.canonical import digest
        from .lease import LeaseError, landing_object_id_from_permit

        if payload.get("permit_digest") != digest(permit):
            raise ReceiptError("landing receipt permit_digest mismatch")
        try:
            object_id = landing_object_id_from_permit(permit)
        except LeaseError as exc:
            raise ReceiptError(f"permit subject is invalid: {exc}") from exc
        if payload.get("landing_object_id") != object_id:
            raise ReceiptError("landing receipt landing_object_id mismatch")
        authorized = permit.get("candidate_tree_sha") or permit.get("result_tree_sha")
        if payload.get("landed_tree") != authorized:
            raise ReceiptError("landing receipt landed_tree mismatch")
        decision_digest = permit.get("decision_receipt_digest")
        if isinstance(decision_digest, str) and decision_digest:
            if payload.get("decision_receipt_digest") != decision_digest:
                raise ReceiptError("landing receipt decision_receipt_digest mismatch")
    if landed_tree is not None and payload.get("landed_tree") != landed_tree:
        raise ReceiptError("landing receipt landed_tree mismatch")
    _consume_nonce(nonce_store, str(payload["nonce"]))
    return payload


__all__ = [
    "DECISION_PAYLOAD_TYPE",
    "LANDING_PAYLOAD_TYPE",
    "ReceiptError",
    "build_decision_envelope",
    "build_envelope",
    "build_landing_envelope",
    "envelope_digest",
    "payload_digest",
    "validate_decision_payload",
    "validate_landing_payload",
    "verify_decision_receipt",
    "verify_envelope",
    "verify_landing_receipt",
]
