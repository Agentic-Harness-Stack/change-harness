from __future__ import annotations

import base64
import importlib
import io
import json
import sys
import unittest
import urllib.error
from unittest import mock

from service_support import REPO_ROOT as ROOT

SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

host_contract = importlib.import_module("change_harness.host_contract")
clients = importlib.import_module("control_plane.clients")
github = importlib.import_module("change_harness.hosts.github")
gitlab = importlib.import_module("change_harness.hosts.gitlab")
gerrit = importlib.import_module("change_harness.hosts.gerrit")

HostEvent = host_contract.HostEvent
Decision = host_contract.Decision

BASE = "a" * 40
HEAD = "b" * 40
DIGEST = "sha256:" + "d" * 64
REPO = "owner/repo"
PROJECT = "group/subgroup/project"
CHANGE_ID = "I" + "3" * 40
GITHUB_TOKEN = "ghs_installation_token_value"
GITLAB_TOKEN = "glpat_token_value"
GERRIT_USER = "change-harness-bot"
GERRIT_PASSWORD = "gerrit-http-password-value"
GITHUB_BASE = "https://github.example.test"
GITLAB_BASE = "https://gitlab.example.test/api/v4"
GERRIT_BASE = "https://gerrit.example.test"


def make_event(
    provider: str = "github", *, repo: str = REPO
) -> HostEvent:
    return HostEvent(
        provider=provider,
        repo=repo,
        change_id="42",
        base_sha=BASE,
        head_sha=HEAD,
        actor="alice",
        raw_digest=DIGEST,
    )


def make_decision(verdict: str = "pass") -> Decision:
    return Decision(
        verdict=verdict,
        risk="R2",
        reasons=("policy passed",),
        evidence_digests=(DIGEST,),
    )


class Call:
    def __init__(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout: float,
    ) -> None:
        self.method = method
        self.url = url
        self.headers = headers
        self.body = body
        self.timeout = timeout

    def json(self) -> object:
        assert self.body is not None
        return json.loads(self.body.decode("utf-8"))


class FakeTransport:
    def __init__(self, responses: list[object] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls: list[Call] = []

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout: float,
    ) -> clients.Response:
        self.calls.append(Call(method, url, dict(headers), body, timeout))
        if not self.responses:
            raise AssertionError("unexpected transport call")
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        if not isinstance(response, clients.Response):
            raise AssertionError("fake response must be a Response")
        return response


class SleepRecorder:
    def __init__(self) -> None:
        self.delays: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.delays.append(seconds)


def client(
    transport: FakeTransport,
    *,
    sleep: SleepRecorder | None = None,
    max_attempts: int = 3,
    backoff: float = 0.5,
    timeout: float = 7.5,
) -> clients.HostClient:
    return clients.HostClient(
        transport,
        timeout=timeout,
        max_attempts=max_attempts,
        backoff=backoff,
        sleep=sleep,
        github_api_base=GITHUB_BASE,
        gitlab_api_base=GITLAB_BASE,
        gerrit_base_url=GERRIT_BASE,
    )


