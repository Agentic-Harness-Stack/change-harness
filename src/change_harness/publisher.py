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
            signatures=((_entry_key_id(message), _entry_signature(message)),),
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
            signatures=((_entry_key_id(candidate), _entry_signature(candidate)),),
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
) -> PublisherResult:
    """Verify that a publisher may report success for the exact change.

    The result can be ``success`` only when the evidence bundle, permit, and
    gate-signature evidence agree on repository, base, head, result tree, policy
    digest, and evidence digest. Missing, malformed, expired, mismatched, or
    replayed input becomes ``blocking`` or ``action_required``.

    Supplying ``verifier`` and/or ``public_key`` opts into cryptographic
    verification. A verifier without a public key is blocking; a public key
    without a verifier uses the local Ed25519 custody primitive. Without either,
    the structural result is returned with ``signature_verification:
    "unavailable"`` and ``cryptographic_trust: false``. This function never
    decides policy, never merges, never handles a private key, and never calls
    the network.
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

    verification_requested = (
        request.verifier is not None or request.public_key is not None
    )
    signature_verification = SIGNATURE_UNAVAILABLE
    if verification_requested:
        signature_verification = SIGNATURE_FAILED
        public_key = _public_key_text(request.public_key)
        verifier: VerifierPort | None = request.verifier
        if public_key is None:
            blocking.append("publisher public key is missing or malformed")
        if verifier is None:
            verifier = _default_verify_signature
        elif not _verifier_supported(verifier):
            blocking.append("publisher signature verifier is malformed")
            verifier = None
        if public_key is not None and verifier is not None:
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
                "repo": repo,
                "base_sha": base,
                "head_sha": head,
                "tree_sha": tree,
                "policy_digest": policy,
                "check_name": check_name,
                "delivery_id": request.delivery_id if _is_id(request.delivery_id) else "",
            }
        )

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
    "PublisherRequest",
    "PublisherResult",
    "PublisherVerifier",
    "SIGNATURE_FAILED",
    "SIGNATURE_UNAVAILABLE",
    "SIGNATURE_VERIFIED",
    "gate_signing_payload",
    "verify_publisher_input",
    "verify_publisher_request",
]
