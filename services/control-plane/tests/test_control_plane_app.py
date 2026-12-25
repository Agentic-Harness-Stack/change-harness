from __future__ import annotations

import hashlib
import hmac
import importlib
import json
import sys
import unittest

from service_support import REPO_ROOT as ROOT

SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

host_contract = importlib.import_module("change_harness.host_contract")
settings_module = importlib.import_module("control_plane.settings")
webhooks = importlib.import_module("control_plane.webhooks")
app_module = importlib.import_module("control_plane.app")

Settings = settings_module.Settings
ConfigurationError = settings_module.ConfigurationError
Decision = host_contract.Decision
body_digest = host_contract.body_digest

try:
    from fastapi.testclient import TestClient
except Exception as exc:
    TestClient = None  # type: ignore[assignment,misc]
    TEST_CLIENT_REASON = (
        f"FastAPI TestClient unavailable ({exc}); install "
        "change-harness-control-plane[server]"
    )
else:
    TEST_CLIENT_REASON = "FastAPI TestClient available"

SECRET = "github-webhook-secret-value"
TOKEN = "gitlab-webhook-token-value"
BASE = "a" * 40
HEAD = "b" * 40
DIGEST = "sha256:" + "d" * 64
REPO = "owner/repo"
PROJECT = "team/project"
CHANGE_ID = "I" + "3" * 40

ENV = {
    "CHANGE_HARNESS_PROVIDERS": "github,gitlab,gerrit",
    "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": SECRET,
    "CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN": TOKEN,
    "CHANGE_HARNESS_EXPECTED_REPO": REPO,
    "CHANGE_HARNESS_EXPECTED_PROJECT": PROJECT,
}


