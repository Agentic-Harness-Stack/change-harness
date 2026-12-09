"""Cosign-based evidence and permit signature verification."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SignatureResult:
    ok: bool
    detail: str


def public_key_digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


class CosignVerifier:
    def __init__(
        self,
        public_key: Path,
        cosign: str = "cosign",
        expected_public_key_digest: str | None = None,
    ) -> None:
        self.public_key = public_key
        self.cosign = cosign
        self.expected_public_key_digest = expected_public_key_digest

    def available(self) -> bool:
        return shutil.which(self.cosign) is not None or Path(self.cosign).exists()

    def _check_key(self) -> SignatureResult | None:
        if not self.public_key.exists():
            return SignatureResult(False, "public key is missing")
        if not self.expected_public_key_digest:
            return SignatureResult(False, "no trusted public key digest supplied")
        if public_key_digest(self.public_key) != self.expected_public_key_digest:
            return SignatureResult(False, "public key does not match the trusted digest")
        return None

    def verify(self, payload: Path, bundle: Path) -> SignatureResult:
        try:
            data = payload.read_bytes()
        except OSError as exc:
            return SignatureResult(False, str(exc))
        return self.verify_bytes(data, bundle)

    def verify_bytes(self, payload: bytes, bundle: Path) -> SignatureResult:
        key_check = self._check_key()
        if key_check is not None:
            return key_check
        if not self.available():
            return SignatureResult(False, "cosign is not available")
        if not bundle.exists():
            return SignatureResult(False, "signature bundle is missing")
        with tempfile.NamedTemporaryFile(delete=False, suffix=".payload") as handle:
            handle.write(payload)
            temp_path = Path(handle.name)
        try:
            result = subprocess.run(
                [
                    self.cosign,
                    "verify-blob",
                    "--key",
                    str(self.public_key),
                    "--bundle",
                    str(bundle),
                    "--insecure-ignore-tlog=true",
                    str(temp_path),
                ],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
        finally:
            temp_path.unlink(missing_ok=True)
        if result.returncode != 0:
            return SignatureResult(False, (result.stderr or result.stdout).strip()[:1000])
        return SignatureResult(True, "cosign verified")
