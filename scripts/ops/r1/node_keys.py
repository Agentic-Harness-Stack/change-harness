"""Ephemeral ECDSA P-256 keys and a Node-backed signing/verification port.

The R1 root/agent path needs real key material to prove the registry and
attestation envelopes end to end, but the repository test suite must not ship or
commit keys. This module generates a password-encrypted PKCS#8 ECDSA P-256 key
in an explicitly chosen directory and signs/verifies with Node's crypto.

The key and signature shapes are the ones cosign uses for ``sign-blob``:
SPKI/PEM public keys, encrypted PKCS#8/PEM private keys, and base64 ASN.1 DER
ECDSA signatures over SHA-256 of the exact payload bytes. The same generated
pair therefore works with ``cosign sign-blob``/``verify-blob`` on a host that has
cosign, while tests use this module as an injected trust port and do not need
the cosign binary.

The password is never placed on a command line, written to a file by this
module, or returned in a result. It reaches the ephemeral Node child through an
environment variable. Private keys are created with owner-only permissions where
the platform supports it. Callers must delete the directory when done; the
``r1_e2e`` helper does that automatically.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

CHILD_PASSWORD_ENV = "CH_R1_KEY_PASSWORD"
DEFAULT_PASSWORD_ENV = "AGENT_KEY_PASSWORD"
MIN_PASSWORD_LENGTH = 16

_AGENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")

_GENERATE_JS = r"""
const crypto = require("crypto");
const fs = require("fs");
const [keyPath, pubPath] = process.argv.slice(1);
const passphrase = process.env.CH_R1_KEY_PASSWORD;
if (!passphrase) { console.error("missing password"); process.exit(2); }
const { privateKey, publicKey } = crypto.generateKeyPairSync("ec", {
  namedCurve: "prime256v1",
  privateKeyEncoding: {
    type: "pkcs8", format: "pem", cipher: "aes-256-cbc", passphrase,
  },
  publicKeyEncoding: { type: "spki", format: "pem" },
});
fs.writeFileSync(keyPath, privateKey, { mode: 0o600, flag: "wx" });
fs.writeFileSync(pubPath, publicKey, { mode: 0o644, flag: "wx" });
"""

_SIGN_JS = r"""
const crypto = require("crypto");
const fs = require("fs");
const keyPath = process.argv[1];
const passphrase = process.env.CH_R1_KEY_PASSWORD;
if (!passphrase) { console.error("missing password"); process.exit(2); }
const chunks = [];
process.stdin.on("data", (chunk) => chunks.push(chunk));
process.stdin.on("end", () => {
  const key = crypto.createPrivateKey({
    key: fs.readFileSync(keyPath), passphrase,
  });
  const signature = crypto.sign("sha256", Buffer.concat(chunks), key);
  process.stdout.write(signature.toString("base64"));
});
"""

_VERIFY_JS = r"""
const crypto = require("crypto");
const fs = require("fs");
const [pubPath, signatureB64] = process.argv.slice(1);
const chunks = [];
process.stdin.on("data", (chunk) => chunks.push(chunk));
process.stdin.on("end", () => {
  let ok = false;
  try {
    const key = crypto.createPublicKey({ key: fs.readFileSync(pubPath), format: "pem" });
    ok = crypto.verify(
      "sha256",
      Buffer.concat(chunks),
      key,
      Buffer.from(signatureB64, "base64"),
    );
  } catch (error) {
    ok = false;
  }
  process.exit(ok ? 0 : 1);
});
"""


class NodeKeyError(RuntimeError):
    """Node.js is unavailable, or key generation/signing failed."""


def find_node(node: str = "node") -> str:
    found = shutil.which(node)
    if found is None:
        raise NodeKeyError(
            "node executable not found; install Node.js 18+ for ephemeral R1 keys"
        )
    return found


def validate_agent_name(name: str) -> str:
    if not isinstance(name, str) or not _AGENT_NAME.fullmatch(name):
        raise NodeKeyError(f"unsafe agent name: {name!r}")
    return name


def validate_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise NodeKeyError(
            f"key password must be at least {MIN_PASSWORD_LENGTH} characters"
        )
    return password


def read_password(
    *, password_env: str = DEFAULT_PASSWORD_ENV, password_file: Path | None = None
) -> str:
    """Read a password from an env var or a file, never from argv."""

    if password_file is not None:
        try:
            text = Path(password_file).read_text(encoding="utf-8")
        except OSError as exc:
            raise NodeKeyError(f"cannot read password file: {password_file}") from exc
        password = text.rstrip("\r\n")
        source = f"password file {password_file}"
    else:
        password = os.environ.get(password_env, "")
        source = f"environment variable {password_env}"
        if not password:
            raise NodeKeyError(f"{source} is not set")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise NodeKeyError(
            f"{source} must contain at least {MIN_PASSWORD_LENGTH} characters"
        )
    return password


def key_id(public_key: Path | str) -> str:
    """Return the registry/attestation key id: sha256 of the raw public-key bytes."""

    return hashlib.sha256(Path(public_key).read_bytes()).hexdigest()


def _child_env(password: str) -> dict[str, str]:
    env = dict(os.environ)
    env[CHILD_PASSWORD_ENV] = password
    return env


def _harden(path: Path, mode: int) -> None:
    if os.name == "nt":
        return
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def generate_keypair(
    private_key: Path | str,
    public_key: Path | str,
    password: str,
    *,
    node: str = "node",
) -> None:
    """Create one encrypted ECDSA P-256 key pair, refusing to overwrite."""

    validate_password(password)
    node_exe = find_node(node)
    private_path = Path(private_key)
    public_path = Path(public_key)
    for path in (private_path, public_path):
        if path.exists():
            raise NodeKeyError(f"refusing to overwrite existing key file: {path}")
        if not path.parent.is_dir():
            raise NodeKeyError(f"key directory does not exist: {path.parent}")

    completed = subprocess.run(
        [node_exe, "-e", _GENERATE_JS, "--", str(private_path), str(public_path)],
        env=_child_env(password),
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        remove_files(private_path, public_path)
        detail = (completed.stderr or "").strip()
        suffix = f": {detail[:400]}" if detail else ""
        raise NodeKeyError(f"key generation failed (exit {completed.returncode}){suffix}")
    if not private_path.is_file() or not public_path.is_file():
        remove_files(private_path, public_path)
        raise NodeKeyError("key generation produced no key pair")
    _harden(private_path, 0o600)
    _harden(public_path, 0o644)


def remove_files(*paths: Path) -> None:
    for path in paths:
        try:
            path.unlink()
        except OSError:
            pass


_remove_if_present = remove_files


class NodeSigner:
    """Sign canonical bytes with an encrypted private key through Node.

    ``sign_bytes`` returns the base64 ASN.1 DER ECDSA signature that cosign
    uses; ``verifier`` returns a ``(payload, signature) -> bool`` callable for
    the injected trust ports. The password stays in this object and in the
    child environment only.
    """

    def __init__(
        self,
        private_key: Path | str,
        public_key: Path | str,
        password: str,
        *,
        node: str = "node",
    ) -> None:
        self._private_key = Path(private_key)
        self._public_key = Path(public_key)
        self._password = validate_password(password)
        self._node = find_node(node)
        if not self._private_key.is_file():
            raise NodeKeyError(f"private key not found: {self._private_key}")
        if not self._public_key.is_file():
            raise NodeKeyError(f"public key not found: {self._public_key}")
        self.key_id = key_id(self._public_key)

    def __repr__(self) -> str:
        return f"NodeSigner(key_id={self.key_id!r})"

    def sign_bytes(self, payload: bytes) -> str:
        if not isinstance(payload, (bytes, bytearray)):
            raise TypeError("payload must be bytes")
        completed = subprocess.run(
            [self._node, "-e", _SIGN_JS, "--", str(self._private_key)],
            input=bytes(payload),
            env=_child_env(self._password),
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or b"").decode("utf-8", "replace").strip()
            suffix = f": {detail[:400]}" if detail else ""
            raise NodeKeyError(f"signing failed (exit {completed.returncode}){suffix}")
        signature = completed.stdout.decode("ascii", "strict").strip()
        try:
            raw = base64.b64decode(signature, validate=True)
        except ValueError as exc:
            raise NodeKeyError("signer produced invalid base64") from exc
        if not raw:
            raise NodeKeyError("signer produced an empty signature")
        return signature

    def verifier(self) -> Callable[[bytes, str], bool]:
        public_key = self._public_key
        node_exe = self._node

        def verify(payload: bytes, signature: str) -> bool:
            return verify_signature(public_key, payload, signature, node=node_exe)

        return verify


def verify_signature(
    public_key: Path | str,
    payload: bytes,
    signature: str,
    *,
    node: str = "node",
) -> bool:
    if not isinstance(payload, (bytes, bytearray)) or not isinstance(signature, str):
        return False
    try:
        raw = base64.b64decode(signature, validate=True)
    except ValueError:
        return False
    if not raw:
        return False
    try:
        node_exe = find_node(node)
    except NodeKeyError:
        return False
    completed = subprocess.run(
        [node_exe, "-e", _VERIFY_JS, "--", str(public_key), signature],
        input=bytes(payload),
        capture_output=True,
        check=False,
    )
    return completed.returncode == 0


def verifier_for(
    public_key: Path | str, *, node: str = "node"
) -> Callable[[bytes, str], bool]:
    def verify(payload: bytes, signature: str) -> bool:
        return verify_signature(public_key, payload, signature, node=node)

    return verify