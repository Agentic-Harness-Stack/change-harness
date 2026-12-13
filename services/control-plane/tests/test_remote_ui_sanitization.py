from __future__ import annotations

import unittest

from test_control_plane_web import (
    DIGEST,
    EVIDENCE_URL,
    OPERATOR,
    REPO,
    TENANT,
    TEST_CLIENT_REASON,
    TestClient,
    cookie_header,
    make_client,
    make_store,
    make_ui,
    sample_publication_provider,
    web,
)

TOKEN = "ghp_" + "a" * 20


def evidence_provider(session: object) -> dict[str, object]:
    return {
        "tenant_id": TENANT,
        "repo": REPO,
        "reviewer_status": "approved",
        "grant_status": "granted",
        "verification_status": "verified",
        "evidence": [
            {
                "title": "clean",
                "href": EVIDENCE_URL,
                "status": "pass",
                "digest": DIGEST,
            }
        ],
        "config": {
            "check_name": "https://ci-user:ci-pass@ci.example.test/run",
            "trust_root": "/etc/change-harness/root.pem",
            "default_branch": "main",
            "trust_policy": "https://policy.example.test/doc?sig=SECRETSIG",
        },
    }


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class ConfigRenderingTests(unittest.TestCase):
    def test_config_rows_are_allowlisted_and_redacted(self) -> None:
        rows = dict(
            web._config_rows(
                {
                    "check_name": (
                        "https://ci-user:ci-pass@ci.example.test/run"
                        " root=/home/deploy/key.pem"
                    ),
                    "trust_root": "/etc/change-harness/root.pem",
                    "default_branch": "main",
                    "note": "deploy=/home/deploy/key.pem",
                    "client_secret": "canary-secret",
                    "unknown_key": "value",
                },
                web._safe_text,
            )
        )

        self.assertEqual(
            sorted(rows), ["check_name", "default_branch", "trust_root"]
        )
        self.assertEqual(rows["default_branch"], "main")
        for value in rows.values():
            self.assertNotIn("ci-pass", value)
            self.assertNotIn("/home/", value)
            self.assertNotIn("/etc/", value)
        self.assertIn("[redacted]", rows["check_name"])
        self.assertIn("[redacted]", rows["trust_root"])
        self.assertNotIn("client_secret", rows)
        self.assertNotIn("unknown_key", rows)

    def test_config_rows_redact_dsn_and_shell_style_paths(self) -> None:
        rows = dict(
            web._config_rows(
                {
                    "check_name": (
                        "dsn=postgres://app:dbpass@db.internal/app"
                        " env:/srv/private/run;cache,/var/cache/run"
                        ' "quoted":"/home/user/My Secrets/key"'
                    ),
                },
                web._safe_text,
            )
        )

        value = rows["check_name"]
        self.assertNotIn("app:dbpass", value)
        self.assertNotIn("/srv/", value)
        self.assertNotIn("/var/", value)
        self.assertNotIn("/home/", value)
        self.assertIn("[redacted]", value)

    def test_allowlisted_policy_url_with_signature_is_redacted(self) -> None:
        rows = dict(
            web._config_rows(
                {
                    "trust_policy": (
                        "https://policy.example.test/doc?sig=SECRETSIG"
                    )
                },
                web._safe_text,
            )
        )

        self.assertEqual(rows["trust_policy"], "[redacted]")

    def test_injected_config_pages_render_only_allowlisted_labels(self) -> None:
        ui = make_ui(data_provider=evidence_provider)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)

        expectations = {
            "/ui/config": ("检查名称", "默认分支"),
            "/ui/setup": ("检查名称", "默认分支"),
            "/ui/trust": ("信任根", "信任策略"),
        }
        for path, labels in expectations.items():
            with self.subTest(path=path):
                response = client.get(path, headers=headers)
                self.assertEqual(response.status_code, 200)
                self.assertIn("[redacted]", response.text)
                for label in labels:
                    self.assertIn(label, response.text)
                self.assertNotIn("ci-pass", response.text)
                self.assertNotIn("/etc/change-harness", response.text)
                self.assertNotIn("SECRETSIG", response.text)
                self.assertNotIn("check_name", response.text)
                self.assertNotIn("client_secret", response.text)

    def test_store_backed_config_pages_render_only_allowlisted_labels(self) -> None:
        store = make_store(self)
        store.bind_repo(TENANT, "github", REPO, default_branch="main")
        store.save_config_snapshot(
            TENANT,
            {
                "check_name": "https://ci-user:ci-pass@ci.example.test/run",
                "trust_root": "/etc/change-harness/root.pem",
                "note": "/home/deploy/private",
                "default_branch": "main",
            },
        )
        ui = make_ui(store=store)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)

        expectations = {
            "/ui/config": ("检查名称",),
            "/ui/setup": ("检查名称",),
            "/ui/trust": ("信任根",),
        }
        for path, labels in expectations.items():
            with self.subTest(path=path):
                response = client.get(path, headers=headers)
                self.assertEqual(response.status_code, 200)
                self.assertIn("[redacted]", response.text)
                for label in labels:
                    self.assertIn(label, response.text)
                self.assertNotIn("ci-pass", response.text)
                self.assertNotIn("/etc/change-harness", response.text)
                self.assertNotIn("/home/deploy", response.text)
                self.assertNotIn("check_name", response.text)
                self.assertNotIn("client_secret", response.text)


