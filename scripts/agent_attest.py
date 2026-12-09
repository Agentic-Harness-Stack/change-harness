"""Local agent attestation producer.

This script builds one agent attestation as an in-toto DSSE envelope. The DSSE
payload is the canonical JSON object containing every ``Attestation`` field
except ``signature`` (and the extra ``key_id``), serialized with
``sort_keys=True``, ``separators=(",", ":")``, ``ensure_ascii=False``, and
UTF-8 encoded. The envelope ``payload`` is the base64 encoding of those exact
bytes.

Signing
-------
Signing is an injected port. The production signer invokes::

    cosign sign-blob --key <key> --yes \
        --output-signature <signature-file> <payload-file>

The file written by cosign contains a base64 signature. The producer decodes it
to raw signature bytes, signs the exact DSSE PAE bytes
``PAE(PAYLOAD_TYPE, payload)``, and stores the canonical base64 signature in the
envelope together with ``keyid``. Verifiers must reconstruct the same PAE bytes
and verify the envelope signature; they must not verify the raw payload.

``key_id`` is the lowercase hex SHA-256 of the raw public-key bytes
(``--public-key``, ``--key-id``, or a sibling ``<key>.pub`` file), matching the
seat-registry convention in ``docs/operations/root/root-registry.md``. The private
key is only passed to cosign; this tool never reads it and never writes it to
the attestation, stdout, stderr, or logs.

Output
------
The output document contains the DSSE ``envelope`` and a ``compatibility``
summary with ``key_id``, ``signature``, and ``payload_digest``. The summary is a
convenience view for consumers of the previous flat fields; it is not a second
signature and is never evidence in place of the verified envelope.

Scope
-----
This is an attestation *producer* only. It does not verify quorum, and its
output is not evidence of independent approval.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from change_harness.verification.attestation import VERDICTS, Attestation
from change_harness.evidence.dsse import (
    PAYLOAD_TYPE,
    create_envelope,
    envelope_digest,
    envelope_statement,
    verify_envelope,
)

UNSIGNED = "unsigned"

PAYLOAD_FIELDS = (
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

_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


class AttestationError(ValueError):
    """The input, the signer result, or the output path is invalid or unsafe."""


@dataclass(frozen=True)
class Signature:
    """One base64-encoded signature and the key identifier verifiers must trust."""

    signature: str
    key_id: str

    def __post_init__(self) -> None:
        for name in ("signature", "key_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")


Signer = Callable[[bytes], Signature]
Verifier = Callable[[bytes, str, bytes], bool]
Runner = Callable[..., Any]


def _decode_signature(value: str) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True)
    except ValueError as exc:
        raise AttestationError("signature must be base64") from exc
    if not raw:
        raise AttestationError("signature must not be empty")
    return raw


def canonical_payload(attestation: Attestation | Mapping[str, object]) -> bytes:
    """Return the exact bytes that are signed for an attestation."""

    if isinstance(attestation, Attestation):
        record = {name: getattr(attestation, name) for name in PAYLOAD_FIELDS}
    elif isinstance(attestation, Mapping):
        missing = [name for name in PAYLOAD_FIELDS if name not in attestation]
        if missing:
            raise AttestationError("payload is missing fields: " + ", ".join(missing))
        record = {name: attestation[name] for name in PAYLOAD_FIELDS}
    else:
        raise TypeError("attestation must be an Attestation or a mapping")
    return json.dumps(
        record,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def _require_digest(value: str | None, name: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not _DIGEST.fullmatch(value):
        raise AttestationError(
            f"{name} must be 'sha256:' followed by 64 lowercase hex characters"
        )


def _validate_times(issued_at: str, expires_at: str) -> None:
    if _parse_utc(expires_at) <= _parse_utc(issued_at):
        raise AttestationError("expires_at must be later than issued_at")


def build_attestation(
    *,
    signer: Signer,
    attestation_id: str,
    change_id: str,
    repo: str,
    base_sha: str,
    head_sha: str,
    seat: str,
    principal: str,
    vendor: str,
    model_family: str,
    framework: str,
    context: str,
    verdict: str,
    issued_at: str,
    expires_at: str,
    tree_sha: str | None = None,
    policy_digest: str | None = None,
    evidence_bundle_digest: str | None = None,
    grant_id: str | None = None,
    verifier: Verifier | None = None,
) -> dict[str, object]:
    """Validate, canonicalize, sign, and return the DSSE attestation document."""

    if not callable(signer):
        raise AttestationError("signer must be callable")
    if verifier is not None and not callable(verifier):
        raise AttestationError("verifier must be callable")
    _require_digest(policy_digest, "policy_digest")
    _require_digest(evidence_bundle_digest, "evidence_bundle_digest")

    try:
        unsigned = Attestation(
            attestation_id=attestation_id,
            change_id=change_id,
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            seat=seat,
            principal=principal,
            vendor=vendor,
            model_family=model_family,
            framework=framework,
            context=context,
            verdict=verdict,
            issued_at=issued_at,
            expires_at=expires_at,
            signature=UNSIGNED,
            tree_sha=tree_sha,
            policy_digest=policy_digest,
            evidence_bundle_digest=evidence_bundle_digest,
            grant_id=grant_id,
        )
    except (TypeError, ValueError) as exc:
        raise AttestationError(str(exc)) from exc
    _validate_times(unsigned.issued_at, unsigned.expires_at)

    payload = canonical_payload(unsigned)
    statement = {name: getattr(unsigned, name) for name in PAYLOAD_FIELDS}

    def dsse_signer(authentication: bytes) -> tuple[str, bytes]:
        try:
            result = signer(authentication)
        except AttestationError:
            raise
        except Exception as exc:
            raise AttestationError("signing failed") from exc
        if not isinstance(result, Signature):
            raise AttestationError("signer must return a Signature")
        return result.key_id, _decode_signature(result.signature)

    try:
        envelope = create_envelope(statement, dsse_signer)
    except AttestationError:
        raise
    except (TypeError, ValueError) as exc:
        raise AttestationError(f"could not build DSSE envelope: {exc}") from exc

    try:
        round_trip = envelope_statement(envelope)
    except ValueError as exc:
        raise AttestationError("envelope payload did not round-trip") from exc
    if canonical_payload(round_trip) != payload:
        raise AttestationError("envelope payload did not round-trip")

    if verifier is not None and not verify_envelope(envelope, verifier):
        raise AttestationError("envelope verification failed")

    signature = envelope["signatures"][0]
    return {
        "envelope": envelope,
        "compatibility": {
            "key_id": signature["keyid"],
            "signature": signature["sig"],
            "payload_digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
        },
    }


class CosignSigner:
    """Sign PAE bytes with a cosign private key.

    ``runner`` is injectable for tests. It must accept ``subprocess.run`` keyword
    arguments and return an object with ``returncode``, ``stdout``, and
    ``stderr``.
    """

    def __init__(
        self,
        key: Path,
        *,
        cosign: str = "cosign",
        public_key: Path | None = None,
        key_id: str | None = None,
        runner: Runner | None = None,
    ) -> None:
        self.key = key
        self.cosign = cosign
        self.public_key = public_key
        self._key_id = key_id
        self.runner = runner or subprocess.run

    def _resolve_key_id(self) -> str:
        if self._key_id is not None:
            if not self._key_id.strip():
                raise AttestationError("key_id must be a non-empty string")
            return self._key_id
        public_key = self.public_key or self.key.with_suffix(".pub")
        try:
            material = public_key.read_bytes()
        except OSError as exc:
            raise AttestationError(
                "key_id requires --key-id/--public-key or a readable sibling .pub file"
            ) from exc
        return hashlib.sha256(material).hexdigest()

    def __call__(self, payload: bytes) -> Signature:
        if not self.key.is_file():
            raise AttestationError(f"cosign private key not found: {self.key}")
        if not os.environ.get("COSIGN_PASSWORD"):
            raise AttestationError("COSIGN_PASSWORD is required for cosign key signing")
        key_id = self._resolve_key_id()
        with tempfile.TemporaryDirectory(prefix="change-harness-attest-") as tmp:
            payload_path = Path(tmp) / "pae.bin"
            signature_path = Path(tmp) / "payload.sig"
            payload_path.write_bytes(payload)
            command = [
                self.cosign,
                "sign-blob",
                "--key",
                str(self.key),
                "--yes",
                "--output-signature",
                str(signature_path),
                str(payload_path),
            ]
            try:
                result = self.runner(
                    command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                )
            except OSError as exc:
                raise AttestationError("cosign could not be executed") from exc
            if result.returncode != 0:
                detail = (result.stderr or result.stdout or "").strip()
                suffix = f": {detail[:500]}" if detail else ""
                raise AttestationError(
                    f"cosign sign-blob failed (exit {result.returncode}){suffix}"
                )
            try:
                signature = signature_path.read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise AttestationError("cosign produced no signature file") from exc
        if not signature:
            raise AttestationError("cosign produced an empty signature")
        return Signature(signature=signature, key_id=key_id)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-attest",
        description=(
            "Build and sign one local agent attestation as a DSSE envelope. This "
            "producer does not verify quorum and does not claim independent approval."
        ),
    )
    parser.add_argument(
        "--key",
        required=True,
        type=Path,
        help="cosign encrypted private key path (passed to cosign, never read here)",
    )
    parser.add_argument("--seat", required=True)
    parser.add_argument("--principal", required=True)
    parser.add_argument("--vendor", required=True)
    parser.add_argument("--model-family", required=True)
    parser.add_argument("--framework", required=True)
    parser.add_argument("--context", required=True)
    parser.add_argument("--change-id", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--base", required=True, dest="base_sha")
    parser.add_argument("--head", required=True, dest="head_sha")
    parser.add_argument("--tree", dest="tree_sha")
    parser.add_argument("--policy-digest", dest="policy_digest")
    parser.add_argument("--evidence-digest", dest="evidence_bundle_digest")
    parser.add_argument("--grant-id")
    parser.add_argument("--verdict", required=True, choices=sorted(VERDICTS))
    parser.add_argument("--expires", required=True, dest="expires_at")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--issued-at",
        dest="issued_at",
        help="ISO-8601 timestamp with offset; defaults to the current UTC time",
    )
    parser.add_argument(
        "--attestation-id",
        help="attestation id; defaults to a random 'att-<hex>' value",
    )
    parser.add_argument("--cosign", default="cosign", help="cosign executable")
    parser.add_argument(
        "--public-key",
        type=Path,
        help="cosign public key used only to derive key_id (never read for signing)",
    )
    parser.add_argument("--key-id", dest="key_id", help="explicit key identifier")
    return parser


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def main(argv: Sequence[str] | None = None, *, signer: Signer | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.out.resolve() == args.key.resolve():
        print(
            json.dumps({"ok": False, "error": "--out must not be the private key path"}),
            file=sys.stderr,
        )
        return 1
    if signer is None:
        signer = CosignSigner(
            args.key,
            cosign=args.cosign,
            public_key=args.public_key,
            key_id=args.key_id,
        )
    try:
        document = build_attestation(
            signer=signer,
            attestation_id=args.attestation_id or f"att-{uuid.uuid4().hex}",
            change_id=args.change_id,
            repo=args.repo,
            base_sha=args.base_sha,
            head_sha=args.head_sha,
            seat=args.seat,
            principal=args.principal,
            vendor=args.vendor,
            model_family=args.model_family,
            framework=args.framework,
            context=args.context,
            verdict=args.verdict,
            issued_at=args.issued_at or _now(),
            expires_at=args.expires_at,
            tree_sha=args.tree_sha,
            policy_digest=args.policy_digest,
            evidence_bundle_digest=args.evidence_bundle_digest,
            grant_id=args.grant_id,
        )
    except AttestationError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1

    envelope = document["envelope"]
    compatibility = document["compatibility"]
    if not isinstance(envelope, dict) or not isinstance(compatibility, dict):
        print(
            json.dumps({"ok": False, "error": "invalid attestation document"}),
            file=sys.stderr,
        )
        return 1

    text = json.dumps(document, indent=2, sort_keys=True) + "\n"
    try:
        args.out.write_text(text, encoding="utf-8")
    except OSError:
        print(json.dumps({"ok": False, "error": "could not write --out"}), file=sys.stderr)
        return 1
    statement = envelope_statement(envelope)
    print(
        json.dumps(
            {
                "ok": True,
                "out": str(args.out),
                "attestation_id": statement["attestation_id"],
                "key_id": compatibility["key_id"],
                "signature": compatibility["signature"],
                "payload_digest": compatibility["payload_digest"],
                "envelope_digest": envelope_digest(envelope),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())