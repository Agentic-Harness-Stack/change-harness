"""Tests for the control-plane signer client boundary.

The control plane may request and cache short-lived installation tokens; it may
not hold an App private key or sign an App JWT. No test uses a real key.
"""

from __future__ import annotations

import importlib
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

clients = importlib.import_module("control_plane.clients")
credentials = importlib.import_module("control_plane.credentials")

CredentialError = credentials.CredentialError
InstallationTokenProvider = credentials.InstallationTokenProvider
SignerClient = credentials.SignerClient
SignerClientError = credentials.SignerClientError

SIGNER_URL = "https://signer.internal.example"
SERVICE_TOKEN = "signer-service-token-value"
APP_ID = 12345
INSTALLATION_ID = 77
NOW = 1_700_000_000
TOKEN = "ghs_installation_token_marker"


class FakeClock:
    def __init__(self, now: float = NOW) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeTransport:
    def __init__(self, status: int = 200, body: bytes = b"") -> None:
        self.status = status
        self.body = body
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
        return SimpleNamespace(status=self.status, body=self.body, headers={})


def token_body(
    token: str = TOKEN, expires_at: str = "2030-01-01T00:00:00Z"
) -> bytes:
    return json.dumps(
        {"token": token, "expires_at": expires_at}
    ).encode("utf-8")


class SignerClientTests(unittest.TestCase):
    def test_requests_and_parses_an_installation_token(self) -> None:
        transport = FakeTransport(body=token_body())
        client = SignerClient(SIGNER_URL, SERVICE_TOKEN, transport=transport)
        minted = client.installation_token(APP_ID, INSTALLATION_ID)
        self.assertEqual(minted.token, TOKEN)
        self.assertEqual(minted.expires_at, "2030-01-01T00:00:00Z")
        call = transport.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertTrue(str(call["url"]).endswith("/v1/installation-token"))
        self.assertEqual(
            call["headers"]["Authorization"], f"Bearer {SERVICE_TOKEN}"
        )
        self.assertEqual(
            json.loads(call["body"]),
            {"app_id": APP_ID, "installation_id": INSTALLATION_ID},
        )

    def test_repr_redacts_the_service_token(self) -> None:
        client = SignerClient(
            SIGNER_URL, SERVICE_TOKEN, transport=FakeTransport()
        )
        self.assertNotIn(SERVICE_TOKEN, repr(client))
        self.assertIn("redacted", repr(client))

    def test_rejects_plain_http_outside_loopback(self) -> None:
        with self.assertRaises(SignerClientError):
            SignerClient(
                "http://signer.example", SERVICE_TOKEN, transport=FakeTransport()
            )
        SignerClient(
            "http://127.0.0.1:8770",
            SERVICE_TOKEN,
            transport=FakeTransport(),
        )

    def test_rejects_a_weak_service_token(self) -> None:
        with self.assertRaises(SignerClientError):
            SignerClient(SIGNER_URL, "short", transport=FakeTransport())

    def test_non_200_or_malformed_responses_fail_closed(self) -> None:
        for status, body in (
            (401, b'{"error":"unauthorized"}'),
            (200, b"not-json"),
            (200, b'{"expires_at":"2030-01-01T00:00:00Z"}'),
            (200, b'{"token":"value"}'),
        ):
            with self.subTest(status=status, body=body):
                client = SignerClient(
                    SIGNER_URL,
                    SERVICE_TOKEN,
                    transport=FakeTransport(status=status, body=body),
                )
                with self.assertRaises(SignerClientError) as caught:
                    client.installation_token(APP_ID, INSTALLATION_ID)
                self.assertNotIn(TOKEN, str(caught.exception))


class FakeSource:
    def __init__(self, token: str = TOKEN, expires_at: str = "2030-01-01T00:00:00Z", error=None):
        self.token = token
        self.expires_at = expires_at
        self.error = error
        self.calls: list[tuple[int, int]] = []

    def installation_token(self, app_id, installation_id):
        self.calls.append((app_id, installation_id))
        if self.error is not None:
            raise self.error
        return SimpleNamespace(token=self.token, expires_at=self.expires_at)


class InstallationTokenProviderTests(unittest.TestCase):
    def test_caches_until_the_safety_margin(self) -> None:
        source = FakeSource()
        clock = FakeClock()
        provider = InstallationTokenProvider(
            source, APP_ID, INSTALLATION_ID, clock=clock
        )
        self.assertEqual(provider.get_token(), TOKEN)
        self.assertEqual(provider.get_token(), TOKEN)
        self.assertEqual(len(source.calls), 1)
        self.assertTrue(provider.cached)

    def test_refreshes_inside_the_safety_margin(self) -> None:
        source = FakeSource(expires_at="2023-11-14T22:14:00Z")
        clock = FakeClock(NOW)
        provider = InstallationTokenProvider(
            source, APP_ID, INSTALLATION_ID, clock=clock,
            safety_margin=120.0,
        )
        provider.get_token()
        clock.now = NOW + 30
        provider.get_token()
        self.assertEqual(len(source.calls), 2)

    def test_explicit_invalidate_forces_a_refresh(self) -> None:
        source = FakeSource()
        provider = InstallationTokenProvider(
            source, APP_ID, INSTALLATION_ID, clock=FakeClock()
        )
        provider.get_token()
        provider.invalidate()
        provider.get_token()
        self.assertEqual(len(source.calls), 2)

    def test_installation_override_is_forwarded(self) -> None:
        source = FakeSource()
        provider = InstallationTokenProvider(
            source, APP_ID, clock=FakeClock()
        )
        self.assertEqual(provider.get_token(INSTALLATION_ID), TOKEN)
        self.assertEqual(source.calls, [(APP_ID, INSTALLATION_ID)])

    def test_missing_installation_id_fails_closed(self) -> None:
        provider = InstallationTokenProvider(
            FakeSource(), APP_ID, clock=FakeClock()
        )
        with self.assertRaises(CredentialError):
            provider.get_token()
        with self.assertRaises(CredentialError):
            provider.get_token()

    def test_source_failure_is_sanitized(self) -> None:
        provider = InstallationTokenProvider(
            FakeSource(error=RuntimeError(TOKEN)),
            APP_ID,
            INSTALLATION_ID,
            clock=FakeClock(),
        )
        with self.assertRaises(CredentialError) as caught:
            provider.get_token()
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_repr_never_contains_a_token(self) -> None:
        provider = InstallationTokenProvider(
            FakeSource(), APP_ID, INSTALLATION_ID, clock=FakeClock()
        )
        provider.get_token()
        self.assertNotIn(TOKEN, repr(provider))
        self.assertIn("cached", repr(provider))


class NoPrivateKeyTests(unittest.TestCase):
    def test_app_key_signer_is_removed_from_the_control_plane(self) -> None:
        with self.assertRaises(CredentialError):
            credentials.GitHubAppCredentials(APP_ID, "not-accepted")

    def test_control_plane_source_has_no_private_key_signing(self) -> None:
        root = ROOT / "services" / "control-plane" / "src" / "control_plane"
        forbidden = (
            "load_pem_private_key",
            "BEGIN RSA PRIVATE KEY",
            "BEGIN PRIVATE KEY",
            "_default_signer",
        )
        for path in sorted(root.rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            for needle in forbidden:
                with self.subTest(path=path.relative_to(root).as_posix(), needle=needle):
                    self.assertNotIn(needle, text)


if __name__ == "__main__":
    unittest.main()
