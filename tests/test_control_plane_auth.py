from __future__ import annotations

import importlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

auth = importlib.import_module("control_plane.auth")

CLIENT_ID = "Iv1.example-client-id"
REDIRECT_URI = "https://control-plane.example.test/oauth/callback"
STATE_SECRET = "state-secret-canary-value"
SESSION_SECRET = "session-secret-canary-value"
CLIENT_SECRET = "oauth-client-secret-canary-value"
NOW = 1_700_000_000


def config(**overrides: object) -> auth.GitHubOAuthConfig:
    values: dict[str, object] = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "state_secret": STATE_SECRET,
        "session_secret": SESSION_SECRET,
        "client_secret": CLIENT_SECRET,
        "state_ttl_seconds": 60,
        "session_ttl_seconds": 120,
    }
    values.update(overrides)
    return auth.GitHubOAuthConfig(**values)


def random_bytes(length: int) -> bytes:
    return (b"deterministic-random-" * 4)[:length]


def flow(**overrides: object) -> auth.GitHubOAuth:
    kwargs: dict[str, object] = {
        "clock": lambda: NOW,
        "random_bytes": random_bytes,
    }
    kwargs.update(overrides)
    return auth.GitHubOAuth(config(), **kwargs)


class ConfigurationTests(unittest.TestCase):
    def test_repr_never_contains_secrets(self) -> None:
        rendered = repr(config())
        self.assertNotIn(STATE_SECRET, rendered)
        self.assertNotIn(SESSION_SECRET, rendered)
        self.assertNotIn(CLIENT_SECRET, rendered)
        self.assertIn(CLIENT_ID, rendered)

    def test_from_env_reads_required_values(self) -> None:
        loaded = auth.GitHubOAuthConfig.from_env(
            {
                "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID": CLIENT_ID,
                "CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI": REDIRECT_URI,
                "CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET": STATE_SECRET,
            }
        )
        self.assertEqual(loaded.client_id, CLIENT_ID)
        self.assertEqual(loaded.redirect_uri, REDIRECT_URI)
        self.assertEqual(loaded.state_secret, STATE_SECRET)

    def test_missing_client_id_fails_closed_without_values(self) -> None:
        with self.assertRaises(auth.ConfigurationError) as caught:
            auth.GitHubOAuthConfig("", REDIRECT_URI, STATE_SECRET)
        self.assertNotIn(STATE_SECRET, str(caught.exception))
        self.assertNotIn(REDIRECT_URI, str(caught.exception))

    def test_non_http_redirect_is_rejected(self) -> None:
        with self.assertRaises(auth.ConfigurationError):
            config(redirect_uri="javascript:alert(1)")
        with self.assertRaises(auth.ConfigurationError):
            config(redirect_uri="/relative/callback")

    def test_ttl_must_be_positive(self) -> None:
        with self.assertRaises(auth.ConfigurationError):
            config(state_ttl_seconds=0)
        with self.assertRaises(auth.ConfigurationError):
            config(session_ttl_seconds=-1)


class StateTests(unittest.TestCase):
    def test_begin_login_builds_state_and_authorize_url(self) -> None:
        oauth = flow()
        start = oauth.begin_login()
        self.assertIsInstance(start, str)
        self.assertEqual(start.state, str(start))
        self.assertIn("client_id=", start.authorize_url)
        self.assertIn("redirect_uri=", start.authorize_url)
        self.assertIn("state=", start.authorize_url)
        self.assertIn(start.state, start.authorize_url)
        self.assertNotIn(CLIENT_SECRET, start.authorize_url)
        self.assertNotIn(STATE_SECRET, start.authorize_url)
        self.assertEqual(start.expires_at, NOW + 60)
        self.assertNotIn(str(start), repr(start))

    def test_callback_accepts_only_the_issued_state_once(self) -> None:
        oauth = flow()
        start = oauth.begin_login()
        callback = oauth.verify_callback("authorization-code", start)
        self.assertEqual(callback, "authorization-code")
        self.assertEqual(callback.code, "authorization-code")
        self.assertEqual(callback.state, start.state)
        self.assertNotIn("authorization-code", repr(callback))
        with self.assertRaises(auth.StateReplayError):
            oauth.verify_callback("authorization-code", start)

    def test_callback_rejects_tampered_state(self) -> None:
        oauth = flow()
        start = oauth.begin_login()
        tampered = start.state[:-2] + ("AA" if start.state[-2:] != "AA" else "BB")
        with self.assertRaises(auth.StateMismatchError) as caught:
            oauth.verify_callback("authorization-code", tampered)
        self.assertNotIn(STATE_SECRET, str(caught.exception))
        self.assertNotIn(tampered, str(caught.exception))

    def test_callback_rejects_unknown_state(self) -> None:
        oauth = flow()
        with self.assertRaises(auth.StateMismatchError):
            oauth.verify_callback("authorization-code", "unknown.state")

    def test_state_from_another_deployment_is_rejected(self) -> None:
        first = flow()
        start = first.begin_login()
        second = flow()
        with self.assertRaises(auth.StateMismatchError):
            second.verify_callback("authorization-code", start)

    def test_state_expires(self) -> None:
        oauth = flow()
        start = oauth.begin_login()
        with self.assertRaises(auth.StateExpiredError) as caught:
            oauth.verify_callback("authorization-code", start, now=NOW + 60)
        self.assertNotIn(str(start), str(caught.exception))

    def test_callback_requires_a_code(self) -> None:
        oauth = flow()
        start = oauth.begin_login()
        with self.assertRaises(auth.CallbackError):
            oauth.verify_callback("", start)


