from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import socket
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from unittest import mock

REPO = repo_root()
ADAPTER_TOOL = REPO / "scripts" / "ops" / "github_ruleset_adapter.py"
APPLY_TOOL = REPO / "scripts" / "ops" / "ruleset_apply.py"
PLAN_TOOL = REPO / "tools" / "ruleset_plan.py"

TOKEN = "ghp_test_secret_value"
BASE = "https://api.github.test"
REPO_SLUG = "owner/repo"
RULESET_ID = 27826412
RULESET_URL = f"{BASE}/repos/{REPO_SLUG}/rulesets/{RULESET_ID}"
LIVE_RULESET_URL = (
    f"https://api.github.com/repos/{REPO_SLUG}/rulesets/{RULESET_ID}"
)
VERDICT = "change-harness/verdict"
ROOT_APPROVAL = "change-harness/root-approval"
ADJUDICATOR = 4242
ACTIONS_APP = 15368


def load_tool(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
        sys.modules.pop(spec.name, None)
    return module


def canonical(document: Any) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


class FakeTransport:
    def __init__(self, response: Any = None) -> None:
        self.response = response
        self.responses: list[Any] = []
        self.calls: list[dict[str, Any]] = []

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout: float,
    ) -> Any:
        self.calls.append(
            {
                "body": body,
                "headers": dict(headers),
                "method": method,
                "timeout": timeout,
                "url": url,
            }
        )
        item = self.responses.pop(0) if self.responses else self.response
        if isinstance(item, BaseException):
            raise item
        return item


class FakeResponse:
    def __init__(
        self, status: int, payload: bytes = b"", headers: dict[str, str] | None = None
    ) -> None:
        self.status = status
        self.payload = payload
        self.headers = headers or {}

    def read(self) -> bytes:
        return self.payload

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


class GitHubRulesetAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = load_tool("github_ruleset_adapter_under_test", ADAPTER_TOOL)
        self.transport = FakeTransport()

    def http(
        self,
        status: int,
        payload: Any = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        return self.adapter.HttpResponse(status, payload, headers or {})

    def make_adapter(
        self, transport: FakeTransport | None = None, **overrides: Any
    ) -> Any:
        arguments: dict[str, Any] = {
            "base_url": BASE,
            "repo": REPO_SLUG,
            "ruleset_id": RULESET_ID,
            "sleep": lambda seconds: None,
            "token_provider": lambda: TOKEN,
            "transport": self.transport if transport is None else transport,
        }
        arguments.update(overrides)
        return self.adapter.GitHubRulesetAdapter(**arguments)

    def test_get_uses_exact_url_headers_and_no_body(self) -> None:
        transport = FakeTransport(self.http(200, {"id": RULESET_ID}))
        adapter = self.make_adapter(transport)

        self.assertEqual(adapter.get(), {"id": RULESET_ID})

        self.assertEqual(len(transport.calls), 1)
        call = transport.calls[0]
        self.assertEqual(call["method"], "GET")
        self.assertEqual(call["url"], RULESET_URL)
        self.assertIsNone(call["body"])
        self.assertEqual(call["timeout"], 30.0)
        self.assertEqual(
            call["headers"],
            {
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {TOKEN}",
                "User-Agent": "change-harness-ruleset-apply",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        self.assertNotIn(TOKEN, RULESET_URL)

    def test_update_uses_exact_url_body_and_headers(self) -> None:
        body = {
            "name": "main protection",
            "target": "branch",
            "enforcement": "active",
            "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
            "bypass_actors": [],
            "rules": [{"type": "deletion"}],
        }
        transport = FakeTransport(
            self.http(200, {"id": RULESET_ID, "name": "main protection"})
        )
        adapter = self.make_adapter(transport)

        result = adapter.update(body)

        call = transport.calls[0]
        self.assertEqual(call["method"], "PUT")
        self.assertEqual(call["url"], RULESET_URL)
        self.assertEqual(call["body"], canonical(body))
        self.assertEqual(
            call["headers"],
            {
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {TOKEN}",
                "Content-Type": "application/json",
                "User-Agent": "change-harness-ruleset-apply",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        self.assertEqual(
            result["request_body_digest"],
            "sha256:" + hashlib.sha256(canonical(body)).hexdigest(),
        )
        self.assertEqual(result["adapter"], "GitHubRulesetAdapter")
        self.assertEqual(result["method"], "PUT")
        self.assertEqual(result["ruleset_id"], RULESET_ID)
        self.assertEqual(result["url"], RULESET_URL)
        self.assertEqual(result["status"], 200)
        self.assertEqual(result["response_id"], RULESET_ID)
        self.assertEqual(result["response_name"], "main protection")
        self.assertIsNotNone(result["response_body_digest"])
        self.assertNotIn(TOKEN, json.dumps(result))

        alias = adapter.apply(copy_of(body))
        self.assertEqual(transport.calls[1]["body"], canonical(body))
        self.assertEqual(alias["method"], "PUT")

    def test_update_accepts_204_without_a_body(self) -> None:
        transport = FakeTransport(self.http(204, None))
        adapter = self.make_adapter(transport)

        result = adapter.update({"name": "main protection"})

        self.assertEqual(result["status"], 204)
        self.assertIsNone(result["response_body_digest"])
        self.assertIsNone(result["response_id"])

    def test_4xx_fails_closed_without_retry(self) -> None:
        for status in (400, 401, 403, 404, 422):
            with self.subTest(status=status):
                transport = FakeTransport(self.http(status, {"message": "no"}))
                adapter = self.make_adapter(transport)
                with self.assertRaises(
                    self.adapter.GitHubRulesetAdapterError
                ) as caught:
                    adapter.get()
                self.assertEqual(caught.exception.code, "GITHUB_HTTP_ERROR")
                self.assertEqual(len(transport.calls), 1)
                self.assertNotIn(TOKEN, str(caught.exception))
                self.assertIn(str(status), str(caught.exception))

    def test_429_retries_with_retry_after_and_no_secret_log(self) -> None:
        sleeps: list[float] = []
        transport = FakeTransport(self.http(200, {"id": RULESET_ID}))
        transport.responses = [
            self.http(429, {"message": "rate limited"}, {"Retry-After": "0"})
        ]
        adapter = self.make_adapter(transport, sleep=sleeps.append)

        with self.assertLogs(self.adapter.__name__, level="WARNING") as logs:
            self.assertEqual(adapter.get(), {"id": RULESET_ID})

        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(sleeps, [0.0])
        self.assertNotIn(TOKEN, "\n".join(logs.output))

    def test_429_exhaustion_fails_closed(self) -> None:
        sleeps: list[float] = []
        transport = FakeTransport()
        transport.responses = [
            self.http(429, {"message": "rate limited"}, {"Retry-After": "1"})
            for _ in range(3)
        ]
        adapter = self.make_adapter(transport, sleep=sleeps.append, max_attempts=3)

        with self.assertRaises(self.adapter.GitHubRulesetAdapterError) as caught:
            adapter.get()

        self.assertEqual(caught.exception.code, "GITHUB_RETRY_EXHAUSTED")
        self.assertEqual(len(transport.calls), 3)
        self.assertEqual(sleeps, [1.0, 1.0])
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_5xx_retries_then_fails_closed_when_exhausted(self) -> None:
        sleeps: list[float] = []
        transport = FakeTransport(self.http(200, {"id": RULESET_ID}))
        transport.responses = [self.http(502, None), self.http(503, None)]
        adapter = self.make_adapter(transport, sleep=sleeps.append)

        self.assertEqual(adapter.get(), {"id": RULESET_ID})
        self.assertEqual(len(transport.calls), 3)
        self.assertEqual(sleeps, [1.0, 2.0])

        exhausted = FakeTransport()
        exhausted.responses = [self.http(500, None) for _ in range(2)]
        adapter = self.make_adapter(
            exhausted, sleep=lambda seconds: None, max_attempts=2
        )
        with self.assertRaises(self.adapter.GitHubRulesetAdapterError) as caught:
            adapter.get()
        self.assertEqual(caught.exception.code, "GITHUB_RETRY_EXHAUSTED")
        self.assertEqual(len(exhausted.calls), 2)

    def test_timeout_is_retried_then_fails_closed(self) -> None:
        sleeps: list[float] = []
        transport = FakeTransport()
        transport.responses = [TimeoutError("slow") for _ in range(3)]
        adapter = self.make_adapter(transport, sleep=sleeps.append, max_attempts=3)

        with self.assertRaises(self.adapter.GitHubRulesetAdapterError) as caught:
            adapter.get()

        self.assertEqual(caught.exception.code, "GITHUB_TIMEOUT")
        self.assertEqual(len(transport.calls), 3)
        self.assertEqual(len(sleeps), 2)
        self.assertNotIn(TOKEN, str(caught.exception))

        recovered = FakeTransport(self.http(200, {"id": RULESET_ID}))
        recovered.responses = [TimeoutError("slow")]
        adapter = self.make_adapter(recovered)
        self.assertEqual(adapter.get(), {"id": RULESET_ID})
        self.assertEqual(len(recovered.calls), 2)

    def test_missing_token_fails_before_transport(self) -> None:
        for token in (None, "", "   "):
            with self.subTest(token=token):
                transport = FakeTransport(self.http(200, {"id": RULESET_ID}))
                adapter = self.make_adapter(transport, token_provider=lambda: token)
                with self.assertRaises(
                    self.adapter.GitHubRulesetAdapterError
                ) as caught:
                    adapter.get()
                self.assertEqual(caught.exception.code, "MISSING_TOKEN")
                self.assertEqual(transport.calls, [])
                self.assertNotIn(TOKEN, str(caught.exception))

        def broken_provider() -> str:
            raise RuntimeError("very-secret-provider-detail")

        transport = FakeTransport(self.http(200, {"id": RULESET_ID}))
        adapter = self.make_adapter(transport, token_provider=broken_provider)
        with self.assertRaises(self.adapter.GitHubRulesetAdapterError) as caught:
            adapter.get()
        self.assertEqual(caught.exception.code, "MISSING_TOKEN")
        self.assertEqual(transport.calls, [])
        self.assertNotIn("very-secret-provider-detail", str(caught.exception))

    def test_update_rejects_invalid_bodies_before_transport(self) -> None:
        transport = FakeTransport(self.http(200, {"id": RULESET_ID}))
        adapter = self.make_adapter(transport)
        for body in (None, [], {"bad": object()}):
            with self.subTest(body=body):
                with self.assertRaises(
                    self.adapter.GitHubRulesetAdapterError
                ) as caught:
                    adapter.update(body)
                self.assertEqual(caught.exception.code, "INVALID_REQUEST")
        self.assertEqual(transport.calls, [])

    def test_constructor_rejects_unsafe_configuration(self) -> None:
        cases: list[tuple[dict[str, Any], str]] = [
            ({"base_url": "http://api.github.test"}, "INSECURE_URL"),
            (
                {"base_url": "https://user:pass@api.github.test"},
                "INVALID_BASE_URL",
            ),
            ({"base_url": "https://api.github.test?x=1"}, "INVALID_BASE_URL"),
            ({"repo": "owner/repo/extra"}, "INVALID_REPO"),
            ({"repo": "owner/repo?x=1"}, "INVALID_REPO"),
            ({"repo": "../repo"}, "INVALID_REPO"),
            ({"repo": "owner/.."}, "INVALID_REPO"),
            ({"ruleset_id": 0}, "INVALID_RULESET_ID"),
            ({"ruleset_id": True}, "INVALID_RULESET_ID"),
            ({"ruleset_id": "27826412"}, "INVALID_RULESET_ID"),
            ({"timeout": 0}, "INVALID_TIMEOUT"),
            ({"max_attempts": 0}, "INVALID_RETRY_POLICY"),
            ({"retry_base_seconds": -1}, "INVALID_RETRY_POLICY"),
            ({"token_provider": "ghp_literal"}, "INVALID_TOKEN_PROVIDER"),
            ({"token_provider": None}, "INVALID_TOKEN_PROVIDER"),
        ]
        for overrides, code in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(
                    self.adapter.GitHubRulesetAdapterError
                ) as caught:
                    self.make_adapter(**overrides)
                self.assertEqual(caught.exception.code, code)

    def test_repr_never_contains_the_token(self) -> None:
        adapter = self.make_adapter()
        text = repr(adapter)
        self.assertIn(REPO_SLUG, text)
        self.assertIn(str(RULESET_ID), text)
        self.assertNotIn(TOKEN, text)

    def test_urllib_transport_sends_headers_body_and_timeout(self) -> None:
        transport = self.adapter.UrllibRulesetTransport()
        captured: dict[str, Any] = {}

        def fake_urlopen(request: Any, timeout: float) -> FakeResponse:
            captured["request"] = request
            captured["timeout"] = timeout
            return FakeResponse(200, b'{"id": 1}', {"Content-Type": "application/json"})

        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        with mock.patch.object(urllib.request, "urlopen", fake_urlopen):
            response = transport.request("PUT", RULESET_URL, headers, b"{}", 12.5)

        request = captured["request"]
        self.assertEqual(response.status, 200)
        self.assertEqual(response.payload, {"id": 1})
        self.assertEqual(request.full_url, RULESET_URL)
        self.assertEqual(request.get_method(), "PUT")
        self.assertEqual(request.data, b"{}")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {TOKEN}")
        self.assertEqual(
            request.get_header("X-github-api-version"), "2022-11-28"
        )
        self.assertEqual(captured["timeout"], 12.5)
        self.assertNotIn(TOKEN, request.full_url)

        error = urllib.error.HTTPError(
            RULESET_URL, 403, "Forbidden", {}, io.BytesIO(b'{"message": "no"}')
        )
        with mock.patch.object(urllib.request, "urlopen", side_effect=error):
            response = transport.request("GET", RULESET_URL, {}, None, 1.0)
        self.assertEqual(response.status, 403)
        self.assertEqual(response.payload, {"message": "no"})

        with mock.patch.object(
            urllib.request, "urlopen", side_effect=urllib.error.URLError("down")
        ):
            with self.assertRaises(
                self.adapter.GitHubRulesetAdapterError
            ) as caught:
                transport.request("GET", RULESET_URL, {}, None, 1.0)
        self.assertEqual(caught.exception.code, "GITHUB_TRANSPORT_ERROR")
        self.assertNotIn(TOKEN, str(caught.exception))

        with self.assertRaises(self.adapter.GitHubRulesetAdapterError) as caught:
            transport.request("GET", "http://api.github.test", {}, None, 1.0)
        self.assertEqual(caught.exception.code, "INSECURE_URL")


def copy_of(document: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(document))


def ruleset(
    *,
    checks: list[dict[str, Any]] | None = None,
    strict: bool = False,
    merge_queue: bool = False,
    bypass_actors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    rules: list[dict[str, Any]] = [
        {
            "type": "required_status_checks",
            "parameters": {
                "strict_required_status_checks_policy": strict,
                "required_status_checks": checks
                if checks is not None
                else [{"context": "test", "integration_id": ACTIONS_APP}],
            },
        },
        {"type": "pull_request", "parameters": {}},
        {"type": "required_linear_history"},
        {"type": "non_fast_forward"},
        {"type": "deletion"},
    ]
    if merge_queue:
        rules.insert(
            1,
            {
                "type": "merge_queue",
                "parameters": {
                    "grouping_strategy": "ALLGREEN",
                    "merge_method": "SQUASH",
                },
            },
        )
    return {
        "id": RULESET_ID,
        "name": "main protection",
        "target": "branch",
        "source": "Agentic-Harness-Stack/change-harness",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [] if bypass_actors is None else bypass_actors,
        "rules": rules,
    }


def risky_current() -> dict[str, Any]:
    return ruleset(
        bypass_actors=[
            {
                "actor_id": 206904126,
                "actor_type": "User",
                "bypass_mode": "always",
            }
        ]
    )


class RulesetApplyAdapterIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.apply = load_tool("ruleset_apply_live_under_test", APPLY_TOOL)
        self.plan = load_tool("ruleset_plan_live_under_test", PLAN_TOOL)
        self.adapter = load_tool(
            "github_ruleset_adapter_live_under_test", ADAPTER_TOOL
        )
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.transport = FakeTransport()

    def http(
        self,
        status: int,
        payload: Any = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        return self.adapter.HttpResponse(status, payload, headers or {})

    def build_plan(self) -> dict[str, Any]:
        return self.plan.build_ruleset_plan(
            required_checks=["test"],
            required_apps={VERDICT: ADJUDICATOR, ROOT_APPROVAL: ADJUDICATOR},
            remove_bypass_actors=True,
        )

    def write(self, document: Any, name: str) -> Path:
        path = self.root / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def run_cli(
        self,
        *args: str,
        adapter: Any = None,
        transport: Any = None,
        environ: dict[str, str] | None = None,
    ) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()

        def deny(*unused: Any, **kwargs: Any) -> Any:
            raise AssertionError("network call attempted")

        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with mock.patch.object(socket, "socket", deny), mock.patch.object(
                socket, "create_connection", deny
            ), mock.patch.object(urllib.request, "urlopen", deny):
                code = self.apply.main(
                    list(args),
                    adapter=adapter,
                    transport=transport,
                    environ=environ,
                )
        return code, out.getvalue(), err.getvalue()

    def live_args(self, current: Path, desired: Path) -> list[str]:
        return [
            "--current",
            str(current),
            "--desired",
            str(desired),
            "--apply",
            "--confirm",
            "--github-repo",
            REPO_SLUG,
            "--ruleset-id",
            str(RULESET_ID),
            "--token-env",
            "GH_TOKEN",
        ]

    def test_cli_refuses_apply_without_every_github_flag(self) -> None:
        current = self.write(risky_current(), "current.json")
        desired = self.write(self.build_plan(), "desired.json")
        base = ["--current", str(current), "--desired", str(desired), "--apply"]
        cases = (
            ([], {"--github-repo", "--ruleset-id", "--token-env", "--confirm"}),
            (
                ["--github-repo", REPO_SLUG],
                {"--ruleset-id", "--token-env", "--confirm"},
            ),
            (
                ["--github-repo", REPO_SLUG, "--ruleset-id", str(RULESET_ID)],
                {"--token-env", "--confirm"},
            ),
            (
                [
                    "--github-repo",
                    REPO_SLUG,
                    "--ruleset-id",
                    str(RULESET_ID),
                    "--token-env",
                    "GH_TOKEN",
                ],
                {"--confirm"},
            ),
            (
                [
                    "--github-repo",
                    REPO_SLUG,
                    "--ruleset-id",
                    str(RULESET_ID),
                    "--confirm",
                ],
                {"--token-env"},
            ),
            (
                ["--ruleset-id", str(RULESET_ID), "--token-env", "GH_TOKEN", "--confirm"],
                {"--github-repo"},
            ),
            (
                ["--github-repo", REPO_SLUG, "--token-env", "GH_TOKEN", "--confirm"],
                {"--ruleset-id"},
            ),
        )
        for extra, missing in cases:
            with self.subTest(missing=missing):
                code, out, err = self.run_cli(*base, *extra, environ={})
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertIn("OFFLINE_ADAPTER_REQUIRED", err)
                self.assertIn("adapter", err)
                self.assertIn("No GitHub API call was made", err)
                for option in missing:
                    self.assertIn(option, err)

        code, out, err = self.run_cli("--apply")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("OFFLINE_ADAPTER_REQUIRED", err)

    def test_cli_refuses_without_the_named_token(self) -> None:
        current = self.write(risky_current(), "current.json")
        desired = self.write(self.build_plan(), "desired.json")
        args = self.live_args(current, desired)
        for environ in ({}, {"GH_TOKEN": ""}, {"GH_TOKEN": "   "}):
            with self.subTest(environ=environ):
                code, out, err = self.run_cli(
                    *args, transport=self.transport, environ=environ
                )
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertIn("MISSING_TOKEN", err)
                self.assertIn("GH_TOKEN", err)
                self.assertIn("No GitHub API call was made", err)
                self.assertEqual(self.transport.calls, [])

    def test_cli_applies_metadata_only_through_the_github_adapter(self) -> None:
        current_document = risky_current()
        desired_document = self.build_plan()
        current = self.write(current_document, "current.json")
        desired = self.write(desired_document, "desired.json")
        transport = FakeTransport(
            self.http(200, {"id": RULESET_ID, "name": "main protection"})
        )

        code, out, err = self.run_cli(
            *self.live_args(current, desired),
            transport=transport,
            environ={"GH_TOKEN": TOKEN},
        )

        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        result = json.loads(out)
        self.assertEqual(result["schema"], self.apply.APPLY_SCHEMA)
        self.assertTrue(result["applied"])
        metadata = result["result"]
        self.assertEqual(metadata["adapter"], "GitHubRulesetAdapter")
        self.assertEqual(metadata["method"], "PUT")
        self.assertEqual(metadata["ruleset_id"], RULESET_ID)
        self.assertEqual(metadata["url"], LIVE_RULESET_URL)
        self.assertEqual(metadata["status"], 200)
        self.assertNotIn(TOKEN, out)
        self.assertNotIn(TOKEN, err)

        expected = self.apply.build_apply_request(
            current_document, desired_document, confirm=True
        )
        self.assertEqual(len(transport.calls), 1)
        call = transport.calls[0]
        self.assertEqual(call["method"], "PUT")
        self.assertEqual(call["url"], LIVE_RULESET_URL)
        self.assertEqual(call["body"], canonical(expected))
        self.assertEqual(call["headers"]["Authorization"], f"Bearer {TOKEN}")
        self.assertEqual(
            call["headers"]["Content-Type"], "application/json"
        )
        self.assertNotIn(TOKEN, call["url"])

    def test_apply_ruleset_does_not_auto_create_or_read_a_token(self) -> None:
        request = self.apply.build_apply_request(
            risky_current(), self.build_plan(), confirm=True
        )
        with mock.patch.dict(
            os.environ, {"GH_TOKEN": TOKEN, "GITHUB_TOKEN": TOKEN}
        ):
            with self.assertRaises(self.apply.ApplyError) as caught:
                self.apply.apply_ruleset(request)
        self.assertEqual(caught.exception.code, "OFFLINE_ADAPTER_REQUIRED")
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_cli_refuses_an_invalid_repo_before_any_request(self) -> None:
        current = self.write(risky_current(), "current.json")
        desired = self.write(self.build_plan(), "desired.json")
        args = self.live_args(current, desired)
        args[args.index(REPO_SLUG)] = "owner/repo/extra"

        code, out, err = self.run_cli(
            *args, transport=self.transport, environ={"GH_TOKEN": TOKEN}
        )

        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("INVALID_REPO", err)
        self.assertEqual(self.transport.calls, [])
        self.assertNotIn(TOKEN, err)

    def test_cli_requires_a_positive_ruleset_id(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as caught:
                self.apply.main(
                    ["--apply", "--ruleset-id", "0"],
                    environ={"GH_TOKEN": TOKEN},
                )
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("positive integer", err.getvalue())

    def test_injected_adapter_path_still_needs_only_confirm(self) -> None:
        current = self.write(risky_current(), "current.json")
        desired = self.write(self.build_plan(), "desired.json")

        class FakeAdapter:
            def __init__(self) -> None:
                self.requests: list[dict[str, Any]] = []

            def apply(self, request: dict[str, Any]) -> dict[str, Any]:
                self.requests.append(request)
                return {"id": RULESET_ID, "updated": True}

        adapter = FakeAdapter()
        code, out, err = self.run_cli(
            "--current",
            str(current),
            "--desired",
            str(desired),
            "--apply",
            "--confirm",
            adapter=adapter,
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertEqual(len(adapter.requests), 1)
        result = json.loads(out)
        self.assertEqual(result["result"]["id"], RULESET_ID)


if __name__ == "__main__":
    unittest.main()
