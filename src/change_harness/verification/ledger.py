"""Local single-use permit ledger for the M2 rehearsal stage.

Records can be signed with an Ed25519 ledger key and a signed checkpoint can be
written over the record set. P0 keeps the checkpoint as a local artifact that an
operator pins as a Git tag/release asset; there is no Rekor/Trillian dependency.
Unsigned legacy records remain readable but are not authoritative when trusted
keys are configured.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ..evidence.canonical import canonical_bytes, digest
from .lease import Lease, LeaseError, LeaseStore, landing_object_id_from_permit

_TREE_RE = re.compile(r"^[0-9a-f]{40}$")
CHECKPOINT_SCHEMA = "change-harness/ledger-checkpoint/v0.1"


def _permit_c0_approval_digest(permit: Mapping[str, Any]) -> str | None:
    direct = permit.get("c0_approval_digest")
    if isinstance(direct, str) and direct:
        return direct
    approval = permit.get("c0_approval")
    if isinstance(approval, Mapping):
        payload = approval.get("payload_digest")
        if isinstance(payload, str) and payload:
            return payload
    return None


@dataclass(frozen=True)
class LedgerResult:
    ok: bool
    state: str
    reason: str
    record: dict[str, Any] | None = None


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def parse_trusted_keys(values: Iterable[str]) -> dict[str, str]:
    """Parse repeatable ``KEY_ID=BASE64_PUBLIC_KEY`` ledger trust anchors."""

    import re

    from ..root.root_custody import CustodyError, key_id_for_public_key

    trusted: dict[str, str] = {}
    for value in values:
        if not isinstance(value, str) or "=" not in value:
            raise ValueError(
                "--ledger-trusted-key must be KEY_ID=BASE64_PUBLIC_KEY"
            )
        key_id, public_key = value.split("=", 1)
        if re.fullmatch(r"[0-9a-f]{64}", key_id) is None:
            raise ValueError("ledger trusted key id must be a sha256 fingerprint")
        if not public_key:
            raise ValueError("ledger trusted key has an empty public key")
        try:
            derived = key_id_for_public_key(public_key)
        except CustodyError as exc:
            raise ValueError(f"ledger trusted public key is invalid: {exc}") from None
        if derived != key_id:
            raise ValueError("ledger trusted key id does not match the public key")
        trusted[key_id] = public_key
    return trusted


def load_signing_key(path: Any, passphrase: str) -> Any:
    """Load a passphrase-encrypted Ed25519 ledger signing key."""

    from ..root.root_custody import EncryptedFileStore

    return EncryptedFileStore(path, passphrase).load()


def _canonical_record_bytes(record: Mapping[str, Any]) -> bytes:
    unsigned = dict(record)
    unsigned.pop("signature", None)
    return canonical_bytes(unsigned)


def sign_ledger_record(
    record: Mapping[str, Any], signing_key: Any
) -> dict[str, Any]:
    """Return a copy of ``record`` with a detached-content Ed25519 signature.

    The signature covers the canonical record without the ``signature`` field,
    so adding the signature cannot change what was signed. The key is a
    :class:`change_harness.root.root_custody.RootKeyMaterial`; importing that
    module lazily keeps the ledger usable without the optional bootstrap extra.
    """

    from ..root.root_custody import sign_payload

    unsigned = dict(record)
    unsigned.pop("signature", None)
    signature = sign_payload(signing_key, _canonical_record_bytes(unsigned))
    signed = dict(unsigned)
    signed["signature"] = {
        "key_id": signing_key.key_id,
        "alg": "ed25519",
        "sig": signature,
    }
    return signed


def verify_ledger_record(
    record: Mapping[str, Any], trusted_keys: Mapping[str, str]
) -> list[str]:
    """Verify a record's Ed25519 signature against ``key_id -> public key``.

    Unsigned legacy records return ``["ledger record is unsigned"]``; callers
    that require an authoritative record must treat that as not-a-pass.
    """

    from ..root.root_custody import verify_payload

    signature = record.get("signature")
    if signature is None:
        return ["ledger record is unsigned"]
    if not isinstance(signature, dict):
        return ["ledger record signature is malformed"]
    errors = signature_shape_errors(signature)
    if errors:
        return errors
    if signature.get("alg") != "ed25519":
        return ["ledger record signature algorithm is not ed25519"]
    key_id = signature.get("key_id")
    public_key = trusted_keys.get(key_id) if isinstance(key_id, str) else None
    if not isinstance(public_key, str) or not public_key:
        return ["ledger record signing key is not trusted"]
    sig = signature.get("sig")
    if not isinstance(sig, str):
        return ["ledger record signature is malformed"]
    if not verify_payload(
        public_key,
        _canonical_record_bytes(record),
        sig,
    ):
        return ["ledger record signature is invalid"]
    return []


class LocalLedger:
    def __init__(
        self,
        root: Path,
        *,
        signing_key: Any | None = None,
        trusted_keys: Mapping[str, str] | None = None,
    ) -> None:
        self.root = root
        self.permits = root / "permits"
        self.tmp = root / "tmp"
        self.signing_key = signing_key
        self.trusted_keys = dict(trusted_keys) if trusted_keys else None
        self.permits.mkdir(parents=True, exist_ok=True)
        self.tmp.mkdir(parents=True, exist_ok=True)
        self.receipts = root / "receipts"
        self.lease_store = LeaseStore(root)

    def _receipt_path_for(self, permit_id: str) -> Path:
        key = hashlib.sha256(permit_id.encode("utf-8")).hexdigest()
        return self.receipts / f"{key}.json"

    def _permit_record_state(self, permit_id: str) -> str:
        path = self._path_for(permit_id)
        if not path.exists():
            return "NOT_CONSUMED"
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "RECORD_CORRUPT"
        if not isinstance(record, dict) or record.get("state") != "CONSUMED":
            return "RECORD_CORRUPT"
        return "CONSUMED"

    def receipt_state(self, permit: Mapping[str, Any]) -> str:
        permit_id = permit.get("permit_id")
        if not isinstance(permit_id, str) or not permit_id:
            raise ValueError("permit_id is required")
        state = self._permit_record_state(permit_id)
        if state != "CONSUMED":
            return state
        path = self._receipt_path_for(permit_id)
        if not path.exists():
            return "RECEIPT_PENDING"
        try:
            envelope = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "RECEIPT_CORRUPT"
        if not isinstance(envelope, dict) or set(envelope) != {
            "payloadType",
            "payload",
            "signatures",
        }:
            return "RECEIPT_CORRUPT"
        if envelope.get("payloadType") != "application/vnd.change-harness.landing-receipt.v1+json":
            return "RECEIPT_CORRUPT"
        if not isinstance(envelope.get("payload"), str) or not isinstance(
            envelope.get("signatures"), list
        ) or not envelope["signatures"]:
            return "RECEIPT_CORRUPT"
        return "RECEIPTED"

    def record_landing_receipt(
        self, permit_id: str, envelope: Mapping[str, Any]
    ) -> Path:
        import base64

        from .receipts import LANDING_PAYLOAD_TYPE, ReceiptError, validate_landing_payload

        if not isinstance(permit_id, str) or not permit_id:
            raise ValueError("permit_id is required")
        if self._permit_record_state(permit_id) != "CONSUMED":
            raise ValueError("permit has not been consumed")
        if not isinstance(envelope, Mapping) or set(envelope) != {
            "payloadType",
            "payload",
            "signatures",
        }:
            raise ValueError("landing receipt envelope is malformed")
        if envelope.get("payloadType") != LANDING_PAYLOAD_TYPE:
            raise ValueError("landing receipt payloadType mismatch")
        payload = envelope.get("payload")
        signatures = envelope.get("signatures")
        if not isinstance(payload, str) or not isinstance(signatures, list) or not signatures:
            raise ValueError("landing receipt envelope is malformed")
        try:
            decoded = json.loads(base64.b64decode(payload, validate=True).decode("utf-8"))
            validate_landing_payload(decoded)
        except (ValueError, UnicodeDecodeError, ReceiptError) as exc:
            raise ValueError(f"landing receipt payload is invalid: {exc}") from None
        for item in signatures:
            if (
                not isinstance(item, Mapping)
                or not isinstance(item.get("keyid"), str)
                or not item["keyid"]
                or not isinstance(item.get("sig"), str)
                or not item["sig"]
            ):
                raise ValueError("landing receipt signature entry is malformed")
        path = self._receipt_path_for(permit_id)
        self.receipts.mkdir(parents=True, exist_ok=True)
        temp_path = self.tmp / f"{uuid.uuid4().hex}.json"
        data = canonical_bytes(dict(envelope))
        fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            os.link(temp_path, path)
        except FileExistsError:
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise ValueError("existing landing receipt is unreadable") from None
            if existing != dict(envelope):
                raise ValueError("a different landing receipt is already recorded") from None
        finally:
            temp_path.unlink(missing_ok=True)
        return path

    def _path_for(self, permit_id: str) -> Path:
        key = hashlib.sha256(permit_id.encode("utf-8")).hexdigest()
        return self.permits / f"{key}.json"

    def consume(
        self,
        permit: dict[str, Any],
        request_id: str,
        now: datetime | None = None,
    ) -> LedgerResult:
        current = now or datetime.now(UTC)
        permit_id = permit.get("permit_id")
        expires_at = permit.get("expires_at")
        if not permit_id or not expires_at:
            return LedgerResult(False, "INVALID", "permit_id and expires_at are required")
        if not request_id:
            return LedgerResult(False, "INVALID", "request_id is required")
        schema = permit.get("schema")
        if schema not in (
            "change-harness/merge-permit/v0.1",
            "change-harness/merge-permit/v0.2",
        ):
            return LedgerResult(False, "INVALID", "permit schema is not supported")
        candidate_tree_sha = None
        if schema == "change-harness/merge-permit/v0.2":
            candidate_tree_sha = permit.get("candidate_tree_sha")
            if not isinstance(candidate_tree_sha, str) or _TREE_RE.fullmatch(
                candidate_tree_sha
            ) is None:
                return LedgerResult(
                    False, "INVALID", "v0.2 permit requires candidate_tree_sha"
                )
            if candidate_tree_sha != permit.get("result_tree_sha"):
                return LedgerResult(
                    False,
                    "INVALID",
                    "permit result_tree_sha does not match candidate_tree_sha",
                )
        try:
            if _parse_time(expires_at) <= current:
                return LedgerResult(False, "EXPIRED", "permit is expired")
        except ValueError:
            return LedgerResult(False, "INVALID", "permit expiry is invalid")

        record = {
            "schema": "change-harness/local-ledger-record/v0.1",
            "permit_id": permit_id,
            "request_id": request_id,
            "permit_digest": digest(permit),
            "consumption_slot": permit.get("consumption_slot"),
            "repo": permit.get("repo"),
            "head_sha": permit.get("head_sha"),
            "head_tree_sha": permit.get("head_tree_sha"),
            "result_tree_sha": permit.get("result_tree_sha"),
            "candidate_tree_sha": candidate_tree_sha,
            "epoch": permit.get("epoch"),
            "decision_receipt_digest": permit.get("decision_receipt_digest"),
            "c0_approval_digest": _permit_c0_approval_digest(permit),
            "consumed_at": current.isoformat().replace("+00:00", "Z"),
            "state": "CONSUMED",
        }
        if self.signing_key is not None:
            record = sign_ledger_record(record, self.signing_key)
        elif self.trusted_keys is not None:
            return LedgerResult(
                False,
                "SIGNING_UNAVAILABLE",
                "ledger signing key is required when trusted keys are configured",
            )
        path = self._path_for(permit_id)
        temp_path = self.tmp / f"{uuid.uuid4().hex}.json"
        fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, canonical_bytes(record))
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            os.link(temp_path, path)
        except FileExistsError:
            return self._existing(path, permit, request_id)
        finally:
            temp_path.unlink(missing_ok=True)
        return LedgerResult(True, "CONSUMED", "permit consumed", record)

    def _lease_permit_fields(
        self, permit: Mapping[str, Any], current: datetime
    ) -> tuple[str, datetime, str]:
        permit_id = permit.get("permit_id")
        expires_at = permit.get("expires_at")
        if not isinstance(permit_id, str) or not permit_id:
            raise LeaseError("INVALID_PERMIT", "permit_id is required")
        if not isinstance(expires_at, str) or not expires_at:
            raise LeaseError("INVALID_PERMIT", "permit expires_at is required")
        schema = permit.get("schema")
        if schema not in (
            "change-harness/merge-permit/v0.1",
            "change-harness/merge-permit/v0.2",
        ):
            raise LeaseError("INVALID_PERMIT", "permit schema is not supported")
        if schema == "change-harness/merge-permit/v0.2":
            candidate = permit.get("candidate_tree_sha")
            if not isinstance(candidate, str) or _TREE_RE.fullmatch(candidate) is None:
                raise LeaseError("INVALID_PERMIT", "v0.2 permit requires candidate_tree_sha")
            if candidate != permit.get("result_tree_sha"):
                raise LeaseError("INVALID_PERMIT", "permit result_tree_sha does not match candidate_tree_sha")
        try:
            expiry = _parse_time(expires_at)
        except ValueError as exc:
            raise LeaseError("INVALID_PERMIT", "permit expiry is invalid") from exc
        if expiry <= current:
            raise LeaseError("PERMIT_EXPIRED", "permit is expired")
        return permit_id, expiry, landing_object_id_from_permit(permit)

    def acquire_lease(
        self,
        permit: Mapping[str, Any],
        *,
        owner: str,
        now: datetime | None = None,
        lease_seconds: int = 300,
    ) -> Lease:
        current = now or datetime.now(UTC)
        permit_id, expiry, object_id = self._lease_permit_fields(permit, current)
        return self.lease_store.acquire(
            landing_object_id=object_id,
            permit_id=permit_id,
            permit_digest=digest(permit),
            permit_expires_at=expiry,
            owner=owner,
            now=current,
            lease_seconds=lease_seconds,
        )

    def takeover_lease(
        self,
        permit: Mapping[str, Any],
        *,
        owner: str,
        now: datetime | None = None,
        lease_seconds: int = 300,
    ) -> Lease:
        current = now or datetime.now(UTC)
        permit_id, expiry, object_id = self._lease_permit_fields(permit, current)
        return self.lease_store.takeover(
            landing_object_id=object_id,
            permit_id=permit_id,
            permit_expires_at=expiry,
            owner=owner,
            now=current,
            lease_seconds=lease_seconds,
        )

    def _already_consumed(
        self,
        permit: Mapping[str, Any],
        request_id: str,
        *,
        owner: str | None = None,
        fence: int | None = None,
    ) -> LedgerResult | None:
        existing = self.lookup(dict(permit), request_id)
        if existing.state == "NOT_FOUND":
            return None
        if existing.state == "REQUEST_MISMATCH":
            return LedgerResult(
                False, "REPLAY", "permit was already consumed for another request"
            )
        if existing.ok and existing.state == "CONSUMED":
            if owner is not None or fence is not None:
                try:
                    object_id = landing_object_id_from_permit(permit)
                except LeaseError as exc:
                    return LedgerResult(False, exc.code, exc.detail or str(exc))
                lease = self.lease_store.read(object_id)
                if lease is None:
                    return LedgerResult(False, "NO_LEASE", "consumed lease record is missing")
                if lease.owner != owner or lease.fence != fence:
                    return LedgerResult(
                        False, "STALE_FENCE", "lease owner/fence does not match"
                    )
            return LedgerResult(
                True, "ALREADY_CONSUMED", "permit already consumed", existing.record
            )
        return existing

    def consume_with_lease(
        self,
        permit: dict[str, Any],
        request_id: str,
        *,
        owner: str,
        fence: int,
        landed_tree: str,
        now: datetime | None = None,
    ) -> LedgerResult:
        current = now or datetime.now(UTC)
        existing = self._already_consumed(
            permit, request_id, owner=owner, fence=fence
        )
        if existing is not None:
            return existing
        try:
            permit_id, _expiry, object_id = self._lease_permit_fields(permit, current)
            lease = self.lease_store.check(
                landing_object_id=object_id, owner=owner, fence=fence, now=current
            )
        except LeaseError as exc:
            return LedgerResult(False, exc.code, exc.detail or str(exc))
        if lease.permit_id != permit_id or lease.permit_digest != digest(permit):
            return LedgerResult(
                False, "LEASE_PERMIT_MISMATCH", "lease belongs to a different permit revision"
            )
        authorized_tree = permit.get("candidate_tree_sha") or permit.get("result_tree_sha")
        if not isinstance(landed_tree, str) or landed_tree != authorized_tree:
            return LedgerResult(
                False,
                "INCIDENT",
                "landed tree does not match authorized permit tree",
            )
        result = self.consume(permit, request_id, current)
        if result.ok:
            try:
                self.lease_store.release(object_id, status="consumed")
            except LeaseError as exc:
                return LedgerResult(
                    False, "LEASE_CORRUPT", exc.detail or str(exc), result.record
                )
        return result

    def reconcile_lease(
        self,
        permit: dict[str, Any],
        request_id: str,
        *,
        owner: str,
        fence: int,
        landed_tree: str | None,
        forge_confirmed: bool,
        now: datetime | None = None,
    ) -> LedgerResult:
        current = now or datetime.now(UTC)
        existing = self._already_consumed(
            permit, request_id, owner=owner, fence=fence
        )
        if existing is not None:
            return existing
        try:
            permit_id, _expiry, object_id = self._lease_permit_fields(permit, current)
        except LeaseError as exc:
            return LedgerResult(False, exc.code, exc.detail or str(exc))
        lease = self.lease_store.read(object_id)
        if lease is None:
            return LedgerResult(False, "NO_LEASE", "no lease was acquired")
        if lease.status != "active":
            return LedgerResult(False, "NO_LEASE", f"lease is {lease.status}")
        if lease.permit_id != permit_id or lease.permit_digest != digest(permit):
            return LedgerResult(
                False, "LEASE_PERMIT_MISMATCH", "lease belongs to a different permit revision"
            )
        if lease.owner != owner or lease.fence != fence:
            return LedgerResult(
                False, "STALE_FENCE", "lease owner/fence does not match"
            )
        if not forge_confirmed:
            if current > _parse_time(lease.deadline):
                return LedgerResult(False, "LEASE_EXPIRED", "lease deadline has passed")
            return LedgerResult(False, "NOT_LANDED", "forge has not confirmed a landing")
        authorized_tree = permit.get("candidate_tree_sha") or permit.get("result_tree_sha")
        if not isinstance(landed_tree, str) or landed_tree != authorized_tree:
            return LedgerResult(
                False,
                "INCIDENT",
                "landed tree does not match authorized permit tree",
            )
        result = self.consume(permit, request_id, current)
        if result.ok:
            try:
                self.lease_store.release(object_id, status="consumed")
            except LeaseError as exc:
                return LedgerResult(
                    False, "LEASE_CORRUPT", exc.detail or str(exc), result.record
                )
        return result

    def max_epoch(self) -> int:
        """Highest epoch recorded by any consumed permit.

        A missing/malformed epoch is treated as a corrupt ledger entry and
        fails closed rather than lowering the floor.
        """

        highest = 0
        for path in self.permits.glob("*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError(f"ledger record is unreadable: {path}: {exc}") from exc
            if not isinstance(record, dict):
                raise ValueError(f"ledger record is not an object: {path}")
            signature_errors = self._record_signature_errors(record)
            if signature_errors:
                raise ValueError(
                    f"ledger record is not authoritative: {path}: {signature_errors[0]}"
                )
            epoch = record.get("epoch")
            if not isinstance(epoch, int) or isinstance(epoch, bool) or epoch < 0:
                raise ValueError(f"ledger record has no valid epoch: {path}")
            highest = max(highest, epoch)
        return highest

    def lookup(self, permit: dict[str, Any], request_id: str) -> LedgerResult:
        permit_id = permit.get("permit_id")
        if not permit_id:
            return LedgerResult(False, "INVALID", "permit_id is required")
        path = self._path_for(permit_id)
        if not path.exists():
            return LedgerResult(False, "NOT_FOUND", "permit has not been consumed")
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return LedgerResult(False, "CORRUPT", "ledger record is unreadable")
        signature_errors = self._record_signature_errors(record)
        if signature_errors:
            state = (
                "UNSIGNED_LEGACY"
                if "ledger record is unsigned" in signature_errors
                else "SIGNATURE_INVALID"
            )
            return LedgerResult(False, state, signature_errors[0])
        if record.get("permit_digest") != digest(permit):
            return LedgerResult(False, "BINDING_MISMATCH", "ledger record permit digest mismatch")
        expected_c0_digest = _permit_c0_approval_digest(permit)
        for field, expected in (
            ("repo", permit.get("repo")),
            ("head_sha", permit.get("head_sha")),
            ("head_tree_sha", permit.get("head_tree_sha")),
            ("result_tree_sha", permit.get("result_tree_sha")),
            ("candidate_tree_sha", permit.get("candidate_tree_sha")),
            ("decision_receipt_digest", permit.get("decision_receipt_digest")),
            ("c0_approval_digest", expected_c0_digest),
        ):
            if record.get(field) != expected:
                return LedgerResult(False, "BINDING_MISMATCH", f"ledger record {field} mismatch")
        if record.get("request_id") != request_id:
            return LedgerResult(False, "REQUEST_MISMATCH", "ledger record request id mismatch")
        return LedgerResult(True, "CONSUMED", "permit already consumed", record)

    def _existing(self, path: Path, permit: dict[str, Any], request_id: str) -> LedgerResult:
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return LedgerResult(False, "CORRUPT", "existing record is unreadable")
        signature_errors = self._record_signature_errors(existing)
        if signature_errors:
            state = (
                "UNSIGNED_LEGACY"
                if "ledger record is unsigned" in signature_errors
                else "SIGNATURE_INVALID"
            )
            return LedgerResult(False, state, signature_errors[0], existing)
        if existing.get("permit_digest") != digest(permit):
            return LedgerResult(False, "BINDING_MISMATCH", "existing permit digest mismatch", existing)
        expected_c0_digest = _permit_c0_approval_digest(permit)
        for field, expected in (
            ("repo", permit.get("repo")),
            ("head_sha", permit.get("head_sha")),
            ("head_tree_sha", permit.get("head_tree_sha")),
            ("result_tree_sha", permit.get("result_tree_sha")),
            ("candidate_tree_sha", permit.get("candidate_tree_sha")),
            ("decision_receipt_digest", permit.get("decision_receipt_digest")),
            ("c0_approval_digest", expected_c0_digest),
        ):
            if existing.get(field) != expected:
                return LedgerResult(False, "BINDING_MISMATCH", f"existing {field} mismatch", existing)
        if existing.get("request_id") == request_id:
            return LedgerResult(True, "ALREADY_CONSUMED", "idempotent retry", existing)
        return LedgerResult(False, "REPLAY", "permit was already consumed", existing)

    def _record_signature_errors(self, record: Mapping[str, Any]) -> list[str]:
        if self.trusted_keys is None:
            return []
        return verify_ledger_record(record, self.trusted_keys)

    def records(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for path in self.permits.glob("*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError(f"ledger record is unreadable: {path}: {exc}") from exc
            if not isinstance(record, dict):
                raise ValueError(f"ledger record is not an object: {path}")
            signature_errors = self._record_signature_errors(record)
            if signature_errors:
                raise ValueError(
                    f"ledger record is not authoritative: {path}: {signature_errors[0]}"
                )
            records.append(record)
        records.sort(
            key=lambda record: (
                str(record.get("consumed_at", "")),
                str(record.get("permit_id", "")),
                str(record.get("request_id", "")),
            )
        )
        return records

    def write_checkpoint(
        self,
        path: Path,
        *,
        now: datetime | None = None,
        ttl_seconds: int = 3600,
    ) -> dict[str, Any]:
        if self.signing_key is None:
            raise ValueError("checkpoint signing requires a ledger signing key")
        current = now or datetime.now(UTC)
        if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool) or ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be a positive int")
        records = self.records()
        # ``seq`` and ``records_digest`` already commit to the exact record set.
        # The readable floor fields below make the same claim legible to an
        # operator: which permits and which epoch the checkpoint anchors. They
        # are optional on read so checkpoints written before them still verify.
        permit_ids = sorted(
            str(record.get("permit_id", "")) for record in records
        )
        max_epoch = self.max_epoch()
        checkpoint = {
            "schema": CHECKPOINT_SCHEMA,
            "seq": len(records),
            "records_digest": digest(records),
            "permit_ids": permit_ids,
            "max_epoch": max_epoch,
            "issued_at": current.isoformat().replace("+00:00", "Z"),
            "expires_at": (current + timedelta(seconds=ttl_seconds))
            .isoformat()
            .replace("+00:00", "Z"),
        }
        signed = sign_ledger_record(checkpoint, self.signing_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(signed, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return signed

    def verify_checkpoint(
        self,
        path: Path,
        *,
        now: datetime | None = None,
        min_seq: int = 0,
    ) -> list[str]:
        if self.trusted_keys is None:
            return ["no trusted ledger keys configured"]
        try:
            checkpoint = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return [f"checkpoint is unreadable: {exc}"]
        if not isinstance(checkpoint, dict):
            return ["checkpoint is not an object"]
        if checkpoint.get("schema") != CHECKPOINT_SCHEMA:
            return ["checkpoint schema is not supported"]
        errors = verify_ledger_record(checkpoint, self.trusted_keys)
        if errors:
            return errors
        try:
            records = self.records()
        except ValueError as exc:
            return [str(exc)]
        if checkpoint.get("seq") != len(records):
            return ["checkpoint sequence does not match the ledger record count"]
        if not isinstance(checkpoint.get("seq"), int) or isinstance(
            checkpoint.get("seq"), bool
        ) or checkpoint["seq"] < min_seq:
            return ["checkpoint sequence is below the required floor"]
        if checkpoint.get("records_digest") != digest(records):
            return ["checkpoint records digest does not match the ledger"]
        if "permit_ids" in checkpoint:
            expected_ids = sorted(
                str(record.get("permit_id", "")) for record in records
            )
            permit_ids = checkpoint["permit_ids"]
            if not isinstance(permit_ids, list) or sorted(
                str(value) for value in permit_ids
            ) != expected_ids:
                return ["checkpoint permit ids do not match the ledger"]
        if "max_epoch" in checkpoint:
            try:
                ledger_epoch = self.max_epoch()
            except ValueError as exc:
                return [str(exc)]
            if (
                type(checkpoint["max_epoch"]) is not int
                or checkpoint["max_epoch"] < 0
                or checkpoint["max_epoch"] != ledger_epoch
            ):
                return ["checkpoint max epoch does not match the ledger"]
        try:
            expires_at = _parse_time(checkpoint["expires_at"])
            issued_at = _parse_time(checkpoint["issued_at"])
        except (KeyError, TypeError, ValueError):
            return ["checkpoint timestamps are malformed"]
        current = now or datetime.now(UTC)
        if expires_at <= current:
            return ["checkpoint is expired"]
        if issued_at > current + timedelta(minutes=5):
            return ["checkpoint issued_at is in the future"]
        return []


EVENT_TYPES = ("LEASE_ACQUIRED", "CONSUMED", "MERGED", "FAILED")
# Fields that describe the permit/landing identity. A MERGED or FAILED event
# that disagrees with the CONSUMED event it references is either a splice or a
# second permit for the same landing, so every field present on both must agree.
LINK_FIELDS = (
    "repo",
    "pr",
    "base_sha",
    "head_sha",
    "result_tree_sha",
    "permit_digest",
    "consumption_slot",
    "check_run_id",
    "root_key_id",
    "decision_receipt_digest",
    "c0_approval_digest",
    "lease_seq",
)
SIGNATURE_ALGORITHMS = ("ed25519", "ecdsa-sha256", "rsa-sha256")
SIGNATURE_FIELDS = ("key_id", "alg", "sig")
LEGACY_MAX_SEQ = 6
LEGACY_LINE_SHA256 = (
    "4b6d5249bb960b0123e4f91dc9ab31431967fffc4df127333beea832f997a595",
    "b492a55b987e8a1a4fd78548c100d718f609935c421151fe2b4ee101bd4d812d",
    "56a3f41faf3b61c7f491384b2ad05a3fbeaec8bee804aa465efe36b132ca6a86",
    "93e547b85660da0e503933e7b23e7d81e5039e06a33acdbe237c81567c3212aa",
    "e98d91ba5490ef476bf9579fd60df7ece9b50f48290931fd602fc4f3200f72b1",
    "89f51a107adb22e929c789f227693ef849681f71b00eaaa27227fcd74a69e8e8",
)


def _sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: set[str] = set()
    for name, _ in pairs:
        if name in seen:
            raise ValueError(f"duplicate key {name!r}")
        seen.add(name)
    return dict(pairs)


def _split_exact_lines(text: str) -> list[str]:
    """Split on newlines only, keeping the exact bytes each line carried."""

    parts = text.split("\n")
    if parts and parts[-1] == "":
        parts.pop()
        trailing = True
    else:
        trailing = False
    lines = []
    for index, part in enumerate(parts):
        if index < len(parts) - 1 or trailing:
            lines.append(part + "\n")
        else:
            lines.append(part)
    return lines


def parse_events(text: str) -> list[tuple[int, dict[str, Any], str]]:
    """Return (line number, event, exact line text) for every parseable event.

    Uses the same split as the chain check, so a caller cannot see a different
    line set than the one the chain hashed.
    """

    events: list[tuple[int, dict[str, Any], str]] = []
    for index, line in enumerate(_split_exact_lines(text), start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line, object_pairs_hook=_reject_duplicate_keys)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append((index, event, line))
    return events


def signature_shape_errors(value: Any) -> list[str]:
    """Return errors for a ledger event's optional ``signature`` block.

    The block is optional because the ledger branch still holds unsigned
    legacy events. But if an event *claims* a signature, it must name a real
    algorithm and a key: an ``alg: none`` / empty ``sig`` / unknown field
    document must not become a schema-valid second trust path the way the
    permit and evidence schemas once allowed. Verifying the cryptographic
    signature itself needs a root-pinned ledger key and is a follow-up.
    """
    if not isinstance(value, dict):
        return ["signature is not an object"]
    errors: list[str] = []
    extra = set(value) - set(SIGNATURE_FIELDS)
    if extra:
        errors.append(f"signature has unknown fields: {', '.join(sorted(extra))}")
    for field in SIGNATURE_FIELDS:
        if not isinstance(value.get(field), str) or not value[field]:
            errors.append(f"signature.{field} is missing or not a non-empty string")
    if isinstance(value.get("alg"), str) and value["alg"] not in SIGNATURE_ALGORITHMS:
        errors.append(f"signature.alg {value['alg']!r} is not an allowed algorithm")
    return errors


def verify_ledger_event_signature(
    event: Mapping[str, Any], trusted_keys: Mapping[str, str]
) -> list[str]:
    """Verify an event's Ed25519 signature against a trusted key map."""

    signature = event.get("signature")
    if signature is None:
        return ["ledger event is unsigned"]
    if not isinstance(signature, dict):
        return ["ledger event signature is malformed"]
    errors = signature_shape_errors(signature)
    if errors:
        return errors
    if signature.get("alg") != "ed25519":
        return ["ledger event signature algorithm is not ed25519"]
    key_id = signature.get("key_id")
    public_key = trusted_keys.get(key_id) if isinstance(key_id, str) else None
    if not isinstance(public_key, str) or not public_key:
        return ["ledger event signing key is not trusted"]
    unsigned = dict(event)
    unsigned.pop("signature", None)
    try:
        from ..root.root_custody import verify_payload

        valid = verify_payload(
            public_key,
            canonical_bytes(unsigned),
            signature["sig"],
        )
    except Exception:  # noqa: BLE001 - any verifier failure is fail-closed
        return ["ledger event signature cannot be verified"]
    if not valid:
        return ["ledger event signature is invalid"]
    return []


