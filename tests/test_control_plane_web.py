from __future__ import annotations

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ROOT / "services" / "control-plane"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

app_module = importlib.import_module("control_plane.app")
audit_module = importlib.import_module("control_plane.audit")
auth = importlib.import_module("control_plane.auth")
settings_module = importlib.import_module("control_plane.settings")
tenants_module = importlib.import_module("control_plane.tenants")
web = importlib.import_module("control_plane.web")

Settings = settings_module.Settings
ConfigurationError = settings_module.ConfigurationError
TenantBinding = tenants_module.TenantBinding

try:
    from fastapi.testclient import TestClient
except Exception as exc:
    TestClient = None  # type: ignore[assignment,misc]
    TEST_CLIENT_REASON = (
        f"FastAPI TestClient unavailable ({exc}); install "
        "services/control-plane[server]"
    )
else:
    TEST_CLIENT_REASON = "FastAPI TestClient available"

CLIENT_ID = "Iv1.remote-ui-client-id"
REDIRECT_URI = "https://control-plane.example.test/ui/callback"
STATE_SECRET = "remote-ui-state-secret-canary"
SESSION_SECRET = "remote-ui-session-secret-canary"
CLIENT_SECRET = "remote-ui-client-secret-canary"
OPERATOR = "octocat"
TENANT = "tenant-one"
OTHER_TENANT = "tenant-two"
REPO = "owner/repo"
PROJECT = "team/project"
CODE = "authorization-code-canary"
NOW = 1_700_000_000
DIGEST = "sha256:" + "a" * 64

WEBHOOK_SECRET = "github-webhook-secret-value"
GITLAB_TOKEN = "gitlab-webhook-token-value"

_DEFAULT = object()


class RandomSource:
    def __init__(self) -> None:
        self.count = 0

    def __call__(self, length: int) -> bytes:
        self.count += 1
        return (
            f"{self.count:04d}-remote-ui-random-".encode("utf-8") * 8
        )[:length]


class FakeExchange:
    def __init__(
        self,
        identity: object = None,
        error: Exception | None = None,
    ) -> None:
        self.identity = (
            {"operator_id": OPERATOR} if identity is None else identity
        )
        self.error = error
        self.calls: list[str] = []

    def __call__(self, code: str) -> object:
        self.calls.append(code)
        if self.error is not None:
            raise self.error
        return self.identity


class FailingAudit:
    def append(self, *args: object, **kwargs: object) -> object:
        raise audit_module.AuditError("audit sink unavailable")


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "github_webhook_secret": WEBHOOK_SECRET,
        "gitlab_webhook_token": GITLAB_TOKEN,
        "expected_repo": REPO,
        "expected_project": PROJECT,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def make_oauth(clock: object = None) -> auth.GitHubOAuth:
    return auth.GitHubOAuth(
        auth.GitHubOAuthConfig(
            client_id=CLIENT_ID,
            redirect_uri=REDIRECT_URI,
            state_secret=STATE_SECRET,
            session_secret=SESSION_SECRET,
            client_secret=CLIENT_SECRET,
            scope="read:user",
            state_ttl_seconds=60,
            session_ttl_seconds=120,
        ),
        clock=(lambda: NOW) if clock is None else clock,  # type: ignore[arg-type]
        random_bytes=RandomSource(),
    )


def make_ui(
    *,
    clock: object = None,
    exchange: object = _DEFAULT,
    audit: object = None,
    tenant: TenantBinding | None = None,
    config_reader: object = None,
    evidence_reader: object = None,
) -> web.RemoteUI:
    binding = (
        TenantBinding(
            tenant_id=TENANT, provider="github", repo=REPO
        )
        if tenant is None
        else tenant
    )
    exchange_code = (
        FakeExchange() if exchange is _DEFAULT else exchange
    )
    return web.RemoteUI(
        make_oauth(clock),
        binding,
        audit=audit,
        exchange_code=exchange_code,  # type: ignore[arg-type]
        config_reader=config_reader,  # type: ignore[arg-type]
        evidence_reader=evidence_reader,  # type: ignore[arg-type]
    )


