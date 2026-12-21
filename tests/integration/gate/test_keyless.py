from __future__ import annotations

try:
    from tests.paths import TESTS_ROOT
except ImportError:
    from paths import TESTS_ROOT

import base64
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from change_harness.verification import keyless
from change_harness.verification.attestation import APPROVE
from change_harness.verification.keyless import (
    KeylessError,
    KeylessSigner,
    KeylessVerifier,
    certificate_san_uris,
    identity_keyid,
)

IDENTITY = (
    "https://github.com/zeren-org/LegacyPilot/.github/workflows/review.yml@refs/heads/main"
)
ISSUER = "https://token.actions.githubusercontent.com"
FIXTURE = TESTS_ROOT / "fixtures" / "keyless"
RAW_SIG = b"raw-signature-bytes"


class _Completed:
    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class FakeRunner:
    """Drop-in replacement for subprocess.run used by the keyless module."""

    def __init__(
        self,
        bundle: dict,
        *,
        sign_code: int = 0,
        verify_code: int = 0,
    ) -> None:
        self.bundle = bundle
        self.sign_code = sign_code
        self.verify_code = verify_code
        self.commands: list[list[str]] = []

    def __call__(self, command: list[str], **_kwargs: object) -> _Completed:
        self.commands.append(list(command))
        subcommand = command[1]
        if subcommand == "sign-blob":
            if self.sign_code != 0:
                return _Completed(self.sign_code, stderr="signing failed")
            bundle_index = command.index("--bundle")
            Path(command[bundle_index + 1]).write_text(
                json.dumps(self.bundle), encoding="utf-8"
            )
            return _Completed(0)
        if subcommand == "verify-blob":
            return _Completed(self.verify_code, stderr="verify failed")
        return _Completed(1, stderr="unknown command")


def cert_pem() -> bytes:
    return (FIXTURE / "test-cert.pem").read_bytes()


def cert_der() -> bytes:
    return keyless._as_der(cert_pem())


def make_bundle(certificate: bytes, raw_signature: bytes = RAW_SIG) -> dict:
    return {
        "mediaType": "application/vnd.dev.sigstore.bundle.v0.3+json",
        "verificationMaterial": {
            "certificate": {"rawBytes": base64.b64encode(certificate).decode("ascii")},
        },
        "content": {
            "messageSignature": {
                "signature": {
                    "base64Signature": base64.b64encode(raw_signature).decode("ascii")
                },
            },
        },
    }


def real_v3_bundle(certificate: bytes, raw_signature: bytes = RAW_SIG) -> dict:
    """Match the real cosign v3.1.5 output: top-level messageSignature.signature."""
    return {
        "mediaType": "application/vnd.dev.sigstore.bundle.v0.3+json",
        "verificationMaterial": {
            "certificate": {"rawBytes": base64.b64encode(certificate).decode("ascii")},
            "tlogEntries": [],
            "timestampVerificationData": {"rfc3161Timestamps": []},
        },
        "messageSignature": {
            "messageDigest": {"algorithm": "SHA2_256", "digest": "x"},
            "signature": base64.b64encode(raw_signature).decode("ascii"),
        },
    }


def legacy_bundle(certificate: bytes, raw_signature: bytes = RAW_SIG) -> dict:
    """Match the legacy cosign bundle: top-level base64Signature and PEM cert."""
    pem = (FIXTURE / "test-cert.pem").read_bytes()
    return {
        "base64Signature": base64.b64encode(raw_signature).decode("ascii"),
        "cert": base64.b64encode(pem).decode("ascii"),
        "rekorBundle": {},
    }


def make_attestation(**overrides: object) -> keyless.Attestation:
    values: dict[str, object] = {
        "attestation_id": "att-1",
        "change_id": "42",
        "repo": "github:zeren-org/LegacyPilot",
        "base_sha": "a" * 40,
        "head_sha": "b" * 40,
        "seat": "reviewer-1",
        "principal": "agent-alpha",
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "ctx-a",
        "verdict": APPROVE,
        "issued_at": "2026-11-23T06:00:00Z",
        "expires_at": "2026-11-23T18:00:00Z",
        "signature": "sig:valid",
        "identity": IDENTITY,
        "bundle": make_bundle(cert_der()),
    }
    values.update(overrides)
    return keyless.Attestation(**values)


class CertificateSanTests(unittest.TestCase):
    def test_reads_uri_from_pem(self) -> None:
        self.assertEqual(certificate_san_uris(cert_pem()), [IDENTITY])

    def test_reads_uri_from_der(self) -> None:
        self.assertEqual(certificate_san_uris(cert_der()), [IDENTITY])

    def test_bad_der_raises(self) -> None:
        with self.assertRaises(KeylessError):
            certificate_san_uris(b"\x30\x05\x00\x01\x02\x03")


