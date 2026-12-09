from __future__ import annotations

import base64
import hashlib
import hmac
import importlib
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

clients = importlib.import_module("control_plane.clients")
credentials = importlib.import_module("control_plane.credentials")

CredentialError = credentials.CredentialError
GitHubAppCredentials = credentials.GitHubAppCredentials
InstallationTokenProvider = credentials.InstallationTokenProvider

NOW = 1_700_000_000
APP_ID = 12345
INSTALLATION_ID = 77
PRIVATE_KEY = (
    "-----BEGIN RSA PRIVATE KEY-----\n"
    "private-key-marker-never-rendered\n"
    "-----END RSA PRIVATE KEY-----\n"
)
JWT_TOKEN = "header.payload.signature"
INSTALLATION_TOKEN = "ghs_installation_token_marker"
SIGNING_SECRET = b"test-signing-secret"


class FakeClock:
    def __init__(self, now: float = NOW) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


class FakeSigner:
    def __init__(self) -> None:
        self.calls: list[tuple[dict[str, object], str]] = []

    def __call__(
        self, claims: dict[str, object], private_key_pem: str
    ) -> str:
        self.calls.append((dict(claims), private_key_pem))
        header = b64url(
            json.dumps(
                {"alg": "RS256", "typ": "JWT"}, separators=(",", ":")
            ).encode("utf-8")
        )
        payload = b64url(
            json.dumps(claims, separators=(",", ":")).encode("utf-8")
        )
        signing_input = f"{header}.{payload}".encode("ascii")
        signature = b64url(
            hmac.new(SIGNING_SECRET, signing_input, hashlib.sha256).digest()
        )
        return f"{header}.{payload}.{signature}"


class FakeTransport:
    def __init__(self, responses: list[object] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls: list[dict[str, object]] = []

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout: float,
    ) -> object:
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "body": body,
                "timeout": timeout,
            }
        )
        if not self.responses:
            raise AssertionError("unexpected transport call")
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