class GitHubClientTests(unittest.TestCase):
    def test_create_check_run_maps_payload_headers_and_timeout(self) -> None:
        transport = FakeTransport([clients.Response(status=201)])
        host = client(transport)
        event = make_event("github")
        decision = make_decision()

        response = host.create_check_run(
            event, decision, installation_token=GITHUB_TOKEN
        )

        self.assertEqual(response.status, 201)
        self.assertEqual(len(transport.calls), 1)
        call = transport.calls[0]
        self.assertEqual(call.method, "POST")
        self.assertEqual(
            call.url, f"{GITHUB_BASE}/repos/{REPO}/check-runs"
        )
        self.assertEqual(
            call.headers["Authorization"], f"Bearer {GITHUB_TOKEN}"
        )
        self.assertEqual(
            call.headers["Accept"], "application/vnd.github+json"
        )
        self.assertEqual(
            call.headers["X-GitHub-Api-Version"], "2022-11-28"
        )
        self.assertEqual(call.headers["Content-Type"], "application/json")
        self.assertIn("change-harness", call.headers["User-Agent"])
        self.assertEqual(call.timeout, 7.5)
        self.assertEqual(
            call.json(), github.build_check_run(event, decision)
        )

    def test_update_check_run_uses_the_check_run_id(self) -> None:
        transport = FakeTransport([clients.Response(status=200)])
        host = client(transport)
        event = make_event("github")
        decision = make_decision("fail")

        host.update_check_run(
            event,
            decision,
            installation_token=GITHUB_TOKEN,
            check_run_id=1234,
        )

        call = transport.calls[0]
        self.assertEqual(call.method, "PATCH")
        self.assertEqual(
            call.url, f"{GITHUB_BASE}/repos/{REPO}/check-runs/1234"
        )
        self.assertEqual(
            call.json(), github.build_check_run(event, decision)
        )

    def test_publish_check_run_creates_or_updates(self) -> None:
        transport = FakeTransport(
            [clients.Response(status=201), clients.Response(status=200)]
        )
        host = client(transport)
        event = make_event("github")
        decision = make_decision()

        host.publish_check_run(
            event, decision, installation_token=GITHUB_TOKEN
        )
        host.publish_check_run(
            event,
            decision,
            installation_token=GITHUB_TOKEN,
            check_run_id=9,
        )

        self.assertEqual(transport.calls[0].method, "POST")
        self.assertEqual(transport.calls[1].method, "PATCH")
        self.assertTrue(transport.calls[1].url.endswith("/check-runs/9"))

    def test_wrong_provider_fails_before_the_transport(self) -> None:
        transport = FakeTransport()
        host = client(transport)

        with self.assertRaises(github.GitHubWebhookError):
            host.create_check_run(
                make_event("gitlab", repo=PROJECT),
                make_decision(),
                installation_token=GITHUB_TOKEN,
            )

        self.assertEqual(transport.calls, [])


