"""Sign and verify a consumer root document (``ch root sign`` / ``ch root verify``).

Design constraints, taken from the repository's own decisions:

* ADR 0007: the root of trust belongs to each deployment, so these commands take
  explicit paths and never infer a repository root.
* ADR 0012 / ``docs/design/history/signature-choice.md``: the signature stack is
  cosign over the canonical bytes of the document. This module performs no
  cryptography itself; signing and verification are injected ports, exactly like
  :mod:`change_harness.custody.registry`. The private key is handled by cosign on the
  offline machine and is never read, copied, or logged here.
* The verdict is three-valued and never ambiguous: ``ok`` means the signature
  verified *and* the signed bytes still match the file on disk, ``mismatch``
  means the cryptography is unavailable but the bytes provably changed since the
  signature was produced, and ``unavailable`` means we could not establish
  either fact (missing key, missing file, unknown key id, no usable signature).
  A fourth state would be needed to say "signature fine, document changed"; we
  refuse to invent one and report ``mismatch`` only when the digest differs.

Envelope shape (a sidecar ``<document>.bundle`` next to the document)::

    {
      "schema": "change-harness/root-signature/v0.1",
      "document": "trust-policy.json",
      "key_id": "<root key id>",
      "fingerprint": "sha256:<hex of the document bytes>",
      "signature": "<opaque signature returned by the injected signer>"
    }

``bundle_bytes`` held the exact bytes cosign signed; the fingerprint binds them
to the document, so tampering with either side is detectable without cosign.
"""

from __future__ import annotations

import base64
import binascii
import ctypes
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT_SIGNATURE_SCHEMA = "change-harness/root-signature/v0.1"
VERDICT_OK = "ok"
VERDICT_MISMATCH = "mismatch"
VERDICT_UNAVAILABLE = "unavailable"
VERDICTS = (VERDICT_OK, VERDICT_MISMATCH, VERDICT_UNAVAILABLE)
EXIT_CODES = {VERDICT_OK: 0, VERDICT_MISMATCH: 2, VERDICT_UNAVAILABLE: 3}

Signer = Callable[[bytes], str]
Verifier = Callable[[bytes, str], bool]
# Maps the raw bytes of a root document to the exact bytes that get signed and
# verified. ``None`` means "sign the file as-is".
BindPayload = Callable[[bytes], bytes]


class RootSignError(RuntimeError):
    """The root document cannot be signed; nothing usable was written."""


class RootSignRefused(RootSignError):
    """The operator did not confirm, or the environment is not interactive."""


def default_bundle_path(document: Path) -> Path:
    """Sidecar bundle path for a root-signed document.

    Root-approval pairs are uploaded under the canonical
    ``root-approval.json.bundle`` name. Trust policy documents keep the
    established ``<name>.bundle`` convention (``trust-policy.json`` ->
    ``trust-policy.bundle``) that shipped bundles and attestations bind to.
    """

    if document.name == "root-approval.json":
        return document.with_name(document.name + ".bundle")
    return document.with_suffix("").with_suffix(".bundle")


def document_fingerprint(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RootSignError(f"{name} must be a non-empty string")
    return value


_BASE64_ALPHABET = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=\n\r \t"
)

# Ed25519 signatures and private-key blobs are both 64 bytes, and a raw private
# seed is 32 bytes. A 32-byte base64 value is rejected in every slot; the
# 64-byte shape is rejected in key_id and allowed only in the signature slot,
# where a real Ed25519 signature has the same length.
_PRIVATE_MATERIAL_LENGTHS = frozenset({32, 64})


def _looks_like_bare_key_body(value: str) -> bool:
    """True when ``value`` is only base64 characters and decodes to key bytes.

    The PEM-marker check alone misses the common leak: copying the base64 body
    out of a ``-----BEGIN PRIVATE KEY-----`` block. That text contains no
    marker, so it passed. Decode it and look at the length instead - a private
    seed is 32 bytes, an Ed25519 private key blob 64.
    """

    compact = "".join(value.split())
    if len(compact) < 40 or len(compact) % 4 != 0:
        return False
    if any(char not in _BASE64_ALPHABET for char in compact):
        return False
    try:
        padded = compact + "=" * (-len(compact) % 4)
        decoded = base64.b64decode(padded, validate=True)
    except (ValueError, binascii.Error):
        return False
    return len(decoded) in _PRIVATE_MATERIAL_LENGTHS