class EvidenceHrefTests(unittest.TestCase):
    def test_safe_href_rejects_secret_query_and_fragment_material(self) -> None:
        for value in (
            "https://evidence.example.test/run?access_token=canary",
            "https://evidence.example.test/run?token=canary",
            "https://evidence.example.test/run?id_token=canary",
            "https://evidence.example.test/run?refresh_token=canary",
            "https://evidence.example.test/run?signature=canary",
            "https://evidence.example.test/run?X-Amz-Signature=canary",
            "https://evidence.example.test/run?password=canary",
            "https://evidence.example.test/run?secret=canary",
            "https://evidence.example.test/run?private_key=canary",
            "https://evidence.example.test/run?api_key=canary",
            "https://evidence.example.test/run?access%5Ftoken=canary",
            "https://evidence.example.test/run#access_token=canary",
            f"https://evidence.example.test/run?q={TOKEN}",
            "https://evidence.example.test/run?q=-----BEGIN%20PRIVATE%20KEY-----",
        ):
            with self.subTest(value=value):
                self.assertIsNone(web._safe_href(value))

        self.assertEqual(
            web._safe_href("https://evidence.example.test/run?a=1&b=2"),
            "https://evidence.example.test/run?a=1&b=2",
        )
        self.assertEqual(
            web._safe_href("https://evidence.example.test/run?monkey=1"),
            "https://evidence.example.test/run?monkey=1",
        )

    @unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
    def test_evidence_pages_drop_secret_hrefs(self) -> None:
        def provider(session: object) -> dict[str, object]:
            return {
                "tenant_id": TENANT,
                "repo": REPO,
                "reviewer_status": "approved",
                "grant_status": "granted",
                "verification_status": "verified",
                "evidence": [
                    {
                        "title": "clean",
                        "href": EVIDENCE_URL,
                        "status": "pass",
                    },
                    {
                        "title": "access token",
                        "href": "https://evidence.example.test/run?access_token=canary",
                        "status": "pass",
                    },
                    {
                        "title": "signature",
                        "href": "https://evidence.example.test/run?sig=canary",
                        "status": "pass",
                    },
                    {
                        "title": "github token",
                        "href": f"https://evidence.example.test/run?q={TOKEN}",
                        "status": "pass",
                    },
                ],
            }

        ui = make_ui(data_provider=provider)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)

        for path in ("/ui/", "/ui/evidence", "/ui/trust"):
            with self.subTest(path=path):
                response = client.get(path, headers=headers)
                self.assertEqual(response.status_code, 200)
                self.assertIn(EVIDENCE_URL, response.text)
                self.assertNotIn("access_token", response.text)
                self.assertNotIn("sig=canary", response.text)
                self.assertNotIn(TOKEN, response.text)


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class ErrorLinkTests(unittest.TestCase):
    def test_tenant_denied_has_a_help_link(self) -> None:
        ui = make_ui()
        client = make_client(ui)
        other = ui.oauth.issue_session(OPERATOR, "tenant-two")

        response = client.get(
            "/ui/", headers=cookie_header(web.SESSION_COOKIE_NAME, other)
        )

        self.assertEqual(response.status_code, 403)
        self.assertIn("Reference: tenant_denied", response.text)
        self.assertIn('href="/ui/help"', response.text)
        self.assertIn("查看帮助", response.text)
        self.assertNotIn('action="/ui/', response.text)

    def test_store_unavailable_has_help_and_retry_links(self) -> None:
        store = make_store(self)
        ui = make_ui(store=store)
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)
        store.close()

        response = client.get("/ui/", headers=headers)

        self.assertEqual(response.status_code, 503)
        self.assertIn("Reference: store_unavailable", response.text)
        self.assertIn('href="/ui/help"', response.text)
        self.assertIn("查看帮助", response.text)
        self.assertIn('href="/ui/"', response.text)
        self.assertIn("重试", response.text)
        self.assertNotIn('action="/ui/', response.text)


@unittest.skipUnless(TestClient is not None, TEST_CLIENT_REASON)
class PresentationMappingTests(unittest.TestCase):
    def test_statuses_actions_timestamps_and_config_keys_are_mapped(
        self,
    ) -> None:
        def provider(session: object) -> dict[str, object]:
            return {
                **sample_publication_provider(session),
                "config": {"check_name": "custom/check"},
            }

        ui = make_ui(
            data_provider=provider,
            audit_reader=lambda session: [
                {
                    "seq": "3",
                    "timestamp": "2026-12-11T00:01:00Z",
                    "actor": OPERATOR,
                    "action": "login",
                    "target": REPO,
                    "result": "success",
                }
            ],
        )
        client = make_client(ui)
        token = ui.oauth.issue_session(OPERATOR, TENANT)
        headers = cookie_header(web.SESSION_COOKIE_NAME, token)

        dashboard = client.get("/ui/", headers=headers)
        config = client.get("/ui/config", headers=headers)
        audit = client.get("/ui/audit", headers=headers)

        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("待处理", dashboard.text)
        self.assertIn("成功", dashboard.text)
        self.assertNotIn(">pending<", dashboard.text)
        self.assertNotIn(">success<", dashboard.text)

        self.assertEqual(config.status_code, 200)
        self.assertIn("检查名称", config.text)
        self.assertNotIn("check_name", config.text)

        self.assertEqual(audit.status_code, 200)
        self.assertIn("登录", audit.text)
        self.assertIn("成功", audit.text)
        self.assertIn("2026-12-11 00:01:00 UTC", audit.text)
        self.assertNotIn(">login<", audit.text)


if __name__ == "__main__":
    unittest.main()
