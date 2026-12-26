from __future__ import annotations

import asyncio
import importlib
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from service_support import REPO_ROOT as ROOT

SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

app_module = importlib.import_module("control_plane.app")
audit_module = importlib.import_module("control_plane.audit")
auth = importlib.import_module("control_plane.auth")
oauth_module = importlib.import_module("control_plane.oauth")
settings_module = importlib.import_module("control_plane.settings")
store_module = importlib.import_module("control_plane.store")
tenants_module = importlib.import_module("control_plane.tenants")
web = importlib.import_module("control_plane.web")
web_assets = importlib.import_module("control_plane.web_assets")

Settings = settings_module.Settings
ConfigurationError = settings_module.ConfigurationError
Store = store_module.Store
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
OTHER_OPERATOR = "hubot"
TENANT = "tenant-one"
OTHER_TENANT = "tenant-two"
REPO = "owner/repo"
OTHER_REPO = "owner/other"
PROJECT = "team/project"
CODE = "authorization-code-canary"
NOW = 1_700_000_000
SAME_ORIGIN = "https://testserver"
CROSS_ORIGIN = "https://evil.example.test"
DIGEST = "sha256:" + "a" * 64
OTHER_DIGEST = "sha256:" + "b" * 64
EVIDENCE_DIGEST = "sha256:" + "e" * 64
PERMIT_DIGEST = "sha256:" + "f" * 64
BASE_SHA = "1" * 40
HEAD_SHA = "2" * 40
TREE_SHA = "3" * 40
PRIVATE_PATH = "/home/remote-ui/private/evidence.json"
OTHER_PATH = "/srv/remote-ui/private/config.json"
EVIDENCE_URL = "https://evidence.example.test/run/1"

WEBHOOK_SECRET = "github-webhook-secret-value"
GITLAB_TOKEN = "gitlab-webhook-token-value"

_DEFAULT = object()

_BOOTSTRAP_ENV = {
    "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID": CLIENT_ID,
    "CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI": REDIRECT_URI,
    "CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET": STATE_SECRET,
    "CHANGE_HARNESS_SESSION_SECRET": SESSION_SECRET,
    "CHANGE_HARNESS_TENANT_ID": TENANT,
    "CHANGE_HARNESS_EXPECTED_REPO": REPO,
    "CHANGE_HARNESS_TENANT_PROVIDER": "github",
}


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


class FakeOAuthTransport:
    """Deterministic live-style transport; no test opens a socket."""

    def __init__(self, *responses: object) -> None:
        self.responses = list(responses)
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


def oauth_response(status: int, body: object = b"") -> object:
    if isinstance(body, str):
        body = body.encode("utf-8")
    return oauth_module.Response(status=status, body=body)  # type: ignore[arg-type]


def token_response() -> object:
    return oauth_response(
        200,
        '{"access_token":"github-access-token-canary",'
        '"token_type":"bearer","scope":"read:user"}',
    )


def user_response(login: str = OPERATOR, **claims: object) -> object:
    document = {"login": login, "id": 7, **claims}
    return oauth_response(200, json.dumps(document))


def repo_response(name: str = REPO) -> object:
    return oauth_response(200, '{"full_name":"%s"}' % name)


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
    data_provider: object = None,
    config_reader: object = None,
    evidence_reader: object = None,
    audit_reader: object = None,
    publication_reader: object = None,
    publisher_reader: object = None,
    decision_reader: object = None,
    publication_provider: object = None,
    store: object = None,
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
        data_provider=data_provider,
        config_reader=config_reader,  # type: ignore[arg-type]
        evidence_reader=evidence_reader,  # type: ignore[arg-type]
        audit_reader=audit_reader,  # type: ignore[arg-type]
        publication_reader=publication_reader,  # type: ignore[arg-type]
        publisher_reader=publisher_reader,  # type: ignore[arg-type]
        decision_reader=decision_reader,  # type: ignore[arg-type]
        publication_provider=publication_provider,
        store=store,
    )


def sample_provider(session: object) -> dict[str, object]:
    return {
        "tenant_id": TENANT,
        "repo": REPO,
        "reviewer_status": "approved",
        "grant_status": "granted",
        "verification_status": "verified",
        "evidence": [
            {
                "title": "Gate run",
                "href": EVIDENCE_URL,
                "status": "pass",
                "fresh": True,
                "digest": DIGEST,
            }
        ],
        "config": {"check_name": "custom/check"},
    }


def sample_publication_provider(session: object) -> dict[str, object]:
    return {
        "tenant_id": TENANT,
        "repo": REPO,
        "publications": [
            {
                "delivery_id": "delivery-1",
                "state": "pending",
                "provider": "github",
                "repo": REPO,
                "change_id": "pr-7",
                "base_sha": BASE_SHA,
                "head_sha": HEAD_SHA,
                "tree_sha": TREE_SHA,
                "policy_digest": DIGEST,
                "evidence_digest": EVIDENCE_DIGEST,
                "permit_digest": PERMIT_DIGEST,
                "created_at": "2026-12-11T00:00:00Z",
            }
        ],
        "publisher": {
            "published": True,
            "status": "success",
            "check_name": "change-harness/verdict",
            "reasons": ["gate evidence verified"],
            "result": {
                "evidence_digest": EVIDENCE_DIGEST,
                "permit_digest": PERMIT_DIGEST,
            },
        },
        "decisions": [
            {
                "seq": "12",
                "timestamp": "2026-12-11T00:01:00Z",
                "actor": OPERATOR,
                "action": "publish_status",
                "verdict": "pass",
                "risk": "R0",
                "check_name": "change-harness/verdict",
                "target": REPO,
                "evidence_digest": EVIDENCE_DIGEST,
                "permit_digest": PERMIT_DIGEST,
                "reasons": ["publication verified"],
            }
        ],
    }


class FakePublicationStore:
    """Read-only fake provider with provider-style method names."""

    def __init__(self, payload: object = None) -> None:
        self.payload = sample_publication_provider(None) if payload is None else payload
        self.calls: list[str] = []

    def publication(self, session: object) -> object:
        self.calls.append("publication")
        return self.payload

    def publisher_outcome(self, session: object) -> object:
        self.calls.append("publisher")
        return self.payload

    def decisions(self, session: object) -> object:
        self.calls.append("decisions")
        return self.payload


def make_client(ui: web.RemoteUI) -> object:
    app = app_module.create_app(make_settings(), ui=ui)
    return TestClient(app, base_url="https://testserver")


def make_store(case: unittest.TestCase) -> object:
    temp = tempfile.TemporaryDirectory()
    case.addCleanup(temp.cleanup)
    root = Path(temp.name).resolve()
    store = Store(
        root / "state" / "control-plane.sqlite",
        root=root,
        clock=lambda: NOW,
    )
    case.addCleanup(store.close)
    return store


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


def is_html(response: object) -> bool:
    content_type = response.headers["content-type"]  # type: ignore[attr-defined]
    return content_type.startswith("text/html")


def form_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    if match is None:
        raise AssertionError("csrf token was not rendered")
    return match.group(1)


