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
clients = importlib.import_module("control_plane.clients")
credentials = importlib.import_module("control_plane.credentials")
service_module = importlib.import_module("control_plane.service")
settings_module = importlib.import_module("control_plane.settings")
webhooks = importlib.import_module("control_plane.webhooks")
app_module = importlib.import_module("control_plane.app")

ControlPlaneService = service_module.ControlPlaneService
CredentialError = credentials.CredentialError
Decision = host_contract.Decision
Settings = settings_module.Settings
ConfigurationError = settings_module.ConfigurationError

SECRET = "github-webhook-secret-value"
WEBHOOK_TOKEN = "gitlab-webhook-token-value"
GITLAB_API_TOKEN = "glpat-outbound-token-value"
GERRIT_USERNAME = "change-harness-bot"
GERRIT_PASSWORD = "gerrit-http-password-value"
APP_ID = 12345
INSTALLATION_ID = 77
SIGNER_URL = "https://signer.internal.example"
SIGNER_TOKEN = "signer-service-token-value"
INSTALLATION_TOKEN = "ghs_installation_token_marker"
BASE = "a" * 40
HEAD = "b" * 40
DIGEST = "sha256:" + "d" * 64
REPO = "owner/repo"
PROJECT = "team/project"
CHANGE_ID = "I" + "3" * 40
GERRIT_BASE = "https://gerrit.example.test"