def _reject_private_material(
    value: str, name: str, *, allow_ed25519_signature: bool = False
) -> None:
    upper = value.upper()
    if "PRIVATE" in upper or "BEGIN " in upper:
        raise RootSignError(f"{name} must not contain private key material")
    if not _looks_like_bare_key_body(value):
        return
    if allow_ed25519_signature and name == "signature":
        # A raw Ed25519 signature is 64 bytes and therefore indistinguishable
        # from a 64-byte private-key blob by length alone. The signer already
        # produced this value, and verification still has to accept it, so the
        # signature slot permits the 64-byte shape while the key_id slot keeps
        # rejecting it. A 32-byte seed is still rejected everywhere.
        compact = "".join(value.split())
        try:
            decoded = base64.b64decode(compact + "=" * (-len(compact) % 4), validate=True)
        except (ValueError, binascii.Error):
            decoded = b""
        if len(decoded) != 64:
            raise RootSignError(
                f"{name} looks like raw key material: it is pure base64 that decodes "
                "to a key-sized blob"
            )
        return
    raise RootSignError(
        f"{name} looks like raw key material: it is pure base64 that decodes "
        "to a key-sized blob"
    )


def _signer_value(signer: Signer, payload: bytes) -> str:
    value = signer(payload)
    if hasattr(value, "signature"):
        value = value.signature
    if not isinstance(value, str) or not value.strip():
        raise RootSignError("signer must return a non-empty signature string")
    _reject_private_material(value, "signature", allow_ed25519_signature=True)
    return value


def validate_document(data: bytes) -> None:
    """Refuse to sign bytes that are not a JSON object.

    A root document is the trust policy or the gate root; both are JSON objects.
    Signing arbitrary bytes would make ``verify`` useless as a trust statement.
    """

    if not data.strip():
        raise RootSignError("document is empty")
    try:
        parsed = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RootSignError(f"document is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise RootSignError("document must be a JSON object")


def build_bundle(
    data: bytes,
    *,
    document_name: str,
    key_id: str,
    signer: Signer,
    payload_binder: BindPayload | None = None,
) -> dict[str, Any]:
    """Return the signature envelope for ``data``. Pure: no disk, no key material.

    When ``payload_binder`` is supplied, the fingerprint and signature cover the
    bytes it returns rather than the whole file, which is how a document that
    carries its own signature field avoids signing itself.
    """

    key_id = _text(key_id, "key_id")
    _reject_private_material(key_id, "key_id")
    validate_document(data)
    payload = payload_binder(data) if payload_binder is not None else data
    return {
        "schema": ROOT_SIGNATURE_SCHEMA,
        "document": _text(document_name, "document"),
        "key_id": key_id,
        "fingerprint": document_fingerprint(payload),
        "signature": _signer_value(signer, payload),
    }


def parse_bundle(payload: object) -> dict[str, str]:
    if not isinstance(payload, dict):
        raise RootSignError("signature bundle must be a JSON object")
    expected = {"schema", "document", "key_id", "fingerprint", "signature"}
    unknown = set(payload) - expected
    if unknown:
        raise RootSignError(f"signature bundle has unknown fields: {', '.join(sorted(unknown))}")
    missing = expected - set(payload)
    if missing:
        raise RootSignError(f"signature bundle is missing fields: {', '.join(sorted(missing))}")
    if payload["schema"] != ROOT_SIGNATURE_SCHEMA:
        raise RootSignError("unexpected signature bundle schema")
    envelope = {name: _text(payload[name], name) for name in expected - {"schema"}}
    _reject_private_material(envelope["key_id"], "key_id")
    _reject_private_material(
        envelope["signature"], "signature", allow_ed25519_signature=True
    )
    if not envelope["fingerprint"].startswith("sha256:"):
        raise RootSignError("fingerprint must be sha256:<hex>")
    return envelope


@dataclass(frozen=True)
class VerifyResult:
    verdict: str
    detail: str
    document: str = ""
    bundle: str = ""
    key_id: str = ""
    fingerprint: str = ""

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.verdict]

    def as_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "ok": self.verdict == VERDICT_OK,
            "detail": self.detail,
            "document": self.document,
            "bundle": self.bundle,
            "key_id": self.key_id,
            "fingerprint": self.fingerprint,
        }


