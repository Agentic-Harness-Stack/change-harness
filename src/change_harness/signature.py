"""Cosign-based evidence signature verification."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SignatureResult:
    ok: bool
    detail: str


class CosignVerifier:
    def __init__(self, public_key: Path, cosign: str = "cosign") -> None:
        self.public_key = public_key
        self.cosign = cosign

    def available(self) -> bool:
        return shutil.which(self.cosign) is not None or Path(self.cosign).exists()

    def verify(self, payload: Path, bundle: Path) -> SignatureResult:
        if not self.available():
            return SignatureResult(False, "cosign is not available")
        if not self.public_key.exists():
            return SignatureResult(False, "public key is missing")
        if not bundle.exists():
            return SignatureResult(False, "signature bundle is missing")
        result = subprocess.run(
            [
                self.cosign,
                "verify-blob",
                "--key",
                str(self.public_key),
                "--bundle",
                str(bundle),
                "--insecure-ignore-tlog=true",
                str(payload),
            ],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if result.returncode != 0:
            return SignatureResult(False, (result.stderr or result.stdout).strip()[:1000])
        return SignatureResult(True, "cosign verified")