def make_client(ui: web.RemoteUI) -> object:
    app = app_module.create_app(make_settings(), ui=ui)
    return TestClient(app, base_url="https://testserver")


def cookie_parts(header: str) -> tuple[str, str]:
    name_value = header.split(";", 1)[0]
    name, value = name_value.split("=", 1)
    return name, value


def set_cookies(response: object) -> list[str]:
    return list(response.headers.get_list("set-cookie"))  # type: ignore[attr-defined]


def cookie_named(response: object, name: str) -> str | None:
    for header in set_cookies(response):
        candidate, value = cookie_parts(header)
        if candidate == name:
            return "" if value == '""' else value
    return None


def cookie_header(name: str, value: str) -> dict[str, str]:
    return {"Cookie": f"{name}={value}"}


class PureHelperTests(unittest.TestCase):
    def test_csrf_token_is_bound_to_the_session(self) -> None:
        ui = make_ui()
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        csrf = ui.csrf_token(token)

        self.assertTrue(ui.verify_csrf(token, csrf))
        self.assertFalse(ui.verify_csrf(token, "wrong"))
        other = ui.oauth.issue_session(OPERATOR, TENANT)
        self.assertFalse(ui.verify_csrf(other, csrf))

    def test_callback_requires_the_browser_state_cookie(self) -> None:
        ui = make_ui()
        start = ui.begin_login()

        with self.assertRaises(auth.StateError):
            ui.verify_callback(CODE, start.state)
        with self.assertRaises(auth.StateError):
            ui.verify_callback(
                CODE, start.state, state_cookie="different-state"
            )
        callback = ui.verify_callback(
            CODE, start.state, state_cookie=start.state
        )
        self.assertEqual(callback.code, CODE)

    def test_complete_login_binds_operator_and_tenant(self) -> None:
        ui = make_ui()
        callback = auth.Callback(CODE, "state", NOW)
        result = ui.complete_login(
            callback, {"operator_id": OPERATOR, "repo": REPO}
        )

        session = ui.oauth.verify_session(result.session_token)
        self.assertEqual(session.operator_id, OPERATOR)
        self.assertEqual(session.tenant_id, TENANT)
        self.assertEqual(result.target, REPO)
        self.assertNotIn(result.session_token, repr(result))
        self.assertNotIn(result.csrf_token, repr(result))

    def test_complete_login_rejects_cross_tenant_identity(self) -> None:
        ui = make_ui()
        callback = auth.Callback(CODE, "state", NOW)

        with self.assertRaises(tenants_module.CrossTenantError):
            ui.complete_login(
                callback,
                {"operator_id": OPERATOR, "tenant_id": OTHER_TENANT},
            )


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class LoginRouteTests(unittest.TestCase):
    def start_login(
        self, client: object
    ) -> tuple[object, str, str]:
        response = client.get(  # type: ignore[attr-defined]
            "/ui/login", follow_redirects=False
        )
        self.assertEqual(response.status_code, 303)
        location = response.headers["location"]
        state = parse_qs(urlsplit(location).query)["state"][0]
        state_cookie = cookie_named(response, web.STATE_COOKIE_NAME)
        self.assertIsNotNone(state_cookie)
        return response, state, state_cookie or ""

    def callback(
        self,
        client: object,
        state: str,
        state_cookie: str,
        *,
        code: str = CODE,
    ) -> object:
        return client.get(  # type: ignore[attr-defined]
            "/ui/callback",
            params={"code": code, "state": state},
            headers=cookie_header(web.STATE_COOKIE_NAME, state_cookie),
            follow_redirects=False,
        )

    def session_cookie(self, response: object) -> tuple[str, str]:
        for header in set_cookies(response):
            name, value = cookie_parts(header)
            if name == web.SESSION_COOKIE_NAME:
                return value, header
        self.fail("session cookie was not set")

    def test_login_redirects_with_state_and_secure_state_cookie(self) -> None:
        client = make_client(make_ui())

        response, state, state_cookie = self.start_login(client)

        location = response.headers["location"]
        parts = urlsplit(location)
        query = parse_qs(parts.query)
        self.assertEqual(parts.scheme, "https")
        self.assertEqual(parts.netloc, "github.com")
        self.assertEqual(parts.path, "/login/oauth/authorize")
        self.assertEqual(query["client_id"], [CLIENT_ID])
        self.assertEqual(query["redirect_uri"], [REDIRECT_URI])
        self.assertEqual(query["scope"], ["read:user"])
        self.assertEqual(query["state"], [state])
        self.assertEqual(state, state_cookie)
        self.assertEqual(response.text, "")
        for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET):
            self.assertNotIn(secret, location)
            self.assertNotIn(secret, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(
            response.headers["x-content-type-options"], "nosniff"
        )

        state_header = next(
            header
            for header in set_cookies(response)
            if cookie_parts(header)[0] == web.STATE_COOKIE_NAME
        )
        lowered = state_header.lower()
        self.assertIn("secure", lowered)
        self.assertIn("httponly", lowered)
        self.assertIn("samesite=lax", lowered)
        self.assertIn("path=/", lowered)
        self.assertIn("max-age=60", lowered)

    def test_callback_rejects_missing_or_mismatched_state(self) -> None:
        exchange = FakeExchange()
        ui = make_ui(exchange=exchange)
        client = make_client(ui)
        _, state, _ = self.start_login(client)
        fresh_client = make_client(ui)

        missing = fresh_client.get(
            "/ui/callback",
            params={"code": CODE, "state": state},
            follow_redirects=False,
        )
        mismatched = client.get(
            "/ui/callback",
            params={"code": CODE, "state": state},
            headers=cookie_header(
                web.STATE_COOKIE_NAME, "different-state"
            ),
            follow_redirects=False,
        )
        unknown_state = "unknown-state"
        unknown = client.get(
            "/ui/callback",
            params={"code": CODE, "state": unknown_state},
            headers=cookie_header(
                web.STATE_COOKIE_NAME, unknown_state
            ),
            follow_redirects=False,
        )
        tampered = state[:-2] + (
            "AA" if not state.endswith("AA") else "BB"
        )
        tampered_response = client.get(
            "/ui/callback",
            params={"code": CODE, "state": tampered},
            headers=cookie_header(web.STATE_COOKIE_NAME, tampered),
            follow_redirects=False,
        )

        for response in (missing, mismatched, unknown, tampered_response):
            self.assertEqual(response.status_code, 400)
            self.assertEqual(
                response.json()["error"]["code"], "state_mismatch"
            )
            self.assertNotIn(CODE, response.text)
            self.assertNotIn(state, response.text)
            self.assertIsNone(
                cookie_named(response, web.SESSION_COOKIE_NAME)
            )
            self.assertEqual(
                cookie_named(response, web.STATE_COOKIE_NAME), ""
            )
        self.assertEqual(exchange.calls, [])

    def test_callback_rejects_expired_state(self) -> None:
        now = [NOW]
        exchange = FakeExchange()
        ui = make_ui(clock=lambda: now[0], exchange=exchange)
        client = make_client(ui)
        _, state, state_cookie = self.start_login(client)
        now[0] = NOW + 61

        response = self.callback(client, state, state_cookie)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["error"]["code"], "state_expired"
        )
        self.assertEqual(exchange.calls, [])
        self.assertNotIn(state, response.text)

    def test_callback_rejects_replayed_state(self) -> None:
        exchange = FakeExchange()
        client = make_client(make_ui(exchange=exchange))
        _, state, state_cookie = self.start_login(client)

        first = self.callback(client, state, state_cookie)
        second = self.callback(client, state, state_cookie)

        self.assertEqual(first.status_code, 303)
        self.assertEqual(second.status_code, 400)
        self.assertEqual(
            second.json()["error"]["code"], "state_replayed"
        )
        self.assertEqual(exchange.calls, [CODE])
        self.assertIsNone(second.json().get("code"))

    def test_callback_sets_session_cookie_and_audits_login(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            log = audit_module.AuditLog(path)
            exchange = FakeExchange(
                {
                    "operator_id": OPERATOR,
                    "tenant_id": TENANT,
                    "repo": REPO,
                }
            )
            ui = make_ui(exchange=exchange, audit=log)
            client = make_client(ui)
            _, state, state_cookie = self.start_login(client)

            response = self.callback(client, state, state_cookie)

            self.assertEqual(response.status_code, 303)
            self.assertEqual(
                response.headers["location"], web.POST_LOGIN_PATH
            )
            token, header = self.session_cookie(response)
            lowered = header.lower()
            self.assertIn("secure", lowered)
            self.assertIn("httponly", lowered)
            self.assertIn("samesite=lax", lowered)
            self.assertIn("path=/", lowered)
            self.assertIn("max-age=120", lowered)
            self.assertEqual(
                cookie_named(response, web.STATE_COOKIE_NAME), ""
            )
            session = ui.oauth.verify_session(token)
            self.assertEqual(session.operator_id, OPERATOR)
            self.assertEqual(session.tenant_id, TENANT)
            self.assertEqual(exchange.calls, [CODE])

            dashboard = client.get("/ui/")
            self.assertEqual(dashboard.status_code, 200)
            self.assertEqual(dashboard.json()["tenant"], TENANT)
            self.assertEqual(dashboard.json()["operator"], OPERATOR)
            self.assertNotIn(token, dashboard.text)

            events = log.read()
            self.assertEqual(len(events), 1)
            event = events[0]
            self.assertEqual(event.actor, OPERATOR)
            self.assertEqual(event.tenant, TENANT)
            self.assertEqual(event.action, "login")
            self.assertEqual(event.target, REPO)
            self.assertEqual(event.result, "success")
            text = path.read_text(encoding="utf-8")
            for marker in (
                CODE,
                state,
                token,
                CLIENT_SECRET,
                STATE_SECRET,
                SESSION_SECRET,
            ):
                self.assertNotIn(marker, text)

    def test_callback_binds_identity_to_tenant_repo_and_provider(self) -> None:
        cases = (
            {"operator_id": OPERATOR, "tenant_id": OTHER_TENANT},
            {"operator_id": OPERATOR, "repo": "other/repo"},
            {"operator_id": OPERATOR, "project": "other/project"},
            {"operator_id": OPERATOR, "provider": "gitlab"},
        )
        for identity in cases:
            with self.subTest(identity=identity):
                exchange = FakeExchange(identity)
                client = make_client(make_ui(exchange=exchange))
                _, state, state_cookie = self.start_login(client)

                response = self.callback(client, state, state_cookie)

                self.assertEqual(response.status_code, 403)
                self.assertEqual(
                    response.json()["error"]["code"], "tenant_denied"
                )
                self.assertIsNone(
                    cookie_named(response, web.SESSION_COOKIE_NAME)
                )

    def test_bound_operator_mismatch_is_forbidden(self) -> None:
        binding = TenantBinding(
            tenant_id=TENANT,
            provider="github",
            repo=REPO,
            operator_id="bound-user",
        )
        exchange = FakeExchange({"operator_id": OPERATOR})
        client = make_client(
            make_ui(tenant=binding, exchange=exchange)
        )
        _, state, state_cookie = self.start_login(client)

        response = self.callback(client, state, state_cookie)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["error"]["code"], "tenant_denied"
        )

    def test_exchange_and_identity_failures_are_generic(self) -> None:
        exchange = FakeExchange(
            error=RuntimeError("exchange secret marker")
        )
        client = make_client(make_ui(exchange=exchange))
        _, state, state_cookie = self.start_login(client)
        failed = self.callback(client, state, state_cookie)

        self.assertEqual(failed.status_code, 502)
        self.assertEqual(
            failed.json()["error"]["code"], "exchange_failed"
        )
        for marker in (
            "exchange secret marker",
            CODE,
            state,
            CLIENT_SECRET,
            STATE_SECRET,
            SESSION_SECRET,
        ):
            self.assertNotIn(marker, failed.text)

        missing_identity = FakeExchange({})
        client = make_client(make_ui(exchange=missing_identity))
        _, state, state_cookie = self.start_login(client)
        invalid = self.callback(client, state, state_cookie)
        self.assertEqual(invalid.status_code, 502)
        self.assertEqual(
            invalid.json()["error"]["code"], "identity_invalid"
        )

        no_exchange = make_ui(exchange=None)
        client = make_client(no_exchange)
        _, state, state_cookie = self.start_login(client)
        unconfigured = self.callback(client, state, state_cookie)
        self.assertEqual(unconfigured.status_code, 502)
        self.assertEqual(
            unconfigured.json()["error"]["code"], "exchange_failed"
        )

    def test_audit_failure_fails_login_closed(self) -> None:
        client = make_client(make_ui(audit=FailingAudit()))
        _, state, state_cookie = self.start_login(client)

        response = self.callback(client, state, state_cookie)

        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json()["error"]["code"], "audit_unavailable"
        )
        self.assertIsNone(
            cookie_named(response, web.SESSION_COOKIE_NAME)
        )

    def test_oauth_error_parameter_is_rejected_without_exchange(self) -> None:
        exchange = FakeExchange()
        client = make_client(make_ui(exchange=exchange))

        response = client.get(
            "/ui/callback?error=access_denied", follow_redirects=False
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["error"]["code"], "oauth_denied"
        )
        self.assertEqual(exchange.calls, [])


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class SessionRouteTests(unittest.TestCase):
    def test_missing_invalid_and_expired_sessions_are_unauthenticated(
        self,
    ) -> None:
        now = [NOW]
        ui = make_ui(clock=lambda: now[0])
        client = make_client(ui)

        self.assertEqual(client.get("/ui/").status_code, 401)
        self.assertEqual(client.get("/ui/config").status_code, 401)
        self.assertEqual(client.get("/ui/evidence").status_code, 401)

        token = ui.oauth.issue_session(OPERATOR, TENANT)
        tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
        response = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, tampered)
        )
        self.assertEqual(response.status_code, 401)

        now[0] = NOW + 121
        expired = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, token)
        )
        self.assertEqual(expired.status_code, 401)
        self.assertEqual(
            expired.json()["error"]["code"], "unauthenticated"
        )

    def test_session_tenant_mismatch_is_forbidden(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        other = ui.oauth.issue_session(OPERATOR, OTHER_TENANT)

        response = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, other)
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "tenant_denied")

    def test_dashboard_returns_session_metadata_and_csrf(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)

        response = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, token)
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["operator"], OPERATOR)
        self.assertEqual(body["tenant"], TENANT)
        self.assertEqual(body["provider"], "github")
        self.assertEqual(body["repo"], REPO)
        self.assertTrue(ui.verify_csrf(token, body["csrf_token"]))
        self.assertNotIn(token, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_config_and_evidence_reads_require_the_bound_tenant(self) -> None:
        ui = make_ui(
            config_reader=lambda session: {"check_name": "custom/check"},
            evidence_reader=lambda session: [
                {"digest": DIGEST, "result": "pass"}
            ],
        )
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)

        config_response = client.get("/ui/config", headers=headers)
        evidence_response = client.get("/ui/evidence", headers=headers)

        self.assertEqual(config_response.status_code, 200)
        self.assertEqual(
            config_response.json()["config"],
            {"check_name": "custom/check"},
        )
        self.assertEqual(config_response.json()["tenant"], TENANT)
        self.assertEqual(evidence_response.status_code, 200)
        self.assertEqual(
            evidence_response.json()["evidence"],
            [{"digest": DIGEST, "result": "pass"}],
        )
        self.assertEqual(
            client.get("/ui/config?tenant=" + TENANT, headers=headers)
            .status_code,
            200,
        )
        for path in (
            "/ui/?tenant=" + OTHER_TENANT,
            "/ui/config?tenant=" + OTHER_TENANT,
            "/ui/evidence?tenant=" + OTHER_TENANT,
        ):
            denied = client.get(path, headers=headers)
            self.assertEqual(denied.status_code, 403)
            self.assertEqual(
                denied.json()["error"]["code"], "tenant_denied"
            )

    def test_logout_requires_csrf_and_clears_the_session_cookie(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        start = client.get("/ui/login", follow_redirects=False)
        location = start.headers["location"]
        state = parse_qs(urlsplit(location).query)["state"][0]
        state_cookie = cookie_named(start, web.STATE_COOKIE_NAME)
        login = client.get(
            "/ui/callback",
            params={"code": CODE, "state": state},
            headers=cookie_header(
                web.STATE_COOKIE_NAME, state_cookie or ""
            ),
            follow_redirects=False,
        )
        self.assertEqual(login.status_code, 303)
        dashboard = client.get("/ui/")
        csrf = dashboard.json()["csrf_token"]

        self.assertEqual(client.post("/ui/logout").status_code, 403)
        wrong = client.post(
            "/ui/logout", headers={web.CSRF_HEADER_NAME: "wrong"}
        )
        self.assertEqual(wrong.status_code, 403)
        self.assertEqual(wrong.json()["error"]["code"], "csrf_invalid")

        logout = client.post(
            "/ui/logout", headers={web.CSRF_HEADER_NAME: csrf}
        )
        self.assertEqual(logout.status_code, 200)
        self.assertTrue(logout.json()["ok"])
        cleared = [
            header
            for header in set_cookies(logout)
            if cookie_parts(header)[0] == web.SESSION_COOKIE_NAME
        ]
        self.assertTrue(cleared)
        self.assertIn("max-age=0", cleared[0].lower())
        self.assertEqual(client.get("/ui/").status_code, 401)

    def test_logout_accepts_json_csrf_body(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        csrf = ui.csrf_token(token)

        response = client.post(
            "/ui/logout",
            json={"csrf_token": csrf},
            headers=cookie_header(web.SESSION_COOKIE_NAME, token),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])

    def test_ui_responses_do_not_render_secrets_or_tokens(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        login = client.get("/ui/login", follow_redirects=False)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        authenticated = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, token)
        )
        responses = [
            client.get("/ui/"),
            client.get("/ui/config"),
            client.get("/ui/evidence"),
            client.get(
                "/ui/callback?error=access_denied",
                follow_redirects=False,
            ),
            authenticated,
        ]

        for response in responses:
            rendered = response.text + "\n" + "\n".join(
                f"{key}: {value}" for key, value in response.headers.items()
            )
            for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET):
                self.assertNotIn(secret, rendered)
            self.assertNotIn(CODE, rendered)
            if response is not authenticated:
                self.assertNotIn(token, rendered)
        for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET):
            self.assertNotIn(secret, login.text)
            self.assertNotIn(secret, login.headers["location"])


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class AppRegistrationTests(unittest.TestCase):
    def test_app_without_ui_has_no_remote_ui_routes(self) -> None:
        app = app_module.create_app(make_settings())
        client = TestClient(app, base_url="https://testserver")

        paths = set(app.openapi()["paths"])
        self.assertIn("/healthz", paths)
        self.assertFalse(
            any(path.startswith("/ui") for path in paths), paths
        )
        self.assertEqual(client.get("/ui/login").status_code, 404)
        self.assertEqual(client.get("/healthz").json(), {"status": "ok"})
        self.assertEqual(
            client.post("/webhooks/github", content=b"{}").status_code,
            400,
        )

    def test_ui_registration_is_optional_and_keeps_service_routes(self) -> None:
        ui = make_ui()
        app = app_module.create_app(make_settings(), ui=ui)
        client = TestClient(app, base_url="https://testserver")

        paths = set(app.openapi()["paths"])
        self.assertIn("/healthz", paths)
        for path in (
            "/ui/login",
            "/ui/callback",
            "/ui/",
            "/ui/config",
            "/ui/evidence",
            "/ui/logout",
        ):
            self.assertIn(path, paths)
        self.assertEqual(client.get("/healthz").status_code, 200)
        self.assertEqual(
            client.get("/ui/login", follow_redirects=False).status_code,
            303,
        )

    def test_router_factory_and_invalid_ui(self) -> None:
        ui = make_ui()
        calls: list[bool] = []

        def factory() -> object:
            calls.append(True)
            return ui.router()

        app = app_module.create_app(make_settings(), ui=factory)
        self.assertTrue(calls)
        self.assertIn("/ui/login", set(app.openapi()["paths"]))
        with self.assertRaises(ConfigurationError):
            app_module.create_app(make_settings(), ui=object())


if __name__ == "__main__":
    unittest.main()