def verify_root_document(
    document: Path,
    bundle: Path,
    *,
    verifier: Verifier | None,
    known_key_ids: set[str] | None = None,
    signed_payload: BindPayload | None = None,
) -> VerifyResult:
    """Verify ``bundle`` against ``document`` and classify the result.

    Order matters: file presence first (``unavailable``), then the digest
    comparison (a changed document is ``mismatch`` even without cosign), then
    the cryptographic check (``unavailable`` when no verifier exists).
    """

    try:
        data = document.read_bytes()
    except OSError as exc:
        return VerifyResult(VERDICT_UNAVAILABLE, f"cannot read document: {exc}", str(document), bundle=str(bundle))
    try:
        envelope = parse_bundle(json.loads(bundle.read_text(encoding="utf-8-sig")))
    except OSError as exc:
        return VerifyResult(VERDICT_UNAVAILABLE, f"cannot read signature bundle: {exc}", str(document), bundle=str(bundle))
    # `json.JSONDecodeError` subclasses `ValueError`, so a truncated or
    # non-JSON bundle is classified here instead of escaping as a traceback.
    # The CLI contract is one verdict JSON plus a stable exit code; a corrupt
    # bundle is exactly the input `unavailable` exists for.
    except ValueError as exc:
        return VerifyResult(
            VERDICT_UNAVAILABLE,
            f"signature bundle is not valid JSON: {exc}",
            str(document),
            bundle=str(bundle),
        )
    except RootSignError as exc:
        return VerifyResult(VERDICT_UNAVAILABLE, f"signature bundle is unusable: {exc}", str(document), bundle=str(bundle))

    # The `document` field binds a bundle to one file name. Without this check
    # a bundle signed for another root document with the same shape could be
    # replayed against this one.
    if envelope["document"] != document.name:
        return VerifyResult(
            VERDICT_UNAVAILABLE,
            f"signature bundle names a different document: {envelope['document']!r} != {document.name!r}",
            str(document),
            bundle=str(bundle),
            key_id=envelope["key_id"],
            fingerprint=envelope["fingerprint"],
        )

    identity = dict(
        document=str(document),
        bundle=str(bundle),
        key_id=envelope["key_id"],
        fingerprint=envelope["fingerprint"],
    )
    # The fingerprint in the bundle is only a claim, so it is recomputed from
    # the exact bytes handed to the verifier (`signed_payload`). Scripts that
    # call this module pass a normaliser (the root CLI signs and verifies the
    # canonical text), which keeps the signed bytes and the fingerprinted bytes
    # the same object instead of two independent reads of the same file.
    verified_at = signed_payload(data) if signed_payload is not None else data
    actual = document_fingerprint(verified_at)
    if actual != envelope["fingerprint"]:
        return VerifyResult(
            VERDICT_MISMATCH,
            f"document fingerprint {actual} does not match the signed {envelope['fingerprint']}",
            **identity,
        )
    if known_key_ids is not None and envelope["key_id"] not in known_key_ids:
        return VerifyResult(
            VERDICT_UNAVAILABLE,
            f"signing key_id {envelope['key_id']} is not trusted",
            **identity,
        )
    if verifier is None:
        return VerifyResult(
            VERDICT_UNAVAILABLE,
            "no public key supplied, so the signature was not checked; "
            "pass --public-key <pem> to establish trust",
            **identity,
        )
    try:
        accepted = verifier(verified_at, envelope["signature"]) is True
    except Exception as exc:  # noqa: BLE001 - injected port; never mask as ok
        if isinstance(exc, FileNotFoundError):
            # The most common "unavailable" in practice: the cosign binary is not
            # there. Say which tool is missing and how to get it, so a reader can
            # tell "your environment lacks a tool" from "trust cannot be built".
            # The verdict is unchanged: a missing tool is still unavailable, and
            # unavailable is still not ok.
            return VerifyResult(
                VERDICT_UNAVAILABLE,
                "cosign is not on PATH, so the signature could not be checked; "
                "install cosign (or pass --cosign <path>) and re-run",
                **identity,
            )
        return VerifyResult(VERDICT_UNAVAILABLE, f"signature check failed: {exc}", **identity)
    if not accepted:
        return VerifyResult(
            VERDICT_UNAVAILABLE,
            "signature did not verify with the supplied public key",
            **identity,
        )
    return VerifyResult(VERDICT_OK, "signature verified and document matches", **identity)