class GitLabClientTests(unittest.TestCase):
    def test_create_commit_status_maps_payload_headers_and_url(self) -> None:
        transport = FakeTransport([clients.Response(status=201)])
        host = client(transport)
        event = make_event("gitlab", repo=PROJECT)
        decision = make_decision()

        response = host.create_commit_status(
            event, decision, token=GITLAB_TOKEN
        )

        self.assertEqual(response.status, 201)
        call = transport.calls[0]
        self.assertEqual(call.method, "POST")
        self.assertEqual(
            call.url,
            f"{GITLAB_BASE}/projects/group%2Fsubgroup%2Fproject"
            f"/statuses/{HEAD}",
        )
        self.assertEqual(call.headers["PRIVATE-TOKEN"], GITLAB_TOKEN)
        self.assertEqual(call.headers["Content-Type"], "application/json")
        self.assertEqual(call.headers["Accept"], "application/json")
        self.assertNotIn("Authorization", call.headers)
        self.assertEqual(call.timeout, 7.5)
        self.assertEqual(
            call.json(), gitlab.build_commit_status(event, decision)
        )
        self.assertNotIn(GITLAB_TOKEN, call.url)
        self.assertIsNotNone(call.body)
        self.assertNotIn(GITLAB_TOKEN.encode("utf-8"), call.body)

    def test_target_url_override_is_sent_in_the_body(self) -> None:
        transport = FakeTransport([clients.Response(status=201)])
        host = client(transport)
        event = make_event("gitlab", repo=PROJECT)

        host.create_commit_status(
            event,
            make_decision(),
            token=GITLAB_TOKEN,
            target_url="https://ci.example.test/verdict/42",
        )

        payload = transport.calls[0].json()
        self.assertEqual(
            payload["target_url"], "https://ci.example.test/verdict/42"
        )

    def test_2xx_statuses_are_accepted(self) -> None:
        for status in (200, 201, 202):
            with self.subTest(status=status):
                transport = FakeTransport([clients.Response(status=status)])
                host = client(transport)
                response = host.create_commit_status(
                    make_event("gitlab", repo=PROJECT),
                    make_decision(),
                    token=GITLAB_TOKEN,
                )
                self.assertEqual(response.status, status)

    def test_4xx_fails_closed_without_retry(self) -> None:
        for status in (400, 401, 403, 404, 422):
            with self.subTest(status=status):
                transport = FakeTransport([clients.Response(status=status)])
                sleep = SleepRecorder()
                host = client(transport, sleep=sleep)

                with self.assertRaises(clients.HostClientError) as caught:
                    host.create_commit_status(
                        make_event("gitlab", repo=PROJECT),
                        make_decision(),
                        token=GITLAB_TOKEN,
                    )

                self.assertEqual(caught.exception.status, status)
                self.assertEqual(len(transport.calls), 1)
                self.assertEqual(sleep.delays, [])
                self.assertNotIn(GITLAB_TOKEN, str(caught.exception))

    def test_5xx_is_retried_then_fails_closed(self) -> None:
        transport = FakeTransport(
            [
                clients.Response(status=500),
                clients.Response(status=502),
                clients.Response(status=503),
            ]
        )
        sleep = SleepRecorder()
        host = client(transport, sleep=sleep, max_attempts=3, backoff=0.25)

        with self.assertRaises(clients.HostClientError) as caught:
            host.create_commit_status(
                make_event("gitlab", repo=PROJECT),
                make_decision(),
                token=GITLAB_TOKEN,
            )

        self.assertEqual(caught.exception.status, 503)
        self.assertEqual(len(transport.calls), 3)
        self.assertEqual(sleep.delays, [0.25, 0.5])
        self.assertNotIn(GITLAB_TOKEN, str(caught.exception))

    def test_timeout_is_not_retried_and_hides_the_token(self) -> None:
        transport = FakeTransport([TimeoutError(GITLAB_TOKEN)])
        sleep = SleepRecorder()
        host = client(transport, sleep=sleep)

        with self.assertRaises(clients.HostClientError) as caught:
            host.create_commit_status(
                make_event("gitlab", repo=PROJECT),
                make_decision(),
                token=GITLAB_TOKEN,
            )

        self.assertIn("timed out", str(caught.exception))
        self.assertNotIn(GITLAB_TOKEN, str(caught.exception))
        self.assertNotIn(GITLAB_TOKEN, repr(caught.exception))
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(sleep.delays, [])

    def test_numeric_project_override_is_not_percent_encoded(self) -> None:
        transport = FakeTransport([clients.Response(status=200)])
        host = client(transport)
        event = make_event("gitlab", repo=PROJECT)

        host.create_commit_status(
            event,
            make_decision(),
            token=GITLAB_TOKEN,
            project=77,
        )

        self.assertIn("/projects/77/statuses/", transport.calls[0].url)

    def test_wrong_provider_fails_before_the_transport(self) -> None:
        transport = FakeTransport()
        host = client(transport)

        with self.assertRaises(gitlab.GitLabWebhookError):
            host.create_commit_status(
                make_event("github"),
                make_decision(),
                token=GITLAB_TOKEN,
            )

        self.assertEqual(transport.calls, [])


