"""Sigstore keyless signing and verification for attestations (mode C).

The module implements the two injected trust ports used by the DSSE and quorum
layers without changing their data flow:

* :class:`KeylessSigner` matches the DSSE signer port: it receives the exact
  PAE bytes and returns ``(keyid, raw_signature)``.
* :class:`KeylessVerifier` matches the ``signature_verifier`` port consumed by
  :func:`change_harness.verification.attestation.verify_quorum`: it receives an
  :class:`~change_harness.verification.attestation.Attestation` and returns a boolean.

There is no long-lived private key. ``cosign sign-blob`` exchanges the ambient
OIDC identity for a short-lived Fulcio certificate and writes a standard
Sigstore bundle. Trust is anchored on the certificate SAN matching the
registered, exact workflow identity; the DSSE ``keyid`` is only a logging
handle derived from that identity.

The module uses only the Python standard library. It includes a focused DER
reader for the subjectAltName extension instead of relying on private
``ssl`` helpers or third-party X.509 packages.
"""

from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final

from .attestation import Attestation
from ..evidence.dsse import PAYLOAD_TYPE, pae

# Business payload fields. The signed bytes never include signature, key_id,
# identity, or the bundle. Keep this aligned with scripts/agent_attest.py.
_PAYLOAD_FIELDS: Final = (
    "attestation_id",
    "change_id",
    "repo",
    "base_sha",
    "head_sha",
    "seat",
    "principal",
    "vendor",
    "model_family",
    "framework",
    "context",
    "verdict",
    "issued_at",
    "expires_at",
    "tree_sha",
    "policy_digest",
    "evidence_bundle_digest",
    "grant_id",
)

_GITHUB_OIDC_ISSUER: Final = "https://token.actions.githubusercontent.com"
_BUNDLE_MEDIA_TYPE: Final = "application/vnd.dev.sigstore.bundle.v0.3+json"

# DER encoding of the subjectAltName extension OID 2.5.29.17.
_SAN_OID: Final = b"\x55\x1d\x11"
# GeneralName choice uniformResourceIdentifier is context-specific [6], primitive.
_TAG_URI: Final = 0x86
_TAG_EXTENSIONS: Final = 0xA3  # [3] constructed

# Candidate JSON locations across the current bundle format and the legacy
# cosign bundle. The first present path wins.
_CERT_PATHS: Final = (
    ("verificationMaterial", "certificate", "rawBytes"),
    ("cert",),
)
_SIGNATURE_PATHS: Final = (
    ("messageSignature", "signature"),
    ("content", "messageSignature", "signature"),
    ("content", "value", "signature"),
    ("messageSignature", "signature", "base64Signature"),
    ("content", "messageSignature", "signature", "base64Signature"),
    ("content", "value", "signature", "base64Signature"),
    ("base64Signature",),
)


class KeylessError(ValueError):
    """Raised when keyless signing cannot produce a trusted result."""


def _dig_path(document: Mapping[str, object], path: Sequence[str]) -> object | None:
    current: object = document
    for key in path:
        if not isinstance(current, Mapping) or key not in current:
            return None
        current = current[key]
    return current


def _as_der(cert_bytes: bytes) -> bytes:
    """Return DER bytes, accepting either DER or a PEM certificate."""
    if b"-----BEGIN" not in cert_bytes:
        return cert_bytes
    body = b"".join(
        line.strip()
        for line in cert_bytes.splitlines()
        if not line.startswith(b"-----")
    )
    return base64.b64decode(body)


def _read_tlv(data: bytes, offset: int) -> tuple[int, bytes, int]:
    tag = data[offset]
    length = data[offset + 1]
    offset += 2
    if length & 0x80:
        size = length & 0x7F
        if size == 0 or offset + size > len(data):
            raise KeylessError("malformed DER length")
        length = int.from_bytes(data[offset : offset + size], "big")
        offset += size
    end = offset + length
    if end > len(data):
        raise KeylessError("malformed DER value")
    return tag, data[offset:end], end


def _children(value: bytes) -> list[tuple[int, bytes]]:
    items: list[tuple[int, bytes]] = []
    offset = 0
    while offset < len(value):
        tag, child, offset = _read_tlv(value, offset)
        items.append((tag, child))
    return items


def certificate_san_uris(cert_bytes: bytes) -> list[str]:
    """Extract every URI subjectAltName from a PEM or DER certificate.

    The reader walks the fixed TBSCertificate structure to the extensions
    field and reads only the subjectAltName extension. Any structural surprise
    raises :class:`KeylessError`; callers treat that as a failed verification.
    """
    der = _as_der(cert_bytes)
    try:
        outer_tag, outer_value, _ = _read_tlv(der, 0)
        if outer_tag != 0x30:
            raise KeylessError("certificate is not a SEQUENCE")
        tbs = _children(outer_value)[0][1]
        extensions = next(
            (value for tag, value in _children(tbs) if tag == _TAG_EXTENSIONS),
            None,
        )
        if extensions is None:
            raise KeylessError("certificate has no extensions field")
        extension_sequence = _children(extensions)[0][1]
        uris: list[str] = []
        for _, extension in _children(extension_sequence):
            parts = _children(extension)
            if not parts or parts[0][1] != _SAN_OID:
                continue
            # extnValue is the last element, an OCTET STRING wrapping the SAN.
            san_sequence = _children(parts[-1][1])[0][1]
            uris.extend(
                value.decode("utf-8")
                for tag, value in _children(san_sequence)
                if tag == _TAG_URI
            )
        return uris
    except (IndexError, UnicodeDecodeError) as exc:
        raise KeylessError("could not parse certificate SAN") from exc


