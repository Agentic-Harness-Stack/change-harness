"""Error-path coverage for the control-plane service boundaries.

The tests exercise only implemented fail-closed behavior:

* the live GitHub OAuth adapter's transport, exchange, identity, and binding
  errors, plus signed-session rejection (malformed claims, expiry boundary,
  tenant/operator/repository mismatch, and revocation);
* the signer HTTP client and installation-token cache with non-HTTPS URLs,
  transport failures, timeouts, non-200 responses, malformed payloads, and
  invalid token expiries;
* the webhook-to-status service with invalid dependencies, gate/token/publish
  failures, and the check-run idempotency boundary;
* the Remote UI exchange with non-200 responses, malformed payloads,
  connection failures, and the exact 502 ``exchange_failed`` page.

Every transport is an in-memory fake and every clock is injected; no test opens
a socket or uses a real key.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import importlib
import io
import json
import sys
import unittest
import urllib.error
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from service_support import REPO_ROOT as ROOT

SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

app_module = importlib.import_module("control_plane.app")
auth = importlib.import_module("control_plane.auth")
clients = importlib.import_module("control_plane.clients")
host_contract = importlib.import_module("change_harness.host_contract")
oauth = importlib.import_module("control_plane.oauth")
service_module = importlib.import_module("control_plane.service")
settings_module = importlib.import_module("control_plane.settings")
signer_client = importlib.import_module("control_plane.signer_client.client")
signer_credentials = importlib.import_module("control_plane.signer_client.credentials")
tenants_module = importlib.import_module("control_plane.tenancy")
web_module = importlib.import_module("control_plane.remote_ui.web")

try:
    from fastapi.testclient import TestClient
except Exception:
    TestClient = None  # type: ignore[assignment,misc]

CLIENT_ID = "Iv1.error-path-client"
CLIENT_SECRET = "oauth-client-secret-canary"
STATE_SECRET = "oauth-state-secret-canary"
SESSION_SECRET = "oauth-session-secret-canary"
REDIRECT_URI = "https://control-plane.example.test/ui/callback"
TOKEN = "gho_access-token-canary"
CODE = "authorization-code-canary"
OPERATOR = "octocat"
OTHER_OPERATOR = "hubot"
TENANT = "tenant-one"
REPO = "acme/widgets"
OTHER_REPO = "acme/other"
NOW = 1_700_000_000
WEBHOOK_SECRET = "github-webhook-secret-value"
SIGNER_URL = "https://signer.internal.example"
SIGNER_TOKEN = "signer-service-token-value"
APP_ID = 12345
INSTALLATION_ID = 77
INSTALLATION_TOKEN = "ghs_installation_token_marker"

_SESSION_KEY = auth._derive_key(
    SESSION_SECRET, auth.SESSION_PURPOSE, "session secret"
)


class FakeTransport:
    """Deterministic transport that raises queued exceptions without I/O."""

    def __init__(self, *responses: object) -> None:
        self.responses = list(responses)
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
            raise AssertionError("unexpected HTTP request")
        outcome = self.responses.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def oauth_response(status: int, body: object = b"") -> object:
    if isinstance(body, str):
        body = body.encode("utf-8")
    return oauth.Response(status=status, body=body)  # type: ignore[arg-type]


def oauth_settings(**overrides: object) -> oauth.OAuthSettings:
    values: dict[str, object] = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "client_secret": CLIENT_SECRET,
        "state_secret": STATE_SECRET,
        "session_secret": SESSION_SECRET,
        "expected_repo": REPO,
        "state_ttl_seconds": 60,
        "session_ttl_seconds": 120,
    }
    values.update(overrides)
    return oauth.OAuthSettings(**values)  # type: ignore[arg-type]


def make_adapter(
    transport: object | None = None, **overrides: object
) -> oauth.GitHubOAuthAdapter:
    return oauth.GitHubOAuthAdapter(
        oauth_settings(**overrides),
        transport=transport if transport is not None else FakeTransport(),
        clock=lambda: NOW,
    )


def claims(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "v": auth.SESSION_TOKEN_VERSION,
        "operator_id": OPERATOR,
        "tenant_id": TENANT,
        "exp": NOW + 120,
        "iat": NOW,
        "nonce": "session-nonce",
        "repo_id": REPO,
        "gen": 0,
    }
    values.update(overrides)
    return values


def signed(claim_values: dict[str, object], secret: str = SESSION_SECRET) -> str:
    key = auth._derive_key(secret, auth.SESSION_PURPOSE, "session secret")
    payload = auth._b64encode(auth._canonical_bytes(claim_values))
    return f"{payload}.{auth._session_signature(key, payload)}"


class OAuthAdapterErrorPathTests(unittest.TestCase):
    def test_transport_exception_and_timeout_are_sanitized(self) -> None:
        for error in (RuntimeError(TOKEN), TimeoutError()):
            with self.subTest(error=type(error).__name__):
                adapter = make_adapter(FakeTransport(error))
                with self.assertRaises(oauth.OAuthTransportError) as caught:
                    adapter.exchange_code(CODE)
                self.assertEqual(str(caught.exception), "OAuth request failed")
                self.assertNotIn(TOKEN, str(caught.exception))

    def test_keyword_only_transport_is_supported(self) -> None:
        class KeywordTransport:
            def __init__(self) -> None:
                self.calls: list[dict[str, object]] = []

            def request(
                self,
                *,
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
                return oauth_response(
                    200, '{"access_token":"%s"}' % TOKEN
                )

        transport = KeywordTransport()
        adapter = make_adapter(transport)
        self.assertEqual(adapter.exchange_code(CODE), TOKEN)
        self.assertEqual(transport.calls[0]["method"], "POST")

    def test_invalid_transport_response_shapes_are_rejected(self) -> None:
        cases = (
            (object(), "OAuth transport returned an invalid response"),
            (
                {"status": "200", "body": b"{}"},
                "OAuth transport returned an invalid response",
            ),
            (
                {"status": True, "body": b"{}"},
                "OAuth transport returned an invalid response",
            ),
            (
                {"status": 200, "body": 123},
                "OAuth transport returned an invalid response",
            ),
            (
                {"status": 200, "body": b"x" * (oauth.MAX_RESPONSE_BYTES + 1)},
                "OAuth transport response was too large",
            ),
        )
        for response, message in cases:
            with self.subTest(message=message):
                adapter = make_adapter(FakeTransport(response))
                with self.assertRaises(oauth.OAuthTransportError) as caught:
                    adapter.exchange_code(CODE)
                self.assertEqual(str(caught.exception), message)

    def test_exchange_code_non_200_and_malformed_bodies_fail_closed(self) -> None:
        cases = (
            (
                oauth_response(500, b'{"access_token":"%s"}' % TOKEN.encode()),
                oauth.OAuthExchangeError,
                "GitHub OAuth code exchange failed with HTTP 500",
            ),
            (
                oauth_response(200, b"not-json"),
                oauth.OAuthExchangeError,
                "GitHub OAuth code exchange response is invalid",
            ),
            (
                oauth_response(200, b""),
                oauth.OAuthExchangeError,
                "GitHub OAuth code exchange response is invalid",
            ),
            (
                oauth_response(200, b"\xff"),
                oauth.OAuthExchangeError,
                "GitHub OAuth code exchange response is invalid",
            ),
            (
                oauth_response(200, b"[1]"),
                oauth.OAuthExchangeError,
                "GitHub OAuth code exchange response is invalid",
            ),
            (
                oauth_response(200, b'{"error":"bad_verification_code"}'),
                oauth.OAuthExchangeError,
                "GitHub OAuth code exchange was refused",
            ),
            (
                oauth_response(200, b'{"access_token":"bad token"}'),
                oauth.OAuthExchangeError,
                "GitHub OAuth code exchange response is invalid",
            ),
            (
                oauth_response(200, b'{"access_token":123}'),
                oauth.OAuthExchangeError,
                "GitHub OAuth code exchange response is invalid",
            ),
        )
        for response, error_type, message in cases:
            with self.subTest(message=message):
                adapter = make_adapter(FakeTransport(response))
                with self.assertRaises(error_type) as caught:
                    adapter.exchange_code(CODE)
                self.assertEqual(str(caught.exception), message)
                self.assertNotIn(TOKEN, str(caught.exception))
                self.assertNotIn(CODE, str(caught.exception))

    def test_exchange_code_validates_inputs_before_any_request(self) -> None:
        transport = FakeTransport()
        adapter = make_adapter(transport)
        for code in ("", "bad\ncode", None, 7):
            with self.subTest(code=code):
                with self.assertRaises(oauth.OAuthExchangeError) as caught:
                    adapter.exchange_code(code)
                self.assertEqual(
                    str(caught.exception), "authorization code is invalid"
                )
        for verifier in ("bad verifier", "x" * 257, "bad\nverifier"):
            with self.subTest(verifier=verifier[:12]):
                with self.assertRaises(oauth.OAuthExchangeError) as caught:
                    adapter.exchange_code(CODE, verifier)
                self.assertEqual(
                    str(caught.exception), "PKCE verifier is invalid"
                )
        self.assertEqual(transport.calls, [])

    def test_exchange_code_requires_a_configured_client_secret(self) -> None:
        adapter = make_adapter(client_secret=None)
        with self.assertRaises(oauth.OAuthExchangeError) as caught:
            adapter.exchange_code(CODE)
        self.assertEqual(
            str(caught.exception),
            "GitHub OAuth client secret is not configured",
        )

    def test_fetch_user_refusals_and_malformed_claims_fail_closed(self) -> None:
        cases = (
            (
                oauth_response(401),
                oauth.OAuthIdentityError,
                "GitHub user fetch was refused",
            ),
            (
                oauth_response(403),
                oauth.OAuthIdentityError,
                "GitHub user fetch was refused",
            ),
            (
                oauth_response(500),
                oauth.OAuthIdentityError,
                "GitHub user fetch failed with HTTP 500",
            ),
            (
                oauth_response(200, b"not-json"),
                oauth.OAuthAdapterError,
                "GitHub user response is not valid JSON",
            ),
            (
                oauth_response(200, b"[]"),
                oauth.OAuthIdentityError,
                "GitHub user response is invalid",
            ),
            (
                oauth_response(200, b'{"login":"bad login"}'),
                oauth.OAuthIdentityError,
                "GitHub login is invalid",
            ),
            (
                oauth_response(200, b'{"login":"octocat","id":true}'),
                oauth.OAuthIdentityError,
                "GitHub user id is invalid",
            ),
            (
                oauth_response(200, b'{"login":"octocat","id":"7"}'),
                oauth.OAuthIdentityError,
                "GitHub user id is invalid",
            ),
        )
        for response, error_type, message in cases:
            with self.subTest(message=message):
                adapter = make_adapter(FakeTransport(response))
                with self.assertRaises(error_type) as caught:
                    adapter.fetch_user(TOKEN)
                self.assertEqual(str(caught.exception), message)

    def test_fetch_user_rejects_an_empty_access_token(self) -> None:
        adapter = make_adapter(FakeTransport())
        for token in ("", 7):
            with self.subTest(token=token):
                with self.assertRaises(oauth.OAuthIdentityError) as caught:
                    adapter.fetch_user(token)
                self.assertEqual(
                    str(caught.exception), "GitHub access token is invalid"
                )

    def test_organization_and_repository_error_paths(self) -> None:
        org_cases = (
            (
                oauth_response(403),
                oauth.OAuthIdentityError,
                "GitHub organization fetch was refused",
            ),
            (
                oauth_response(500),
                oauth.OAuthIdentityError,
                "GitHub organization fetch failed with HTTP 500",
            ),
            (
                oauth_response(200, b"{}"),
                oauth.OAuthIdentityError,
                "GitHub organization response is invalid",
            ),
        )
        for response, error_type, message in org_cases:
            with self.subTest(message=message):
                adapter = make_adapter(FakeTransport(response))
                with self.assertRaises(error_type) as caught:
                    adapter.fetch_organizations(TOKEN)
                self.assertEqual(str(caught.exception), message)

        repo_cases = (
            (
                oauth_response(403),
                oauth.OAuthRepoMismatchError,
                "GitHub account cannot access the expected repository",
            ),
            (
                oauth_response(404),
                oauth.OAuthRepoMismatchError,
                "GitHub account cannot access the expected repository",
            ),
            (
                oauth_response(500),
                oauth.OAuthIdentityError,
                "GitHub repository fetch failed with HTTP 500",
            ),
            (
                oauth_response(200, b"not-json"),
                oauth.OAuthAdapterError,
                "GitHub repository response is not valid JSON",
            ),
            (
                oauth_response(200, b"[]"),
                oauth.OAuthIdentityError,
                "GitHub repository response is invalid",
            ),
            (
                oauth_response(
                    200, b'{"full_name":"acme/not-the-repo"}'
                ),
                oauth.OAuthRepoMismatchError,
                "GitHub repository does not match the expected repository",
            ),
        )
        for response, error_type, message in repo_cases:
            with self.subTest(message=message):
                adapter = make_adapter(FakeTransport(response))
                with self.assertRaises(error_type) as caught:
                    adapter.fetch_repository(TOKEN, REPO)
                self.assertEqual(str(caught.exception), message)

    def test_repository_and_operator_bindings_fail_closed(self) -> None:
        adapter = make_adapter(expected_repo=None)
        with self.assertRaises(oauth.OAuthAdapterError) as caught:
            adapter.fetch_repository(TOKEN)
        self.assertEqual(
            str(caught.exception), "expected repository is not configured"
        )

        adapter = make_adapter(expected_operator=OPERATOR)
        with self.assertRaises(oauth.OAuthBindingError) as caught:
            adapter.verify_operator(oauth.GitHubUser(login=OTHER_OPERATOR))
        self.assertEqual(
            str(caught.exception),
            "GitHub account is not the expected operator",
        )

        with self.assertRaises(oauth.OAuthRepoMismatchError) as caught:
            adapter.verify_identity(
                oauth.GitHubUser(
                    login=OPERATOR, repositories=(OTHER_REPO,)
                ),
                access_token=TOKEN,
            )
        self.assertEqual(
            str(caught.exception),
            "GitHub repository does not match the expected repository",
        )

    def test_authorize_url_and_transport_configuration_fail_closed(self) -> None:
        adapter = make_adapter()
        with self.assertRaises(oauth.OAuthAdapterError) as caught:
            adapter.authorize_url("")
        self.assertEqual(str(caught.exception), "OAuth state is required")
        with self.assertRaises(oauth.OAuthAdapterError) as caught:
            adapter.authorize_url("state", code_challenge="")
        self.assertEqual(str(caught.exception), "PKCE challenge is invalid")

        with self.assertRaises(auth.ConfigurationError) as caught:
            oauth.GitHubOAuthAdapter(oauth_settings(), transport=object())
        self.assertEqual(
            str(caught.exception), "transport must provide request()"
        )


class SessionRejectionTests(unittest.TestCase):
    def test_expiry_boundary_and_future_issued_at_clock_skew(self) -> None:
        adapter = make_adapter()
        token = adapter.issue_session(
            OPERATOR, TENANT, repo_id=REPO, now=NOW
        )

        live = adapter.verify_session(
            token, now=NOW + 119, required_tenant=TENANT
        )
        self.assertEqual(live.expires_at, NOW + 120)
        with self.assertRaises(auth.SessionExpiredError) as caught:
            adapter.verify_session(token, now=NOW + 120)
        self.assertEqual(str(caught.exception), "session token has expired")

        skewed = adapter.issue_session(
            OPERATOR, TENANT, repo_id=REPO, now=NOW + 30
        )
        session = adapter.verify_session(skewed, now=NOW)
        self.assertEqual(session.issued_at, NOW + 30)
        with self.assertRaises(auth.SessionExpiredError):
            adapter.verify_session(skewed, now=NOW + 150)

    def test_malformed_session_claims_are_rejected(self) -> None:
        adapter = make_adapter()
        claims_cases = (
            ("version", dict(claims(), v=2), "session token version is invalid"),
            ("operator", claims(operator_id=""), "session token claims are invalid"),
            ("tenant", claims(tenant_id=""), "session token claims are invalid"),
            ("expiry-bool", claims(exp=True), "session token claims are invalid"),
            ("expiry-text", claims(exp="later"), "session token claims are invalid"),
            ("issued-bool", claims(iat=True), "session token claims are invalid"),
            ("nonce", claims(nonce=""), "session token claims are invalid"),
            ("generation", claims(gen=-1), "session token claims are invalid"),
            ("repo", claims(repo_id=7), "session token claims are invalid"),
        )
        for name, claim_values, message in claims_cases:
            with self.subTest(name=name):
                with self.assertRaises(auth.SessionInvalidError) as caught:
                    adapter.verify_session(signed(claim_values), now=NOW)
                self.assertEqual(str(caught.exception), message)

        missing = claims()
        missing.pop("v")
        with self.assertRaises(auth.SessionInvalidError) as caught:
            adapter.verify_session(signed(missing), now=NOW)
        self.assertEqual(
            str(caught.exception), "session token version is invalid"
        )
        missing_tenant = claims()
        missing_tenant.pop("tenant_id")
        with self.assertRaises(auth.SessionInvalidError) as caught:
            adapter.verify_session(signed(missing_tenant), now=NOW)
        self.assertEqual(
            str(caught.exception), "session token claims are invalid"
        )

    def test_malformed_encodings_and_signatures_are_rejected(self) -> None:
        adapter = make_adapter()
        for token in (None, 7, "", "one-part", "a.b.c", "a\nb.c"):
            with self.subTest(token=token):
                with self.assertRaises(auth.SessionInvalidError) as caught:
                    adapter.verify_session(token, now=NOW)
                self.assertEqual(
                    str(caught.exception), "session token is invalid"
                )
        with self.assertRaises(auth.SessionInvalidError) as caught:
            adapter.verify_session("!!!!.signature", now=NOW)
        self.assertEqual(str(caught.exception), "token encoding is invalid")

        valid = signed(claims())
        payload, _signature = valid.split(".")
        with self.assertRaises(auth.SessionInvalidError) as caught:
            adapter.verify_session(f"{payload}.AAAA", now=NOW)
        self.assertEqual(
            str(caught.exception), "session token signature does not match"
        )
        with self.assertRaises(auth.SessionInvalidError) as caught:
            adapter.verify_session(signed(claims(), "other-session-secret"))
        self.assertEqual(
            str(caught.exception), "session token signature does not match"
        )

    def test_required_tenant_operator_and_repository_mismatches(self) -> None:
        adapter = make_adapter()
        token = adapter.issue_session(
            OPERATOR, TENANT, repo_id=REPO, now=NOW
        )
        cases = (
            (
                {"required_tenant": "tenant-two"},
                "session token is not valid for the required tenant",
            ),
            (
                {"required_operator": OTHER_OPERATOR},
                "session token is not valid for the required operator",
            ),
            (
                {"required_repo": OTHER_REPO},
                "session token is not valid for the required repository",
            ),
            (
                {"required_repository": "acme/widgets"},
                None,
            ),
        )
        for kwargs, message in cases:
            with self.subTest(kwargs=kwargs):
                if message is None:
                    session = adapter.verify_session(
                        token, now=NOW, **kwargs
                    )
                    self.assertEqual(session.repo_id, REPO)
                    continue
                with self.assertRaises(auth.SessionMismatchError) as caught:
                    adapter.verify_session(token, now=NOW, **kwargs)
                self.assertEqual(str(caught.exception), message)

    def test_revoked_sessions_are_rejected(self) -> None:
        adapter = make_adapter()
        token = adapter.issue_session(
            OPERATOR, TENANT, repo_id=REPO, now=NOW
        )

        self.assertTrue(adapter.revoke_session(token, now=NOW))
        with self.assertRaises(auth.SessionRevokedError) as caught:
            adapter.verify_session(token, now=NOW)
        self.assertEqual(str(caught.exception), "session has been revoked")


class SignerClientErrorPathTests(unittest.TestCase):
    def test_url_validation_rejects_non_https_and_embedded_values(self) -> None:
        cases = (
            ("", "signer URL is required"),
            ("http://signer.example", "signer URL must use HTTPS"),
            (
                "https://user:secret@signer.example",
                "signer URL is invalid",
            ),
            (
                "https://signer.example/token?version=1",
                "signer URL must not contain a query or fragment",
            ),
        )
        for url, message in cases:
            with self.subTest(url=url):
                with self.assertRaises(signer_client.SignerClientError) as caught:
                    signer_client.SignerClient(
                        url, SIGNER_TOKEN, transport=FakeTransport()
                    )
                self.assertEqual(str(caught.exception), message)

        loopback = signer_client.SignerClient(
            "http://127.0.0.1:8770/", SIGNER_TOKEN, transport=FakeTransport()
        )
        self.assertIn("127.0.0.1:8770", repr(loopback))

    def test_transport_failure_and_timeout_are_sanitized(self) -> None:
        for error in (RuntimeError(SIGNER_TOKEN), TimeoutError()):
            with self.subTest(error=type(error).__name__):
                client = signer_client.SignerClient(
                    SIGNER_URL,
                    SIGNER_TOKEN,
                    transport=FakeTransport(error),
                )
                with self.assertRaises(
                    signer_client.SignerClientError
                ) as caught:
                    client.installation_token(APP_ID, INSTALLATION_ID)
                self.assertEqual(
                    str(caught.exception),
                    "the signer endpoint is unavailable",
                )
                self.assertNotIn(SIGNER_TOKEN, str(caught.exception))

    def test_signer_error_from_the_transport_is_not_rewrapped(self) -> None:
        error = signer_client.SignerClientError(
            "the signer endpoint must use HTTPS"
        )
        client = signer_client.SignerClient(
            SIGNER_URL, SIGNER_TOKEN, transport=FakeTransport(error)
        )
        with self.assertRaises(signer_client.SignerClientError) as caught:
            client.installation_token(APP_ID, INSTALLATION_ID)
        self.assertIs(caught.exception, error)

    def test_non_200_and_malformed_bodies_fail_closed(self) -> None:
        valid = json.dumps(
            {"token": TOKEN, "expires_at": "2030-01-01T00:00:00Z"}
        ).encode("utf-8")
        cases = (
            (
                201,
                valid,
                "the signer returned no installation token",
            ),
            (200, b"", "the signer returned no installation token"),
            (200, b"[]", "the signer returned no installation token"),
            (200, b"\xff", "the signer returned no installation token"),
            (
                200,
                b'{"token":"value"}',
                "the signer returned no token expiry",
            ),
            (
                200,
                b'{"expires_at":"2030-01-01T00:00:00Z"}',
                "the signer returned no installation token",
            ),
            (
                200,
                b'{"token":"   ","expires_at":"2030-01-01T00:00:00Z"}',
                "the signer returned no installation token",
            ),
            (
                200,
                b'{"token":"value","expires_at":"   "}',
                "the signer returned no token expiry",
            ),
        )
        for status, body, message in cases:
            with self.subTest(status=status, body=body):
                client = signer_client.SignerClient(
                    SIGNER_URL,
                    SIGNER_TOKEN,
                    transport=FakeTransport(
                        SimpleNamespace(status=status, body=body)
                    ),
                )
                with self.assertRaises(
                    signer_client.SignerClientError
                ) as caught:
                    client.installation_token(APP_ID, INSTALLATION_ID)
                self.assertEqual(str(caught.exception), message)

    def test_invalid_construction_and_ids_fail_closed(self) -> None:
        with self.assertRaises(signer_client.SignerClientError) as caught:
            signer_client.SignerClient(
                SIGNER_URL, "short", transport=FakeTransport()
            )
        self.assertEqual(
            str(caught.exception),
            "signer service token must be at least 16 characters",
        )
        with self.assertRaises(signer_client.SignerClientError) as caught:
            signer_client.SignerClient(
                SIGNER_URL, SIGNER_TOKEN, timeout=0, transport=FakeTransport()
            )
        self.assertEqual(str(caught.exception), "signer timeout must be positive")
        with self.assertRaises(signer_client.SignerClientError) as caught:
            signer_client.SignerClient(
                SIGNER_URL, SIGNER_TOKEN, transport=object()
            )
        self.assertEqual(
            str(caught.exception), "transport must provide request()"
        )

        client = signer_client.SignerClient(
            SIGNER_URL, SIGNER_TOKEN, transport=FakeTransport()
        )
        for app_id in (0, -1, True, "not-a-number"):
            with self.subTest(app_id=app_id):
                with self.assertRaises(
                    signer_client.SignerClientError
                ) as caught:
                    client.installation_token(app_id, INSTALLATION_ID)
                self.assertEqual(
                    str(caught.exception),
                    "app_id must be a positive integer",
                )
        for installation_id in (0, -1, True, "not-a-number"):
            with self.subTest(installation_id=installation_id):
                with self.assertRaises(
                    signer_client.SignerClientError
                ) as caught:
                    client.installation_token(APP_ID, installation_id)
                self.assertEqual(
                    str(caught.exception),
                    "installation_id must be a positive integer",
                )

    def test_urllib_transport_refuses_non_https_without_io(self) -> None:
        transport = signer_client.UrllibTransport()
        for url in ("http://signer.example", "https:///token", "file:///tmp/x"):
            with self.subTest(url=url):
                with self.assertRaises(
                    signer_client.SignerClientError
                ) as caught:
                    transport.request("GET", url, {}, None, 1.0)
                self.assertEqual(
                    str(caught.exception),
                    "the signer endpoint must use HTTPS",
                )

    def test_urllib_transport_maps_timeout_connection_and_http_errors(self) -> None:
        transport = signer_client.UrllibTransport()
        for error in (TimeoutError(), urllib.error.URLError("boom")):
            with self.subTest(error=type(error).__name__):
                with patch(
                    "urllib.request.urlopen", side_effect=error
                ):
                    with self.assertRaises(
                        signer_client.SignerClientError
                    ) as caught:
                        transport.request(
                            "POST",
                            "https://signer.example/token",
                            {},
                            b"{}",
                            1.0,
                        )
                self.assertEqual(
                    str(caught.exception),
                    "the signer endpoint is unavailable",
                )

        http_error = urllib.error.HTTPError(
            "https://signer.example/token",
            503,
            "unavailable",
            None,
            io.BytesIO(b'{"error":"unavailable"}'),
        )
        with patch("urllib.request.urlopen", side_effect=http_error):
            response = transport.request(
                "POST", "https://signer.example/token", {}, b"{}", 1.0
            )
        self.assertEqual(response.status, 503)
        self.assertEqual(response.body, b'{"error":"unavailable"}')


class InstallationTokenProviderErrorPathTests(unittest.TestCase):
    def test_invalid_construction_inputs_fail_closed(self) -> None:
        cases = (
            (
                lambda: signer_credentials.InstallationTokenProvider(
                    object(), APP_ID, INSTALLATION_ID
                ),
                "source must provide installation_token() or be callable",
            ),
            (
                lambda: signer_credentials.InstallationTokenProvider(
                    lambda *args: TOKEN, 0, INSTALLATION_ID
                ),
                "app_id must be a positive integer",
            ),
            (
                lambda: signer_credentials.InstallationTokenProvider(
                    lambda *args: TOKEN, APP_ID, 0
                ),
                "installation_id must be a positive integer",
            ),
            (
                lambda: signer_credentials.InstallationTokenProvider(
                    lambda *args: TOKEN, APP_ID, clock=object()  # type: ignore[arg-type]
                ),
                "clock must be callable",
            ),
            (
                lambda: signer_credentials.InstallationTokenProvider(
                    lambda *args: TOKEN,
                    APP_ID,
                    INSTALLATION_ID,
                    safety_margin=-1,
                ),
                "safety_margin must be a finite non-negative number",
            ),
            (
                lambda: signer_credentials.InstallationTokenProvider(
                    lambda *args: TOKEN,
                    APP_ID,
                    INSTALLATION_ID,
                    safety_margin=float("inf"),
                ),
                "safety_margin must be a finite non-negative number",
            ),
            (
                lambda: signer_credentials.InstallationTokenProvider(
                    lambda *args: TOKEN,
                    APP_ID,
                    INSTALLATION_ID,
                    safety_margin=True,
                ),
                "safety_margin must be a number",
            ),
        )
        for build, message in cases:
            with self.subTest(message=message):
                with self.assertRaises(
                    signer_credentials.CredentialError
                ) as caught:
                    build()
                self.assertEqual(str(caught.exception), message)

    def test_missing_token_and_invalid_expiry_are_rejected(self) -> None:
        now = [NOW]

        def source(value: object) -> object:
            return lambda *args: value

        cases = (
            (
                {"expires_at": "2030-01-01T00:00:00Z"},
                "GitHub installation token response is invalid",
            ),
            (
                SimpleNamespace(token=None, expires_at="2030-01-01T00:00:00Z"),
                "GitHub installation token response is invalid",
            ),
            (
                SimpleNamespace(token="bad\x01token", expires_at="2030-01-01T00:00:00Z"),
                "GitHub installation token response is invalid",
            ),
            (
                SimpleNamespace(token=TOKEN, expires_at="not-a-date"),
                "signer token expiry is invalid",
            ),
            (
                SimpleNamespace(token=TOKEN, expires_at=-1),
                "signer token expiry is invalid",
            ),
            (
                SimpleNamespace(token=TOKEN, expires_at=float("nan")),
                "signer token expiry is invalid",
            ),
        )
        for value, message in cases:
            with self.subTest(value=value):
                provider = signer_credentials.InstallationTokenProvider(
                    source(value),
                    APP_ID,
                    INSTALLATION_ID,
                    clock=lambda: now[0],
                )
                with self.assertRaises(
                    signer_credentials.CredentialError
                ) as caught:
                    provider.get_token()
                self.assertEqual(str(caught.exception), message)

    def test_source_failure_is_sanitized_and_credential_errors_propagate(self) -> None:
        provider = signer_credentials.InstallationTokenProvider(
            lambda *args: (_ for _ in ()).throw(RuntimeError(TOKEN)),
            APP_ID,
            INSTALLATION_ID,
            clock=lambda: NOW,
        )
        with self.assertRaises(signer_credentials.CredentialError) as caught:
            provider.get_token()
        self.assertEqual(
            str(caught.exception), "signer token request failed"
        )
        self.assertNotIn(TOKEN, str(caught.exception))

        expected = signer_credentials.CredentialError("fixed source failure")

        def raising_source(*args: object) -> object:
            raise expected

        provider = signer_credentials.InstallationTokenProvider(
            raising_source,
            APP_ID,
            INSTALLATION_ID,
            clock=lambda: NOW,
        )
        with self.assertRaises(signer_credentials.CredentialError) as caught:
            provider.get_token()
        self.assertIs(caught.exception, expected)

    def test_one_argument_source_fallbacks_and_invalid_overrides(self) -> None:
        class OneArgumentSource:
            def __init__(self) -> None:
                self.calls: list[int] = []

            def installation_token(self, installation_id: int) -> object:
                self.calls.append(installation_id)
                return SimpleNamespace(
                    token=TOKEN, expires_at="2030-01-01T00:00:00Z"
                )

        source = OneArgumentSource()
        provider = signer_credentials.InstallationTokenProvider(
            source, APP_ID, INSTALLATION_ID, clock=lambda: NOW
        )
        self.assertEqual(provider.get_token(), TOKEN)
        self.assertEqual(source.calls, [INSTALLATION_ID])

        callable_source = lambda installation_id: SimpleNamespace(  # noqa: E731
            token=TOKEN, expires_at="2030-01-01T00:00:00Z"
        )
        provider = signer_credentials.InstallationTokenProvider(
            callable_source, APP_ID, INSTALLATION_ID, clock=lambda: NOW
        )
        self.assertEqual(provider.get_token(), TOKEN)

        provider = signer_credentials.InstallationTokenProvider(
            lambda *args: TOKEN, APP_ID, clock=lambda: NOW
        )
        with self.assertRaises(signer_credentials.CredentialError) as caught:
            provider.get_token()
        self.assertEqual(
            str(caught.exception),
            "GitHub installation id is not configured",
        )
        for installation_id in (0, -1, True):
            with self.subTest(installation_id=installation_id):
                with self.assertRaises(
                    signer_credentials.CredentialError
                ) as caught:
                    provider.get_token(installation_id)
                self.assertEqual(
                    str(caught.exception),
                    "installation_id must be a positive integer",
                )
        with self.assertRaises(signer_credentials.CredentialError) as caught:
            provider.invalidate(0)
        self.assertEqual(
            str(caught.exception),
            "installation_id must be a positive integer",
        )

    def test_cache_refreshes_at_the_safety_margin(self) -> None:
        now = [NOW]
        calls: list[int] = []

        def source(*args: object) -> object:
            calls.append(1)
            return SimpleNamespace(
                token=f"{TOKEN}-{len(calls)}",
                expires_at="2023-11-14T22:16:00Z",
            )

        provider = signer_credentials.InstallationTokenProvider(
            source,
            APP_ID,
            INSTALLATION_ID,
            clock=lambda: now[0],
            safety_margin=60.0,
        )
        first = provider.get_token()
        now[0] = NOW + 99
        self.assertEqual(provider.get_token(), first)
        now[0] = NOW + 100
        second = provider.get_token()
        self.assertNotEqual(second, first)
        self.assertEqual(len(calls), 2)


class ServiceErrorPathTests(unittest.TestCase):
    def test_constructor_rejects_invalid_dependencies(self) -> None:
        host = HostClient()
        with self.assertRaises(settings_module.ConfigurationError) as caught:
            service_module.ControlPlaneService(
                object(), gate=lambda event, decision: None, host_client=host
            )
        self.assertEqual(
            str(caught.exception), "settings must be a Settings instance"
        )
        with self.assertRaises(settings_module.ConfigurationError) as caught:
            service_module.ControlPlaneService(
                {"unknown": "value"},
                gate=lambda event, decision: None,
                host_client=host,
            )
        self.assertEqual(str(caught.exception), "settings are invalid")
        with self.assertRaises(TypeError) as caught:
            service_module.ControlPlaneService(
                service_settings(), gate=None, host_client=host  # type: ignore[arg-type]
            )
        self.assertEqual(str(caught.exception), "gate must be callable")
        with self.assertRaises(TypeError) as caught:
            service_module.ControlPlaneService(
                service_settings(),
                gate=lambda event, decision: None,
                host_client=object(),
            )
        self.assertEqual(
            str(caught.exception),
            "host_client must provide a status publisher",
        )

    def test_malformed_dispatch_results_are_internal_errors(self) -> None:
        service, _, _, _ = make_service()
        cases = (
            {"ok": True},
            {
                "ok": True,
                "event": object(),
                "decision": object(),
            },
        )
        for dispatched in cases:
            with self.subTest(dispatched=dispatched):
                with patch.object(
                    service_module,
                    "dispatch_webhook",
                    return_value=dispatched,
                ):
                    result = service.handle_webhook("github", {}, b"")
                self.assertEqual(
                    result,
                    {
                        "ok": False,
                        "provider": "github",
                        "error": {
                            "code": "internal_error",
                            "message": "webhook dispatch result is invalid",
                        },
                    },
                )

    def test_non_credential_token_failure_is_sanitized(self) -> None:
        service, _, host, _ = make_service(
            token_provider=TokenProvider(error=RuntimeError(TOKEN))
        )
        result = service.handle_webhook(
            "github", github_headers(pull_request_body()), pull_request_body()
        )

        self.assertFalse(result["ok"])
        self.assertFalse(result["published"])
        self.assertEqual(
            result["error"],
            {
                "code": "credential_error",
                "message": "outbound credentials are unavailable or invalid",
            },
        )
        self.assertEqual(host.calls, [])
        self.assertNotIn(TOKEN, json.dumps(result))

    def test_token_method_without_an_installation_argument_is_supported(self) -> None:
        class NoArgumentProvider:
            def get_token(self) -> str:
                return INSTALLATION_TOKEN

        service, _, host, _ = make_service(
            github_credentials=NoArgumentProvider()
        )
        result = service.handle_webhook(
            "github", github_headers(pull_request_body()), pull_request_body()
        )

        self.assertTrue(result["ok"])
        self.assertEqual(
            host.calls[0]["kwargs"]["installation_token"],
            INSTALLATION_TOKEN,
        )

    def test_failed_publish_does_not_remember_a_check_run_id(self) -> None:
        host = HostClient()
        host.errors.append(clients.HostClientError("publication failed"))
        host.responses.extend(
            [
                clients.Response(status=201, body=b'{"id": 55}'),
                clients.Response(status=201, body=b'{"id": 55}'),
            ]
        )
        service, _, _, _ = make_service(host=host)
        body = pull_request_body()
        headers = github_headers(body)

        first = service.handle_webhook("github", headers, body)
        second = service.handle_webhook("github", headers, body)
        third = service.handle_webhook("github", headers, body)

        self.assertEqual(first["error"]["code"], "publish_error")
        self.assertFalse(first["published"])
        self.assertTrue(second["ok"])
        self.assertTrue(third["ok"])
        self.assertEqual(
            [call["kwargs"]["check_run_id"] for call in host.calls],
            [None, None, 55],
        )

    def test_malformed_check_run_ids_are_not_remembered(self) -> None:
        host = HostClient()
        host.responses.extend(
            [
                SimpleNamespace(body=b'{"id": true}'),
                SimpleNamespace(body=b'{"id": "77"}'),
                clients.Response(status=201, body=b'{"id": 88}'),
                SimpleNamespace(body=b'{"id": "not-a-number"}'),
            ]
        )
        service, _, _, _ = make_service(host=host)
        body = pull_request_body()
        headers = github_headers(body)

        for _ in range(4):
            self.assertTrue(
                service.handle_webhook("github", headers, body)["ok"]
            )

        self.assertEqual(
            [call["kwargs"]["check_run_id"] for call in host.calls],
            [None, None, 77, 88],
        )

    def test_signer_client_without_app_or_installation_id_is_blocked(self) -> None:
        signer = signer_client.SignerClient(
            SIGNER_URL, SIGNER_TOKEN, transport=FakeTransport()
        )
        cases = (
            (service_settings(github_app_id=None), signer),
            (
                service_settings(
                    github_app_id=APP_ID, github_installation_id=None
                ),
                signer,
            ),
            (
                service_settings(
                    github_app_id=APP_ID, github_installation_id=0
                ),
                signer,
            ),
            (
                service_settings(
                    github_app_id=APP_ID,
                    signer_url="http://signer.example",
                    signer_token=SIGNER_TOKEN,
                    github_installation_id=INSTALLATION_ID,
                ),
                None,
            ),
        )
        for index, (config, credentials) in enumerate(cases):
            with self.subTest(case=index):
                host = HostClient()
                service = service_module.ControlPlaneService(
                    config,
                    gate=Gate(),
                    host_client=host,
                    github_credentials=credentials,
                )
                body = pull_request_body()
                result = service.handle_webhook(
                    "github", github_headers(body), body
                )
                self.assertFalse(result["ok"])
                self.assertEqual(
                    result["error"]["code"], "credential_error"
                )
                self.assertEqual(host.calls, [])


class RemoteUIExchangeErrorPathTests(unittest.TestCase):
    def make_ui(
        self,
        transport: object,
        *,
        expected_repo: str | None = REPO,
        exchange_code: object = None,
    ) -> web_module.RemoteUI:
        adapter = make_adapter(
            transport, expected_repo=expected_repo
        )
        tenant = tenants_module.TenantBinding(
            TENANT, "github", repo=REPO
        )
        return web_module.RemoteUI(
            adapter, tenant, exchange_code=exchange_code  # type: ignore[arg-type]
        )

    def callback(self) -> auth.Callback:
        return auth.Callback(CODE, "state", NOW)

    def test_non_200_token_response_is_an_exchange_failure(self) -> None:
        ui = self.make_ui(
            FakeTransport(oauth_response(500, b'{"error":"server_error"}'))
        )
        with self.assertRaises(web_module.UIExchangeError) as caught:
            asyncio.run(ui.exchange(self.callback()))
        self.assertEqual(
            str(caught.exception), "OAuth code exchange failed"
        )
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_malformed_token_payload_is_an_exchange_failure(self) -> None:
        ui = self.make_ui(FakeTransport(oauth_response(200, b"not-json")))
        with self.assertRaises(web_module.UIExchangeError) as caught:
            asyncio.run(ui.exchange(self.callback()))
        self.assertEqual(
            str(caught.exception), "OAuth code exchange failed"
        )

    def test_connection_failure_is_an_exchange_failure(self) -> None:
        ui = self.make_ui(FakeTransport(TimeoutError()))
        with self.assertRaises(web_module.UIExchangeError) as caught:
            asyncio.run(ui.exchange(self.callback()))
        self.assertEqual(
            str(caught.exception), "OAuth code exchange failed"
        )

    def test_invalid_identity_shape_is_an_identity_failure(self) -> None:
        ui = self.make_ui(
            FakeTransport(
                oauth_response(
                    200, b'{"access_token":"%s"}' % TOKEN.encode()
                ),
                oauth_response(200, b"[]"),
            )
        )
        with self.assertRaises(web_module.UIIdentityError) as caught:
            asyncio.run(ui.exchange(self.callback()))
        self.assertEqual(
            str(caught.exception), "OAuth identity is invalid"
        )

    def test_repository_binding_mismatch_is_tenant_denied(self) -> None:
        ui = self.make_ui(
            FakeTransport(
                oauth_response(
                    200, b'{"access_token":"%s"}' % TOKEN.encode()
                ),
                oauth_response(
                    200,
                    json.dumps(
                        {
                            "login": OPERATOR,
                            "id": 7,
                            "repositories": [OTHER_REPO],
                        }
                    ),
                ),
            )
        )
        with self.assertRaises(
            tenants_module.TenantAuthorizationError
        ) as caught:
            asyncio.run(ui.exchange(self.callback()))
        self.assertEqual(
            str(caught.exception),
            "OAuth identity does not match the single-tenant binding",
        )

    def test_configured_repo_mismatch_fails_before_exchange(self) -> None:
        transport = FakeTransport()
        ui = self.make_ui(transport, expected_repo=OTHER_REPO)
        with self.assertRaises(
            tenants_module.TenantAuthorizationError
        ) as caught:
            asyncio.run(ui.exchange(self.callback()))
        self.assertEqual(
            str(caught.exception),
            "OAuth identity does not match the single-tenant binding",
        )
        self.assertEqual(transport.calls, [])

    def test_injected_exchange_failure_is_ui_exchange_error(self) -> None:
        def failing_exchange(code: str) -> object:
            raise RuntimeError(f"failed for {code}: {TOKEN}")

        ui = self.make_ui(FakeTransport(), exchange_code=failing_exchange)
        with self.assertRaises(web_module.UIExchangeError) as caught:
            asyncio.run(ui.exchange(self.callback()))
        self.assertEqual(
            str(caught.exception), "OAuth code exchange failed"
        )
        self.assertNotIn(TOKEN, str(caught.exception))


@unittest.skipUnless(
    TestClient is not None and app_module.FASTAPI_AVAILABLE,
    "FastAPI TestClient unavailable",
)
class RemoteUIRouteErrorPathTests(unittest.TestCase):
    def make_client(self, transport: object) -> object:
        adapter = make_adapter(transport)
        tenant = tenants_module.TenantBinding(
            TENANT, "github", repo=REPO
        )
        ui = web_module.RemoteUI(adapter, tenant)
        config = settings_module.Settings(
            github_webhook_secret=WEBHOOK_SECRET,
            expected_repo=REPO,
        )
        return TestClient(
            app_module.create_app(config, ui=ui),
            base_url="https://testserver",
        )

    def start(self, client: object) -> tuple[str, str]:
        response = client.get(  # type: ignore[attr-defined]
            "/ui/login/start", follow_redirects=False
        )
        self.assertEqual(response.status_code, 303)
        state = parse_qs(urlsplit(response.headers["location"]).query)[
            "state"
        ][0]
        state_cookie = response.cookies.get(web_module.STATE_COOKIE_NAME)
        self.assertIsNotNone(state_cookie)
        return state, state_cookie or ""

    def callback(
        self, client: object, state: str, state_cookie: str
    ) -> object:
        return client.get(  # type: ignore[attr-defined]
            "/ui/callback",
            params={"code": CODE, "state": state},
            headers={
                "Cookie": f"{web_module.STATE_COOKIE_NAME}={state_cookie}"
            },
            follow_redirects=False,
        )

    def test_callback_oauth_failures_render_the_exact_502_error(self) -> None:
        cases = (
            oauth_response(500, b'{"error":"server_error"}'),
            oauth_response(200, b"not-json"),
        )
        for response in cases:
            with self.subTest(response=response):
                client = self.make_client(FakeTransport(response))
                state, state_cookie = self.start(client)
                failure = self.callback(client, state, state_cookie)

                self.assertEqual(failure.status_code, 502)
                self.assertIn("Reference: exchange_failed", failure.text)
                self.assertIsNone(
                    failure.cookies.get(web_module.SESSION_COOKIE_NAME)
                )
                for marker in (CODE, state, CLIENT_SECRET):
                    self.assertNotIn(marker, failure.text)


def service_settings(**overrides: object) -> settings_module.Settings:
    values: dict[str, object] = {
        "github_webhook_secret": WEBHOOK_SECRET,
        "expected_repo": REPO,
    }
    values.update(overrides)
    return settings_module.Settings(**values)  # type: ignore[arg-type]


class Gate:
    def __init__(self, decision: object = None) -> None:
        self.decision = (
            host_contract.Decision(
                verdict="pass",
                risk="R0",
                reasons=("policy passed",),
            )
            if decision is None
            else decision
        )

    def __call__(self, event: object, default: object) -> object:
        return self.decision


class TokenProvider:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def get_token(self, installation_id: int | None = None) -> str:
        if self.error is not None:
            raise self.error
        return INSTALLATION_TOKEN


class HostClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.responses: list[object] = []
        self.errors: list[Exception | None] = []

    def publish_check_run(
        self,
        event: object,
        decision: object,
        *,
        installation_token: str,
        check_run_id: int | None = None,
    ) -> object:
        self.calls.append(
            {
                "event": event,
                "decision": decision,
                "kwargs": {
                    "installation_token": installation_token,
                    "check_run_id": check_run_id,
                },
            }
        )
        if self.errors:
            error = self.errors.pop(0)
            if error is not None:
                raise error
        if self.responses:
            return self.responses.pop(0)
        return None


def make_service(
    *,
    host: HostClient | None = None,
    gate: Gate | None = None,
    token_provider: TokenProvider | None = None,
    github_credentials: object | None = None,
) -> tuple[service_module.ControlPlaneService, Gate, HostClient, TokenProvider]:
    host = HostClient() if host is None else host
    gate = Gate() if gate is None else gate
    provider = TokenProvider() if token_provider is None else token_provider
    service = service_module.ControlPlaneService(
        service_settings(),
        gate=gate,
        host_client=host,
        github_credentials=(
            provider if github_credentials is None else github_credentials
        ),
        installation_id=INSTALLATION_ID,
    )
    return service, gate, host, provider


def pull_request_body() -> bytes:
    payload = {
        "action": "opened",
        "number": 7,
        "repository": {"full_name": REPO},
        "pull_request": {
            "number": 7,
            "base": {"sha": "a" * 40, "repo": {"full_name": REPO}},
            "head": {"sha": "b" * 40},
            "user": {"login": "author"},
            "labels": [{"name": "ready"}],
        },
        "sender": {"login": "author"},
    }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def github_headers(body: bytes) -> dict[str, str]:
    signature = "sha256=" + hmac.new(
        WEBHOOK_SECRET.encode("utf-8"), body, hashlib.sha256
    ).hexdigest()
    return {
        "X-Hub-Signature-256": signature,
        "X-GitHub-Event": "pull_request",
    }


if __name__ == "__main__":
    unittest.main()