class GerritClientTests(unittest.TestCase):
    def test_set_verified_label_maps_payload_and_basic_auth(self) -> None:
        transport = FakeTransport([clients.Response(status=200)])
        host = client(transport)
        event = HostEvent(
            provider="gerrit",
            repo="team/project",
            change_id=CHANGE_ID,
            base_sha=BASE,
            head_sha=HEAD,
            actor="alice",
            raw_digest=DIGEST,
        )
        decision = make_decision()

        response = host.set_verified_label(
            event,
            decision,
            username=GERRIT_USER,
            http_password=GERRIT_PASSWORD,
        )

        self.assertEqual(response.status, 200)
        call = transport.calls[0]
        expected_auth = base64.b64encode(
            f"{GERRIT_USER}:{GERRIT_PASSWORD}".encode("utf-8")
        ).decode("ascii")
        self.assertEqual(call.method, "POST")
        self.assertEqual(
            call.url,
            f"{GERRIT_BASE}/a/changes/{CHANGE_ID}"
            f"/revisions/{HEAD}/review",
        )
        self.assertEqual(
            call.headers["Authorization"], f"Basic {expected_auth}"
        )
        self.assertEqual(
            call.headers["Content-Type"],
            "application/json; charset=UTF-8",
        )
        self.assertEqual(
            call.json(), gerrit.build_verified_label(event, decision)
        )
        self.assertNotIn(GERRIT_PASSWORD, call.url)
        self.assertNotIn(GERRIT_PASSWORD, call.body.decode("utf-8"))

    def test_set_gerrit_check_maps_checks_plugin_input(self) -> None:
        transport = FakeTransport([clients.Response(status=201)])
        host = client(transport)
        event = HostEvent(
            provider="gerrit",
            repo="team/project",
            change_id=CHANGE_ID,
            base_sha=BASE,
            head_sha=HEAD,
            actor="alice",
            raw_digest=DIGEST,
        )
        decision = make_decision()

        response = host.set_gerrit_check(
            event,
            decision,
            username=GERRIT_USER,
            http_password=GERRIT_PASSWORD,
            checker_uuid="change-harness:verdict",
        )

        self.assertEqual(response.status, 201)
        call = transport.calls[0]
        self.assertEqual(call.method, "POST")
        self.assertEqual(
            call.url,
            f"{GERRIT_BASE}/a/changes/{CHANGE_ID}"
            f"/revisions/{HEAD}/checks",
        )
        payload = call.json()
        self.assertEqual(payload["checker_uuid"], "change-harness:verdict")
        self.assertEqual(payload["state"], "SUCCESSFUL")
        self.assertIn("binding:", payload["message"])
        self.assertNotIn(GERRIT_PASSWORD, call.url)
        self.assertNotIn(GERRIT_PASSWORD, call.body.decode("utf-8"))

        failed_transport = FakeTransport([clients.Response(status=201)])
        failed_host = client(failed_transport)
        failed = HostEvent(
            provider="gerrit",
            repo="team/project",
            change_id=CHANGE_ID,
            base_sha=BASE,
            head_sha=HEAD,
            actor="alice",
            raw_digest=DIGEST,
        )
        failed_host.set_gerrit_check(
            failed,
            make_decision("unknown"),
            username=GERRIT_USER,
            http_password=GERRIT_PASSWORD,
            checker_uuid="change-harness:verdict",
        )
        self.assertEqual(
            failed_transport.calls[0].json()["state"], "FAILED"
        )

    def test_explicit_change_and_revision_override_event_ids(self) -> None:
        transport = FakeTransport([clients.Response(status=200)])
        host = client(transport)
        event = make_event("gerrit", repo="team/project")

        host.set_verified_label(
            event,
            make_decision(),
            username=GERRIT_USER,
            http_password=GERRIT_PASSWORD,
            change="1234",
            revision="current",
        )

        self.assertTrue(
            transport.calls[0].url.endswith(
                "/changes/1234/revisions/current/review"
            )
        )

    def test_missing_gerrit_base_fails_before_the_transport(self) -> None:
        transport = FakeTransport()
        host = clients.HostClient(transport)
        event = make_event("gerrit", repo="team/project")

        with self.assertRaises(clients.HostClientError) as caught:
            host.set_verified_label(
                event,
                make_decision(),
                username=GERRIT_USER,
                http_password=GERRIT_PASSWORD,
            )

        self.assertIn("not configured", str(caught.exception))
        self.assertEqual(transport.calls, [])

    def test_wrong_provider_fails_before_the_transport(self) -> None:
        transport = FakeTransport()
        host = client(transport)

        with self.assertRaises(gerrit.GerritWebhookError):
            host.set_verified_label(
                make_event("github"),
                make_decision(),
                username=GERRIT_USER,
                http_password=GERRIT_PASSWORD,
            )

        self.assertEqual(transport.calls, [])