def check_ledger_text(
    text: str,
    trusted_keys: Mapping[str, str] | None = None,
    revoked_key_ids: Iterable[str] = (),
) -> tuple[list[str], int]:
    """Verify the append-only ledger's chain and event linkage.

    Each event's ``prev`` is the sha256 of the exact file text before that line,
    so the check hashes raw text rather than re-serialized JSON. Read the file as
    bytes and decode as UTF-8 without newline translation, or a CRLF rewrite is
    invisible.
    """

    errors: list[str] = []
    revoked = set(str(key_id) for key_id in revoked_key_ids)
    lines = _split_exact_lines(text)
    leases: dict[int, dict[str, Any]] = {}
    consumed: dict[int, dict[str, Any]] = {}
    terminal: dict[str, str] = {}
    seen_permits: set[str] = set()
    seen_consumed = False
    legacy = 0
    running = ""
    for index, line in enumerate(lines, start=1):
        if not line.strip():
            errors.append(f"line {index} is blank")
            running += line
            continue
        try:
            event = json.loads(line, object_pairs_hook=_reject_duplicate_keys)
        except ValueError as exc:
            errors.append(f"line {index} is not valid JSON: {exc}")
            running += line
            continue
        if not isinstance(event, dict):
            errors.append(f"line {index} is not a JSON object")
            running += line
            continue
        if event.get("schema") != "change-harness/ledger-event/v0.1":
            errors.append(f"line {index} has an unknown schema")
        if "signature" in event:
            if trusted_keys is not None:
                errors.extend(
                    f"line {index} {message}"
                    for message in verify_ledger_event_signature(
                        event, trusted_keys
                    )
                )
            else:
                errors.extend(
                    f"line {index} {message}"
                    for message in signature_shape_errors(event["signature"])
                )
        elif trusted_keys is not None:
            errors.append(f"line {index} is unsigned")
        signature_block = event.get("signature")
        if revoked and isinstance(signature_block, Mapping):
            signer = signature_block.get("key_id")
            if isinstance(signer, str) and signer in revoked:
                errors.append(f"line {index} is signed by a revoked key")
        if type(event.get("seq")) is not int or event.get("seq") != index:
            errors.append(f"line {index} has seq {event.get('seq')!r}, expected {index}")
        if event.get("prev") != _sha256_text(running):
            errors.append(f"line {index} prev does not match the preceding text")
        event_type = event.get("type")
        if event_type not in EVENT_TYPES:
            errors.append(f"line {index} has unknown type {event_type!r}")
        permit_id = event.get("permit_id")
        if not isinstance(permit_id, str) or not permit_id:
            errors.append(f"line {index} has no permit_id")
        permit_digest = event.get("permit_digest")
        if permit_digest is not None and (
            not isinstance(permit_digest, str)
            or re.fullmatch(r"sha256:[0-9a-f]{64}", permit_digest) is None
        ):
            errors.append(f"line {index} has a malformed permit_digest")
        consumption_slot = event.get("consumption_slot")
        if consumption_slot is not None and (
            not isinstance(consumption_slot, str) or not consumption_slot.strip()
        ):
            errors.append(f"line {index} has a malformed consumption_slot")
        check_run_id = event.get("check_run_id")
        if check_run_id is not None and (
            type(check_run_id) is not int or check_run_id < 0
        ):
            errors.append(f"line {index} has a malformed check_run_id")
        for field in ("decision_receipt_digest", "c0_approval_digest"):
            value = event.get(field)
            if value is not None and (
                not isinstance(value, str)
                or re.fullmatch(r"sha256:[0-9a-f]{64}", value) is None
            ):
                errors.append(f"line {index} has a malformed {field}")
        risk_class = event.get("risk_class")
        if risk_class is not None and risk_class not in {"R0", "R1", "R2", "R3", "C0"}:
            errors.append(f"line {index} has an unknown risk_class {risk_class!r}")
        root_key_id = event.get("root_key_id")
        if root_key_id is not None and (
            not isinstance(root_key_id, str) or not root_key_id.strip()
        ):
            errors.append(f"line {index} has a malformed root_key_id")
        if (
            risk_class == "C0"
            and event_type in {"CONSUMED", "MERGED"}
            and event.get("permit_digest") is not None
        ):
            if root_key_id is None:
                errors.append(f"line {index} C0 event is missing root_key_id")
            if event.get("c0_approval_digest") is None:
                errors.append(f"line {index} C0 event is missing c0_approval_digest")
        if event_type == "LEASE_ACQUIRED":
            owner = event.get("lease_owner")
            if not isinstance(owner, str) or not owner.strip():
                errors.append(f"line {index} has no lease_owner")
            for field in ("lease_attempt", "lease_fence"):
                value = event.get(field)
                if type(value) is not int or value < 1:
                    errors.append(f"line {index} has a malformed {field}")
            deadline = event.get("lease_deadline")
            if not isinstance(deadline, str):
                errors.append(f"line {index} has no lease_deadline")
            else:
                try:
                    _parse_time(deadline)
                except ValueError:
                    errors.append(f"line {index} has a malformed lease_deadline")
            leases[index] = event
        lease_ref = event.get("lease_seq")
        if lease_ref is not None:
            if type(lease_ref) is not int:
                errors.append(f"line {index} has a non-integer lease_seq")
            else:
                lease_event = leases.get(lease_ref)
                if lease_event is None:
                    errors.append(f"line {index} references a missing LEASE_ACQUIRED seq {lease_ref}")
                else:
                    if lease_event.get("permit_id") != permit_id:
                        errors.append(
                            f"line {index} references a LEASE_ACQUIRED event for another permit"
                        )
                    if (
                        lease_event.get("permit_digest") is not None
                        and permit_digest is not None
                        and lease_event.get("permit_digest") != permit_digest
                    ):
                        errors.append(
                            f"line {index} disagrees with its LEASE_ACQUIRED event on permit_digest"
                        )
        if event_type == "CONSUMED":
            seen_consumed = True
            if isinstance(permit_id, str):
                if permit_id in seen_permits:
                    errors.append(f"line {index} consumes an already consumed permit")
                seen_permits.add(permit_id)
                consumed[index] = event
        if event_type == "MERGED" and "consumed_seq" not in event:
            if seen_consumed:
                errors.append(
                    f"line {index} merges without a consumed_seq after the protocol began"
                )
            elif index > LEGACY_MAX_SEQ:
                errors.append(
                    f"line {index} is a legacy merge beyond the pinned prefix of "
                    f"{LEGACY_MAX_SEQ} events"
                )
            elif hashlib.sha256(line.encode("utf-8")).hexdigest() != LEGACY_LINE_SHA256[index - 1]:
                errors.append(f"line {index} does not match the pinned legacy prefix")
            else:
                legacy += 1
        elif event_type in {"MERGED", "FAILED"}:
            reference = event.get("consumed_seq")
            if type(reference) is not int:
                if not (
                    event_type == "FAILED" and type(event.get("lease_seq")) is int
                ):
                    errors.append(f"line {index} has a non-integer consumed_seq")
            else:
                reference_event = consumed.get(reference)
                if reference_event is None:
                    errors.append(f"line {index} references a missing CONSUMED seq {reference}")
                else:
                    if reference_event.get("permit_id") != permit_id:
                        errors.append(
                            f"line {index} references a CONSUMED event for another permit"
                        )
                    for field in LINK_FIELDS:
                        if field in reference_event and field not in event:
                            if reference_event[field] is not None:
                                errors.append(
                                    f"line {index} omits {field} carried by its CONSUMED event"
                                )
                        elif (
                            field in reference_event
                            and field in event
                            and reference_event[field] != event[field]
                        ):
                            errors.append(
                                f"line {index} disagrees with its CONSUMED event on {field}"
                            )
        if event_type in {"MERGED", "FAILED"} and isinstance(permit_id, str):
            if permit_id in terminal:
                errors.append(f"line {index} adds a second terminal event for the permit")
            else:
                terminal[permit_id] = str(event_type)
        running += line
    if not lines:
        errors.append("ledger is empty")
    return errors, legacy