def json_body(payload: object) -> bytes:
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def github_signature(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(
        secret.encode("utf-8"), body, hashlib.sha256
    ).hexdigest()


def github_headers(
    body: bytes,
    *,
    event: str = "pull_request",
    signature: str | None = None,
) -> dict[str, str]:
    return {
        "X-Hub-Signature-256": (
            github_signature(body) if signature is None else signature
        ),
        "X-GitHub-Event": event,
    }


def pull_request_payload() -> dict[str, object]:
    return {
        "action": "opened",
        "number": 7,
        "repository": {"full_name": REPO},
        "pull_request": {
            "number": 7,
            "base": {"sha": BASE, "repo": {"full_name": REPO}},
            "head": {"sha": HEAD},
            "user": {"login": "author"},
            "labels": [{"name": "ready"}],
        },
        "sender": {"login": "author"},
    }


def merge_request_payload() -> dict[str, object]:
    return {
        "object_kind": "merge_request",
        "user": {"username": "alice"},
        "project": {"path_with_namespace": PROJECT},
        "object_attributes": {
            "iid": 42,
            "action": "open",
            "diff_refs": {
                "base_sha": BASE,
                "head_sha": HEAD,
                "start_sha": BASE,
            },
            "last_commit": {"id": HEAD},
            "labels": [],
        },
        "labels": [{"title": "ready"}],
    }


def gitlab_headers(token: str = TOKEN) -> dict[str, str]:
    return {
        "X-Gitlab-Token": token,
        "X-Gitlab-Event": "Merge Request Hook",
    }


def patchset_payload() -> dict[str, object]:
    return {
        "type": "patchset-created",
        "change": {
            "id": f"team/project~main~{CHANGE_ID}",
            "project": PROJECT,
            "branch": "main",
            "owner": {"username": "owner"},
        },
        "patchSet": {
            "number": 2,
            "revision": HEAD,
            "parents": [BASE],
            "uploader": {"email": "alice@example.com"},
        },
    }


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "providers": ("github", "gitlab", "gerrit"),
        "github_webhook_secret": SECRET,
        "gitlab_webhook_token": TOKEN,
        "expected_repo": REPO,
        "expected_project": PROJECT,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


class SettingsTests(unittest.TestCase):
    def test_missing_configuration_fails_closed(self) -> None:
        with self.assertRaises(ConfigurationError):
            Settings.from_env({})
        partial_envs = [
            {key: value for key, value in ENV.items() if key != key_to_drop}
            for key_to_drop in (
                "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET",
                "CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN",
            )
        ]
        partial_envs.append(
            {
                "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": SECRET,
                "CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN": TOKEN,
            }
        )
        for environ in partial_envs:
            with self.subTest(environ=sorted(environ)):
                with self.assertRaises(ConfigurationError):
                    Settings.from_env(environ)

    def test_reads_prefixed_environment(self) -> None:
        config = Settings.from_env(ENV)

        self.assertEqual(config.github_webhook_secret, SECRET)
        self.assertEqual(config.gitlab_webhook_token, TOKEN)
        self.assertEqual(config.expected_repo, REPO)
        self.assertEqual(config.expected_project, PROJECT)
        self.assertEqual(config.check_name, host_contract.CHECK_NAME)

    def test_reads_unprefixed_environment_aliases(self) -> None:
        config = Settings.from_env(
            {
                "GITHUB_WEBHOOK_SECRET": SECRET,
                "GITLAB_WEBHOOK_TOKEN": TOKEN,
                "EXPECTED_REPO": REPO,
                "EXPECTED_PROJECT": PROJECT,
                "CHECK_NAME": "custom/check",
            }
        )

        self.assertEqual(config.github_webhook_secret, SECRET)
        self.assertEqual(config.check_name, "custom/check")

    def test_explicit_settings_can_be_partial_for_one_provider(self) -> None:
        config = Settings(
            github_webhook_secret=SECRET, expected_repo=REPO
        )

        self.assertIsNone(config.gitlab_webhook_token)
        self.assertEqual(config.enabled_providers(), ("github",))
        config.validate()
        self.assertEqual(config.github_repo, REPO)

    def test_github_only_environment_validates(self) -> None:
        config = Settings.from_env(
            {
                "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": SECRET,
                "CHANGE_HARNESS_EXPECTED_REPO": REPO,
            }
        )

        self.assertEqual(config.enabled_providers(), ("github",))
        self.assertEqual(config.github_repo, REPO)

    def test_gitlab_only_environment_validates(self) -> None:
        config = Settings.from_env(
            {
                "CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN": TOKEN,
                "CHANGE_HARNESS_EXPECTED_PROJECT": PROJECT,
            }
        )

        self.assertEqual(config.enabled_providers(), ("gitlab",))
        self.assertEqual(config.gitlab_project, PROJECT)

    def test_gerrit_must_be_selected_explicitly(self) -> None:
        with self.assertRaises(ConfigurationError):
            Settings.from_env(
                {"CHANGE_HARNESS_EXPECTED_PROJECT": PROJECT}
            )

        config = Settings.from_env(
            {
                "CHANGE_HARNESS_PROVIDERS": "gerrit",
                "CHANGE_HARNESS_EXPECTED_PROJECT": PROJECT,
            }
        )
        self.assertEqual(config.enabled_providers(), ("gerrit",))
        self.assertEqual(config.gerrit_project, PROJECT)

    def test_explicit_provider_list_is_validated(self) -> None:
        with self.assertRaises(ConfigurationError):
            Settings.from_env({"CHANGE_HARNESS_PROVIDERS": "bitbucket"})
        with self.assertRaises(ConfigurationError):
            Settings.from_env({"CHANGE_HARNESS_PROVIDERS": "github"})

    def test_enabled_providers_are_canonical_and_deduplicated(self) -> None:
        config = Settings(
            github_webhook_secret=SECRET,
            expected_repo=REPO,
            providers="gerrit, github,github",
        )

        self.assertEqual(config.enabled_providers(), ("github", "gerrit"))

    def test_binding_falls_back_between_repo_and_project(self) -> None:
        config = Settings(
            github_webhook_secret=SECRET,
            gitlab_webhook_token=TOKEN,
            expected_project=PROJECT,
        )

        config.validate()
        self.assertEqual(config.github_repo, PROJECT)

    def test_secrets_are_not_in_configuration_errors(self) -> None:
        config = Settings.from_env(ENV)
        self.assertNotIn(SECRET, repr(config))
        self.assertNotIn(TOKEN, repr(config))
        with self.assertRaises(ConfigurationError) as caught:
            Settings.from_env(
                {
                    **ENV,
                    "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": " ",
                }
            )
        self.assertNotIn(SECRET, str(caught.exception))
        self.assertNotIn(TOKEN, str(caught.exception))


class DispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = make_settings()

    def dispatch(
        self,
        provider: str,
        headers: object,
        body: object,
        decision: object = None,
        settings: object = None,
    ) -> dict[str, object]:
        return webhooks.dispatch_webhook(
            provider,  # type: ignore[arg-type]
            headers,  # type: ignore[arg-type]
            body,  # type: ignore[arg-type]
            self.settings if settings is None else settings,  # type: ignore[arg-type]
            decision,  # type: ignore[arg-type]
        )

    def test_github_valid_hmac_builds_check_run(self) -> None:
        body = json_body(pull_request_payload())
        decision = Decision(
            verdict="pass",
            risk="R0",
            reasons=("policy passed",),
            evidence_digests=(DIGEST,),
        )

        result = self.dispatch(
            "github", github_headers(body), body, decision
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["provider"], "github")
        self.assertEqual(result["event"]["repo"], REPO)
        self.assertEqual(result["event"]["change_id"], "7")
        self.assertEqual(result["event"]["raw_digest"], body_digest(body))
        self.assertEqual(result["decision"]["verdict"], "pass")
        self.assertEqual(result["status"]["name"], host_contract.CHECK_NAME)
        self.assertEqual(result["status"]["conclusion"], "success")
        self.assertEqual(result["status"], result["payload"])
        self.assertIsInstance(json.dumps(result), str)

    def test_default_decision_is_unknown(self) -> None:
        body = json_body(pull_request_payload())

        result = self.dispatch("github", github_headers(body), body)

        self.assertTrue(result["ok"])
        self.assertEqual(result["decision"]["verdict"], "unknown")
        self.assertEqual(result["decision"]["risk"], "C0")
        self.assertEqual(
            result["status"]["conclusion"], "action_required"
        )

    def test_configured_check_name_is_used(self) -> None:
        config = make_settings(check_name="custom/check")
        body = json_body(pull_request_payload())

        result = self.dispatch(
            "github", github_headers(body), body, settings=config
        )

        self.assertEqual(result["status"]["name"], "custom/check")
        self.assertEqual(result["decision"]["check_name"], "custom/check")

    def test_invalid_github_hmac_fails_closed_without_echo(self) -> None:
        body = json_body(pull_request_payload())
        marker = body.decode("utf-8")
        for signature in (
            github_signature(body, "wrong-secret"),
            "sha256=" + "0" * 64,
            "sha1=" + "0" * 40,
            "not-a-signature",
        ):
            with self.subTest(signature=signature):
                result = self.dispatch(
                    "github",
                    github_headers(body, signature=signature),
                    body,
                )
                rendered = json.dumps(result)
                self.assertFalse(result["ok"])
                self.assertEqual(
                    result["error"]["code"], "invalid_signature"
                )
                self.assertNotIn(SECRET, rendered)
                self.assertNotIn(TOKEN, rendered)
                self.assertNotIn(marker, rendered)

    def test_missing_credentials_fail_closed(self) -> None:
        body = json_body(pull_request_payload())
        missing_signature = {"X-GitHub-Event": "pull_request"}
        result = self.dispatch(
            "github",
            missing_signature,
            body,
            settings=make_settings(github_webhook_secret=None),
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "configuration_error")

        result = self.dispatch("github", missing_signature, body)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "invalid_signature")

    def test_gitlab_token_is_verified(self) -> None:
        body = json_body(merge_request_payload())

        accepted = self.dispatch("gitlab", gitlab_headers(), body)
        rejected = self.dispatch(
            "gitlab", gitlab_headers("wrong-token"), body
        )

        self.assertTrue(accepted["ok"])
        self.assertEqual(accepted["event"]["repo"], PROJECT)
        self.assertEqual(accepted["status"]["state"], "failed")
        self.assertFalse(rejected["ok"])
        self.assertEqual(rejected["error"]["code"], "invalid_token")
        self.assertNotIn(TOKEN, json.dumps(rejected))

    def test_gerrit_validates_shape(self) -> None:
        body = json_body(patchset_payload())
        decision = Decision(verdict="pass", risk="R0")

        accepted = self.dispatch(
            "gerrit", {}, body, decision
        )
        mapping_accepted = self.dispatch(
            "gerrit", None, patchset_payload(), decision
        )
        malformed = self.dispatch("gerrit", {}, b"{")
        wrong_project = self.dispatch(
            "gerrit",
            {},
            json_body({**patchset_payload(), "type": "change-merged"}),
        )

        self.assertTrue(accepted["ok"])
        self.assertTrue(mapping_accepted["ok"])
        self.assertEqual(accepted["event"]["provider"], "gerrit")
        self.assertEqual(
            accepted["status"]["labels"], {"Verified": "+1"}
        )
        self.assertFalse(malformed["ok"])
        self.assertEqual(malformed["error"]["code"], "invalid_event")
        self.assertFalse(wrong_project["ok"])
        self.assertEqual(wrong_project["error"]["code"], "invalid_event")

    def test_gerrit_gateway_token_is_verified_before_parsing(self) -> None:
        gateway_token = "gerrit-gateway-token-value"
        settings = Settings(
            providers=("gerrit",),
            expected_project=PROJECT,
            gerrit_webhook_token=gateway_token,
        )
        body = json_body(patchset_payload())
        decision = Decision(verdict="pass", risk="R0")

        rejected = self.dispatch(
            "gerrit", {}, body, decision, settings=settings
        )
        wrong = self.dispatch(
            "gerrit",
            {"X-Change-Harness-Gateway-Token": "wrong-token"},
            body,
            decision,
            settings=settings,
        )
        accepted = self.dispatch(
            "gerrit",
            {"x-change-harness-gateway-token": gateway_token},
            body,
            decision,
            settings=settings,
        )

        self.assertFalse(rejected["ok"])
        self.assertEqual(rejected["error"]["code"], "verification_failed")
        self.assertFalse(wrong["ok"])
        self.assertTrue(accepted["ok"])
        self.assertEqual(accepted["event"]["provider"], "gerrit")
        self.assertNotIn(gateway_token, json.dumps(rejected))
        self.assertNotIn(gateway_token, json.dumps(accepted))
        self.assertNotIn(gateway_token, repr(settings))

    def test_unknown_provider_and_bad_input_fail_closed(self) -> None:
        unknown = self.dispatch("bitbucket", {}, b"{}")
        bad_body = self.dispatch("github", {}, "not-bytes")
        bad_headers = self.dispatch("github", [], b"{}")
        bad_decision = self.dispatch(
            "github", {}, b"{}", object()
        )

        self.assertEqual(unknown["error"]["code"], "unsupported_provider")
        self.assertEqual(bad_body["error"]["code"], "invalid_request")
        self.assertEqual(bad_headers["error"]["code"], "invalid_request")
        self.assertEqual(bad_decision["error"]["code"], "invalid_decision")

    def test_supplied_decision_mapping_is_supported(self) -> None:
        body = json_body(pull_request_payload())

        result = self.dispatch(
            "github",
            github_headers(body),
            body,
            {"verdict": "fail", "risk": "R1", "reasons": ["blocked"]},
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"]["conclusion"], "failure")
        self.assertEqual(result["decision"]["reasons"], ["blocked"])


@unittest.skipUnless(
    TestClient is not None, TEST_CLIENT_REASON
)
class AppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(
            app_module.create_app(make_settings())
        )

    def test_health_needs_no_secret(self) -> None:
        response = self.client.get("/healthz")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertNotIn(SECRET, response.text)

    def test_readyz_and_metrics_are_available(self) -> None:
        ready = self.client.get("/readyz")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json(), {"status": "ready"})

        metrics = self.client.get("/metrics")
        self.assertEqual(metrics.status_code, 200)
        self.assertIn("change_harness_http_requests_total", metrics.text)
        self.assertIn("change_harness_ready 1", metrics.text)

    def test_github_endpoint_accepts_and_rejects(self) -> None:
        body = json_body(pull_request_payload())

        accepted = self.client.post(
            "/webhooks/github",
            content=body,
            headers=github_headers(body),
        )
        rejected = self.client.post(
            "/webhooks/github",
            content=body,
            headers=github_headers(
                body, signature=github_signature(body, "wrong")
            ),
        )

        self.assertEqual(accepted.status_code, 200)
        self.assertTrue(accepted.json()["ok"])
        self.assertEqual(rejected.status_code, 400)
        self.assertFalse(rejected.json()["ok"])
        self.assertNotIn(SECRET, rejected.text)
        self.assertNotIn(body.decode("utf-8"), rejected.text)

    def test_gitlab_and_gerrit_endpoints(self) -> None:
        gitlab_body = json_body(merge_request_payload())
        gerrit_body = json_body(patchset_payload())

        gitlab_response = self.client.post(
            "/webhooks/gitlab",
            content=gitlab_body,
            headers=gitlab_headers(),
        )
        gerrit_response = self.client.post(
            "/webhooks/gerrit", content=gerrit_body
        )

        self.assertEqual(gitlab_response.status_code, 200)
        self.assertEqual(gerrit_response.status_code, 200)

    def test_unknown_path_and_wrong_method_are_defaults(self) -> None:
        self.assertEqual(
            self.client.post("/webhooks/bitbucket", content=b"{}").status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/webhooks/github").status_code, 405
        )

    def test_route_mapping_is_exact(self) -> None:
        routes = {
            (route.path, tuple(sorted(route.methods or ())))
            for route in self.client.app.routes
        }

        self.assertIn(("/healthz", ("GET",)), routes)
        for provider in ("github", "gitlab", "gerrit"):
            self.assertIn(
                (f"/webhooks/{provider}", ("POST",)), routes
            )

    def test_github_only_app_registers_only_github_route(self) -> None:
        settings = Settings.from_env(
            {
                "CHANGE_HARNESS_PROVIDERS": "github",
                "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": SECRET,
                "CHANGE_HARNESS_EXPECTED_REPO": REPO,
            }
        )
        client = TestClient(app_module.create_app(settings))
        routes = {route.path for route in client.app.routes}

        self.assertIn("/healthz", routes)
        self.assertIn("/webhooks/github", routes)
        self.assertNotIn("/webhooks/gitlab", routes)
        self.assertNotIn("/webhooks/gerrit", routes)
        self.assertEqual(
            client.post("/webhooks/gitlab", content=b"{}").status_code,
            404,
        )

    def test_missing_configuration_fails_at_startup(self) -> None:
        with self.assertRaises(ConfigurationError):
            app_module.create_app(Settings())


@unittest.skipUnless(
    not app_module.FASTAPI_AVAILABLE,
    "FastAPI is installed, so create_app is available",
)
class FastAPIAbsenceTests(unittest.TestCase):
    def test_create_app_reports_missing_fastapi(self) -> None:
        with self.assertRaises(app_module.FastAPIUnavailableError):
            app_module.create_app()


if __name__ == "__main__":
    unittest.main()