ENV = {
    "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": SECRET,
    "CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN": WEBHOOK_TOKEN,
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
    body: bytes, *, signature: str | None = None
) -> dict[str, str]:
    return {
        "X-Hub-Signature-256": (
            github_signature(body) if signature is None else signature
        ),
        "X-GitHub-Event": "pull_request",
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


def gitlab_headers() -> dict[str, str]:
    return {
        "X-Gitlab-Token": WEBHOOK_TOKEN,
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
        "github_webhook_secret": SECRET,
        "gitlab_webhook_token": WEBHOOK_TOKEN,
        "expected_repo": REPO,
        "expected_project": PROJECT,
        "publish_enabled": True,
        "github_app_id": APP_ID,
        "signer_url": SIGNER_URL,
        "signer_token": SIGNER_TOKEN,
        "github_installation_id": INSTALLATION_ID,
        "gitlab_api_token": GITLAB_API_TOKEN,
        "gerrit_username": GERRIT_USERNAME,
        "gerrit_http_password": GERRIT_PASSWORD,
        "gerrit_base_url": GERRIT_BASE,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


class FakeTokenProvider:
    def __init__(
        self, token: str = INSTALLATION_TOKEN, error: Exception | None = None
    ) -> None:
        self.token = token
        self.error = error
        self.calls: list[int | None] = []

    def get_token(self, installation_id: int | None = None) -> str:
        self.calls.append(installation_id)
        if self.error is not None:
            raise self.error
        return self.token


class RecordingTransport:
    def __init__(self, responses: list[object]) -> None:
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
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


class FakeHostClient:
    def __init__(
        self,
        response: object | None = None,
        error: Exception | None = None,
        *,
        transport: object | None = None,
    ) -> None:
        self.response = response
        self.error = error
        self.transport = transport
        self.calls: list[dict[str, object]] = []

    def _record(self, name: str, event: object, decision: object, **kwargs: object) -> object:
        self.calls.append(
            {
                "method": name,
                "event": event,
                "decision": decision,
                "kwargs": dict(kwargs),
            }
        )
        if self.error is not None:
            raise self.error
        return self.response

    def publish_check_run(
        self,
        event: object,
        decision: object,
        *,
        installation_token: str,
        check_run_id: int | None = None,
    ) -> object:
        return self._record(
            "publish_check_run",
            event,
            decision,
            installation_token=installation_token,
            check_run_id=check_run_id,
        )

    def create_commit_status(
        self,
        event: object,
        decision: object,
        *,
        token: str,
        project: str | int | None = None,
    ) -> object:
        return self._record(
            "create_commit_status",
            event,
            decision,
            token=token,
            project=project,
        )

    def set_verified_label(
        self,
        event: object,
        decision: object,
        *,
        username: str,
        http_password: str,
    ) -> object:
        return self._record(
            "set_verified_label",
            event,
            decision,
            username=username,
            http_password=http_password,
        )

    def set_gerrit_check(
        self,
        event: object,
        decision: object,
        *,
        username: str,
        http_password: str,
        checker_uuid: str,
    ) -> object:
        return self._record(
            "set_gerrit_check",
            event,
            decision,
            username=username,
            http_password=http_password,
            checker_uuid=checker_uuid,
        )


def pass_decision() -> Decision:
    return Decision(
        verdict="pass",
        risk="R0",
        reasons=("policy passed",),
        evidence_digests=(DIGEST,),
    )


class Gate:
    def __init__(
        self, decision: object = None, error: Exception | None = None
    ) -> None:
        self.decision = pass_decision() if decision is None else decision
        self.error = error
        self.calls: list[tuple[object, object]] = []

    def __call__(self, event: object, default: object) -> object:
        self.calls.append((event, default))
        if self.error is not None:
            raise self.error
        return self.decision


def make_service(
    *,
    settings: Settings | None = None,
    gate: Gate | None = None,
    host: FakeHostClient | None = None,
    token_provider: FakeTokenProvider | None = None,
    github_credentials: object | None = None,
    installation_id: int | None = INSTALLATION_ID,
) -> tuple[ControlPlaneService, Gate, FakeHostClient, FakeTokenProvider]:
    gate = gate or Gate()
    host = host or FakeHostClient()
    provider = token_provider or FakeTokenProvider()
    service = ControlPlaneService(
        settings or make_settings(),
        gate=gate,
        host_client=host,
        github_credentials=(
            provider if github_credentials is None else github_credentials
        ),
        installation_id=installation_id,
    )
    return service, gate, host, provider


class GitHubServiceTests(unittest.TestCase):
    def test_publishes_check_run_with_a_minted_token(self) -> None:
        service, gate, host, provider = make_service()
        body = json_body(pull_request_payload())

        result = service.handle_webhook(
            "github", github_headers(body), body
        )

        self.assertTrue(result["ok"])
        self.assertTrue(result["published"])
        self.assertEqual(result["decision"]["verdict"], "pass")
        self.assertEqual(result["status"]["conclusion"], "success")
        self.assertEqual(result["status"]["name"], host_contract.CHECK_NAME)
        self.assertEqual(len(gate.calls), 1)
        self.assertEqual(gate.calls[0][1].verdict, "unknown")
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(provider.calls[0], INSTALLATION_ID)
        self.assertEqual(len(host.calls), 1)
        call = host.calls[0]
        self.assertEqual(call["method"], "publish_check_run")
        self.assertEqual(
            call["kwargs"]["installation_token"], INSTALLATION_TOKEN
        )
        self.assertIsNone(call["kwargs"]["check_run_id"])

    def test_reuses_published_check_run_id_for_updates(self) -> None:
        host = FakeHostClient(
            response=clients.Response(
                status=201, body=b'{"id": 7711}'
            )
        )
        service, _, _, _ = make_service(host=host)
        body = json_body(pull_request_payload())

        service.handle_webhook("github", github_headers(body), body)
        service.handle_webhook("github", github_headers(body), body)

        self.assertEqual(len(host.calls), 2)
        self.assertIsNone(host.calls[0]["kwargs"]["check_run_id"])
        self.assertEqual(host.calls[1]["kwargs"]["check_run_id"], 7711)

    def test_explicit_check_run_id_is_used(self) -> None:
        service, _, host, _ = make_service()
        body = json_body(pull_request_payload())

        service.handle_webhook(
            "github", github_headers(body), body, check_run_id=99
        )

        self.assertEqual(host.calls[0]["kwargs"]["check_run_id"], 99)

    def test_configured_signer_returns_an_installation_token(self) -> None:
        signer_transport = RecordingTransport(
            [
                clients.Response(
                    status=200,
                    body=(
                        b'{"token":"ghs_from_signer",'
                        b'"expires_at":"2030-01-01T00:00:00Z"}'
                    ),
                )
            ]
        )
        host = FakeHostClient()
        signer_client = credentials.SignerClient(
            SIGNER_URL, SIGNER_TOKEN, transport=signer_transport
        )
        service = ControlPlaneService(
            make_settings(),
            gate=Gate(),
            host_client=host,
            github_credentials=signer_client,
        )
        body = json_body(pull_request_payload())

        result = service.handle_webhook(
            "github", github_headers(body), body
        )

        self.assertTrue(result["ok"])
        self.assertEqual(len(signer_transport.calls), 1)
        self.assertTrue(
            str(signer_transport.calls[0]["url"]).endswith(
                "/v1/installation-token"
            )
        )
        self.assertEqual(
            host.calls[0]["kwargs"]["installation_token"],
            "ghs_from_signer",
        )
        self.assertEqual(host.calls[0]["decision"].verdict, "pass")


class OtherProviderServiceTests(unittest.TestCase):
    def test_gitlab_publishes_a_commit_status(self) -> None:
        service, gate, host, provider = make_service()
        body = json_body(merge_request_payload())

        result = service.handle_webhook(
            "gitlab", gitlab_headers(), body
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"]["state"], "success")
        self.assertEqual(result["status"]["name"], host_contract.CHECK_NAME)
        self.assertEqual(len(gate.calls), 1)
        self.assertEqual(provider.calls, [])
        call = host.calls[0]
        self.assertEqual(call["method"], "create_commit_status")
        self.assertEqual(call["kwargs"]["token"], GITLAB_API_TOKEN)
        self.assertIsNone(call["kwargs"]["project"])

    def test_gerrit_sets_the_verified_label(self) -> None:
        service, gate, host, provider = make_service()
        body = json_body(patchset_payload())

        result = service.handle_webhook("gerrit", {}, body)

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"]["labels"], {"Verified": "+1"})
        self.assertEqual(len(gate.calls), 1)
        self.assertEqual(provider.calls, [])
        call = host.calls[0]
        self.assertEqual(call["method"], "set_verified_label")
        self.assertEqual(call["kwargs"]["username"], GERRIT_USERNAME)
        self.assertEqual(
            call["kwargs"]["http_password"], GERRIT_PASSWORD
        )
        self.assertNotIn(GERRIT_PASSWORD, json.dumps(result))

    def test_gerrit_sets_checks_plugin_result_when_checker_configured(self) -> None:
        service, gate, host, provider = make_service(
            settings=make_settings(
                gerrit_checker_uuid="change-harness:verdict"
            )
        )
        body = json_body(patchset_payload())

        result = service.handle_webhook("gerrit", {}, body)

        self.assertTrue(result["ok"])
        self.assertEqual(len(gate.calls), 1)
        self.assertEqual(len(host.calls), 1)
        call = host.calls[0]
        self.assertEqual(call["method"], "set_gerrit_check")
        self.assertEqual(
            call["kwargs"]["checker_uuid"], "change-harness:verdict"
        )
        self.assertEqual(call["kwargs"]["username"], GERRIT_USERNAME)

    def test_unknown_provider_never_reaches_gate_or_host(self) -> None:
        service, gate, host, _ = make_service()

        result = service.handle_webhook("bitbucket", {}, b"{}")

        self.assertFalse(result["ok"])
        self.assertEqual(
            result["error"]["code"], "unsupported_provider"
        )
        self.assertEqual(gate.calls, [])
        self.assertEqual(host.calls, [])

    def test_invalid_webhook_never_reaches_gate_or_host(self) -> None:
        service, gate, host, _ = make_service()
        body = json_body(pull_request_payload())

        result = service.handle_webhook(
            "github",
            github_headers(
                body, signature=github_signature(body, "wrong-secret")
            ),
            body,
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "invalid_signature")
        self.assertEqual(gate.calls, [])
        self.assertEqual(host.calls, [])
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertNotIn(body.decode("utf-8"), json.dumps(result))


class FailureModeTests(unittest.TestCase):
    def test_gate_timeout_publishes_a_blocking_unknown(self) -> None:
        service, gate, host, _ = make_service(
            gate=Gate(error=TimeoutError(SECRET))
        )
        body = json_body(pull_request_payload())

        result = service.handle_webhook(
            "github", github_headers(body), body
        )

        self.assertTrue(result["ok"])
        self.assertTrue(result["gate_failed"])
        self.assertEqual(result["gate_error"], "gate_timeout")
        self.assertEqual(result["decision"]["verdict"], "unknown")
        self.assertEqual(
            result["status"]["conclusion"], "action_required"
        )
        self.assertEqual(host.calls[0]["decision"].verdict, "unknown")
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertEqual(len(gate.calls), 1)

    def test_gate_exception_publishes_a_blocking_unknown(self) -> None:
        service, _, host, _ = make_service(
            gate=Gate(error=RuntimeError(INSTALLATION_TOKEN))
        )
        body = json_body(pull_request_payload())

        result = service.handle_webhook(
            "github", github_headers(body), body
        )

        self.assertEqual(result["decision"]["verdict"], "unknown")
        self.assertEqual(result["gate_error"], "gate_error")
        self.assertEqual(host.calls[0]["decision"].verdict, "unknown")
        self.assertNotIn(INSTALLATION_TOKEN, json.dumps(result))

    def test_invalid_gate_decision_is_blocking(self) -> None:
        service, _, host, _ = make_service(
            gate=Gate(decision={"verdict": "merge"})
        )
        body = json_body(pull_request_payload())

        result = service.handle_webhook(
            "github", github_headers(body), body
        )

        self.assertEqual(result["decision"]["verdict"], "unknown")
        self.assertEqual(result["gate_error"], "gate_error")
        self.assertEqual(host.calls[0]["decision"].verdict, "unknown")

    def test_token_failure_is_blocking_without_a_publish(self) -> None:
        provider = FakeTokenProvider(
            error=CredentialError(INSTALLATION_TOKEN)
        )
        service, _, host, _ = make_service(token_provider=provider)
        body = json_body(pull_request_payload())

        result = service.handle_webhook(
            "github", github_headers(body), body
        )

        rendered = json.dumps(result)
        self.assertFalse(result["ok"])
        self.assertFalse(result["published"])
        self.assertEqual(result["decision"]["verdict"], "unknown")
        self.assertEqual(
            result["status"]["conclusion"], "action_required"
        )
        self.assertEqual(
            result["error"]["code"], "credential_error"
        )
        self.assertEqual(host.calls, [])
        self.assertNotIn(INSTALLATION_TOKEN, rendered)

    def test_missing_outbound_credentials_is_blocking(self) -> None:
        settings = make_settings(
            github_app_id=None,
            signer_url=None,
            signer_token=None,
            github_installation_id=None,
        )
        service = ControlPlaneService(
            settings,
            gate=Gate(),
            host_client=FakeHostClient(),
        )
        body = json_body(pull_request_payload())

        result = service.handle_webhook(
            "github", github_headers(body), body
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["decision"]["verdict"], "unknown")
        self.assertEqual(
            result["error"]["code"], "credential_error"
        )

    def test_missing_gitlab_outbound_token_is_blocking(self) -> None:
        settings = make_settings(gitlab_api_token=None)
        service = ControlPlaneService(
            settings, gate=Gate(), host_client=FakeHostClient()
        )
        body = json_body(merge_request_payload())

        result = service.handle_webhook(
            "gitlab", gitlab_headers(), body
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["decision"]["verdict"], "unknown")
        self.assertEqual(
            result["error"]["code"], "credential_error"
        )
        self.assertEqual(result["status"]["state"], "failed")

    def test_publish_failure_is_blocking_and_hides_the_error(self) -> None:
        host = FakeHostClient(
            error=clients.HostClientError(INSTALLATION_TOKEN)
        )
        service, _, _, _ = make_service(host=host)
        body = json_body(pull_request_payload())

        result = service.handle_webhook(
            "github", github_headers(body), body
        )

        rendered = json.dumps(result)
        self.assertFalse(result["ok"])
        self.assertEqual(result["decision"]["verdict"], "unknown")
        self.assertEqual(result["error"]["code"], "publish_error")
        self.assertNotIn(INSTALLATION_TOKEN, rendered)
        self.assertNotIn(SECRET, rendered)

    def test_result_never_contains_configured_secrets(self) -> None:
        service, _, _, _ = make_service()
        for provider, headers, body in (
            (
                "github",
                github_headers(json_body(pull_request_payload())),
                json_body(pull_request_payload()),
            ),
            (
                "gitlab",
                gitlab_headers(),
                json_body(merge_request_payload()),
            ),
            ("gerrit", {}, json_body(patchset_payload())),
        ):
            with self.subTest(provider=provider):
                result = service.handle_webhook(provider, headers, body)
                rendered = json.dumps(result)
                for secret in (
                    SECRET,
                    WEBHOOK_TOKEN,
                    GITLAB_API_TOKEN,
                    GERRIT_PASSWORD,
                    SIGNER_TOKEN,
                    INSTALLATION_TOKEN,
                ):
                    self.assertNotIn(secret, rendered)

    def test_service_exposes_no_merge_or_approval_surface(self) -> None:
        service, _, host, _ = make_service()

        self.assertFalse(hasattr(service, "merge"))
        self.assertFalse(hasattr(service, "approve"))
        self.assertFalse(hasattr(service, "enqueue"))
        self.assertFalse(hasattr(host, "merge"))


class SettingsPublishingTests(unittest.TestCase):
    def test_publishing_configuration_is_optional_by_default(self) -> None:
        config = Settings.from_env(ENV)

        self.assertFalse(config.publish_enabled)
        config.validate_publishing()

    def test_publishing_validation_requires_outbound_credentials(self) -> None:
        with self.assertRaises(ConfigurationError):
            Settings.from_env(
                {**ENV, "CHANGE_HARNESS_PUBLISH_ENABLED": "1"}
            )

    def test_publishing_validation_accepts_complete_signer_config(self) -> None:
        config = Settings.from_env(
            {
                **ENV,
                "CHANGE_HARNESS_PUBLISH_ENABLED": "true",
                "CHANGE_HARNESS_APP_ID": str(APP_ID),
                "CHANGE_HARNESS_SIGNER_URL": SIGNER_URL,
                "CHANGE_HARNESS_SIGNER_TOKEN": SIGNER_TOKEN,
                "CHANGE_HARNESS_INSTALLATION_ID": str(INSTALLATION_ID),
            }
        )

        self.assertTrue(config.publish_enabled)
        self.assertEqual(config.github_app_id, APP_ID)
        self.assertEqual(config.github_installation_id, INSTALLATION_ID)
        self.assertEqual(
            config.signer_publish_config(),
            (APP_ID, INSTALLATION_ID, SIGNER_URL, SIGNER_TOKEN),
        )
        config.validate()

    def test_publishing_validation_refuses_app_private_keys(self) -> None:
        with self.assertRaises(ConfigurationError):
            Settings.from_env(
                {
                    **ENV,
                    "CHANGE_HARNESS_PUBLISH_ENABLED": "1",
                    "CHANGE_HARNESS_APP_ID": str(APP_ID),
                    "CHANGE_HARNESS_APP_PRIVATE_KEY": "not-accepted",
                    "CHANGE_HARNESS_INSTALLATION_ID": str(INSTALLATION_ID),
                }
            )

    def test_in_process_app_key_signer_is_removed(self) -> None:
        with self.assertRaises(CredentialError):
            credentials.GitHubAppCredentials(APP_ID, "not-accepted")

    def test_publishing_validation_rejects_insecure_signer_url(self) -> None:
        with self.assertRaises(ConfigurationError):
            Settings.from_env(
                {
                    **ENV,
                    "CHANGE_HARNESS_PUBLISH_ENABLED": "1",
                    "CHANGE_HARNESS_APP_ID": str(APP_ID),
                    "CHANGE_HARNESS_SIGNER_URL": "http://signer.example",
                    "CHANGE_HARNESS_SIGNER_TOKEN": SIGNER_TOKEN,
                    "CHANGE_HARNESS_INSTALLATION_ID": str(INSTALLATION_ID),
                }
            )

    def test_publishing_validation_rejects_partial_github_config(self) -> None:
        with self.assertRaises(ConfigurationError):
            Settings.from_env(
                {
                    **ENV,
                    "CHANGE_HARNESS_PUBLISH_ENABLED": "1",
                    "CHANGE_HARNESS_APP_ID": str(APP_ID),
                    "CHANGE_HARNESS_SIGNER_URL": SIGNER_URL,
                }
            )

    def test_publishing_validation_rejects_partial_gerrit_config(self) -> None:
        with self.assertRaises(ConfigurationError):
            Settings.from_env(
                {
                    **ENV,
                    "CHANGE_HARNESS_PUBLISH_ENABLED": "1",
                    "CHANGE_HARNESS_GERRIT_USERNAME": GERRIT_USERNAME,
                }
            )

    def test_publishing_validation_reads_gitlab_token_aliases(self) -> None:
        config = Settings.from_env(
            {
                **ENV,
                "CHANGE_HARNESS_PUBLISH_ENABLED": "1",
                "GITLAB_API_TOKEN": GITLAB_API_TOKEN,
            }
        )

        self.assertEqual(config.gitlab_api_token, GITLAB_API_TOKEN)
        self.assertEqual(config.gitlab_publish_token(), GITLAB_API_TOKEN)
        config.validate_publishing()

    def test_settings_repr_hides_new_secrets(self) -> None:
        config = make_settings()
        rendered = repr(config)

        self.assertNotIn(SIGNER_TOKEN, rendered)
        self.assertNotIn(GITLAB_API_TOKEN, rendered)
        self.assertNotIn(GERRIT_PASSWORD, rendered)
        self.assertIn(str(APP_ID), rendered)


try:
    from fastapi.testclient import TestClient
except Exception:
    TestClient = None  # type: ignore[assignment,misc]


@unittest.skipUnless(
    TestClient is not None and app_module.FASTAPI_AVAILABLE,
    "FastAPI TestClient unavailable",
)
class ServiceAppTests(unittest.TestCase):
    def test_create_app_delegates_routes_to_the_installed_service(self) -> None:
        class FakeService:
            settings = make_settings()
            calls: list[tuple[str, object]] = []

            def handle_webhook(
                self,
                provider: str,
                headers: object,
                body: bytes,
            ) -> dict[str, object]:
                self.calls.append((provider, body))
                return {
                    "ok": True,
                    "provider": provider,
                    "published": False,
                }

        service = FakeService()
        client = TestClient(
            app_module.create_app(service.settings, service=service)
        )

        response = client.post(
            "/webhooks/github",
            content=b"{}",
            headers={"X-GitHub-Event": "pull_request"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["published"], False)
        self.assertEqual(service.calls, [("github", b"{}")])
        self.assertIs(client.app.state.service, service)


class DispatchCompatibilityTests(unittest.TestCase):
    def test_direct_dispatch_still_works_with_publishing_settings(self) -> None:
        body = json_body(pull_request_payload())

        result = webhooks.dispatch_webhook(
            "github", github_headers(body), body, make_settings()
        )

        self.assertTrue(result["ok"])
        self.assertNotIn("published", result)

    def test_app_import_does_not_require_optional_signing_dependencies(self) -> None:
        self.assertTrue(hasattr(app_module, "create_app"))
        self.assertIs(app_module.dispatch_webhook, webhooks.dispatch_webhook)


if __name__ == "__main__":
    unittest.main()