class SessionTests(unittest.TestCase):
    def test_round_trip_binds_operator_tenant_expiry_and_nonce(self) -> None:
        oauth = flow()
        token = oauth.issue_session("operator-1", "tenant-1")
        session = oauth.verify_session(token)
        self.assertEqual(session.operator_id, "operator-1")
        self.assertEqual(session.tenant_id, "tenant-1")
        self.assertEqual(session.expires_at, NOW + 120)
        self.assertEqual(session.issued_at, NOW)
        self.assertTrue(session.nonce)
        self.assertEqual(session.exp, session.expires_at)
        self.assertEqual(session.operator, "operator-1")
        self.assertEqual(session.tenant, "tenant-1")
        self.assertNotIn(token, repr(session))

    def test_session_expiry_is_enforced(self) -> None:
        oauth = flow()
        token = oauth.issue_session("operator-1", "tenant-1")
        with self.assertRaises(auth.SessionExpiredError) as caught:
            oauth.verify_session(token, now=NOW + 120)
        self.assertNotIn(token, str(caught.exception))

    def test_each_issued_session_has_a_fresh_nonce(self) -> None:
        values = iter((b"a" * 16, b"b" * 16))

        oauth = flow(random_bytes=lambda length: next(values))
        first = oauth.verify_session(oauth.issue_session("operator-1", "tenant-1"))
        second = oauth.verify_session(oauth.issue_session("operator-1", "tenant-1"))
        self.assertNotEqual(first.nonce, second.nonce)

    def test_tampered_payload_is_rejected(self) -> None:
        oauth = flow()
        token = oauth.issue_session("operator-1", "tenant-1")
        payload, signature = token.split(".")
        replacement = "A" if payload[0] != "A" else "B"
        tampered = replacement + payload[1:] + "." + signature
        with self.assertRaises(auth.SessionInvalidError) as caught:
            oauth.verify_session(tampered)
        self.assertNotIn(token, str(caught.exception))

    def test_tampered_signature_is_rejected(self) -> None:
        oauth = flow()
        token = oauth.issue_session("operator-1", "tenant-1")
        payload, signature = token.split(".")
        replacement = "A" if signature[0] != "A" else "B"
        tampered = payload + "." + replacement + signature[1:]
        with self.assertRaises(auth.SessionInvalidError):
            oauth.verify_session(tampered)

    def test_malformed_tokens_are_rejected(self) -> None:
        oauth = flow()
        for token in ("", "one-part", "a.b.c", "not base64!.signature"):
            with self.assertRaises(auth.SessionInvalidError):
                oauth.verify_session(token)

    def test_required_tenant_and_operator_are_checked(self) -> None:
        oauth = flow()
        token = oauth.issue_session("operator-1", "tenant-1")
        with self.assertRaises(auth.SessionMismatchError):
            oauth.verify_session(token, required_tenant="tenant-2")
        with self.assertRaises(auth.SessionMismatchError):
            oauth.verify_session(token, required_operator="operator-2")
        self.assertEqual(
            oauth.verify_session(
                token,
                required_tenant="tenant-1",
                required_operator="operator-1",
            ).tenant_id,
            "tenant-1",
        )

    def test_session_signed_with_another_secret_is_rejected(self) -> None:
        first = flow()
        token = first.issue_session("operator-1", "tenant-1")
        second = auth.GitHubOAuth(config(session_secret="another-session-secret"))
        with self.assertRaises(auth.SessionInvalidError):
            second.verify_session(token)

    def test_secrets_and_tokens_stay_out_of_errors(self) -> None:
        oauth = flow()
        token = oauth.issue_session("operator-1", "tenant-1")
        with self.assertRaises(auth.SessionExpiredError) as caught:
            oauth.verify_session(token, now=NOW + 120)
        message = str(caught.exception)
        self.assertNotIn(token, message)
        self.assertNotIn(SESSION_SECRET, message)
        self.assertNotIn(STATE_SECRET, message)

    def test_top_level_session_helpers_accept_config_or_signer(self) -> None:
        token = auth.issue_session(config(), "operator-1", "tenant-1")
        session = auth.verify_session(config(), token)
        self.assertEqual(session.operator_id, "operator-1")
        signer = auth.SessionSigner(SESSION_SECRET)
        self.assertEqual(
            auth.verify_session(signer, token).tenant_id, "tenant-1"
        )

    def test_top_level_callback_helpers_share_a_store(self) -> None:
        oauth = flow()
        start = auth.begin_login(oauth.config, clock=lambda: NOW, random_bytes=random_bytes, state_store=oauth.state_store)
        callback = auth.verify_callback(
            oauth.config,
            "authorization-code",
            start,
            clock=lambda: NOW,
            state_store=oauth.state_store,
        )
        self.assertEqual(callback.code, "authorization-code")


if __name__ == "__main__":
    unittest.main()
