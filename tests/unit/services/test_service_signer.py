"""Tests for the separate App-key signer service.

The tests generate an ephemeral RSA key; no committed private key is used and
no socket is opened.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
except ModuleNotFoundError:
    hashes = serialization = padding = rsa = load_pem_public_key = None

ROOT = repo_root()
SIGNER_SRC = ROOT / "services" / "signer" / "src"
if str(SIGNER_SRC) not in sys.path:
    sys.path.insert(0, str(SIGNER_SRC))

try:
    signer = importlib.import_module("signer")
except ModuleNotFoundError:
    signer = None

APP_ID = 12345
INSTALLATION_ID = 77
SERVICE_TOKEN = "signer-service-token-value"
NOW = 1_700_000_000


class FakeClock:
    def __init__(self, now: float = NOW) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeTransport:
    def __init__(self, status: int = 201, payload: object = None) -> None:
        self.status = status
        self.payload = (
            {
                "token": "ghs_installation_token",
                "expires_at": "2026-12-09T13:00:00Z",
            }
            if payload is None
            else payload
        )
        self.calls: list[dict[str, object]] = []

    def request(self, method, url, headers, body, timeout):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "body": body,
                "timeout": timeout,
            }
        )
        return signer._TransportResponse(
            self.status,
            json.dumps(self.payload).encode("utf-8"),
            {},
        )


def make_key() -> tuple[bytes, str]:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public = private.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return pem, public.decode("utf-8")


def decode_part(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


@unittest.skipUnless(hashes is not None and signer is not None, "cryptography not installed")
class AppKeySignerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pem, cls.public_pem = make_key()

    def test_repr_and_errors_never_render_key_material(self) -> None:
        subject = signer.AppKeySigner(APP_ID, self.pem, FakeClock())
        self.assertNotIn("BEGIN", repr(subject))
        self.assertIn("redacted", repr(subject))
        with self.assertRaises(signer.SignerConfigError) as caught:
            signer.AppKeySigner(APP_ID, "not-a-key", FakeClock())
        self.assertNotIn(self.pem.decode("utf-8"), str(caught.exception))

    def test_jwt_has_expected_claims_and_verifies(self) -> None:
        subject = signer.AppKeySigner(APP_ID, self.pem, FakeClock())
        token = subject.jwt()
        header_b64, payload_b64, signature_b64 = token.split(".")
        header = json.loads(decode_part(header_b64))
        payload = json.loads(decode_part(payload_b64))
        self.assertEqual(header, {"alg": "RS256", "typ": "JWT"})
        self.assertEqual(payload["iss"], APP_ID)
        self.assertEqual(payload["iat"], NOW - 60)
        self.assertEqual(payload["exp"], NOW + 540)

        public = load_pem_public_key(self.public_pem.encode("utf-8"))
        public.verify(
            decode_part(signature_b64),
            f"{header_b64}.{payload_b64}".encode("ascii"),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )

    def test_from_file_rejects_missing_file(self) -> None:
        with self.assertRaises(signer.SignerConfigError):
            signer.AppKeySigner.from_file(APP_ID, ROOT / "absent.pem")


@unittest.skipUnless(hashes is not None and signer is not None, "cryptography not installed")
class InstallationTokenMinterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pem, _ = make_key()

    def test_mints_a_token_over_the_injected_transport(self) -> None:
        transport = FakeTransport()
        subject = signer.AppKeySigner(APP_ID, self.pem, FakeClock())
        minter = signer.InstallationTokenMinter(
            subject, transport, clock=FakeClock()
        )
        minted = minter.mint(INSTALLATION_ID)
        self.assertEqual(minted.token, "ghs_installation_token")
        self.assertEqual(minted.expires_at, "2026-12-09T13:00:00Z")
        call = transport.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertIn(f"/app/installations/{INSTALLATION_ID}/access_tokens", call["url"])
        self.assertTrue(
            str(call["headers"]["Authorization"]).startswith("Bearer ")
        )

    def test_failed_exchange_never_returns_a_token(self) -> None:
        transport = FakeTransport(status=401, payload={"message": "bad"})
        subject = signer.AppKeySigner(APP_ID, self.pem, FakeClock())
        minter = signer.InstallationTokenMinter(subject, transport)
        with self.assertRaises(signer.InstallationTokenError):
            minter.mint(INSTALLATION_ID)


@unittest.skipUnless(hashes is not None and signer is not None, "cryptography not installed")
class SignerServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pem, _ = make_key()

    def service(self) -> object:
        subject = signer.AppKeySigner(APP_ID, self.pem, FakeClock())
        minter = signer.InstallationTokenMinter(
            subject, FakeTransport(), clock=FakeClock()
        )
        return signer.SignerService(
            subject, SERVICE_TOKEN, minter=minter, clock=FakeClock()
        )

    def test_health_is_public_and_token_endpoints_require_bearer(self) -> None:
        service = self.service()
        status, payload = service.handle("GET", "/healthz", {}, b"")
        self.assertEqual((status, payload), (200, {"status": "ok"}))
        status, payload = service.handle(
            "POST", "/v1/app-jwt", {}, b"{}"
        )
        self.assertEqual(status, 401)
        self.assertFalse(payload["ok"])
        status, _ = service.handle(
            "POST",
            "/v1/app-jwt",
            {"Authorization": "Bearer wrong"},
            b"{}",
        )
        self.assertEqual(status, 401)

    def test_app_jwt_and_installation_token_success(self) -> None:
        service = self.service()
        auth = {"Authorization": f"Bearer {SERVICE_TOKEN}"}
        status, payload = service.handle(
            "POST", "/v1/app-jwt", auth, b"{}"
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["expires_at"], NOW + 540)
        self.assertEqual(payload["jwt"].count("."), 2)

        status, payload = service.handle(
            "POST",
            "/v1/installation-token",
            auth,
            json.dumps({"installation_id": INSTALLATION_ID}).encode(),
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["token"], "ghs_installation_token")

    def test_rejects_inline_key_and_weak_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "app.pem"
            path.write_bytes(self.pem)
            path.chmod(0o600)
            env = {
                "CHANGE_HARNESS_SIGNER_APP_ID": str(APP_ID),
                "CHANGE_HARNESS_SIGNER_APP_PRIVATE_KEY_FILE": str(path),
                "CHANGE_HARNESS_SIGNER_SERVICE_TOKEN": SERVICE_TOKEN,
            }
            service, host, port = signer.build_from_env(env)
            self.assertEqual(service.app_id, APP_ID)
            self.assertEqual((host, port), ("127.0.0.1", 8770))

            inline = dict(env)
            inline["CHANGE_HARNESS_SIGNER_APP_PRIVATE_KEY"] = "inline-key"
            with self.assertRaises(signer.SignerConfigError):
                signer.build_from_env(inline)

            weak = dict(env)
            weak["CHANGE_HARNESS_SIGNER_SERVICE_TOKEN"] = "short"
            with self.assertRaises(signer.SignerConfigError):
                signer.build_from_env(weak)

    @unittest.skipUnless(os.name == "posix", "POSIX file modes only")
    def test_refuses_group_or_world_readable_key_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "app.pem"
            path.write_bytes(self.pem)
            path.chmod(0o644)
            env = {
                "CHANGE_HARNESS_SIGNER_APP_ID": str(APP_ID),
                "CHANGE_HARNESS_SIGNER_APP_PRIVATE_KEY_FILE": str(path),
                "CHANGE_HARNESS_SIGNER_SERVICE_TOKEN": SERVICE_TOKEN,
            }
            with self.assertRaises(signer.SignerConfigError):
                signer.build_from_env(env)

    def test_check_entrypoint_prints_no_secret(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "app.pem"
            path.write_bytes(self.pem)
            path.chmod(0o600)
            env = {
                "CHANGE_HARNESS_SIGNER_APP_ID": str(APP_ID),
                "CHANGE_HARNESS_SIGNER_APP_PRIVATE_KEY_FILE": str(path),
                "CHANGE_HARNESS_SIGNER_SERVICE_TOKEN": SERVICE_TOKEN,
            }
            main = importlib.import_module("signer.__main__").main
            with mock.patch.dict(os.environ, env, clear=False):
                with mock.patch("builtins.print") as printed:
                    self.assertEqual(main(["--check"]), 0)
            output = " ".join(str(call) for call in printed.call_args_list)
            self.assertNotIn(SERVICE_TOKEN, output)
            self.assertNotIn("BEGIN", output)


if __name__ == "__main__":
    unittest.main()