def cosign_signer(cosign: str, key: Path, runner: Callable[..., Any] | None = None) -> Signer:
    """Sign bytes with cosign ``sign-blob`` and return the raw signature.

    The signing config turns off every remote service (fulcio, OIDC, rekor,
    TSA). Without it cosign wants to reach sigstore, and on the offline machine
    a root ceremony is supposed to run on, it fails with the sigstore terms of
    use rather than a network error -- the same flags
    ``change-harness-enforce.yml`` already passes. A ceremony that needs the
    network is not an offline ceremony.
    """

    def sign(payload: bytes) -> str:
        run = runner or subprocess.run
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload"
            bundle_path = Path(tmp) / "signature.bundle"
            config_path = Path(tmp) / "signing-config.json"
            payload_path.write_bytes(payload)

            created = run(
                [
                    cosign,
                    "signing-config",
                    "create",
                    "--no-default-fulcio",
                    "--no-default-oidc",
                    "--no-default-rekor",
                    "--no-default-tsa",
                    "--out",
                    str(config_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if created.returncode != 0 or not config_path.is_file():
                raise RootSignError(
                    "cosign signing-config create failed: "
                    f"{created.stderr.strip()[:500]}"
                )

            completed = run(
                [
                    cosign,
                    "sign-blob",
                    "--key",
                    str(key),
                    "--yes",
                    "--signing-config",
                    str(config_path),
                    "--bundle",
                    str(bundle_path),
                    str(payload_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if completed.returncode != 0 or not bundle_path.is_file():
                raise RootSignError(f"cosign sign-blob failed: {completed.stderr.strip()[:500]}")
            try:
                document = json.loads(bundle_path.read_text(encoding="utf-8"))
                signature = document["messageSignature"]["signature"]
            except (ValueError, KeyError, TypeError) as exc:
                raise RootSignError(f"cosign bundle is not usable: {exc}") from exc
            return _signer_value(lambda _: signature, payload)

    return sign


def cosign_verifier(cosign: str, public_key: Path, runner: Callable[..., Any] | None = None) -> Verifier:
    """Verify a raw signature against ``public_key`` with cosign ``verify-blob``."""

    def verify(payload: bytes, signature: str) -> bool:
        try:
            raw = base64.b64decode(signature, validate=True)
        except ValueError:
            return False
        if not raw:
            return False
        run = runner or subprocess.run
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload"
            signature_path = Path(tmp) / "signature"
            payload_path.write_bytes(payload)
            signature_path.write_bytes(raw)
            completed = run(
                [
                    cosign,
                    "verify-blob",
                    "--key",
                    str(public_key),
                    "--signature",
                    str(signature_path),
                    "--insecure-ignore-tlog=true",
                    str(payload_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        return completed.returncode == 0

    return verify


def operator_confirmed(
    prompt: str,
    *,
    stdin_is_tty: bool | None = None,
    read_line: Callable[[], str] | None = None,
    out: Any = None,
) -> bool:
    """Ask a yes/no question; refuse (raise) when stdin is not a terminal.

    A signature that can be produced unattended is a signature an agent can
    produce, which defeats the point of the ceremony. There is deliberately no
    ``--yes`` flag: non-interactive signing is not supported.
    """

    stream = out or sys.stdout
    is_tty = sys.stdin.isatty() if stdin_is_tty is None else stdin_is_tty
    if not is_tty:
        raise RootSignRefused(
            "refusing to sign: stdin is not a terminal (this command requires an "
            "interactive ceremony; there is no --yes bypass)"
        )
    stream.write(prompt)
    stream.flush()
    read = read_line or (lambda: sys.stdin.readline())
    answer = read().strip().lower()
    return answer in {"y", "yes"}


def sign_document(
    document: Path,
    *,
    key_id: str,
    signer: Signer,
    out: Path | None = None,
    confirm: Callable[[str], bool] | None = None,
    force: bool = False,
    out_stream: Any = None,
    payload_binder: BindPayload | None = None,
) -> dict[str, Any]:
    """Sign ``document`` and write the sidecar bundle atomically.

    ``confirm`` receives a human-readable summary and must return ``True``. When
    ``out`` already exists it is only replaced with ``force``; a partially
    written bundle is removed so a failure never leaves a half-signed file.
    """

    stream = out_stream or sys.stdout
    target = out or default_bundle_path(document)
    try:
        data = document.read_bytes()
    except OSError as exc:
        raise RootSignError(f"cannot read document: {exc}") from exc
    validate_document(data)
    if target.exists() and not force:
        raise RootSignError(f"{target} already exists; pass --force to replace it")
    signed_payload = payload_binder(data) if payload_binder is not None else data
    summary = "\n".join(
        (
            f"document:    {document}",
            f"fingerprint: {document_fingerprint(signed_payload)}",
            f"bytes:       {len(signed_payload)}",
            f"key id:      {key_id}",
            f"signature:   {target}",
        )
    )
    if confirm is not None:
        stream.write(summary + "\n")
        stream.flush()
        if confirm(summary) is not True:
            raise RootSignRefused("signature was not confirmed; nothing was written")

    envelope = build_bundle(
        data,
        document_name=document.name,
        key_id=key_id,
        signer=signer,
        payload_binder=payload_binder,
    )
    text = json.dumps(envelope, indent=2, sort_keys=True) + "\n"
    temp: Path | None = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="\n",
            dir=target.parent,
            prefix=target.name + ".",
            suffix=".tmp",
            delete=False,
        )
        temp = Path(handle.name)
        try:
            handle.write(text)
        finally:
            handle.close()
        os.replace(temp, target)
        temp = None
    except OSError as exc:
        raise RootSignError(f"cannot write {target}: {exc}") from exc
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return {
        "document": str(document),
        "bundle": str(target),
        "fingerprint": envelope["fingerprint"],
        "key_id": envelope["key_id"],
    }


def _enable_windows_ansi(stream: Any) -> None:
    """Turn on VT processing so the ceremony colours render on Windows consoles."""

    if os.name != "nt":
        return
    try:
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        mode = ctypes.c_uint32()
        handle = kernel32.GetStdHandle(-11)
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)) == 0:
            return
        kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except (AttributeError, OSError):
        return


def render_human(result: VerifyResult, stream: Any = None) -> str:
    """Human-readable one-screen verdict; never contradicts the JSON verdict."""

    out = stream or sys.stdout
    _enable_windows_ansi(out)
    colors = {
        VERDICT_OK: "\033[32m",
        VERDICT_MISMATCH: "\033[31m",
        VERDICT_UNAVAILABLE: "\033[33m",
    }
    labels = {
        VERDICT_OK: "OK — signature verified, document matches",
        VERDICT_MISMATCH: "MISMATCH — the document changed after signing",
        VERDICT_UNAVAILABLE: "UNAVAILABLE — trust could not be established",
    }
    reset = "\033[0m" if getattr(out, "isatty", lambda: False)() else ""
    lines = [
        f"{colors[result.verdict]}{labels[result.verdict]}{reset}",
        f"  verdict:     {result.verdict}",
        f"  detail:      {result.detail}",
        f"  document:    {result.document}",
        f"  bundle:      {result.bundle}",
        f"  key id:      {result.key_id}",
        f"  fingerprint: {result.fingerprint}",
    ]
    return "\n".join(lines)
