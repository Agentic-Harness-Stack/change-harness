from __future__ import annotations

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from service_support import REPO_ROOT as ROOT

SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

auth = importlib.import_module("control_plane.auth")
oauth = importlib.import_module("control_plane.oauth")
store_module = importlib.import_module("control_plane.store")

Store = store_module.Store

CLIENT_ID = "Iv1.example-oauth-client"
CLIENT_SECRET = "oauth-client-secret-canary"
STATE_SECRET = "oauth-state-secret-canary"
SESSION_SECRET = "oauth-session-secret-canary"
REDIRECT_URI = "https://control-plane.example.test/ui/callback"
TOKEN = "gho_access-token-canary-do-not-store"
CODE = "authorization-code-canary"
TENANT = "tenant-one"
OTHER_TENANT = "tenant-two"
OPERATOR = "octocat"
OTHER_OPERATOR = "hubot"
ORG = "acme"
OTHER_ORG = "other-org"
REPO = "acme/widgets"
OTHER_REPO = "acme/other"
NOW = 1_700_000_000


def settings(**overrides: object) -> oauth.OAuthSettings:
    values: dict[str, object] = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "client_secret": CLIENT_SECRET,
        "state_secret": STATE_SECRET,
        "session_secret": SESSION_SECRET,
        "scope": "read:user",
        "expected_org": ORG,
        "expected_repo": REPO,
        "state_ttl_seconds": 60,
        "session_ttl_seconds": 120,
    }
    values.update(overrides)
    return oauth.OAuthSettings(**values)  # type: ignore[arg-type]