def token_response(
    token: str = INSTALLATION_TOKEN, expires_in: int = 3600
) -> object:
    expires_at = datetime.fromtimestamp(
        NOW + expires_in, tz=timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    return clients.Response(
        status=201,
        body=json.dumps(
            {"token": token, "expires_at": expires_at}
        ).encode("utf-8"),
    )


def make_credentials(
    clock: FakeClock | None = None, signer: FakeSigner | None = None
) -> GitHubAppCredentials:
    return GitHubAppCredentials(
        APP_ID,
        PRIVATE_KEY,
        clock or FakeClock(),
        signer=signer,
    )


def make_provider(
    transport: FakeTransport,
    clock: FakeClock | None = None,
    *,
    safety_margin: float = 60.0,
    installation_id: int | None = INSTALLATION_ID,
) -> InstallationTokenProvider:
    return InstallationTokenProvider(
        make_credentials(signer=FakeSigner()),
        installation_id,
        transport,
        clock=clock or FakeClock(),
        safety_margin=safety_margin,
        timeout=4.5,
    )


class JWTClaimTests(unittest.TestCase):
    def test_claims_are_iat_exp_iss_with_github_skew(self) -> None:
        signer = FakeSigner()
        creds = make_credentials(signer=signer)

        claims = creds.claims()

        self.assertEqual(claims["iat"], NOW - 60)
        self.assertEqual(claims["exp"], NOW + 540)
        self.assertEqual(claims["iss"], APP_ID)
        self.assertEqual(claims["exp"] - claims["iat"], 600)

    def test_jwt_is_rs256_and_signature_matches_injected_signer(self) -> None:
        signer = FakeSigner()
        token = make_credentials(signer=signer).jwt()

        header_part, payload_part, signature_part = token.split(".")
        header = json.loads(b64url_decode(header_part))
        claims = json.loads(b64url_decode(payload_part))
        expected = b64url(
            hmac.new(
                SIGNING_SECRET,
                f"{header_part}.{payload_part}".encode("ascii"),
                hashlib.sha256,
            ).digest()
        )

        self.assertEqual(header, {"alg": "RS256", "typ": "JWT"})
        self.assertEqual(claims["iat"], NOW - 60)
        self.assertEqual(claims["exp"], NOW + 540)
        self.assertEqual(claims["iss"], APP_ID)
        self.assertEqual(signature_part, expected)
        self.assertEqual(len(signer.calls), 1)
        self.assertEqual(signer.calls[0][0], claims)
        self.assertEqual(signer.calls[0][1], PRIVATE_KEY)

    def test_signer_can_be_injected_per_call(self) -> None:
        first = FakeSigner()
        second = FakeSigner()
        creds = make_credentials(signer=first)

        first_token = creds.jwt()
        second_token = creds.create_jwt(signer=second, now=NOW + 100)

        self.assertNotEqual(first_token, second_token)
        self.assertEqual(len(first.calls), 1)
        self.assertEqual(len(second.calls), 1)

    def test_private_key_is_never_in_repr(self) -> None:
        creds = make_credentials(signer=FakeSigner())

        rendered = repr(creds)

        self.assertIn(str(APP_ID), rendered)
        self.assertIn("redacted", rendered)
        self.assertNotIn(PRIVATE_KEY, rendered)
        self.assertNotIn("private-key-marker-never-rendered", rendered)

    def test_signer_error_is_sanitized(self) -> None:
        def signer(claims: object, key: str) -> str:
            raise RuntimeError(PRIVATE_KEY)

        creds = make_credentials(signer=signer)

        with self.assertRaises(CredentialError) as caught:
            creds.jwt()

        rendered = str(caught.exception) + repr(caught.exception)
        self.assertNotIn(PRIVATE_KEY, rendered)
        self.assertNotIn("private-key-marker-never-rendered", rendered)
        self.assertIn("sign", rendered)

    def test_empty_private_key_fails_closed(self) -> None:
        with self.assertRaises(CredentialError) as caught:
            GitHubAppCredentials(APP_ID, "", FakeClock())

        self.assertNotIn(PRIVATE_KEY, str(caught.exception))

    def test_default_signer_with_invalid_key_fails_closed(self) -> None:
        creds = GitHubAppCredentials(
            APP_ID, PRIVATE_KEY, FakeClock()
        )

        with self.assertRaises(CredentialError) as caught:
            creds.jwt()

        rendered = str(caught.exception) + repr(caught.exception)
        self.assertNotIn(PRIVATE_KEY, rendered)
        self.assertNotIn("private-key-marker-never-rendered", rendered)

    def test_default_signer_reports_missing_optional_dependencies(self) -> None:
        creds = GitHubAppCredentials(
            APP_ID, PRIVATE_KEY, FakeClock()
        )

        with mock.patch.object(credentials, "_pyjwt", None), mock.patch.object(
            credentials, "_sign_with_cryptography"
        ) as fallback:
            fallback.side_effect = CredentialError(
                "PyJWT[crypto] or cryptography is required"
            )
            with self.assertRaises(CredentialError) as caught:
                creds.jwt()

        self.assertIn("PyJWT", str(caught.exception))
        self.assertNotIn(PRIVATE_KEY, str(caught.exception))


class InstallationTokenTests(unittest.TestCase):
    def test_mints_one_token_and_caches_it(self) -> None:
        clock = FakeClock()
        transport = FakeTransport([token_response()])
        provider = make_provider(transport, clock)

        first = provider.get_token()
        clock.now += 100
        second = provider.get_token()

        self.assertEqual(first, INSTALLATION_TOKEN)
        self.assertEqual(second, INSTALLATION_TOKEN)
        self.assertEqual(len(transport.calls), 1)
        call = transport.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertTrue(
            str(call["url"]).endswith(
                f"/app/installations/{INSTALLATION_ID}/access_tokens"
            )
        )
        headers = call["headers"]
        self.assertTrue(
            str(headers["Authorization"]).startswith("Bearer ")
        )
        self.assertEqual(
            headers["X-GitHub-Api-Version"], "2022-11-28"
        )
        self.assertEqual(call["body"], None)
        self.assertEqual(call["timeout"], 4.5)
        self.assertTrue(provider.cached)
        self.assertNotIn(INSTALLATION_TOKEN, repr(provider))

    def test_refreshes_inside_the_safety_margin(self) -> None:
        clock = FakeClock()
        transport = FakeTransport(
            [
                token_response("ghs_first", expires_in=100),
                token_response("ghs_second", expires_in=100),
            ]
        )
        provider = make_provider(
            transport, clock, safety_margin=60.0
        )

        self.assertEqual(provider.get_token(), "ghs_first")
        clock.now += 39
        self.assertEqual(provider.get_token(), "ghs_first")
        self.assertEqual(len(transport.calls), 1)
        clock.now += 2
        self.assertEqual(provider.get_token(), "ghs_second")
        self.assertEqual(len(transport.calls), 2)

    def test_expired_token_is_refreshed(self) -> None:
        clock = FakeClock()
        transport = FakeTransport(
            [
                token_response("ghs_first", expires_in=100),
                token_response("ghs_second", expires_in=100),
            ]
        )
        provider = make_provider(transport, clock, safety_margin=10.0)

        provider.get_token()
        clock.now += 101
        refreshed = provider.get_token()

        self.assertEqual(refreshed, "ghs_second")
        self.assertEqual(len(transport.calls), 2)

    def test_explicit_invalidate_forces_a_refresh(self) -> None:
        transport = FakeTransport(
            [
                token_response("ghs_first", expires_in=3600),
                token_response("ghs_second", expires_in=3600),
            ]
        )
        provider = make_provider(transport)

        provider.get_token()
        provider.invalidate()
        refreshed = provider.get_token()

        self.assertEqual(refreshed, "ghs_second")
        self.assertEqual(len(transport.calls), 2)

    def test_http_error_is_sanitized_and_not_cached(self) -> None:
        transport = FakeTransport(
            [
                clients.Response(
                    status=401,
                    body=(
                        b'{"message":"bad token '
                        + INSTALLATION_TOKEN.encode("utf-8")
                        + b'"}'
                    ),
                ),
                token_response(),
            ]
        )
        provider = make_provider(transport)

        with self.assertRaises(CredentialError) as caught:
            provider.get_token()

        rendered = str(caught.exception) + repr(caught.exception)
        self.assertIn("HTTP 401", rendered)
        self.assertNotIn(INSTALLATION_TOKEN, rendered)
        self.assertFalse(provider.cached)
        self.assertEqual(provider.get_token(), INSTALLATION_TOKEN)
        self.assertEqual(len(transport.calls), 2)

    def test_transport_exception_is_sanitized(self) -> None:
        transport = FakeTransport(
            [RuntimeError(INSTALLATION_TOKEN)]
        )
        provider = make_provider(transport)

        with self.assertRaises(CredentialError) as caught:
            provider.get_token()

        rendered = str(caught.exception) + repr(caught.exception)
        self.assertNotIn(INSTALLATION_TOKEN, rendered)

    def test_missing_token_and_expiry_fail_closed(self) -> None:
        responses = [
            clients.Response(
                status=201,
                body=b'{"expires_at":"2030-01-01T00:00:00Z"}',
            ),
            clients.Response(
                status=201, body=b'{"token":"ghs_token_without_expiry"}'
            ),
            clients.Response(status=201, body=b"not-json"),
        ]
        for body in responses:
            with self.subTest(body=body.body):
                provider = make_provider(
                    FakeTransport([body])
                )
                with self.assertRaises(CredentialError) as caught:
                    provider.get_token()
                self.assertNotIn(
                    "ghs_token_without_expiry", str(caught.exception)
                )

    def test_missing_installation_id_fails_closed(self) -> None:
        provider = make_provider(
            FakeTransport(), installation_id=None
        )

        with self.assertRaises(CredentialError) as caught:
            provider.get_token()

        self.assertIn("installation id", str(caught.exception))

    def test_get_token_accepts_an_installation_id_override(self) -> None:
        transport = FakeTransport(
            [token_response("ghs_other_installation")]
        )
        provider = make_provider(transport, installation_id=None)

        token = provider.get_token(99)

        self.assertEqual(token, "ghs_other_installation")
        self.assertTrue(
            str(transport.calls[0]["url"]).endswith(
                "/app/installations/99/access_tokens"
            )
        )

    def test_expires_in_is_supported(self) -> None:
        transport = FakeTransport(
            [
                clients.Response(
                    status=201,
                    body=b'{"token":"ghs_expires_in","expires_in":3600}',
                )
            ]
        )
        provider = make_provider(transport)

        self.assertEqual(provider.get_token(), "ghs_expires_in")


if __name__ == "__main__":
    unittest.main()