class RetryTests(unittest.TestCase):
    def test_429_is_retried_then_succeeds(self) -> None:
        transport = FakeTransport(
            [clients.Response(status=429), clients.Response(status=201)]
        )
        sleep = SleepRecorder()
        host = client(transport, sleep=sleep)

        response = host.create_check_run(
            make_event("github"),
            make_decision(),
            installation_token=GITHUB_TOKEN,
        )

        self.assertEqual(response.status, 201)
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(sleep.delays, [0.5])

    def test_500_is_retried_then_succeeds(self) -> None:
        transport = FakeTransport(
            [clients.Response(status=500), clients.Response(status=200)]
        )
        sleep = SleepRecorder()
        host = client(transport, sleep=sleep)

        response = host.create_commit_status(
            make_event("gitlab", repo=PROJECT),
            make_decision(),
            token=GITLAB_TOKEN,
        )

        self.assertEqual(response.status, 200)
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(sleep.delays, [0.5])

    def test_retry_is_bounded_and_backoff_is_exponential(self) -> None:
        transport = FakeTransport(
            [
                clients.Response(status=500),
                clients.Response(status=502),
                clients.Response(status=503),
            ]
        )
        sleep = SleepRecorder()
        host = client(transport, sleep=sleep, max_attempts=3, backoff=0.25)

        with self.assertRaises(clients.HostClientError) as caught:
            host.set_verified_label(
                make_event("gerrit", repo="team/project"),
                make_decision(),
                username=GERRIT_USER,
                http_password=GERRIT_PASSWORD,
            )

        self.assertEqual(caught.exception.status, 503)
        self.assertIn("after 3 attempts", str(caught.exception))
        self.assertEqual(len(transport.calls), 3)
        self.assertEqual(sleep.delays, [0.25, 0.5])

    def test_429_exhaustion_fails_closed(self) -> None:
        transport = FakeTransport(
            [clients.Response(status=429), clients.Response(status=429)]
        )
        sleep = SleepRecorder()
        host = client(transport, sleep=sleep, max_attempts=2)

        with self.assertRaises(clients.HostClientError) as caught:
            host.create_commit_status(
                make_event("gitlab", repo=PROJECT),
                make_decision(),
                token=GITLAB_TOKEN,
            )

        self.assertEqual(caught.exception.status, 429)
        self.assertIn("after 2 attempts", str(caught.exception))
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(sleep.delays, [0.5])

    def test_retry_after_header_extends_the_delay(self) -> None:
        transport = FakeTransport(
            [
                clients.Response(
                    status=429, headers={"Retry-After": "2"}
                ),
                clients.Response(status=201),
            ]
        )
        sleep = SleepRecorder()
        host = client(transport, sleep=sleep)

        host.create_check_run(
            make_event("github"),
            make_decision(),
            installation_token=GITHUB_TOKEN,
        )

        self.assertEqual(sleep.delays, [2.0])

    def test_400_fails_closed_without_retry(self) -> None:
        transport = FakeTransport([clients.Response(status=400)])
        sleep = SleepRecorder()
        host = client(transport, sleep=sleep)

        with self.assertRaises(clients.HostClientError) as caught:
            host.create_check_run(
                make_event("github"),
                make_decision(),
                installation_token=GITHUB_TOKEN,
            )

        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(sleep.delays, [])
        self.assertNotIn(GITHUB_TOKEN, str(caught.exception))

    def test_401_fails_closed_without_retry_or_body_echo(self) -> None:
        transport = FakeTransport(
            [
                clients.Response(
                    status=401,
                    body=(
                        b'{"message":"bad PRIVATE-TOKEN '
                        + GITLAB_TOKEN.encode("utf-8")
                        + b'"}'
                    ),
                )
            ]
        )
        sleep = SleepRecorder()
        host = client(transport, sleep=sleep)

        with self.assertRaises(clients.HostClientError) as caught:
            host.create_commit_status(
                make_event("gitlab", repo=PROJECT),
                make_decision(),
                token=GITLAB_TOKEN,
            )

        self.assertEqual(caught.exception.status, 401)
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(sleep.delays, [])
        self.assertNotIn(GITLAB_TOKEN, str(caught.exception))
        self.assertNotIn(GITLAB_TOKEN, repr(caught.exception))

    def test_gerrit_401_does_not_leak_http_password(self) -> None:
        transport = FakeTransport(
            [
                clients.Response(
                    status=401,
                    body=GERRIT_PASSWORD.encode("utf-8"),
                )
            ]
        )
        host = client(transport)

        with self.assertRaises(clients.HostClientError) as caught:
            host.set_verified_label(
                make_event("gerrit", repo="team/project"),
                make_decision(),
                username=GERRIT_USER,
                http_password=GERRIT_PASSWORD,
            )

        self.assertNotIn(GERRIT_PASSWORD, str(caught.exception))
        self.assertNotIn(GERRIT_PASSWORD, repr(caught.exception))
        self.assertNotIn(
            base64.b64encode(
                f"{GERRIT_USER}:{GERRIT_PASSWORD}".encode("utf-8")
            ).decode("ascii"),
            str(caught.exception),
        )

    def test_timeout_is_not_retried_and_hides_credentials(self) -> None:
        transport = FakeTransport([TimeoutError(GITHUB_TOKEN)])
        sleep = SleepRecorder()
        host = client(transport, sleep=sleep)

        with self.assertRaises(clients.HostClientError) as caught:
            host.create_check_run(
                make_event("github"),
                make_decision(),
                installation_token=GITHUB_TOKEN,
            )

        self.assertIn("timed out", str(caught.exception))
        self.assertNotIn(GITHUB_TOKEN, str(caught.exception))
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(sleep.delays, [])

    def test_urllib_timeout_is_reported_without_retry(self) -> None:
        sleep = SleepRecorder()
        host = clients.HostClient(
            clients.UrllibTransport(), max_attempts=3, sleep=sleep
        )
        with mock.patch.object(
            clients.urllib.request,
            "urlopen",
            side_effect=TimeoutError(GITHUB_TOKEN),
        ) as urlopen:
            with self.assertRaises(clients.HostClientError) as caught:
                host.create_check_run(
                    make_event("github"),
                    make_decision(),
                    installation_token=GITHUB_TOKEN,
                )

        self.assertIn("timed out", str(caught.exception))
        self.assertNotIn(GITHUB_TOKEN, str(caught.exception))
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(sleep.delays, [])

    def test_transport_exception_text_is_not_propagated(self) -> None:
        transport = FakeTransport([RuntimeError(GITHUB_TOKEN)])
        sleep = SleepRecorder()
        host = client(transport, sleep=sleep)

        with self.assertRaises(clients.HostClientError) as caught:
            host.create_check_run(
                make_event("github"),
                make_decision(),
                installation_token=GITHUB_TOKEN,
            )

        self.assertIn("failed in transport", str(caught.exception))
        self.assertNotIn(GITHUB_TOKEN, str(caught.exception))
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(sleep.delays, [])

    def test_published_calls_never_target_a_merge_endpoint(self) -> None:
        transport = FakeTransport(
            [
                clients.Response(status=201),
                clients.Response(status=201),
                clients.Response(status=200),
            ]
        )
        host = client(transport)

        host.create_check_run(
            make_event("github"),
            make_decision(),
            installation_token=GITHUB_TOKEN,
        )
        host.create_commit_status(
            make_event("gitlab", repo=PROJECT),
            make_decision(),
            token=GITLAB_TOKEN,
        )
        host.set_verified_label(
            make_event("gerrit", repo="team/project"),
            make_decision(),
            username=GERRIT_USER,
            http_password=GERRIT_PASSWORD,
        )

        for call in transport.calls:
            self.assertNotIn("merge", call.url.lower())
        self.assertFalse(hasattr(host, "merge"))