def _bundle_certificate(bundle: Mapping[str, object]) -> bytes:
    for path in _CERT_PATHS:
        encoded = _dig_path(bundle, path)
        if isinstance(encoded, str) and encoded:
            return base64.b64decode(encoded)
    raise KeylessError("bundle certificate is missing")


def _bundle_signature(bundle: Mapping[str, object]) -> bytes:
    for path in _SIGNATURE_PATHS:
        candidate = _dig_path(bundle, path)
        encoded: object = None
        if isinstance(candidate, str) and candidate:
            encoded = candidate
        elif isinstance(candidate, Mapping):
            value = candidate.get("base64Signature")
            if isinstance(value, str) and value:
                encoded = value
        if isinstance(encoded, str):
            return base64.b64decode(encoded)
    raise KeylessError("bundle signature is missing")


def _load_bundle(raw: object) -> Mapping[str, object]:
    if not isinstance(raw, Mapping):
        raise KeylessError("attestation bundle must be an object")
    return raw


def _canonical_payload(attestation: Attestation) -> bytes:
    record = {name: getattr(attestation, name) for name in _PAYLOAD_FIELDS}
    return json.dumps(
        record,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def identity_keyid(identity: str) -> str:
    """Return the DSSE keyid handle derived from an identity (D3)."""
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


class KeylessSigner:
    """DSSE signer port backed by ``cosign sign-blob`` in keyless mode."""

    def __init__(
        self,
        identity: str,
        *,
        cosign: str = "cosign",
        trusted_root: Path | str | None = None,
    ) -> None:
        if not identity.strip():
            raise KeylessError("identity must be a non-empty string")
        self.identity = identity
        self.cosign = cosign
        self.trusted_root = Path(trusted_root) if trusted_root is not None else None

    def _command(self, pae_file: Path, bundle_file: Path) -> list[str]:
        command = [
            self.cosign,
            "sign-blob",
            str(pae_file),
            "--bundle",
            str(bundle_file),
            "--yes",
        ]
        if self.trusted_root is not None:
            command += ["--trusted-root", str(self.trusted_root)]
        return command

    def __call__(self, pae_bytes: bytes) -> tuple[str, bytes]:
        with tempfile.TemporaryDirectory(prefix="change-harness-keyless-") as tmp:
            tmp_path = Path(tmp)
            pae_file = tmp_path / "pae.bin"
            bundle_file = tmp_path / "bundle.json"
            pae_file.write_bytes(pae_bytes)
            result = subprocess.run(
                self._command(pae_file, bundle_file),
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()[:1000]
                raise KeylessError(f"cosign sign-blob failed: {detail}")
            bundle = _load_bundle(json.loads(bundle_file.read_text(encoding="utf-8")))
        certificate = _bundle_certificate(bundle)
        san_uris = certificate_san_uris(certificate)
        if self.identity not in san_uris:
            raise KeylessError(
                "certificate SAN does not match the expected identity; "
                f"got {san_uris!r}"
            )
        raw_signature = _bundle_signature(bundle)
        if not raw_signature:
            raise KeylessError("cosign returned an empty signature")
        return identity_keyid(self.identity), raw_signature


class KeylessVerifier:
    """Fail-closed verifier port for keyless attestations."""

    def __init__(
        self,
        expected_identity: str,
        *,
        oidc_issuer: str = _GITHUB_OIDC_ISSUER,
        cosign: str = "cosign",
        trusted_root: Path | str | None = None,
    ) -> None:
        if not expected_identity.strip():
            raise KeylessError("expected_identity must be a non-empty string")
        if not oidc_issuer.strip():
            raise KeylessError("oidc_issuer must be a non-empty string")
        self.expected_identity = expected_identity
        self.oidc_issuer = oidc_issuer
        self.cosign = cosign
        self.trusted_root = Path(trusted_root) if trusted_root is not None else None

    def _command(self, pae_file: Path, bundle_file: Path) -> list[str]:
        command = [
            self.cosign,
            "verify-blob",
            str(pae_file),
            "--bundle",
            str(bundle_file),
            "--certificate-identity",
            self.expected_identity,
            "--certificate-oidc-issuer",
            self.oidc_issuer,
        ]
        if self.trusted_root is not None:
            command += ["--trusted-root", str(self.trusted_root)]
        return command

    def verify(self, attestation: Attestation) -> bool:
        try:
            if not isinstance(attestation, Attestation):
                return False
            if attestation.identity != self.expected_identity:
                return False
            bundle = _load_bundle(attestation.bundle)
            certificate = _bundle_certificate(bundle)
            san_uris = certificate_san_uris(certificate)
            if san_uris != [self.expected_identity]:
                return False
            payload = _canonical_payload(attestation)
            authentication = pae(PAYLOAD_TYPE, payload)
            with tempfile.TemporaryDirectory(
                prefix="change-harness-keyless-verify-"
            ) as tmp:
                tmp_path = Path(tmp)
                pae_file = tmp_path / "pae.bin"
                bundle_file = tmp_path / "bundle.json"
                pae_file.write_bytes(authentication)
                bundle_file.write_text(
                    json.dumps(bundle), encoding="utf-8"
                )
                result = subprocess.run(
                    self._command(pae_file, bundle_file),
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
            return result.returncode == 0
        except (KeylessError, ValueError, TypeError, OSError):
            return False

    def __call__(self, attestation: Attestation) -> bool:
        return self.verify(attestation)