class FakeTransport:
    """Deterministic in-memory transport; no test opens a socket."""

    def __init__(self, responses: list[object] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls: list[dict[str, object]] = []

    def queue(self, *responses: object) -> None:
        self.responses.extend(responses)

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
            raise AssertionError("unexpected OAuth HTTP request")
        return self.responses.pop(0)


def response(status: int, body: object = b"") -> object:
    if isinstance(body, str):
        body = body.encode("utf-8")
    return oauth.Response(status=status, body=body)  # type: ignore[arg-type]


def token_response(token: str = TOKEN) -> object:
    return response(
        200,
        '{"access_token":"%s","token_type":"bearer","scope":"read:user"}'
        % token,
    )


def user_response(login: str = OPERATOR) -> object:
    return response(200, '{"login":"%s","id":7}' % login)


def org_response(*names: str) -> object:
    body = "[" + ",".join('{"login":"%s"}' % name for name in names) + "]"
    return response(200, body)


def repo_response(name: str = REPO) -> object:
    return response(200, '{"full_name":"%s"}' % name)


class AdapterTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "state" / "control-plane.sqlite"
        self.store = Store(self.path, root=self.root, clock=lambda: NOW)
        self.addCleanup(self._close_store)

    def _close_store(self) -> None:
        self.store.close()

    def reopen(self) -> Store:
        self.store.close()
        self.store = Store(self.path, root=self.root, clock=lambda: NOW)
        return self.store

    def adapter(
        self,
        fake: FakeTransport | None = None,
        *,
        store: Store | None = None,
        **overrides: object,
    ) -> oauth.GitHubOAuthAdapter:
        return oauth.GitHubOAuthAdapter(
            settings(**overrides),
            transport=fake if fake is not None else FakeTransport(),
            store=self.store if store is None else store,
            clock=lambda: NOW,
        )


class AuthorizationTests(AdapterTestCase):
    def test_begin_login_adds_state_and_pkce_without_secret_material(self) -> None:
        adapter = self.adapter()
        start = adapter.begin_login(now=NOW)
        parts = urlsplit(start.authorize_url)
        query = parse_qs(parts.query)

        self.assertEqual(parts.scheme, "https")
        self.assertEqual(parts.netloc, "github.com")
        self.assertEqual(parts.path, "/login/oauth/authorize")
        self.assertEqual(query["client_id"], [CLIENT_ID])
        self.assertEqual(query["redirect_uri"], [REDIRECT_URI])
        self.assertEqual(query["scope"], ["read:user"])
        self.assertEqual(query["state"], [start.state])
        self.assertEqual(query["code_challenge"], [start.code_challenge])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertTrue(start.code_verifier)
        self.assertNotEqual(start.code_verifier, start.state)
        self.assertNotIn(start.code_verifier, start.authorize_url)
        self.assertNotIn(CLIENT_SECRET, start.authorize_url)
        self.assertNotIn(STATE_SECRET, start.authorize_url)
        self.assertNotIn(str(start), repr(start))
        self.assertEqual(start.expires_at, NOW + 60)

    def test_durable_state_replay_is_rejected_across_store_restart(self) -> None:
        fake = FakeTransport([token_response(), user_response()])
        adapter = self.adapter(fake)
        start = adapter.begin_login(now=NOW)

        self.assertEqual(
            adapter.verify_callback(CODE, start, now=NOW).code_verifier,
            start.code_verifier,
        )
        with self.assertRaises(auth.StateReplayError):
            adapter.verify_callback(CODE, start, now=NOW)

        reopened = self.reopen()
        restarted = self.adapter(FakeTransport(), store=reopened)
        with self.assertRaises(auth.StateReplayError):
            restarted.verify_callback(CODE, start, now=NOW)

    def test_state_expiry_and_mismatch_fail_closed(self) -> None:
        adapter = self.adapter()
        start = adapter.begin_login(now=NOW)
        with self.assertRaises(auth.StateExpiredError):
            adapter.verify_callback(CODE, start, now=NOW + 60)
        with self.assertRaises(auth.StateMismatchError):
            adapter.verify_callback(CODE, "unknown.state", now=NOW)
        tampered = start.state[:-2] + (
            "AA" if not start.state.endswith("AA") else "BB"
        )
        with self.assertRaises(auth.StateMismatchError):
            adapter.verify_callback(CODE, tampered, now=NOW)

    def test_state_is_bound_to_tenant_when_requested(self) -> None:
        adapter = oauth.GitHubOAuthAdapter(
            settings(),
            transport=FakeTransport(),
            store=self.store,
            tenant_id=TENANT,
            clock=lambda: NOW,
        )
        start = adapter.begin_login(now=NOW, repository=REPO)
        with self.assertRaises(auth.StateMismatchError):
            adapter.verify_callback(
                CODE, start, now=NOW, required_tenant=OTHER_TENANT
            )

    def test_complete_login_rejects_a_state_from_another_tenant(self) -> None:
        fake = FakeTransport()
        adapter = oauth.GitHubOAuthAdapter(
            settings(),
            transport=fake,
            store=self.store,
            tenant_id=TENANT,
            clock=lambda: NOW,
        )
        start = adapter.begin_login(now=NOW, tenant_id=OTHER_TENANT)

        with self.assertRaises(auth.StateMismatchError):
            adapter.complete_login(CODE, start, tenant_id=TENANT, now=NOW)

        self.assertEqual(fake.calls, [])

    def test_attach_store_makes_state_and_sessions_durable(self) -> None:
        adapter = oauth.GitHubOAuthAdapter(
            settings(), transport=FakeTransport(), clock=lambda: NOW
        )
        adapter.attach_store(
            self.store, tenant_id=TENANT, repository=REPO
        )
        start = adapter.begin_login(now=NOW)
        self.assertEqual(
            adapter.verify_callback(CODE, start, now=NOW).code_verifier,
            start.code_verifier,
        )
        token = adapter.issue_session(OPERATOR, TENANT, repo_id=REPO, now=NOW)

        reopened = self.reopen()
        restarted = self.adapter(FakeTransport(), store=reopened)

        with self.assertRaises(auth.StateReplayError):
            restarted.verify_callback(CODE, start, now=NOW)
        session = restarted.verify_session(token, now=NOW, required_repo=REPO)
        self.assertEqual(session.operator_id, OPERATOR)
        self.assertEqual(session.tenant_id, TENANT)


class CallbackExchangeTests(AdapterTestCase):
    def test_callback_exchanges_code_fetches_user_and_checks_bindings(self) -> None:
        fake = FakeTransport(
            [
                token_response(),
                user_response(),
                org_response(ORG),
                repo_response(),
            ]
        )
        adapter = self.adapter(fake)
        start = adapter.begin_login(now=NOW)

        result = adapter.complete_login(CODE, start, tenant_id=TENANT, now=NOW)

        self.assertEqual(result.operator_id, OPERATOR)
        self.assertEqual(result.tenant_id, TENANT)
        self.assertEqual(result.repo_id, REPO)
        self.assertEqual(result.session.operator_id, OPERATOR)
        self.assertEqual(result.session.repo_id, REPO)
        self.assertEqual(result.identity.access_token, TOKEN)
        self.assertEqual([call["method"] for call in fake.calls], ["POST", "GET", "GET", "GET"])
        token_call = fake.calls[0]
        self.assertEqual(token_call["url"], auth.GITHUB_TOKEN_ENDPOINT)
        self.assertIn(b"code=" + CODE.encode("ascii"), token_call["body"])
        self.assertIn(b"client_secret=", token_call["body"])
        self.assertIn(
            b"code_verifier=" + start.code_verifier.encode("ascii"),
            token_call["body"],
        )
        self.assertNotIn(CLIENT_SECRET, str(result))
        self.assertNotIn(TOKEN, repr(result))
        self.assertNotIn(TOKEN, repr(result.identity))

    def test_token_endpoint_form_encoded_response_is_accepted(self) -> None:
        fake = FakeTransport(
            [
                response(200, "access_token=%s&token_type=bearer&scope=read%%3Auser" % TOKEN),
                user_response(),
                org_response(ORG),
                repo_response(),
            ]
        )
        adapter = self.adapter(fake)
        start = adapter.begin_login(now=NOW)
        result = adapter.complete_login(CODE, start, tenant_id=TENANT, now=NOW)
        self.assertEqual(result.identity.access_token, TOKEN)

    def test_exchange_failure_never_echoes_the_response_body(self) -> None:
        fake = FakeTransport(
            [response(400, '{"error":"bad_verification_code","access_token":"%s"}' % TOKEN)]
        )
        adapter = self.adapter(fake)
        start = adapter.begin_login(now=NOW)
        with self.assertRaises(oauth.OAuthExchangeError) as caught:
            adapter.exchange_code(CODE, start.code_verifier)
        message = str(caught.exception)
        self.assertNotIn(TOKEN, message)
        self.assertNotIn(CODE, message)
        self.assertNotIn(CLIENT_SECRET, message)


class BindingTests(AdapterTestCase):
    def test_user_outside_expected_org_is_refused(self) -> None:
        fake = FakeTransport(
            [token_response(), user_response(), org_response(OTHER_ORG)]
        )
        adapter = self.adapter(fake)
        start = adapter.begin_login(now=NOW)
        with self.assertRaises(oauth.OAuthOrgMismatchError) as caught:
            adapter.complete_login(CODE, start, tenant_id=TENANT, now=NOW)
        self.assertNotIn(ORG, str(caught.exception))
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_repository_mismatch_is_refused(self) -> None:
        fake = FakeTransport(
            [token_response(), user_response(), org_response(ORG), response(404)]
        )
        adapter = self.adapter(fake)
        start = adapter.begin_login(now=NOW)
        with self.assertRaises(oauth.OAuthRepoMismatchError):
            adapter.complete_login(CODE, start, tenant_id=TENANT, now=NOW)

    def test_operator_mismatch_is_refused(self) -> None:
        fake = FakeTransport([token_response(), user_response(OTHER_OPERATOR)])
        adapter = self.adapter(fake, expected_operator=OPERATOR)
        start = adapter.begin_login(now=NOW)
        with self.assertRaises(oauth.OAuthBindingError):
            adapter.complete_login(CODE, start, tenant_id=TENANT, now=NOW)

    def test_identity_redacts_token_and_email(self) -> None:
        user = oauth.GitHubUser(
            login=OPERATOR,
            id=7,
            email="octocat@example.test",
            organizations=(ORG,),
            repositories=(REPO,),
        )
        rendered = repr(user)
        self.assertNotIn("octocat@example.test", rendered)
        identity = oauth.OAuthIdentity(
            user=user,
            access_token=oauth.AccessToken(TOKEN),
            organizations=(ORG,),
            repository=REPO,
        )
        self.assertNotIn(TOKEN, repr(identity))


class SessionTests(AdapterTestCase):
    def test_session_round_trip_carries_operator_tenant_and_repo(self) -> None:
        adapter = self.adapter()
        token = adapter.issue_session(OPERATOR, TENANT, repo_id=REPO, now=NOW)
        session = adapter.verify_session(
            token,
            now=NOW,
            required_tenant=TENANT,
            required_operator=OPERATOR,
            required_repo=REPO,
        )
        self.assertEqual(session.operator_id, OPERATOR)
        self.assertEqual(session.tenant_id, TENANT)
        self.assertEqual(session.repo_id, REPO)
        self.assertEqual(session.repo, REPO)
        self.assertEqual(session.expires_at, NOW + 120)
        self.assertNotIn(token, repr(session))
        with self.assertRaises(auth.SessionMismatchError):
            adapter.verify_session(token, now=NOW, required_repo=OTHER_REPO)

    def test_session_revocation_is_durable_across_restart(self) -> None:
        adapter = self.adapter()
        token = adapter.issue_session(OPERATOR, TENANT, repo_id=REPO, now=NOW)
        self.assertTrue(adapter.revoke_session(token, now=NOW))
        with self.assertRaises(auth.SessionRevokedError):
            adapter.verify_session(token, now=NOW)
        self.assertFalse(adapter.revoke_session(token, now=NOW))

        reopened = self.reopen()
        restarted = self.adapter(FakeTransport(), store=reopened)
        with self.assertRaises(auth.SessionRevokedError):
            restarted.verify_session(token, now=NOW)

    def test_session_expiry_is_enforced(self) -> None:
        adapter = self.adapter()
        token = adapter.issue_session(OPERATOR, TENANT, repo_id=REPO, now=NOW)
        with self.assertRaises(auth.SessionExpiredError):
            adapter.verify_session(token, now=NOW + 120)

    def test_store_failure_fails_closed(self) -> None:
        adapter = self.adapter()
        token = adapter.issue_session(OPERATOR, TENANT, repo_id=REPO, now=NOW)
        self.store.close()
        with self.assertRaises(auth.SessionError) as caught:
            adapter.verify_session(token, now=NOW)
        message = str(caught.exception)
        self.assertNotIn(str(self.path), message)
        self.assertNotIn(token, message)

    def test_store_error_on_issue_fails_closed_without_path(self) -> None:
        adapter = self.adapter()
        self.store.close()
        with self.assertRaises(auth.SessionError) as caught:
            adapter.issue_session(OPERATOR, TENANT, repo_id=REPO, now=NOW)
        message = str(caught.exception)
        self.assertNotIn(str(self.path), message)
        self.assertNotIn(CLIENT_SECRET, message)


class PersistenceTests(AdapterTestCase):
    def test_access_token_and_code_are_never_persisted(self) -> None:
        fake = FakeTransport(
            [
                token_response(),
                user_response(),
                org_response(ORG),
                repo_response(),
            ]
        )
        adapter = self.adapter(fake)
        start = adapter.begin_login(now=NOW)
        result = adapter.complete_login(CODE, start, tenant_id=TENANT, now=NOW)
        self.store.close()

        blobs: list[bytes] = []
        for name in (
            "control-plane.sqlite",
            "control-plane.sqlite-wal",
            "control-plane.sqlite-shm",
        ):
            path = self.path.parent / name
            if path.exists():
                blobs.append(path.read_bytes())
        contents = b"".join(blobs)
        for canary in (
            TOKEN,
            CODE,
            CLIENT_SECRET,
            STATE_SECRET,
            SESSION_SECRET,
            start.state,
            result.session_token,
        ):
            self.assertNotIn(canary.encode("utf-8"), contents)

    def test_failed_session_store_does_not_return_a_token(self) -> None:
        class BrokenStore:
            def save_session(self, *args: object, **kwargs: object) -> object:
                raise RuntimeError("database path /private/store.sqlite failed")

            def get_session(self, *args: object, **kwargs: object) -> object:
                return None

            def revoke_session(self, *args: object, **kwargs: object) -> bool:
                return False

        adapter = oauth.GitHubOAuthAdapter(
            settings(),
            transport=FakeTransport(),
            session_store=BrokenStore(),
            clock=lambda: NOW,
        )
        with self.assertRaises(auth.SessionError) as caught:
            adapter.issue_session(OPERATOR, TENANT, repo_id=REPO, now=NOW)
        message = str(caught.exception)
        self.assertNotIn("/private/store.sqlite", message)
        self.assertNotIn(CLIENT_SECRET, message)


class SessionRotationTests(AdapterTestCase):
    def make_flow(self, *, session_ttl_seconds: int = 120) -> auth.GitHubOAuth:
        return auth.GitHubOAuth(
            auth.GitHubOAuthConfig(
                client_id=CLIENT_ID,
                redirect_uri=REDIRECT_URI,
                state_secret=STATE_SECRET,
                session_secret=SESSION_SECRET,
                session_ttl_seconds=session_ttl_seconds,
            ),
            clock=lambda: NOW,
        )

    def test_sqlite_store_satisfies_the_session_and_state_protocols(self) -> None:
        adapter = self.adapter()

        self.assertIsInstance(self.store, auth.OAuthStateBackend)
        self.assertIsInstance(self.store, auth.SessionBackend)
        self.assertIsInstance(self.store, store_module.SessionStoreBackend)
        self.assertIsInstance(self.store, store_module.OAuthStateStoreBackend)
        self.assertIsInstance(adapter.session_store, auth.SQLiteSessionStore)

    def test_rotation_revokes_the_old_token_and_replay_fails(self) -> None:
        adapter = self.adapter()
        original = adapter.issue_session(
            OPERATOR, TENANT, repo_id=REPO, now=NOW
        )

        rotated = adapter.rotate_session(original, now=NOW)

        self.assertNotEqual(rotated, original)
        with self.assertRaises(auth.SessionRevokedError):
            adapter.verify_session(original, now=NOW)
        with self.assertRaises(auth.SessionRevokedError):
            adapter.verify_session(original, now=NOW)
        session = adapter.verify_session(
            rotated, now=NOW, required_repo=REPO
        )
        self.assertEqual(session.operator_id, OPERATOR)
        self.assertEqual(session.tenant_id, TENANT)

        reopened = self.reopen()
        restarted = self.adapter(FakeTransport(), store=reopened)
        with self.assertRaises(auth.SessionRevokedError):
            restarted.verify_session(original, now=NOW)
        self.assertEqual(
            restarted.verify_session(rotated, now=NOW).operator_id,
            OPERATOR,
        )

    def test_idle_expiry_is_shorter_than_the_absolute_ttl(self) -> None:
        adapter = self.adapter(
            session_ttl_seconds=300, session_idle_ttl_seconds=30
        )
        idle_token = adapter.issue_session(
            OPERATOR, TENANT, repo_id=REPO, now=NOW
        )
        active_token = adapter.issue_session(
            OPERATOR, TENANT, repo_id=REPO, now=NOW
        )

        adapter.verify_session(active_token, now=NOW + 29)
        adapter.verify_session(active_token, now=NOW + 50)
        with self.assertRaises(auth.SessionExpiredError):
            adapter.verify_session(active_token, now=NOW + 300)
        with self.assertRaises(auth.SessionExpiredError):
            adapter.verify_session(idle_token, now=NOW + 30)

    def test_absolute_expiry_is_enforced(self) -> None:
        adapter = self.adapter(
            session_ttl_seconds=40, session_idle_ttl_seconds=30
        )
        token = adapter.issue_session(OPERATOR, TENANT, repo_id=REPO, now=NOW)

        with self.assertRaises(auth.SessionExpiredError):
            adapter.verify_session(token, now=NOW + 40)

    def test_revoke_all_sessions_is_durable_and_tenant_scoped(self) -> None:
        adapter = self.adapter()
        first = adapter.issue_session(OPERATOR, TENANT, now=NOW)
        second = adapter.issue_session(OPERATOR, TENANT, now=NOW)
        other_operator = adapter.issue_session(OTHER_OPERATOR, TENANT, now=NOW)
        other_tenant = adapter.issue_session(OPERATOR, OTHER_TENANT, now=NOW)

        count = adapter.revoke_all_sessions(
            tenant_id=TENANT, operator_id=OPERATOR, now=NOW
        )

        self.assertEqual(count, 2)
        for token in (first, second):
            with self.assertRaises(auth.SessionRevokedError):
                adapter.verify_session(token, now=NOW)
        adapter.verify_session(other_operator, now=NOW)
        adapter.verify_session(other_tenant, now=NOW)
        self.assertEqual(
            adapter.revoke_all_sessions(
                tenant_id=TENANT, operator_id=OPERATOR, now=NOW
            ),
            0,
        )

        reopened = self.reopen()
        restarted = self.adapter(FakeTransport(), store=reopened)
        with self.assertRaises(auth.SessionRevokedError):
            restarted.verify_session(first, now=NOW)
        fresh = restarted.issue_session(OPERATOR, TENANT, now=NOW)
        self.assertEqual(
            restarted.verify_session(fresh, now=NOW).operator_id, OPERATOR
        )

    def test_revoke_all_without_a_store_uses_a_generation_claim(self) -> None:
        flow = self.make_flow()
        first = flow.issue_session(OPERATOR, TENANT, now=NOW)
        other = flow.issue_session(OTHER_OPERATOR, TENANT, now=NOW)

        self.assertEqual(
            flow.revoke_all_sessions(
                tenant_id=TENANT, operator_id=OPERATOR, now=NOW
            ),
            1,
        )

        with self.assertRaises(auth.SessionRevokedError):
            flow.verify_session(first, now=NOW)
        flow.verify_session(other, now=NOW)
        fresh = flow.issue_session(OPERATOR, TENANT, now=NOW)
        self.assertEqual(
            flow.verify_session(fresh, now=NOW).operator_id, OPERATOR
        )

    def test_store_rotation_and_revoke_all_fail_closed(self) -> None:
        class BrokenSessionStore:
            def save_session(self, *args: object, **kwargs: object) -> object:
                raise RuntimeError("/private/store.sqlite failed")

            def get_session_record(
                self, *args: object, **kwargs: object
            ) -> object:
                raise RuntimeError("/private/store.sqlite failed")

            def revoke_session(
                self, *args: object, **kwargs: object
            ) -> bool:
                raise RuntimeError("/private/store.sqlite failed")

            def revoke_all_sessions(
                self, *args: object, **kwargs: object
            ) -> int:
                raise RuntimeError("/private/store.sqlite failed")

        signer = auth.SessionSigner(SESSION_SECRET, ttl_seconds=120)
        token = signer.issue(OPERATOR, TENANT, now=NOW)
        adapter = oauth.GitHubOAuthAdapter(
            settings(),
            transport=FakeTransport(),
            session_store=BrokenSessionStore(),
            clock=lambda: NOW,
        )

        with self.assertRaises(auth.SessionStoreError) as caught:
            adapter.verify_session(token, now=NOW)
        message = str(caught.exception)
        self.assertNotIn("/private/store.sqlite", message)
        self.assertNotIn(token, message)

        with self.assertRaises(auth.SessionStoreError) as caught:
            adapter.revoke_all_sessions(
                tenant_id=TENANT, operator_id=OPERATOR, now=NOW
            )
        self.assertNotIn("/private/store.sqlite", str(caught.exception))

    def test_stored_tenant_and_repo_claims_must_match_the_token(self) -> None:
        adapter = self.adapter()
        signer = auth.SessionSigner(SESSION_SECRET, ttl_seconds=120)
        tenant_token = signer.issue(
            OPERATOR, TENANT, repo_id=REPO, now=NOW
        )
        adapter.session_store.save(
            tenant_token,
            OTHER_TENANT,
            OPERATOR,
            ttl_seconds=120,
            repo_id=REPO,
            now=NOW,
        )
        with self.assertRaises(auth.SessionMismatchError):
            adapter.verify_session(tenant_token, now=NOW)

        repo_token = signer.issue(
            OPERATOR, TENANT, repo_id=REPO, now=NOW
        )
        adapter.session_store.save(
            repo_token,
            TENANT,
            OPERATOR,
            ttl_seconds=120,
            repo_id=OTHER_REPO,
            now=NOW,
        )
        with self.assertRaises(auth.SessionMismatchError):
            adapter.verify_session(repo_token, now=NOW)


if __name__ == "__main__":
    unittest.main()