#: What a root's authorization record says about a specific key.
#:
#: These are three outcomes, not two, and the third is not a failure: an event
#: written before ``root_key_id`` existed cannot say who authorized it, and the
#: artifacts that could have answered have expired (7-day retention).  Collapsing
#: that into ``unused`` would turn a question nobody can answer into a historical
#: claim - the exact mistake this field was added to prevent.
ROOT_AUTHORIZED = "authorized"
ROOT_NOT_INVOLVED = "not-involved"
ROOT_UNKNOWABLE = "unknowable"


def root_authorization(events: list[tuple[int, dict[str, Any], str]],
                       key_id: str) -> tuple[str, int | None]:
    """Did ``key_id`` ever authorize an event in ``events``?

    Returns ``(verdict, seq)`` where seq is the first authorizing event's number.

    ``authorized``      some event names this exact key id
    ``not-involved``    every event either names a different key or states ``null``,
                        and at least one event carries the field
    ``unknowable``      no event carries the field at all, so the ledger cannot
                        speak to this question for any key
                        (every event written before the field existed)

    A mixed ledger - some events with the field, some without - answers
    ``not-involved`` only if no event names the key: the silent events cannot have
    used it, because authorization is recorded at consume time and every consume
    after the field existed carries it.  A consume that names another key is not
    this key's use.

    The caller must pass events whose chain already verified.  This answers an
    authorization question; it does not validate the ledger.
    """

    named = 0
    carries_field = 0
    for seq, event, _ in events:
        if "root_key_id" not in event:
            continue
        carries_field += 1
        if event.get("root_key_id") == key_id:
            named += 1
            return ROOT_AUTHORIZED, seq

    if carries_field == 0:
        return ROOT_UNKNOWABLE, None
    return ROOT_NOT_INVOLVED, None