class FakeHTTPResponse:
    def __init__(
        self,
        status: int,
        body: bytes,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status = status
        self._body = body
        self.headers = headers or {}

    def __enter__(self) -> FakeHTTPResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def getcode(self) -> int:
        return self.status

    def read(self) -> bytes:
        return self._body


class UrllibTransportTests(unittest.TestCase):
    def test_request_maps_method_headers_body_and_timeout(self) -> None:
        transport = clients.UrllibTransport()
        response = FakeHTTPResponse(
            200, b'{"ok":true}', {"Content-Type": "application/json"}
        )
        with mock.patch.object(
            clients.urllib.request,
            "urlopen",
            return_value=response,
        ) as urlopen:
            result = transport.request(
                "POST",
                "https://api.example.test/check-runs",
                {"Authorization": "Bearer value"},
                b'{"name":"x"}',
                4.5,
            )

        self.assertEqual(result.status, 200)
        self.assertEqual(result.body, b'{"ok":true}')
        self.assertEqual(
            result.headers["Content-Type"], "application/json"
        )
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.example.test/check-runs")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.data, b'{"name":"x"}')
        self.assertEqual(
            request.headers["Authorization"], "Bearer value"
        )
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 4.5)

    def test_request_uses_the_configured_default_timeout(self) -> None:
        transport = clients.UrllibTransport(default_timeout=2.5)
        response = FakeHTTPResponse(204, b"")
        with mock.patch.object(
            clients.urllib.request,
            "urlopen",
            return_value=response,
        ) as urlopen:
            transport.request(
                "POST",
                "https://api.example.test/x",
                {},
                b"{}",
            )

        self.assertEqual(urlopen.call_args.kwargs["timeout"], 2.5)

    def test_http_error_becomes_a_response(self) -> None:
        transport = clients.UrllibTransport()
        error = urllib.error.HTTPError(
            "https://api.example.test/x",
            401,
            "Unauthorized",
            None,
            io.BytesIO(b'{"message":"no"}'),
        )
        with mock.patch.object(
            clients.urllib.request, "urlopen", side_effect=error
        ):
            result = transport.request(
                "POST",
                "https://api.example.test/x",
                {},
                b"{}",
                1.0,
            )

        self.assertEqual(result.status, 401)
        self.assertEqual(result.body, b'{"message":"no"}')

    def test_timeout_raises_a_safe_transport_error(self) -> None:
        transport = clients.UrllibTransport()
        with mock.patch.object(
            clients.urllib.request,
            "urlopen",
            side_effect=TimeoutError("secret-token"),
        ):
            with self.assertRaises(clients.TransportTimeout) as caught:
                transport.request(
                    "POST",
                    "https://api.example.test/x",
                    {},
                    b"{}",
                    1.0,
                )

        self.assertIn("timed out", str(caught.exception))
        self.assertNotIn("secret-token", str(caught.exception))

    def test_non_https_urls_are_refused_before_any_request(self) -> None:
        transport = clients.UrllibTransport()
        with mock.patch.object(
            clients.urllib.request,
            "urlopen",
            side_effect=AssertionError("network used"),
        ) as urlopen:
            with self.assertRaises(clients.TransportError):
                transport.request(
                    "POST",
                    "http://api.example.test/x",
                    {},
                    b"{}",
                    1.0,
                )

        self.assertEqual(urlopen.call_count, 0)


if __name__ == "__main__":
    unittest.main()