def without_remote_ui_env() -> object:
    return patch.dict(
        os.environ,
        {name: "" for name in app_module.REMOTE_UI_ENV},
        clear=False,
    )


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

    def test_safe_href_only_accepts_http_and_app_links(self) -> None:
        for value in (
            "https://evidence.example.test/run/1",
            "http://evidence.example.test/run/1",
            "/ui/evidence",
        ):
            with self.subTest(value=value):
                self.assertEqual(web._safe_href(value), value)
        for value in (
            "file:///home/user/evidence.json",
            "/home/user/evidence.json",
            "//evidence.example.test/run",
            "javascript:alert(1)",
            "https://user:pass@evidence.example.test/run",
            "https://evidence.example.test/run\\path",
            "relative/path",
            None,
        ):
            with self.subTest(value=value):
                self.assertIsNone(web._safe_href(value))

    def test_safe_text_redacts_absolute_paths(self) -> None:
        self.assertEqual(web._safe_text(PRIVATE_PATH), "[redacted]")
        self.assertEqual(web._safe_text("C:\\Users\\private"), "[redacted]")
        self.assertEqual(web._safe_text("file:///etc/passwd"), "[redacted]")
        self.assertEqual(web._safe_text(REPO), REPO)

    def test_protection_state_requires_supporting_evidence(self) -> None:
        positive = {
            "tenant_id": TENANT,
            "repo": REPO,
            "reviewer_status": "approved",
            "grant_status": "granted",
            "verification_status": "verified",
        }
        empty = web._protection_state(web.UISnapshot(**positive))
        self.assertEqual(empty[0], "待验证")
        self.assertNotEqual(empty[0], "保护已生效")

        failed = web._protection_state(
            web.UISnapshot(
                **positive,
                evidence=(web.UIEvidence(title="run", status="failed"),),
            )
        )
        self.assertEqual(failed[0], "需要处理")

        expired = web._protection_state(
            web.UISnapshot(
                **positive,
                evidence=(
                    web.UIEvidence(
                        title="run", status="pass", fresh=False
                    ),
                ),
            )
        )
        self.assertEqual(expired[0], "需要处理")

        recorded = web._protection_state(
            web.UISnapshot(
                **positive,
                evidence=(web.UIEvidence(title="run", status="recorded"),),
            )
        )
        self.assertEqual(recorded[0], "待验证")

        passing = web._protection_state(
            web.UISnapshot(
                **positive,
                evidence=(
                    web.UIEvidence(
                        title="run", status="pass", fresh=True
                    ),
                ),
            )
        )
        self.assertEqual(passing[0], "保护已生效")

        unknown_freshness = web._protection_state(
            web.UISnapshot(
                **positive,
                evidence=(web.UIEvidence(title="run", status="pass"),),
            )
        )
        self.assertEqual(unknown_freshness[0], "待验证")

    def test_dashboard_uses_rendered_evidence_for_protection(self) -> None:
        ui = make_ui(
            data_provider=sample_provider,
            evidence_reader=lambda session: [],
        )
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)

        response = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, token)
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("待验证", response.text)
        self.assertIn("暂无证据记录", response.text)
        self.assertNotIn('status-pill ok">保护已生效', response.text)

    def test_async_data_provider_is_supported(self) -> None:
        async def provider(session: object) -> dict[str, object]:
            return sample_provider(session)

        ui = make_ui(data_provider=provider)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        session = ui.oauth.verify_session(token)

        view = asyncio.run(ui.page_view(session))

        self.assertEqual(view.snapshot.reviewer_status, "approved")
        self.assertEqual(view.snapshot.grant_status, "granted")
        self.assertEqual(view.snapshot.verification_status, "verified")
        self.assertEqual(view.evidence[0].title, "Gate run")
        self.assertEqual(dict(view.config)["check_name"], "custom/check")


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class LoginRouteTests(unittest.TestCase):
    def start_login(
        self, client: object
    ) -> tuple[object, str, str]:
        response = client.get(  # type: ignore[attr-defined]
            "/ui/login/start", follow_redirects=False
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

    def test_login_landing_renders_a_sign_in_link(self) -> None:
        client = make_client(make_ui())

        response = client.get("/ui/login", follow_redirects=False)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(is_html(response))
        self.assertIn("登录", response.text)
        self.assertIn('href="/ui/login/start"', response.text)
        self.assertIn("使用 GitHub 登录", response.text)
        for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET):
            self.assertNotIn(secret, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn(
            "style-src 'self'", response.headers["content-security-policy"]
        )

    def test_authenticated_login_redirects_to_the_dashboard(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)

        response = client.get(
            "/ui/login",
            headers=cookie_header(web.SESSION_COOKIE_NAME, token),
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], web.POST_LOGIN_PATH)

    def test_login_start_redirects_with_state_and_secure_state_cookie(
        self,
    ) -> None:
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
            self.assertTrue(is_html(response))
            self.assertIn("Reference: state_mismatch", response.text)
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
        self.assertTrue(is_html(response))
        self.assertIn("Reference: state_expired", response.text)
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
        self.assertTrue(is_html(second))
        self.assertIn("Reference: state_replayed", second.text)
        self.assertEqual(exchange.calls, [CODE])
        self.assertNotIn(CODE, second.text)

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
            self.assertTrue(is_html(dashboard))
            for marker in (TENANT, REPO, OPERATOR):
                self.assertIn(marker, dashboard.text)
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
                self.assertTrue(is_html(response))
                self.assertIn("Reference: tenant_denied", response.text)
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
        self.assertIn("Reference: tenant_denied", response.text)

    def test_exchange_and_identity_failures_are_generic(self) -> None:
        exchange = FakeExchange(
            error=RuntimeError("exchange secret marker")
        )
        client = make_client(make_ui(exchange=exchange))
        _, state, state_cookie = self.start_login(client)
        failed = self.callback(client, state, state_cookie)

        self.assertEqual(failed.status_code, 502)
        self.assertTrue(is_html(failed))
        self.assertIn("Reference: exchange_failed", failed.text)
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
        self.assertIn("Reference: identity_invalid", invalid.text)

        no_exchange = make_ui(exchange=None)
        client = make_client(no_exchange)
        _, state, state_cookie = self.start_login(client)
        unconfigured = self.callback(client, state, state_cookie)
        self.assertEqual(unconfigured.status_code, 502)
        self.assertIn("Reference: exchange_failed", unconfigured.text)

    def test_audit_failure_fails_login_closed(self) -> None:
        client = make_client(make_ui(audit=FailingAudit()))
        _, state, state_cookie = self.start_login(client)

        response = self.callback(client, state, state_cookie)

        self.assertEqual(response.status_code, 500)
        self.assertIn("Reference: audit_unavailable", response.text)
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
        self.assertTrue(is_html(response))
        self.assertIn("Reference: oauth_denied", response.text)
        self.assertEqual(exchange.calls, [])


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class SessionRouteTests(unittest.TestCase):
    def test_missing_invalid_and_expired_sessions_are_unauthenticated(
        self,
    ) -> None:
        now = [NOW]
        ui = make_ui(clock=lambda: now[0])
        client = make_client(ui)

        for path in (
            "/ui/",
            "/ui/config",
            "/ui/setup",
            "/ui/trust",
            "/ui/help",
            "/ui/evidence",
        ):
            response = client.get(path)
            self.assertEqual(response.status_code, 401)
            self.assertTrue(is_html(response))
            self.assertIn("Reference: unauthenticated", response.text)
            self.assertIn('href="/ui/login"', response.text)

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
        self.assertIn("Reference: unauthenticated", expired.text)

    def test_session_tenant_mismatch_is_forbidden(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        other = ui.oauth.issue_session(OPERATOR, OTHER_TENANT)

        response = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, other)
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(is_html(response))
        self.assertIn("Reference: tenant_denied", response.text)

    def test_dashboard_shows_session_and_provider_data(self) -> None:
        ui = make_ui(data_provider=sample_provider)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)

        response = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, token)
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(is_html(response))
        for marker in (
            TENANT,
            REPO,
            OPERATOR,
            "已批准",
            "已授权",
            "已验证",
            "保护已生效",
            "Gate run",
            EVIDENCE_URL,
            DIGEST,
        ):
            self.assertIn(marker, response.text)
        csrf = form_csrf(response.text)
        self.assertTrue(ui.verify_csrf(token, csrf))
        self.assertNotIn(token, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_read_only_setup_trust_and_help_pages(self) -> None:
        ui = make_ui(data_provider=sample_provider)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)

        cases = (
            ("/ui/setup", "接入状态", "接入"),
            ("/ui/trust", "仓库信任", "信任"),
            ("/ui/help", "帮助与术语", "帮助"),
        )
        for path, title, nav_label in cases:
            response = client.get(path, headers=headers)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(is_html(response))
            self.assertIn(f"<h1>{title}</h1>", response.text)
            self.assertIn(
                f'aria-current="page">{nav_label}</a>',
                response.text,
            )
            self.assertIn(TENANT, response.text)
            self.assertIn(REPO, response.text)
            self.assertIn(OPERATOR, response.text)
            self.assertIn("只读", response.text)
            self.assertNotIn("<textarea", response.text)
            for write_path in ("setup", "trust", "help"):
                self.assertNotIn(
                    f'action="/ui/{write_path}"', response.text
                )

    def test_dashboard_empty_evidence_state(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)

        response = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, token)
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("暂无证据记录。", response.text)
        self.assertIn("未知", response.text)
        self.assertNotIn("保护已生效", response.text)

    def test_config_page_is_read_only(self) -> None:
        ui = make_ui(data_provider=sample_provider)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)

        response = client.get("/ui/config", headers=headers)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(is_html(response))
        self.assertIn("只读视图", response.text)
        self.assertIn("custom/check", response.text)
        self.assertIn(TENANT, response.text)
        self.assertIn(REPO, response.text)
        self.assertNotIn('action="/ui/config"', response.text)
        self.assertNotIn("<textarea", response.text)
        self.assertNotIn('type="text"', response.text)

    def test_remote_shell_keeps_context_and_read_only_posture(self) -> None:
        ui = make_ui(data_provider=sample_provider)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)

        for path, active in (
            ("/ui/", "dashboard"),
            ("/ui/config", "config"),
            ("/ui/evidence", "evidence"),
            ("/ui/audit", "audit"),
            ("/ui/publication", "publication"),
        ):
            with self.subTest(path=path):
                response = client.get(path, headers=headers)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(is_html(response))
                self.assertIn('<html lang="zh-CN">', response.text)
                self.assertIn(
                    'class="skip-link" href="#main"', response.text
                )
                self.assertIn('id="main" tabindex="-1"', response.text)
                self.assertIn('class="readonly-badge"', response.text)
                self.assertIn("只读", response.text)
                for marker in (TENANT, REPO, OPERATOR):
                    self.assertIn(marker, response.text)
                self.assertIn('aria-current="page"', response.text)
                self.assertIn(
                    f'href="{path}" aria-current="page"', response.text
                )
                self.assertNotIn('action="/ui/config"', response.text)
                self.assertNotIn('action="/ui/evidence"', response.text)
                self.assertNotIn("<textarea", response.text)
                self.assertNotIn('<input type="text"', response.text)

    def test_evidence_page_lists_links_and_empty_state(self) -> None:
        ui = make_ui(data_provider=sample_provider)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)

        response = client.get("/ui/evidence", headers=headers)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(is_html(response))
        self.assertIn("Gate run", response.text)
        self.assertIn(EVIDENCE_URL, response.text)
        self.assertIn(DIGEST, response.text)
        self.assertIn("通过", response.text)

        empty_client = make_client(make_ui())
        empty = empty_client.get(
            "/ui/evidence",
            headers=cookie_header(web.SESSION_COOKIE_NAME, token),
        )
        self.assertEqual(empty.status_code, 200)
        self.assertIn("暂无证据记录。", empty.text)

    def test_config_and_evidence_readers_remain_supported(self) -> None:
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
        self.assertIn("custom/check", config_response.text)
        self.assertEqual(evidence_response.status_code, 200)
        self.assertIn(DIGEST, evidence_response.text)

    def test_dashboard_rejects_mismatched_provider_claims(self) -> None:
        def provider(session: object) -> dict[str, object]:
            return {"tenant_id": OTHER_TENANT, "repo": REPO}

        ui = make_ui(data_provider=provider)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)

        response = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, token)
        )

        self.assertEqual(response.status_code, 500)
        self.assertTrue(is_html(response))
        self.assertIn("Reference: internal_error", response.text)
        self.assertNotIn(OTHER_TENANT, response.text)

    def test_logout_requires_csrf_and_clears_the_session_cookie(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        start = client.get("/ui/login/start", follow_redirects=False)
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
        csrf = form_csrf(dashboard.text)

        missing_origin = client.post("/ui/logout")
        self.assertEqual(missing_origin.status_code, 403)
        self.assertIn("Reference: origin_rejected", missing_origin.text)

        cross_origin = client.post(
            "/ui/logout", headers={"Origin": CROSS_ORIGIN}
        )
        self.assertEqual(cross_origin.status_code, 403)
        self.assertIn("Reference: origin_rejected", cross_origin.text)

        cross_referer = client.post(
            "/ui/logout", headers={"Referer": CROSS_ORIGIN + "/ui/"}
        )
        self.assertEqual(cross_referer.status_code, 403)
        self.assertIn("Reference: origin_rejected", cross_referer.text)

        missing = client.post(
            "/ui/logout", headers={"Origin": SAME_ORIGIN}
        )
        self.assertEqual(missing.status_code, 403)
        self.assertIn("Reference: csrf_invalid", missing.text)
        wrong = client.post(
            "/ui/logout",
            headers={"Origin": SAME_ORIGIN, web.CSRF_HEADER_NAME: "wrong"},
        )
        self.assertEqual(wrong.status_code, 403)
        self.assertIn("Reference: csrf_invalid", wrong.text)

        logout = client.post(
            "/ui/logout",
            headers={
                "Origin": SAME_ORIGIN,
                web.CSRF_HEADER_NAME: csrf,
            },
            follow_redirects=False,
        )
        self.assertEqual(logout.status_code, 303)
        self.assertEqual(logout.headers["location"], web.LOGIN_PATH)
        self.assertIn("cookies", logout.headers["clear-site-data"])
        cleared = [
            header
            for header in set_cookies(logout)
            if cookie_parts(header)[0] == web.SESSION_COOKIE_NAME
        ]
        self.assertTrue(cleared)
        self.assertIn("max-age=0", cleared[0].lower())
        self.assertEqual(client.get("/ui/").status_code, 401)

    def test_logout_accepts_html_form_csrf(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        csrf = ui.csrf_token(token)

        response = client.post(
            "/ui/logout",
            data={"csrf_token": csrf},
            headers={
                **cookie_header(web.SESSION_COOKIE_NAME, token),
                "Origin": SAME_ORIGIN,
            },
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], web.LOGIN_PATH)

    def test_ui_responses_do_not_render_secrets_or_paths(self) -> None:
        def provider(session: object) -> dict[str, object]:
            return {
                "tenant_id": TENANT,
                "repo": REPO,
                "reviewer_status": "approved",
                "grant_status": "granted",
                "verification_status": "verified",
                "evidence": [
                    {
                        "title": PRIVATE_PATH,
                        "href": "file://" + PRIVATE_PATH,
                        "status": "pass",
                        "digest": PRIVATE_PATH,
                    },
                    {
                        "title": OTHER_PATH,
                        "href": OTHER_PATH,
                        "status": "pass",
                    },
                    {
                        "title": "Gate run",
                        "href": EVIDENCE_URL,
                        "status": "pass",
                        "digest": DIGEST,
                    },
                ],
                "config": {
                    "client_secret": CLIENT_SECRET,
                    "state_secret": STATE_SECRET,
                    "note": PRIVATE_PATH,
                    "check_name": "custom/check",
                },
            }

        ui = make_ui(data_provider=provider, exchange=FakeExchange())
        client = make_client(ui)
        login = client.get("/ui/login", follow_redirects=False)
        start = client.get("/ui/login/start", follow_redirects=False)
        state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
        state_cookie = cookie_named(start, web.STATE_COOKIE_NAME)
        callback = client.get(
            "/ui/callback",
            params={"code": CODE, "state": state},
            headers=cookie_header(
                web.STATE_COOKIE_NAME, state_cookie or ""
            ),
            follow_redirects=False,
        )
        token = cookie_named(callback, web.SESSION_COOKIE_NAME) or ""
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)
        responses = [
            login,
            callback,
            client.get("/ui/", headers=headers),
            client.get("/ui/config", headers=headers),
            client.get("/ui/evidence", headers=headers),
            client.get(
                "/ui/callback?error=access_denied",
                follow_redirects=False,
            ),
            client.get("/ui/"),
        ]

        for response in responses:
            rendered = response.text + "\n" + "\n".join(
                f"{key}: {value}"
                for key, value in response.headers.items()
                if key.casefold() != "set-cookie"
            )
            for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET, CODE):
                self.assertNotIn(secret, rendered)
            self.assertNotIn(token, rendered)
            for marker in (PRIVATE_PATH, OTHER_PATH, "file:", "/home/", "/srv/"):
                self.assertNotIn(marker, rendered)
        self.assertIn("Gate run", responses[4].text)
        self.assertIn(EVIDENCE_URL, responses[4].text)
        self.assertIn("检查名称", responses[3].text)
        self.assertNotIn("client_secret", responses[3].text)
        self.assertIn("[redacted]", responses[4].text)

    def test_dynamic_values_are_html_escaped(self) -> None:
        def provider(session: object) -> dict[str, object]:
            return {
                "tenant_id": TENANT,
                "repo": REPO,
                "reviewer_status": '<script>alert("x")</script>',
                "evidence": [
                    {
                        "title": "<img src=x onerror=alert(1)>",
                        "href": "https://evidence.example.test/run?a=1&b=2",
                        "status": "<b>pass</b>",
                        "digest": DIGEST,
                    }
                ],
            }

        ui = make_ui(data_provider=provider)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)

        for path in ("/ui/", "/ui/evidence"):
            response = client.get(path, headers=headers)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("<script>", response.text)
            self.assertIn("&lt;script&gt;", response.text)
            self.assertNotIn("<img", response.text)
            self.assertIn("&lt;img", response.text)
            self.assertIn("&amp;b=2", response.text)

    def test_stylesheet_is_served_without_secrets(self) -> None:
        client = make_client(make_ui())

        response = client.get(web_assets.STYLESHEET_PATH)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/css"))
        self.assertEqual(response.headers["cache-control"], "public, max-age=300")
        self.assertIn("body", response.text)
        for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET):
            self.assertNotIn(secret, response.text)
        self.assertIn(
            "style-src 'self'", response.headers["content-security-policy"]
        )


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class PublicationViewTests(unittest.TestCase):
    def headers(self, ui: web.RemoteUI) -> tuple[str, dict[str, str]]:
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        return token, cookie_header(web.SESSION_COOKIE_NAME, token)

    def test_publication_page_shows_requests_outcome_and_decisions(
        self,
    ) -> None:
        ui = make_ui(data_provider=sample_publication_provider)
        client = make_client(ui)
        token, headers = self.headers(ui)

        response = client.get("/ui/publication", headers=headers)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(is_html(response))
        for marker in (
            "发布请求",
            "delivery-1",
            "待处理",
            "成功",
            "change-harness/verdict",
            EVIDENCE_DIGEST,
            PERMIT_DIGEST,
            "发布状态",
            "通过",
            "门禁证据已验证",
            OPERATOR,
            "只读发布与证据视图",
            'href="/ui/publication" aria-current="page"',
        ):
            self.assertIn(marker, response.text)
        self.assertNotIn("暂无发布方结果。", response.text)
        self.assertNotIn(token, response.text)
        for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET):
            self.assertNotIn(secret, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_publication_empty_state_and_read_only_api(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        token, headers = self.headers(ui)

        page = client.get("/ui/publication", headers=headers)
        api = client.get("/ui/api/publication", headers=headers)

        self.assertEqual(page.status_code, 200)
        for marker in (
            "暂无发布请求。",
            "暂无发布方结果。",
            "暂无证据或许可摘要。",
            "暂无最近裁决。",
        ):
            self.assertIn(marker, page.text)

        self.assertEqual(api.status_code, 200)
        payload = json.loads(api.text)
        self.assertTrue(payload["read_only"])
        self.assertFalse(payload["authorizes_merge"])
        self.assertEqual(payload["merge"], "not_performed")
        self.assertIsNone(payload["publication"])
        self.assertEqual(payload["publications"], [])
        self.assertIsNone(payload["publisher"])
        self.assertEqual(payload["digests"], {"evidence": "", "permit": ""})
        self.assertEqual(payload["decisions"], [])
        self.assertEqual(payload["audit"], [])
        self.assertNotIn(token, api.text)
        self.assertEqual(api.headers["cache-control"], "no-store")

    def test_injected_publication_provider_and_individual_readers(
        self,
    ) -> None:
        fake = FakePublicationStore()
        provider_ui = make_ui(publication_provider=fake)
        provider_client = make_client(provider_ui)
        _, provider_headers = self.headers(provider_ui)

        response = provider_client.get(
            "/ui/publication", headers=provider_headers
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("delivery-1", response.text)
        self.assertEqual(
            sorted(fake.calls), ["decisions", "publication", "publisher"]
        )

        readers_ui = make_ui(
            publication_reader=lambda session: {
                "publications": sample_publication_provider(session)[
                    "publications"
                ]
            },
            publisher_reader=lambda session: sample_publication_provider(
                session
            )["publisher"],
            decision_reader=lambda session: sample_publication_provider(
                session
            )["decisions"],
        )
        readers_client = make_client(readers_ui)
        _, readers_headers = self.headers(readers_ui)

        readers_response = readers_client.get(
            "/ui/publication", headers=readers_headers
        )

        self.assertEqual(readers_response.status_code, 200)
        self.assertIn("delivery-1", readers_response.text)
        self.assertIn(PERMIT_DIGEST, readers_response.text)
        self.assertIn("发布状态", readers_response.text)

    def test_publication_api_returns_allowlisted_json_and_aliases(
        self,
    ) -> None:
        ui = make_ui(data_provider=sample_publication_provider)
        client = make_client(ui)
        token, headers = self.headers(ui)

        response = client.get("/ui/api/publication", headers=headers)
        alias = client.get("/ui/api/publications", headers=headers)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(alias.status_code, 200)
        self.assertTrue(
            response.headers["content-type"].startswith("application/json")
        )
        payload = json.loads(response.text)
        self.assertEqual(payload["tenant_id"], TENANT)
        self.assertEqual(payload["repository"], REPO)
        self.assertEqual(payload["publication"]["delivery_id"], "delivery-1")
        self.assertEqual(payload["publication"]["state"], "pending")
        self.assertEqual(
            payload["digests"],
            {"evidence": EVIDENCE_DIGEST, "permit": PERMIT_DIGEST},
        )
        self.assertEqual(payload["publisher"]["status"], "success")
        self.assertEqual(payload["decisions"][0]["verdict"], "pass")
        self.assertEqual(json.loads(alias.text)["publication"], payload["publication"])
        rendered = response.text + "\n" + "\n".join(
            f"{key}: {value}"
            for key, value in response.headers.items()
            if key.casefold() != "set-cookie"
        )
        for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET, token):
            self.assertNotIn(secret, rendered)
        self.assertNotIn(PRIVATE_PATH, rendered)
        self.assertNotIn("raw_body", rendered)
        self.assertNotIn("private_key", rendered)

    def test_publication_api_requires_a_bound_session(self) -> None:
        ui = make_ui(data_provider=sample_publication_provider)
        client = make_client(ui)
        _, headers = self.headers(ui)

        missing = client.get("/ui/api/publication")
        other = ui.oauth.issue_session(OPERATOR, OTHER_TENANT)
        forbidden = client.get(
            "/ui/api/publication",
            headers=cookie_header(web.SESSION_COOKIE_NAME, other),
        )
        query = client.get(
            "/ui/api/publication",
            params={"tenant": OTHER_TENANT},
            headers=headers,
        )

        self.assertEqual(missing.status_code, 401)
        self.assertEqual(json.loads(missing.text)["error"]["code"], "unauthenticated")
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(json.loads(forbidden.text)["error"]["code"], "tenant_denied")
        self.assertEqual(query.status_code, 403)

    def test_publication_failures_are_generic_and_fail_closed(self) -> None:
        def broken(session: object) -> object:
            raise RuntimeError("provider secret detail")

        broken_ui = make_ui(publication_reader=broken)
        broken_client = make_client(broken_ui)
        _, broken_headers = self.headers(broken_ui)

        page = broken_client.get("/ui/publication", headers=broken_headers)
        api = broken_client.get("/ui/api/publication", headers=broken_headers)

        self.assertEqual(page.status_code, 500)
        self.assertIn("Reference: internal_error", page.text)
        self.assertNotIn("provider secret detail", page.text)
        self.assertEqual(api.status_code, 500)
        self.assertEqual(json.loads(api.text)["error"]["code"], "internal_error")
        self.assertNotIn("provider secret detail", api.text)

        def other_scope(session: object) -> object:
            return {"tenant_id": OTHER_TENANT, "repo": REPO}

        mismatch_ui = make_ui(publication_reader=other_scope)
        mismatch_client = make_client(mismatch_ui)
        _, mismatch_headers = self.headers(mismatch_ui)
        mismatch = mismatch_client.get(
            "/ui/publication", headers=mismatch_headers
        )
        self.assertEqual(mismatch.status_code, 500)
        self.assertIn("Reference: internal_error", mismatch.text)
        self.assertNotIn(OTHER_TENANT, mismatch.text)

        class BrokenStore:
            def publication(self, session: object) -> object:
                raise store_module.StoreError("store detail")

            def publisher_outcome(self, session: object) -> object:
                raise store_module.StoreError("store detail")

            def decisions(self, session: object) -> object:
                raise store_module.StoreError("store detail")

        store_ui = make_ui(publication_provider=BrokenStore())
        store_client = make_client(store_ui)
        _, store_headers = self.headers(store_ui)
        store_page = store_client.get("/ui/publication", headers=store_headers)
        store_api = store_client.get("/ui/api/publication", headers=store_headers)
        self.assertEqual(store_page.status_code, 503)
        self.assertIn("Reference: store_unavailable", store_page.text)
        self.assertEqual(store_api.status_code, 503)
        self.assertEqual(
            json.loads(store_api.text)["error"]["code"], "store_unavailable"
        )
        self.assertNotIn("store detail", store_page.text)
        self.assertNotIn("store detail", store_api.text)

    def test_publication_values_are_escaped_and_redacted(self) -> None:
        def provider(session: object) -> dict[str, object]:
            return {
                "tenant_id": TENANT,
                "repo": REPO,
                "publication": {
                    "delivery_id": "<script>alert(1)</script>",
                    "state": "pending",
                    "evidence_digest": PRIVATE_PATH,
                    "permit_digest": PERMIT_DIGEST,
                    "token": "github-access-token-canary",
                    "raw_body": '{"secret":"raw-webhook-body"}',
                    "private_key": "-----BEGIN PRIVATE KEY-----canary",
                },
                "publisher": {
                    "published": False,
                    "status": "blocking",
                    "reasons": [
                        "token ghp_" + "a" * 20,
                        "path " + PRIVATE_PATH,
                    ],
                    "private_key": "-----BEGIN PRIVATE KEY-----canary",
                },
                "decisions": [
                    {
                        "seq": "7",
                        "action": "verify",
                        "verdict": "<b>pass</b>",
                        "target": PRIVATE_PATH,
                        "reasons": ["<img src=x onerror=alert(1)>"],
                    }
                ],
            }

        ui = make_ui(publication_reader=provider)
        client = make_client(ui)
        token, headers = self.headers(ui)

        page = client.get("/ui/publication", headers=headers)
        api = client.get("/ui/api/publication", headers=headers)

        self.assertEqual(page.status_code, 200)
        self.assertNotIn("<script>", page.text)
        self.assertIn("&lt;script&gt;", page.text)
        self.assertNotIn("<img", page.text)
        self.assertIn("&lt;img", page.text)
        self.assertIn("[redacted]", page.text)
        self.assertNotIn(PRIVATE_PATH, page.text)
        self.assertNotIn("ghp_", page.text)
        self.assertNotIn("BEGIN PRIVATE KEY", page.text)
        self.assertNotIn("raw_body", page.text)
        self.assertNotIn("github-access-token-canary", page.text)
        self.assertNotIn(token, page.text)

        self.assertEqual(api.status_code, 200)
        self.assertNotIn(PRIVATE_PATH, api.text)
        self.assertNotIn("ghp_", api.text)
        self.assertNotIn("BEGIN PRIVATE KEY", api.text)
        self.assertNotIn("raw_body", api.text)
        self.assertNotIn("github-access-token-canary", api.text)

    def test_async_publication_reader_is_supported(self) -> None:
        async def reader(session: object) -> object:
            return sample_publication_provider(session)

        ui = make_ui(publication_reader=reader)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        session = ui.oauth.verify_session(token)

        view = asyncio.run(ui.publication_view(session))

        self.assertEqual(view.latest.delivery_id, "delivery-1")
        self.assertEqual(view.outcome.status, "success")
        self.assertEqual(view.evidence_digest, EVIDENCE_DIGEST)
        self.assertEqual(view.permit_digest, PERMIT_DIGEST)


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class OriginAndRevocationRouteTests(unittest.TestCase):
    def test_origin_and_referer_are_enforced_for_state_changes(self) -> None:
        ui = make_ui()
        client = make_client(ui)

        def session() -> tuple[str, str]:
            token = ui.oauth.issue_session(OPERATOR, TENANT)
            return token, ui.csrf_token(token)

        token, csrf = session()
        cookies = cookie_header(web.SESSION_COOKIE_NAME, token)
        missing = client.post("/ui/logout", headers=cookies)
        self.assertEqual(missing.status_code, 403)
        self.assertIn("Reference: origin_rejected", missing.text)

        cross = client.post(
            "/ui/logout",
            headers={**cookies, "Origin": CROSS_ORIGIN},
        )
        self.assertEqual(cross.status_code, 403)
        self.assertIn("Reference: origin_rejected", cross.text)

        referer = client.post(
            "/ui/logout",
            headers={**cookies, "Referer": CROSS_ORIGIN + "/ui/"},
        )
        self.assertEqual(referer.status_code, 403)
        self.assertIn("Reference: origin_rejected", referer.text)

        same_referer = client.post(
            "/ui/logout",
            headers={
                **cookies,
                "Referer": SAME_ORIGIN + "/ui/",
                web.CSRF_HEADER_NAME: csrf,
            },
            follow_redirects=False,
        )
        self.assertEqual(same_referer.status_code, 303)

        token, csrf = session()
        configured = client.post(
            "/ui/logout",
            headers={
                **cookie_header(web.SESSION_COOKIE_NAME, token),
                "Origin": "https://control-plane.example.test",
                web.CSRF_HEADER_NAME: csrf,
            },
            follow_redirects=False,
        )
        self.assertEqual(configured.status_code, 303)

    def test_missing_csrf_is_rejected_from_an_allowed_origin(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)

        response = client.post(
            "/ui/logout",
            headers={
                **cookie_header(web.SESSION_COOKIE_NAME, token),
                "Origin": SAME_ORIGIN,
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertIn("Reference: csrf_invalid", response.text)
        ui.oauth.verify_session(token, now=NOW)

    def test_callback_rejects_a_cross_origin_fetch(self) -> None:
        client = make_client(make_ui())
        start = client.get("/ui/login/start", follow_redirects=False)
        state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
        state_cookie = cookie_named(start, web.STATE_COOKIE_NAME) or ""

        response = client.get(
            "/ui/callback",
            params={"code": CODE, "state": state},
            headers={
                "Cookie": f"{web.STATE_COOKIE_NAME}={state_cookie}",
                "Origin": CROSS_ORIGIN,
            },
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 403)
        self.assertIn("Reference: origin_rejected", response.text)

    def test_logout_store_failure_is_a_generic_503(self) -> None:
        store = make_store(self)
        ui = make_ui(store=store)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        csrf = ui.csrf_token(token)
        path = store.path
        store.close()

        response = client.post(
            "/ui/logout",
            headers={
                **cookie_header(web.SESSION_COOKIE_NAME, token),
                "Origin": SAME_ORIGIN,
                web.CSRF_HEADER_NAME: csrf,
            },
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 503)
        self.assertIn("Reference: store_unavailable", response.text)
        self.assertNotIn(path, response.text)
        self.assertNotIn(token, response.text)

    def test_ui_rotation_rejects_a_replayed_token(self) -> None:
        ui = make_ui()
        token = ui.oauth.issue_session(OPERATOR, TENANT)

        session, replacement = ui.rotate_session(token)

        self.assertEqual(session.operator_id, OPERATOR)
        self.assertNotEqual(replacement, token)
        self.assertEqual(ui.authenticate(replacement).operator_id, OPERATOR)
        with self.assertRaises(auth.SessionRevokedError):
            ui.authenticate(token)

    def test_login_start_rejects_a_cross_origin_request(self) -> None:
        client = make_client(make_ui())

        rejected = client.get(
            "/ui/login/start",
            headers={"Origin": CROSS_ORIGIN},
            follow_redirects=False,
        )
        allowed = client.get(
            "/ui/login/start",
            headers={"Origin": SAME_ORIGIN},
            follow_redirects=False,
        )

        self.assertEqual(rejected.status_code, 403)
        self.assertIn("Reference: origin_rejected", rejected.text)
        self.assertEqual(allowed.status_code, 303)

    def test_login_rotates_the_previous_session_cookie(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        previous = ui.oauth.issue_session(OPERATOR, TENANT)
        start = client.get("/ui/login/start", follow_redirects=False)
        state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
        state_cookie = cookie_named(start, web.STATE_COOKIE_NAME) or ""

        response = client.get(
            "/ui/callback",
            params={"code": CODE, "state": state},
            headers={
                "Cookie": (
                    f"{web.SESSION_COOKIE_NAME}={previous}; "
                    f"{web.STATE_COOKIE_NAME}={state_cookie}"
                )
            },
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        replacement = cookie_named(response, web.SESSION_COOKIE_NAME) or ""
        self.assertTrue(replacement)
        self.assertNotEqual(replacement, previous)
        with self.assertRaises(auth.SessionRevokedError):
            ui.oauth.verify_session(previous, now=NOW)
        self.assertEqual(
            ui.oauth.verify_session(replacement, now=NOW).operator_id,
            OPERATOR,
        )

    def test_logout_all_revokes_every_operator_session(self) -> None:
        store = make_store(self)
        ui = make_ui(store=store)
        client = make_client(ui)
        first = ui.oauth.issue_session(OPERATOR, TENANT)
        second = ui.oauth.issue_session(OPERATOR, TENANT)
        other = ui.oauth.issue_session(OTHER_OPERATOR, TENANT)
        csrf = ui.csrf_token(first)

        response = client.post(
            "/ui/logout/all",
            headers={
                **cookie_header(web.SESSION_COOKIE_NAME, first),
                "Origin": SAME_ORIGIN,
                web.CSRF_HEADER_NAME: csrf,
            },
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], web.LOGIN_PATH)
        self.assertIn("cookies", response.headers["clear-site-data"])
        for token in (first, second):
            with self.assertRaises(auth.SessionRevokedError):
                ui.oauth.verify_session(token, now=NOW)
        self.assertEqual(
            ui.oauth.verify_session(other, now=NOW).operator_id,
            OTHER_OPERATOR,
        )

    def test_security_headers_cover_csp_transport_and_isolation(self) -> None:
        client = make_client(make_ui())

        response = client.get("/ui/login")

        self.assertIn(
            "script-src 'none'", response.headers["content-security-policy"]
        )
        self.assertIn(
            "object-src 'none'", response.headers["content-security-policy"]
        )
        self.assertIn(
            "frame-ancestors 'none'",
            response.headers["content-security-policy"],
        )
        self.assertEqual(
            response.headers["cross-origin-opener-policy"], "same-origin"
        )
        self.assertEqual(
            response.headers["cross-origin-resource-policy"], "same-origin"
        )
        self.assertIn(
            "max-age=", response.headers["strict-transport-security"]
        )
        self.assertEqual(
            response.headers["x-content-type-options"], "nosniff"
        )
        self.assertIn(
            "camera=()", response.headers["permissions-policy"]
        )


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class StoreBackedPageTests(unittest.TestCase):
    def session_headers(self, ui: web.RemoteUI) -> tuple[str, dict[str, str]]:
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        return token, cookie_header(web.SESSION_COOKIE_NAME, token)

    def test_pages_read_persisted_store_data_and_audit(self) -> None:
        store = make_store(self)
        store.bind_repo(TENANT, "github", REPO, default_branch="main")
        store.save_config_snapshot(
            TENANT,
            {
                "check_name": "custom/check",
                "reviewer_status": "approved",
                "grant_status": "granted",
                "verification_status": "verified",
            },
        )
        store.save_evidence(
            TENANT,
            DIGEST,
            subject={
                "title": "Gate run",
                "status": "pass",
                "href": EVIDENCE_URL,
            },
            provider="github",
            repo_id=REPO,
            object_uri="tenants/one/evidence/" + DIGEST,
            expires_at="2099-01-01T00:00:00Z",
            created_at="2026-12-11T08:00:00Z",
        )
        event = store.append_audit(
            TENANT, OPERATOR, "login", REPO, "success"
        )
        ui = make_ui(store=store)
        client = make_client(ui)
        token, headers = self.session_headers(ui)

        dashboard = client.get("/ui/", headers=headers)
        config = client.get("/ui/config", headers=headers)
        evidence = client.get("/ui/evidence", headers=headers)
        audit = client.get("/ui/audit", headers=headers)

        for response in (dashboard, config, evidence, audit):
            self.assertEqual(response.status_code, 200)
            self.assertTrue(is_html(response))
            self.assertNotIn(token, response.text)
            for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET):
                self.assertNotIn(secret, response.text)
        for marker in (TENANT, REPO, OPERATOR, "已批准", "已授权",
                       "已验证", "保护已生效", "Gate run", EVIDENCE_URL,
                       DIGEST):
            self.assertIn(marker, dashboard.text)
        self.assertIn("custom/check", config.text)
        self.assertIn("Gate run", evidence.text)
        self.assertIn("通过", evidence.text)
        self.assertIn(DIGEST, evidence.text)
        self.assertIn("登录", audit.text)
        self.assertIn(OPERATOR, audit.text)
        self.assertIn("成功", audit.text)
        self.assertIn(event.digest, audit.text)
        self.assertIn('href="/ui/audit"', dashboard.text)
        self.assertEqual(dashboard.headers["cache-control"], "no-store")

    def test_store_expired_evidence_is_blocked(self) -> None:
        store = make_store(self)
        store.bind_repo(TENANT, "github", REPO, default_branch="main")
        store.save_config_snapshot(
            TENANT,
            {
                "reviewer_status": "approved",
                "grant_status": "granted",
                "verification_status": "verified",
            },
        )
        store.save_evidence(
            TENANT,
            DIGEST,
            subject={
                "title": "Expired gate run",
                "status": "pass",
                "fresh": True,
                "href": EVIDENCE_URL,
            },
            provider="github",
            repo_id=REPO,
            object_uri="tenants/one/evidence/" + DIGEST,
            expires_at="2000-01-01T00:00:00Z",
            created_at="1999-12-31T23:00:00Z",
        )
        ui = make_ui(store=store)
        client = make_client(ui)
        _, headers = self.session_headers(ui)

        response = client.get("/ui/", headers=headers)

        self.assertEqual(response.status_code, 200)
        self.assertIn("需要处理", response.text)
        self.assertNotIn('status-pill ok">保护已生效', response.text)

    def test_store_stale_claim_overrides_future_expiry(self) -> None:
        store = make_store(self)
        store.bind_repo(TENANT, "github", REPO, default_branch="main")
        store.save_config_snapshot(
            TENANT,
            {
                "reviewer_status": "approved",
                "grant_status": "granted",
                "verification_status": "verified",
            },
        )
        store.save_evidence(
            TENANT,
            DIGEST,
            subject={
                "title": "Stale claim",
                "status": "pass",
                "fresh": False,
                "href": EVIDENCE_URL,
            },
            provider="github",
            repo_id=REPO,
            object_uri="tenants/one/evidence/" + DIGEST,
            expires_at="2099-01-01T00:00:00Z",
            created_at="2026-12-11T08:00:00Z",
        )
        ui = make_ui(store=store)
        client = make_client(ui)
        _, headers = self.session_headers(ui)

        response = client.get("/ui/", headers=headers)

        self.assertEqual(response.status_code, 200)
        self.assertIn("需要处理", response.text)
        self.assertNotIn('status-pill ok">保护已生效', response.text)

    def test_pages_expose_skip_link_focus_and_current_nav(self) -> None:
        store = make_store(self)
        store.bind_repo(TENANT, "github", REPO, default_branch="main")
        ui = make_ui(store=store)
        client = make_client(ui)
        _, headers = self.session_headers(ui)

        dashboard = client.get("/ui/", headers=headers)
        config = client.get("/ui/config", headers=headers)
        evidence = client.get("/ui/evidence", headers=headers)
        css = client.get("/ui/assets/app.css")

        for response in (dashboard, config, evidence):
            self.assertIn('class="skip-link" href="#main"', response.text)
            self.assertIn('id="main" tabindex="-1"', response.text)
        self.assertIn('aria-current="page"', dashboard.text)
        self.assertIn('href="/ui/config" aria-current="page"', config.text)
        self.assertIn('href="/ui/evidence" aria-current="page"', evidence.text)
        self.assertEqual(css.status_code, 200)
        self.assertIn(":focus-visible", css.text)
        self.assertIn(".skip-link:focus", css.text)
        self.assertIn("prefers-color-scheme: dark", css.text)
        self.assertIn("--accent:", css.text)
        self.assertIn("--surface:", css.text)
        self.assertIn("--faint-ink: #636d66;", css.text)
        self.assertIn("--muted: #626d67;", css.text)
        self.assertIn("--bg: #f7f8f5;", css.text)

    def test_store_config_and_evidence_survive_reopen(self) -> None:
        store = make_store(self)
        store.save_config_snapshot(TENANT, {"check_name": "persisted"})
        store.save_evidence(
            TENANT, DIGEST, subject={"title": "Persisted"}, repo_id=REPO
        )
        path = store.path
        root = store.root
        store.close()
        reopened = Store(path, root=root, clock=lambda: NOW)
        self.addCleanup(reopened.close)
        ui = make_ui(store=reopened)
        client = make_client(ui)
        _, headers = self.session_headers(ui)

        config = client.get("/ui/config", headers=headers)
        evidence = client.get("/ui/evidence", headers=headers)

        self.assertEqual(config.status_code, 200)
        self.assertIn("persisted", config.text)
        self.assertEqual(evidence.status_code, 200)
        self.assertIn("Persisted", evidence.text)
        self.assertIn(DIGEST, evidence.text)

    def test_store_pages_are_tenant_and_repo_isolated(self) -> None:
        store = make_store(self)
        store.save_config_snapshot(TENANT, {"check_name": "tenant-one"})
        store.save_config_snapshot(
            OTHER_TENANT, {"check_name": "tenant-two"}
        )
        store.save_evidence(
            TENANT, DIGEST, subject={"title": "allowed"}, repo_id=REPO
        )
        store.save_evidence(
            TENANT,
            OTHER_DIGEST,
            subject={"title": "other-repo"},
            repo_id=OTHER_REPO,
        )
        store.save_evidence(
            OTHER_TENANT,
            OTHER_DIGEST,
            subject={"title": "other-tenant"},
            repo_id=REPO,
        )
        store.append_audit(TENANT, "alice", "view", REPO, "success")
        store.append_audit(
            OTHER_TENANT, "bob", "view", OTHER_REPO, "success"
        )
        ui = make_ui(store=store)
        client = make_client(ui)
        _, headers = self.session_headers(ui)

        dashboard = client.get("/ui/", headers=headers)
        config = client.get("/ui/config", headers=headers)
        evidence = client.get("/ui/evidence", headers=headers)
        audit = client.get("/ui/audit", headers=headers)

        self.assertIn("allowed", evidence.text)
        self.assertIn("tenant-one", config.text)
        self.assertIn("alice", audit.text)
        for response in (dashboard, config, evidence, audit):
            self.assertEqual(response.status_code, 200)
            for marker in ("other-tenant", "other-repo", "tenant-two", "bob"):
                self.assertNotIn(marker, response.text)

        for path in ("/ui/", "/ui/config", "/ui/evidence", "/ui/audit"):
            tenant_mismatch = client.get(
                path, params={"tenant": OTHER_TENANT}, headers=headers
            )
            repo_mismatch = client.get(
                path, params={"repo": OTHER_REPO}, headers=headers
            )
            self.assertEqual(tenant_mismatch.status_code, 403)
            self.assertEqual(repo_mismatch.status_code, 403)
            self.assertIn("Reference: tenant_denied", tenant_mismatch.text)
            self.assertIn("Reference: tenant_denied", repo_mismatch.text)

        other_token = ui.oauth.issue_session(OPERATOR, OTHER_TENANT)
        other_session = client.get(
            "/ui/",
            headers=cookie_header(
                web.SESSION_COOKIE_NAME, other_token
            ),
        )
        self.assertEqual(other_session.status_code, 403)

    def test_audit_empty_and_missing_store_fallbacks(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        _, headers = self.session_headers(ui)

        audit = client.get("/ui/audit", headers=headers)
        dashboard = client.get("/ui/", headers=headers)

        self.assertEqual(audit.status_code, 200)
        self.assertIn("暂无审计事件。", audit.text)
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("暂无证据记录。", dashboard.text)

        store = make_store(self)
        store.save_config_snapshot(TENANT, {"check_name": "custom/check"})
        store_ui = make_ui(store=store)
        empty_client = make_client(store_ui)
        _, empty_headers = self.session_headers(store_ui)

        empty_config = empty_client.get("/ui/config", headers=empty_headers)
        empty_evidence = empty_client.get(
            "/ui/evidence", headers=empty_headers
        )
        empty_audit = empty_client.get("/ui/audit", headers=empty_headers)

        self.assertIn('custom/check', empty_config.text)
        self.assertIn(
            "暂无证据记录。", empty_evidence.text
        )
        self.assertIn(
            "暂无审计事件。", empty_audit.text
        )

    def test_store_unavailable_and_paths_are_not_rendered(self) -> None:
        store = make_store(self)
        store.save_config_snapshot(
            TENANT,
            {"note": PRIVATE_PATH, "secret_ref": "kms://acme/github"},
        )
        store.save_evidence(
            TENANT,
            DIGEST,
            subject={
                "title": PRIVATE_PATH,
                "status": "pass",
                "href": OTHER_PATH,
            },
            provider="github",
            repo_id=REPO,
            object_uri="tenants/one/evidence/" + DIGEST,
        )
        store.append_audit(TENANT, "alice", "view", PRIVATE_PATH, "success")
        path = store.path
        ui = make_ui(store=store)
        client = make_client(ui)
        token, headers = self.session_headers(ui)

        responses = [
            client.get("/ui/", headers=headers),
            client.get("/ui/config", headers=headers),
            client.get("/ui/evidence", headers=headers),
            client.get("/ui/audit", headers=headers),
        ]
        for response in responses:
            rendered = response.text + "\n" + "\n".join(
                f"{key}: {value}"
                for key, value in response.headers.items()
                if key.casefold() != "set-cookie"
            )
            for marker in (PRIVATE_PATH, OTHER_PATH, "file:", "/home/",
                           "/srv/", path, "control-plane.sqlite"):
                self.assertNotIn(marker, rendered)
            for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET,
                           token):
                self.assertNotIn(secret, rendered)
        self.assertIn("[redacted]", responses[2].text)

        store.close()
        for page in ("/ui/", "/ui/config", "/ui/evidence", "/ui/audit"):
            failed = client.get(page, headers=headers)
            self.assertEqual(failed.status_code, 503)
            self.assertIn("Reference: store_unavailable", failed.text)
            self.assertNotIn(path, failed.text)
            self.assertNotIn("control-plane.sqlite", failed.text)

    def test_store_provider_rejects_cross_tenant_claims(self) -> None:
        store = make_store(self)
        provider = store_module.StoreViewProvider(store, TENANT, REPO)

        with self.assertRaises(store_module.StoreMismatchError):
            provider.snapshot({"tenant_id": OTHER_TENANT})
        with self.assertRaises(store_module.StoreMismatchError):
            provider.evidence(
                {"tenant_id": TENANT, "repo": OTHER_REPO}
            )


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class LiveOAuthWiringTests(unittest.TestCase):
    def make_app(
        self,
        store: object,
        transport: object,
        *,
        clock: object = None,
    ) -> object:
        environment = {
            **_BOOTSTRAP_ENV,
            "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_SECRET": CLIENT_SECRET,
            "CHANGE_HARNESS_REMOTE_UI": "0",
        }
        with patch.dict(os.environ, environment, clear=False):
            return app_module.create_app(
                make_settings(),
                store=store,
                transport=transport,
                clock=(lambda: NOW) if clock is None else clock,  # type: ignore[arg-type]
            )

    def start(self, client: object) -> tuple[str, str]:
        response = client.get(  # type: ignore[attr-defined]
            "/ui/login/start", follow_redirects=False
        )
        self.assertEqual(response.status_code, 303)
        state = parse_qs(urlsplit(response.headers["location"]).query)["state"][0]
        state_cookie = cookie_named(response, web.STATE_COOKIE_NAME)
        self.assertIsNotNone(state_cookie)
        return state, state_cookie or ""

    def callback(self, client: object, state: str, state_cookie: str) -> object:
        return client.get(  # type: ignore[attr-defined]
            "/ui/callback",
            params={"code": CODE, "state": state},
            headers=cookie_header(web.STATE_COOKIE_NAME, state_cookie),
            follow_redirects=False,
        )

    def test_live_exchange_persists_session_and_logout_revokes_it(self) -> None:
        store = make_store(self)
        fake = FakeOAuthTransport(
            token_response(), user_response(), repo_response()
        )
        app = self.make_app(store, fake)
        ui = app.state.ui
        self.assertIsInstance(ui.oauth, oauth_module.GitHubOAuthAdapter)
        client = TestClient(app, base_url="https://testserver")
        state, state_cookie = self.start(client)

        login = self.callback(client, state, state_cookie)

        self.assertEqual(login.status_code, 303)
        token = cookie_named(login, web.SESSION_COOKIE_NAME) or ""
        self.assertTrue(token)
        self.assertEqual(
            [call["method"] for call in fake.calls], ["POST", "GET", "GET"]
        )
        self.assertEqual(fake.calls[0]["url"], auth.GITHUB_TOKEN_ENDPOINT)
        self.assertIn(b"code_verifier=", fake.calls[0]["body"])
        self.assertEqual(fake.calls[1]["url"], auth.GITHUB_API_BASE + "/user")
        self.assertIn(REPO, fake.calls[2]["url"])
        self.assertNotIn(str(store.path), login.text)
        dashboard = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, token)
        )
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(OPERATOR, dashboard.text)
        self.assertNotIn(token, dashboard.text)

        path = store.path
        root = store.root
        store.close()
        reopened = Store(path, root=root, clock=lambda: NOW)
        self.addCleanup(reopened.close)
        restarted = self.make_app(reopened, FakeOAuthTransport())
        restarted_client = TestClient(restarted, base_url="https://testserver")
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)
        persisted = restarted_client.get("/ui/", headers=headers)
        self.assertEqual(persisted.status_code, 200)
        csrf = form_csrf(persisted.text)

        logout = restarted_client.post(
            "/ui/logout",
            headers={
                **headers,
                "Origin": SAME_ORIGIN,
                web.CSRF_HEADER_NAME: csrf,
            },
            follow_redirects=False,
        )

        self.assertEqual(logout.status_code, 303)
        record = reopened.get_session_record(token)
        self.assertIsNotNone(record)
        self.assertIsNotNone(record.revoked_at)
        revoked = restarted_client.get("/ui/", headers=headers)
        self.assertEqual(revoked.status_code, 401)
        self.assertIn("Reference: unauthenticated", revoked.text)
        self.assertNotIn(token, revoked.text)

    def test_live_state_expiry_and_replay_fail_closed_without_exchange(self) -> None:
        now = [NOW]
        store = make_store(self)
        fake = FakeOAuthTransport(
            token_response(), user_response(), repo_response()
        )
        app = self.make_app(store, fake, clock=lambda: now[0])
        client = TestClient(app, base_url="https://testserver")
        state, state_cookie = self.start(client)
        now[0] = NOW + 601

        expired = self.callback(client, state, state_cookie)

        self.assertEqual(expired.status_code, 400)
        self.assertIn("Reference: state_expired", expired.text)
        self.assertEqual(fake.calls, [])

        state, state_cookie = self.start(client)
        first = self.callback(client, state, state_cookie)
        replay = self.callback(client, state, state_cookie)

        self.assertEqual(first.status_code, 303)
        self.assertEqual(replay.status_code, 400)
        self.assertIn("Reference: state_replayed", replay.text)
        self.assertEqual(len(fake.calls), 3)
        self.assertNotIn(state, replay.text)

    def test_live_transport_failure_is_generic_and_sets_no_session(self) -> None:
        store = make_store(self)
        app = self.make_app(store, FakeOAuthTransport())
        client = TestClient(app, base_url="https://testserver")
        state, state_cookie = self.start(client)

        response = self.callback(client, state, state_cookie)

        self.assertEqual(response.status_code, 502)
        self.assertIn("Reference: exchange_failed", response.text)
        self.assertIsNone(cookie_named(response, web.SESSION_COOKIE_NAME))
        for marker in (CODE, state, CLIENT_SECRET, STATE_SECRET, SESSION_SECRET):
            self.assertNotIn(marker, response.text)

    def test_live_identity_repo_mismatch_is_forbidden(self) -> None:
        store = make_store(self)
        fake = FakeOAuthTransport(
            token_response(),
            user_response(repositories=[OTHER_REPO]),
        )
        app = self.make_app(store, fake)
        client = TestClient(app, base_url="https://testserver")
        state, state_cookie = self.start(client)

        response = self.callback(client, state, state_cookie)

        self.assertEqual(response.status_code, 403)
        self.assertIn("Reference: tenant_denied", response.text)
        self.assertIsNone(cookie_named(response, web.SESSION_COOKIE_NAME))
        self.assertNotIn(OTHER_REPO, response.text)

    def test_injected_exchange_keeps_the_previous_ui_path(self) -> None:
        store = make_store(self)
        exchange = FakeExchange()
        with patch.dict(os.environ, _BOOTSTRAP_ENV, clear=False):
            ui = app_module.build_remote_ui(
                {**_BOOTSTRAP_ENV, "CHANGE_HARNESS_REMOTE_UI": "0"},
                exchange_code=exchange,
                store=store,
            )

        self.assertIsInstance(ui.oauth, auth.GitHubOAuth)
        self.assertIs(ui.exchange_code, exchange)
        client = make_client(ui)
        state, state_cookie = self.start(client)
        callback = auth.Callback(CODE, state, NOW)
        result = ui.complete_login(callback, exchange.identity)
        self.assertTrue(result.session_token)


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class AppRegistrationTests(unittest.TestCase):
    def test_app_without_ui_has_no_remote_ui_routes(self) -> None:
        with without_remote_ui_env():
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
            "/ui/login/start",
            "/ui/callback",
            "/ui/",
            "/ui/config",
            "/ui/evidence",
            "/ui/publication",
            "/ui/audit",
            "/ui/api/publication",
            "/ui/logout",
        ):
            self.assertIn(path, paths)
        self.assertNotIn("/ui/assets/app.css", paths)
        self.assertEqual(client.get("/healthz").status_code, 200)
        self.assertEqual(
            client.get("/ui/login", follow_redirects=False).status_code,
            200,
        )
        self.assertEqual(
            client.get(
                "/ui/login/start", follow_redirects=False
            ).status_code,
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

    def test_create_app_builds_store_from_environment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "store.sqlite3"
            environ = {
                **_BOOTSTRAP_ENV,
                "CHANGE_HARNESS_REMOTE_UI": "1",
                "CHANGE_HARNESS_STORE": str(path),
            }
            with patch.dict(os.environ, environ, clear=False):
                app = app_module.create_app(make_settings())

            self.assertIsInstance(app.state.store, Store)
            self.assertEqual(app.state.store.schema_version, Store.SCHEMA_VERSION)
            self.assertTrue(path.is_file())

    def test_readyz_fails_closed_when_the_store_closes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp).resolve() / "store.sqlite3")
            with patch.dict(
                os.environ,
                {**_BOOTSTRAP_ENV, "CHANGE_HARNESS_REMOTE_UI": "0"},
                clear=False,
            ):
                app = app_module.create_app(make_settings(), store=store)
            store.close()
            client = TestClient(app, base_url="https://testserver")

            response = client.get("/readyz")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"status": "not_ready"})
            metrics = client.get("/metrics")
            self.assertIn("change_harness_ready 0", metrics.text)

    def test_create_app_with_store_builds_store_backed_ui(self) -> None:
        store = make_store(self)
        store.save_config_snapshot(TENANT, {"check_name": "custom/check"})
        with patch.dict(
            os.environ,
            {**_BOOTSTRAP_ENV, "CHANGE_HARNESS_REMOTE_UI": "0"},
            clear=False,
        ):
            app = app_module.create_app(make_settings(), store=store)

        self.assertIs(app.state.store, store)
        self.assertIsInstance(app.state.ui, web.RemoteUI)
        self.assertIs(app.state.ui.store, store)
        paths = set(app.openapi()["paths"])
        self.assertIn("/ui/audit", paths)
        client = TestClient(app, base_url="https://testserver")
        token = app.state.ui.oauth.issue_session(OPERATOR, TENANT)
        response = client.get(
            "/ui/config",
            headers=cookie_header(web.SESSION_COOKIE_NAME, token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("custom/check", response.text)
        with self.assertRaises(ConfigurationError):
            app_module.create_app(make_settings(), store=object())

    def test_existing_ui_attaches_store_and_factory_conflicts(self) -> None:
        store = make_store(self)
        ui = make_ui()

        app = app_module.create_app(make_settings(), ui=ui, store=store)

        self.assertIs(ui.store, store)
        self.assertIs(app.state.ui.store, store)
        with self.assertRaises(ConfigurationError):
            app_module.create_app(
                make_settings(),
                ui=lambda: ui.router(),
                store=store,
            )

    def test_existing_ui_attaches_publication_provider(self) -> None:
        fake = FakePublicationStore()
        ui = make_ui()
        built = app_module.build_remote_ui(
            _BOOTSTRAP_ENV, publication_provider=fake
        )
        self.assertIs(
            built.publication_reader.__func__, fake.publication.__func__
        )
        self.assertIs(
            built.publisher_reader.__func__,
            fake.publisher_outcome.__func__,
        )
        self.assertIs(
            built.decision_reader.__func__, fake.decisions.__func__
        )

        app = app_module.create_app(
            make_settings(), ui=ui, publication_provider=fake
        )
        client = TestClient(app, base_url="https://testserver")
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        response = client.get(
            "/ui/publication",
            headers=cookie_header(web.SESSION_COOKIE_NAME, token),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("delivery-1", response.text)
        self.assertIs(ui.publication_reader.__func__, fake.publication.__func__)
        self.assertIs(
            ui.publisher_reader.__func__, fake.publisher_outcome.__func__
        )
        self.assertIs(ui.decision_reader.__func__, fake.decisions.__func__)
        with self.assertRaises(ConfigurationError):
            app_module.create_app(
                make_settings(),
                ui=lambda: ui.router(),
                publication_provider=fake,
            )
        with self.assertRaises(ConfigurationError):
            app_module.create_app(
                make_settings(),
                ui=make_ui(),
                publication_provider=object(),
            )

    def test_environment_flag_builds_the_ui(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store_path = Path(tmp).resolve() / "store.sqlite3"
            with patch.dict(
                os.environ,
                {
                    **_BOOTSTRAP_ENV,
                    "CHANGE_HARNESS_REMOTE_UI": "1",
                    "CHANGE_HARNESS_STORE": str(store_path),
                },
                clear=False,
            ):
                app = app_module.create_app(make_settings())
                client = TestClient(app, base_url="https://testserver")

                self.assertIsInstance(app.state.ui, web.RemoteUI)
                self.assertIsInstance(app.state.store, Store)
                self.assertIn("/ui/login", set(app.openapi()["paths"]))
                response = client.get("/ui/login", follow_redirects=False)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(is_html(response))

    def test_environment_flag_without_a_store_fails_closed(self) -> None:
        with patch.dict(
            os.environ,
            {**_BOOTSTRAP_ENV, "CHANGE_HARNESS_REMOTE_UI": "1"},
            clear=True,
        ):
            with self.assertRaises(ConfigurationError) as caught:
                app_module.create_app(make_settings())

        message = str(caught.exception)
        self.assertIn("no store is configured", message)
        for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET):
            self.assertNotIn(secret, message)
        for marker in (PRIVATE_PATH, OTHER_PATH, "file:", "/home/", "/srv/"):
            self.assertNotIn(marker, message)

    def test_environment_flag_with_an_invalid_store_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(
                os.environ,
                {
                    **_BOOTSTRAP_ENV,
                    "CHANGE_HARNESS_REMOTE_UI": "1",
                    "CHANGE_HARNESS_STORE": str(Path(tmp).resolve()),
                },
                clear=True,
            ):
                with self.assertRaises(ConfigurationError) as caught:
                    app_module.create_app(make_settings())

            message = str(caught.exception)
            self.assertIn("store path is invalid", message)
            self.assertNotIn(str(Path(tmp).resolve()), message)
            for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET):
                self.assertNotIn(secret, message)

    def test_environment_flag_can_disable_the_ui(self) -> None:
        with patch.dict(
            os.environ,
            {**_BOOTSTRAP_ENV, "CHANGE_HARNESS_REMOTE_UI": "0"},
            clear=False,
        ):
            app = app_module.create_app(make_settings())

        self.assertIsNone(app.state.ui)
        self.assertNotIn("/ui/login", set(app.openapi()["paths"]))

    def test_environment_enabled_ui_without_oauth_config_fails_closed(
        self,
    ) -> None:
        with patch.dict(
            os.environ,
            {"CHANGE_HARNESS_REMOTE_UI": "yes"},
            clear=True,
        ):
            with self.assertRaises(ConfigurationError) as caught:
                app_module.create_app(make_settings())

        message = str(caught.exception)
        for secret in (CLIENT_SECRET, STATE_SECRET, SESSION_SECRET):
            self.assertNotIn(secret, message)
        for marker in (PRIVATE_PATH, OTHER_PATH, "file:", "/home/", "/srv/"):
            self.assertNotIn(marker, message)

    def test_invalid_environment_flag_fails_closed(self) -> None:
        with patch.dict(
            os.environ,
            {**_BOOTSTRAP_ENV, "CHANGE_HARNESS_REMOTE_UI": "maybe"},
            clear=False,
        ):
            with self.assertRaises(ConfigurationError):
                app_module.create_app(make_settings())


if __name__ == "__main__":
    unittest.main()
