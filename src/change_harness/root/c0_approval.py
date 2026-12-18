"""Per-change C0 approval verification primitives.

The verifier branch is wired into verification/verify.py behind an explicit
policy opt-in; no shipped policy declares c0_approval. It provides the pure
payload/seat/threshold rules without embedding policy in a CLI, and signature
verification is injected by the caller.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol

SignatureVerifier = Callable[[bytes, str, Path], bool]
_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")


def canonical_payload(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


@dataclass(frozen=True)
class C0Proof:
    role: str
    key_id: str
    public_key: Path
    signature: str
    seat: str | None = None
    principal: str | None = None
    independence: str = "claimed"


class NonceStore(Protocol):
    def consume(self, nonce: str) -> bool: ...


class InMemoryNonceStore:
    def __init__(self) -> None:
        self._used: set[str] = set()

    def consume(self, nonce: str) -> bool:
        if not nonce or nonce in self._used:
            return False
        self._used.add(nonce)
        return True


class FileNonceStore:
    """Durable one-file-per-nonce store; O_EXCL makes consumption atomic."""

    def __init__(self, directory: Path) -> None:
        self._directory = Path(directory)
        self._directory.mkdir(parents=True, exist_ok=True)

    def consume(self, nonce: str) -> bool:
        if not nonce:
            return False
        name = hashlib.sha256(nonce.encode("utf-8")).hexdigest()
        path = self._directory / name
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            return False
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write("consumed\n")
            handle.flush()
            os.fsync(handle.fileno())
        return True


def verify_c0_approval(
    payload: dict[str, Any],
    proofs: list[C0Proof],
    verify_signature: SignatureVerifier,
    *,
    root_threshold: int = 2,
    seat_threshold: int = 2,
    now: datetime | None = None,
    nonce_store: NonceStore | None = None,
    seat_registry: Any = None,
) -> list[str]:
    """Return an empty list only when the per-change C0 approval is valid."""
    errors: list[str] = []
    now = now or datetime.now(timezone.utc)
    if (
        not isinstance(root_threshold, int)
        or isinstance(root_threshold, bool)
        or root_threshold < 2
    ):
        errors.append("root_threshold must be at least 2")
    if (
        not isinstance(seat_threshold, int)
        or isinstance(seat_threshold, bool)
        or seat_threshold < 2
    ):
        errors.append("seat_threshold must be at least 2")
    for field in (
        "repo",
        "base_sha",
        "head_sha",
        "candidate_tree",
        "policy_digest",
        "epoch",
        "c0_paths_digest",
        "evidence_collection_digest",
        "evidence_summary_digest",
        "verifier_provenance_digest",
        "seat_registry_digest",
        "nonce",
        "issued_at",
        "expires_at",
    ):
        if not payload.get(field):
            errors.append(f"missing payload field: {field}")
    registry_version = payload.get("seat_registry_version")
    if (
        not isinstance(registry_version, int)
        or isinstance(registry_version, bool)
        or registry_version < 1
    ):
        errors.append("seat_registry_version must be a positive integer")
    registry_epoch = payload.get("seat_registry_epoch")
    if (
        not isinstance(registry_epoch, int)
        or isinstance(registry_epoch, bool)
        or registry_epoch < 0
    ):
        errors.append("seat_registry_epoch must be a non-negative integer")
    if errors:
        return errors

    for field in ("base_sha", "head_sha", "candidate_tree"):
        if _SHA40_RE.fullmatch(str(payload.get(field))) is None:
            errors.append(f"{field} must be 40 hex characters")
    for field in (
        "policy_digest",
        "c0_paths_digest",
        "evidence_collection_digest",
        "evidence_summary_digest",
        "verifier_provenance_digest",
        "seat_registry_digest",
    ):
        if _SHA256_RE.fullmatch(str(payload.get(field))) is None:
            errors.append(f"{field} must be sha256:<64 hex>")
    epoch = payload.get("epoch")
    if not isinstance(epoch, int) or isinstance(epoch, bool) or epoch < 0:
        errors.append("epoch must be a non-negative integer")
    nonce = payload.get("nonce")
    if not isinstance(nonce, str) or not nonce.strip():
        errors.append("nonce must be a non-empty string")
    if errors:
        return errors

    try:
        expires = datetime.fromisoformat(str(payload["expires_at"]).replace("Z", "+00:00"))
        issued = datetime.fromisoformat(str(payload["issued_at"]).replace("Z", "+00:00"))
    except ValueError:
        return ["issued_at/expires_at are not ISO-8601"]
    if expires <= now:
        errors.append("C0 approval is expired")
    if issued > now:
        errors.append("C0 approval is not yet valid")
    if expires <= issued:
        errors.append("expires_at must be after issued_at")

    canonical = canonical_payload(payload)
    root_proofs = [proof for proof in proofs if proof.role == "root"]
    seat_proofs = [proof for proof in proofs if proof.role == "c0-seat"]
    if any(proof.role not in ("root", "c0-seat") for proof in proofs):
        errors.append("unknown proof role")
    if len(root_proofs) < root_threshold:
        errors.append("root threshold not met")
    if len(seat_proofs) < seat_threshold:
        errors.append("C0 seat threshold not met")
    if len({proof.key_id for proof in root_proofs}) != len(root_proofs):
        errors.append("root key ids are not distinct")
    if len({str(proof.public_key) for proof in root_proofs}) != len(root_proofs):
        errors.append("root public keys are not distinct")
    if len({proof.key_id for proof in seat_proofs}) != len(seat_proofs):
        errors.append("C0 seat key ids are not distinct")
    root_key_ids = {proof.key_id for proof in root_proofs}
    seat_key_ids = {proof.key_id for proof in seat_proofs}
    root_public_keys = {str(proof.public_key) for proof in root_proofs}
    seat_public_keys = {str(proof.public_key) for proof in seat_proofs}
    if root_key_ids & seat_key_ids:
        errors.append("root and C0 seat key ids must be distinct")
    if root_public_keys & seat_public_keys:
        errors.append("root and C0 seat public keys must be distinct")
    if len({str(proof.public_key) for proof in seat_proofs}) != len(seat_proofs):
        errors.append("C0 seat public keys are not distinct")
    if len({proof.seat for proof in seat_proofs}) != len(seat_proofs):
        errors.append("C0 seat ids are not distinct")
    if len({proof.principal for proof in seat_proofs}) != len(seat_proofs):
        errors.append("C0 seat principals are not distinct")
    if any(not proof.seat or not proof.principal for proof in seat_proofs):
        errors.append("C0 seat proof lacks seat/principal")
    if seat_registry is not None:
        if (
            hasattr(seat_registry, "signature_verified")
            and getattr(seat_registry, "signature_verified") is not True
        ):
            errors.append("C0 seat registry is not verified")
        bindings = getattr(seat_registry, "bindings", None)
        if not isinstance(bindings, Mapping):
            errors.append("C0 seat registry has no bindings")
        else:
            registry_bindings = {
                (getattr(binding, "seat", None), getattr(binding, "principal", None)): binding
                for binding in bindings.values()
            }
            for proof in seat_proofs:
                binding = registry_bindings.get((proof.seat, proof.principal))
                if binding is None:
                    errors.append(
                        f"C0 seat proof is not in the seat registry: {proof.seat}"
                    )
                    continue
                registered_key = getattr(binding, "key_id", None)
                if not isinstance(registered_key, str) or not registered_key:
                    errors.append(
                        f"C0 seat registry binding has no content-signing key: {proof.seat}"
                    )
                elif registered_key != proof.key_id:
                    errors.append(
                        f"C0 seat proof key does not match the seat registry: {proof.seat}"
                    )
    if not any(proof.independence == "verified" for proof in seat_proofs):
        errors.append("C0 approval requires at least one verified independent/security seat")
    for proof in proofs:
        if not verify_signature(canonical, proof.signature, proof.public_key):
            errors.append(f"invalid signature for {proof.role}:{proof.key_id}")
    if nonce_store is not None and not nonce_store.consume(str(payload["nonce"])):
        errors.append("C0 approval nonce was already consumed")
    return errors