class BundleExtractionTests(unittest.TestCase):
    def test_signature_extraction_across_real_and_legacy_formats(self) -> None:
        for builder in (make_bundle, real_v3_bundle, legacy_bundle):
            with self.subTest(builder=builder.__name__):
                document = builder(cert_der())
                self.assertEqual(keyless._bundle_signature(document), RAW_SIG)

    def test_certificate_extraction_across_formats(self) -> None:
        for builder in (make_bundle, real_v3_bundle):
            with self.subTest(builder=builder.__name__):
                document = builder(cert_der())
                self.assertEqual(keyless._bundle_certificate(document), cert_der())
        # legacy stores a PEM certificate
        self.assertEqual(
            keyless._bundle_certificate(legacy_bundle(cert_der())), cert_pem()
        )

    def test_missing_signature_raises(self) -> None:
        with self.assertRaises(KeylessError):
            keyless._bundle_signature({"mediaType": "x"})

    def test_signer_accepts_real_v3_bundle(self) -> None:
        runner = FakeRunner(real_v3_bundle(cert_der()))
        with patch.object(keyless.subprocess, "run", runner):
            keyid, signature = KeylessSigner(IDENTITY)(b"pae")
        self.assertEqual(keyid, identity_keyid(IDENTITY))
        self.assertEqual(signature, RAW_SIG)


class KeylessSignerTests(unittest.TestCase):
    def test_returns_identity_keyid_and_signature(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()))
        with patch.object(keyless.subprocess, "run", runner):
            keyid, signature = KeylessSigner(IDENTITY, cosign="cosign")(b"pae")
        self.assertEqual(keyid, identity_keyid(IDENTITY))
        self.assertEqual(signature, RAW_SIG)

    def test_command_uses_bundle_and_yes_without_key(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()))
        with patch.object(keyless.subprocess, "run", runner):
            KeylessSigner(IDENTITY)(b"pae")
        command = runner.commands[0]
        self.assertEqual(command[0:2], ["cosign", "sign-blob"])
        self.assertIn("--bundle", command)
        self.assertIn("--yes", command)
        self.assertNotIn("--key", command)

    def test_fails_on_nonzero_exit(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()), sign_code=1)
        with patch.object(keyless.subprocess, "run", runner):
            with self.assertRaises(KeylessError):
                KeylessSigner(IDENTITY)(b"pae")

    def test_fails_on_san_mismatch(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()))
        with patch.object(keyless.subprocess, "run", runner):
            with self.assertRaises(KeylessError):
                KeylessSigner("https://github.com/other/repo/.github/workflows/x.yml@refs/heads/main")(b"pae")

    def test_passes_trusted_root(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()))
        with patch.object(keyless.subprocess, "run", runner):
            KeylessSigner(IDENTITY, trusted_root="/roots/trusted_root.json")(b"pae")
        command = runner.commands[0]
        self.assertIn("--trusted-root", command)
        self.assertEqual(
            Path(command[command.index("--trusted-root") + 1]),
            Path("/roots/trusted_root.json"),
        )

    def test_rejects_empty_identity(self) -> None:
        with self.assertRaises(KeylessError):
            KeylessSigner("   ")


class KeylessVerifierTests(unittest.TestCase):
    def test_accepts_matching_attestation(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()))
        verifier = KeylessVerifier(IDENTITY)
        with patch.object(keyless.subprocess, "run", runner):
            self.assertTrue(verifier.verify(make_attestation()))

    def test_command_uses_identity_and_issuer(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()))
        with patch.object(keyless.subprocess, "run", runner):
            KeylessVerifier(IDENTITY, oidc_issuer=ISSUER).verify(make_attestation())
        command = runner.commands[0]
        self.assertEqual(command[0:2], ["cosign", "verify-blob"])
        self.assertIn("--bundle", command)
        self.assertEqual(
            command[command.index("--certificate-identity") + 1], IDENTITY
        )
        self.assertEqual(
            command[command.index("--certificate-oidc-issuer") + 1], ISSUER
        )

    def test_rejects_attestation_identity_mismatch(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()))
        verifier = KeylessVerifier(IDENTITY)
        attestation = make_attestation(
            identity="https://github.com/other/repo/.github/workflows/x.yml@refs/heads/main"
        )
        with patch.object(keyless.subprocess, "run", runner):
            self.assertFalse(verifier.verify(attestation))
        self.assertEqual(runner.commands, [])

    def test_rejects_wrong_bundle_san(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()))
        verifier = KeylessVerifier(
            "https://github.com/other/repo/.github/workflows/x.yml@refs/heads/main"
        )
        with patch.object(keyless.subprocess, "run", runner):
            self.assertFalse(verifier.verify(make_attestation()))

    def test_rejects_missing_bundle(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()))
        verifier = KeylessVerifier(IDENTITY)
        attestation = make_attestation(bundle=None)
        with patch.object(keyless.subprocess, "run", runner):
            self.assertFalse(verifier.verify(attestation))

    def test_rejects_nonzero_exit(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()), verify_code=1)
        verifier = KeylessVerifier(IDENTITY)
        with patch.object(keyless.subprocess, "run", runner):
            self.assertFalse(verifier.verify(make_attestation()))

    def test_passes_trusted_root(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()))
        verifier = KeylessVerifier(IDENTITY, trusted_root="/roots/trusted_root.json")
        with patch.object(keyless.subprocess, "run", runner):
            verifier.verify(make_attestation())
        command = runner.commands[0]
        self.assertIn("--trusted-root", command)

    def test_callable_port_matches_verify(self) -> None:
        runner = FakeRunner(make_bundle(cert_der()))
        verifier = KeylessVerifier(IDENTITY)
        with patch.object(keyless.subprocess, "run", runner):
            self.assertTrue(verifier(make_attestation()))

    def test_rejects_bad_constructor(self) -> None:
        with self.assertRaises(KeylessError):
            KeylessVerifier("")
        with self.assertRaises(KeylessError):
            KeylessVerifier(IDENTITY, oidc_issuer="  ")


if __name__ == "__main__":
    unittest.main()
