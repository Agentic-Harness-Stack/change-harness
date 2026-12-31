"""Integration tests for the cloud reviewer runner execution path."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import contextlib
import hashlib
import http.server
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable
from unittest import mock

from change_harness import cli
from change_harness.evidence import dsse
from change_harness.review import reviewers

REPO_ROOT = repo_root()
NODE = shutil.which("node")
PASSWORD = "reviewer-password-" + "x" * 20
BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
POLICY = "sha256:" + "d" * 64
HTTP_TOKEN = "http-reviewer-token-1234567890"
WORKBUDDY_KEY = "workbuddy-secret-key-1234567890"
KILO_KEY = "kilo-secret-key-1234567890"
COZE_API_TOKEN_VALUE = "coze-api-secret-token-1234567890"

requires_node = unittest.skipUnless(NODE, "node is required for reviewer signing tests")

GENERATE_KEYPAIR_JS = r"""
const crypto = require("crypto");
const fs = require("fs");
const { publicKey, privateKey } = crypto.generateKeyPairSync("ec", {
  namedCurve: "prime256v1",
});
const encrypted = privateKey.export({
  type: "pkcs8",
  format: "pem",
  cipher: "aes-256-cbc",
  passphrase: process.argv[3],
});
const pub = publicKey.export({ type: "spki", format: "pem" });
fs.writeFileSync(process.argv[1], encrypted);
fs.writeFileSync(process.argv[2], pub);
"""

VERIFY_JS = r"""
const crypto = require("crypto");
const fs = require("fs");
const chunks = [];
process.stdin.on("data", (chunk) => chunks.push(chunk));
process.stdin.on("end", () => {
  const key = crypto.createPublicKey({ key: fs.readFileSync(process.argv[1]), format: "pem" });
  const ok = crypto.verify(
    "sha256",
    Buffer.concat(chunks),
    key,
    Buffer.from(process.env.CH_TEST_SIGNATURE, "base64"),
  );
  process.exit(ok ? 0 : 1);
});
"""


def generate_keypair(directory: Path, password: str = PASSWORD) -> tuple[Path, Path, str]:
    private_path = directory / "private.key"
    public_path = directory / "public.pub"
    subprocess.run(
        [str(NODE), "-e", GENERATE_KEYPAIR_JS, "--", str(private_path), str(public_path), password],
        check=True,
        capture_output=True,
        text=True,
    )
    key_id = hashlib.sha256(public_path.read_bytes()).hexdigest()
    return private_path, public_path, key_id


def verify_node(public_key: bytes, pae: bytes, signature_b64: str) -> bool:
    with tempfile.TemporaryDirectory() as raw_tmp:
        pub_path = Path(raw_tmp) / "public.pub"
        pub_path.write_bytes(public_key)
        completed = subprocess.run(
            [str(NODE), "-e", VERIFY_JS, "--", str(pub_path)],
            input=pae,
            env={"PATH": os.environ.get("PATH", ""), "CH_TEST_SIGNATURE": signature_b64},
            capture_output=True,
            check=False,
        )
    return completed.returncode == 0


@contextlib.contextmanager
def http_server(
    responder: Callable[[int, bytes], tuple[int, Any]],
):
    requests: list[dict[str, Any]] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def _respond(self, raw: bytes) -> None:
            requests.append(
                {
                    "method": "GET" if isinstance(self.command, str) and self.command == "GET" else "POST",
                    "path": self.path,
                    "headers": {key.lower(): value for key, value in self.headers.items()},
                    "body": raw,
                }
            )
            try:
                status, body = responder(len(requests), raw)
            except Exception as exc:  # noqa: BLE001 - report test server errors as 500
                status, body = 500, {"error": type(exc).__name__}
            if isinstance(body, str):
                payload = body.encode("utf-8")
            elif isinstance(body, bytes):
                payload = body
            else:
                payload = json.dumps(body).encode("utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            self._respond(self.rfile.read(length))

        def do_GET(self) -> None:
            self._respond(b"")

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1], requests
    finally:
        server.shutdown()
        server.server_close()


@contextlib.contextmanager
def delayed_http_server(
    *,
    header_delay: float,
    body_delay: float,
    payload: str,
):
    requests: list[int] = []
    payload_bytes = payload.encode("utf-8")

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            self.rfile.read(length)
            requests.append(1)
            time.sleep(header_delay)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload_bytes)))
                self.end_headers()
                self.wfile.flush()
                time.sleep(body_delay)
                self.wfile.write(payload_bytes)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1], requests
    finally:
        server.shutdown()
        server.server_close()


def result_document(
    *,
    verdict: str = "APPROVE",
    findings: list[dict[str, Any]] | None = None,
    include_binding: bool = True,
) -> dict[str, Any]:
    document: dict[str, Any] = {
        "schema": "change-harness/reviewer-result/v0.1",
        "verdict": verdict,
        "findings": findings if findings is not None else [],
    }
    if include_binding:
        document.update(
            {
                "repo": "owner/repo",
                "base_sha": BASE,
                "head_sha": HEAD,
                "tree_sha": TREE,
            }
        )
    return document


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = cli.main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


@requires_node
class ReviewerRunnerIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._key_temp = tempfile.TemporaryDirectory()
        cls.key_dir = Path(cls._key_temp.name)
        cls.private_key_path, cls.public_key_path, cls.key_id = generate_keypair(
            cls.key_dir
        )
        cls.private_key_b64 = base64.b64encode(
            cls.private_key_path.read_bytes()
        ).decode("ascii")
        cls.public_key_bytes = cls.public_key_path.read_bytes()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._key_temp.cleanup()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.diff_path = self.tmp / "change.diff"
        self.diff_path.write_text(
            "diff --git a/app.py b/app.py\n+print('hello')\n", encoding="utf-8"
        )
        self.output_dir = self.tmp / "reviewer-output"

    def runner_env(self, **overrides: str) -> dict[str, str]:
        env = {
            "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY": self.private_key_b64,
            "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY_PASSWORD": PASSWORD,
        }
        env.update(overrides)
        return env

    def runner_args(self, **overrides: Any) -> SimpleNamespace:
        values: dict[str, Any] = {
            "root": None,
            "seat": "primary_reviewer",
            "provider": "http-json",
            "request": None,
            "repo": "owner/repo",
            "change_id": "42",
            "base": BASE,
            "head": HEAD,
            "tree": TREE,
            "policy_digest": POLICY,
            "evidence_digest": None,
            "grant_id": None,
            "diff": self.diff_path,
            "output_dir": self.output_dir,
            "findings": None,
            "attestation": None,
            "principal": "agent:primary-agent",
            "vendor": "vendor-a",
            "model_family": "model-a",
            "framework": "framework-a",
            "context": "context-a",
            "key_id": None,
            "public_key": str(self.public_key_path),
            "url": None,
            "token_env": None,
            "model": None,
            "fallback_model": None,
            "kilo_api_url": None,
            "kilo_cloud_command": None,
            "workbuddy_bridge": None,
            "timeout": 5.0,
            "attempt_timeout": None,
            "retries": 0,
            "retry_delay": 0.0,
            "expires_minutes": 120,
            "signing_backend": "node",
            "cosign": "cosign",
            "node": str(NODE),
            "json": False,
        }
        values.update(overrides)
        return SimpleNamespace(**values)

    def test_http_json_runner_produces_signed_evidence(self) -> None:
        def responder(_call: int, raw: bytes) -> tuple[int, dict[str, Any]]:
            body = json.loads(raw)
            self.assertEqual(body["schema"], "change-harness/reviewer-request/v0.1")
            self.assertEqual(body["repo"], "owner/repo")
            self.assertIn("+print('hello')", body["diff"])
            self.assertEqual(body["reviewer"]["principal"], "agent:primary-agent")
            return 200, result_document(
                verdict="REJECT",
                findings=[
                    {
                        "rule_id": "SEC-1",
                        "severity": "error",
                        "path": "app.py",
                        "line": 1,
                        "message": "risky change",
                        "fix": "prove safety",
                    }
                ],
            )

        with http_server(responder) as (port, requests):
            env = self.runner_env(
                REVIEWER_HTTP_TOKEN=HTTP_TOKEN,
                CHANGE_HARNESS_KILO_API_KEY=KILO_KEY,
            )
            args = self.runner_args(
                url=f"http://127.0.0.1:{port}/review",
                token_env="REVIEWER_HTTP_TOKEN",
            )
            summary = reviewers.run_reviewer_command(args, env=env)

        self.assertEqual(len(requests), 1)
        self.assertEqual(
            requests[0]["headers"].get("authorization"), f"Bearer {HTTP_TOKEN}"
        )
        self.assertEqual(summary["schema"], "change-harness/reviewer-run/v0.1")
        self.assertEqual(summary["seat"], "primary_reviewer")
        self.assertEqual(summary["provider"], "http-json")
        self.assertEqual(summary["verdict"], "REJECT")
        self.assertEqual(summary["findings_count"], 1)
        self.assertEqual(summary["key_id"], self.key_id)
        self.assertTrue(str(summary["attestation_id"]).startswith("att-"))

        findings = json.loads((self.output_dir / "findings.json").read_text())
        self.assertEqual(findings["verdict"], "REJECT")
        self.assertEqual(findings["repo"], "owner/repo")
        self.assertEqual(findings["tree_sha"], TREE)
        self.assertEqual(
            findings["findings"],
            [
                {
                    "code": "SEC-1",
                    "severity": "high",
                    "target": "app.py:1",
                    "message": "risky change",
                    "fix": "prove safety",
                }
            ],
        )

        attestation = json.loads((self.output_dir / "attestation.json").read_text())
        self.assertEqual(
            set(attestation),
            {
                "payloadType",
                "payload",
                "signatures",
                "envelope",
                "compatibility",
            },
        )
        envelope = attestation["envelope"]
        self.assertEqual(attestation["payloadType"], envelope["payloadType"])
        self.assertEqual(attestation["payload"], envelope["payload"])
        self.assertEqual(attestation["signatures"], envelope["signatures"])
        self.assertEqual(envelope["payloadType"], dsse.PAYLOAD_TYPE)
        statement = dsse.envelope_statement(envelope)
        self.assertEqual(statement["verdict"], "REJECT")
        self.assertEqual(statement["seat"], "primary_reviewer")
        self.assertEqual(statement["principal"], "agent:primary-agent")
        self.assertEqual(statement["vendor"], "vendor-a")
        self.assertEqual(statement["model_family"], "model-a")
        self.assertEqual(statement["framework"], "framework-a")
        self.assertEqual(statement["context"], "context-a")
        self.assertEqual(statement["tree_sha"], TREE)
        self.assertEqual(statement["policy_digest"], POLICY)
        self.assertEqual(statement["repo"], "owner/repo")
        self.assertEqual(statement["base_sha"], BASE)
        self.assertEqual(statement["head_sha"], HEAD)
        self.assertEqual(
            attestation["compatibility"]["key_id"],
            envelope["signatures"][0]["keyid"],
        )
        self.assertEqual(envelope["signatures"][0]["keyid"], self.key_id)
        payload = base64.b64decode(envelope["payload"], validate=True)
        self.assertEqual(
            dsse.pae(dsse.PAYLOAD_TYPE, payload),
            reviewers.signed_attestation_bytes(
                reviewers.Attestation(
                    **{
                        name: statement[name]
                        for name in (
                            "attestation_id",
                            "change_id",
                            "repo",
                            "base_sha",
                            "head_sha",
                            "seat",
                            "principal",
                            "vendor",
                            "model_family",
                            "framework",
                            "context",
                            "verdict",
                            "issued_at",
                            "expires_at",
                            "tree_sha",
                            "policy_digest",
                            "evidence_bundle_digest",
                            "grant_id",
                        )
                    },
                    signature=envelope["signatures"][0]["sig"],
                )
            ),
        )
        self.assertTrue(
            verify_node(
                self.public_key_bytes,
                dsse.pae(dsse.PAYLOAD_TYPE, payload),
                envelope["signatures"][0]["sig"],
            )
        )
        combined = json.dumps(summary) + json.dumps(findings) + json.dumps(attestation)
        self.assertNotIn(HTTP_TOKEN, combined)
        self.assertNotIn(KILO_KEY, combined)
        self.assertNotIn(PASSWORD, combined)

    def test_http_json_retries_transient_and_fails_non_retryable(self) -> None:
        def transient(call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            if call == 1:
                return 503, {"error": "busy"}
            return 200, result_document()

        with http_server(transient) as (port, requests):
            args = self.runner_args(
                url=f"http://127.0.0.1:{port}/review",
                retries=1,
                retry_delay=0.0,
            )
            summary = reviewers.run_reviewer_command(args, env=self.runner_env())
        self.assertTrue(summary["ok"])
        self.assertEqual(len(requests), 2)

        def forbidden(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            return 400, {"error": f"bad token {HTTP_TOKEN}"}

        with http_server(forbidden) as (port, requests):
            args = self.runner_args(
                url=f"http://127.0.0.1:{port}/review",
                token_env="REVIEWER_HTTP_TOKEN",
                retries=2,
                retry_delay=0.0,
                output_dir=self.tmp / "forbidden-output",
            )
            with self.assertRaises(reviewers.RunnerProviderError) as raised:
                reviewers.run_reviewer_command(
                    args, env=self.runner_env(REVIEWER_HTTP_TOKEN=HTTP_TOKEN)
                )
        self.assertEqual(raised.exception.code, "REV-COMMAND-FAILED")
        self.assertEqual(len(requests), 1)
        self.assertNotIn(HTTP_TOKEN, str(raised.exception))
        self.assertFalse((self.tmp / "forbidden-output" / "findings.json").exists())

    def test_reviewer_retries_transient_invalid_output_and_timeout(self) -> None:
        calls = {"n": 0}

        def flaky(_call: int, _raw: bytes) -> tuple[int, str]:
            calls["n"] += 1
            if calls["n"] == 1:
                return 200, "not-json"
            return 200, result_document()

        with http_server(flaky) as (port, requests):
            args = self.runner_args(
                url=f"http://127.0.0.1:{port}/review",
                retries=1,
                retry_delay=0.0,
                attempt_timeout=1.0,
            )
            summary = reviewers.run_reviewer_command(args, env=self.runner_env())
        self.assertTrue(summary["ok"])
        self.assertEqual(len(requests), 2)

        timeout_calls = {"n": 0}

        class TimeoutProvider:
            def complete(self, _request: Any, _metadata: Any, _timeout: float) -> dict[str, Any]:
                timeout_calls["n"] += 1
                if timeout_calls["n"] == 1:
                    raise reviewers.RunnerTimeout("provider timed out")
                return result_document()

        with mock.patch.object(reviewers, "_build_provider", return_value=TimeoutProvider()):
            args = self.runner_args(
                url="http://127.0.0.1:9/review",
                timeout=1.0,
                attempt_timeout=0.05,
                retries=1,
                retry_delay=0.0,
                output_dir=self.tmp / "timeout-retry-output",
            )
            summary = reviewers.run_reviewer_command(args, env=self.runner_env())
        self.assertTrue(summary["ok"])
        self.assertEqual(timeout_calls["n"], 2)

    def test_runner_honors_per_attempt_timeout_from_cli_and_env(self) -> None:
        observed: list[float] = []

        class RecordingProvider:
            def complete(
                self, _request: Any, _metadata: Any, timeout: float
            ) -> dict[str, Any]:
                observed.append(timeout)
                return result_document()

        cases: list[tuple[str, dict[str, Any], dict[str, str], float]] = [
            (
                "cli",
                {"attempt_timeout": 0.25},
                {},
                0.25,
            ),
            (
                "env",
                {"attempt_timeout": None},
                {"CH_REVIEW_ATTEMPT_TIMEOUT_SECONDS": "0.3"},
                0.3,
            ),
        ]
        for name, arg_overrides, env_overrides, expected in cases:
            with self.subTest(source=name):
                observed.clear()
                with mock.patch.object(
                    reviewers, "_build_provider", return_value=RecordingProvider()
                ):
                    args = self.runner_args(
                        url="http://127.0.0.1:9/review",
                        timeout=10.0,
                        retries=2,
                        output_dir=self.tmp / f"attempt-timeout-{name}",
                        **arg_overrides,
                    )
                    summary = reviewers.run_reviewer_command(
                        args, env=self.runner_env(**env_overrides)
                    )
                self.assertTrue(summary["ok"])
                self.assertEqual(len(observed), 1)
                self.assertAlmostEqual(observed[0], expected, places=6)

    def test_reviewer_retries_schema_invalid_output_but_not_binding_or_secret(
        self,
    ) -> None:
        calls = {"n": 0}

        def schema_flaky(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            calls["n"] += 1
            if calls["n"] == 1:
                return 200, {"verdict": "MAYBE", "findings": []}
            return 200, result_document()

        with http_server(schema_flaky) as (port, requests):
            args = self.runner_args(
                url=f"http://127.0.0.1:{port}/review",
                retries=1,
                retry_delay=0.0,
                output_dir=self.tmp / "schema-retry-output",
            )
            summary = reviewers.run_reviewer_command(args, env=self.runner_env())
        self.assertTrue(summary["ok"])
        self.assertEqual(len(requests), 2)

        def mismatched(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            document = result_document()
            document["head_sha"] = "c" * 40
            return 200, document

        with http_server(mismatched) as (port, requests):
            args = self.runner_args(
                url=f"http://127.0.0.1:{port}/review",
                retries=2,
                retry_delay=0.0,
                output_dir=self.tmp / "binding-output",
            )
            with self.assertRaises(reviewers.RunnerBindingError) as raised:
                reviewers.run_reviewer_command(args, env=self.runner_env())
        self.assertEqual(raised.exception.code, "REV-BINDING-MISMATCH")
        self.assertEqual(len(requests), 1)
        self.assertFalse((self.tmp / "binding-output" / "findings.json").exists())

        def leaked(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            return 200, result_document(
                findings=[
                    {
                        "code": "LEAK",
                        "severity": "error",
                        "target": "app.py",
                        "message": f"echoed {HTTP_TOKEN}",
                    }
                ]
            )

        with http_server(leaked) as (port, requests):
            args = self.runner_args(
                url=f"http://127.0.0.1:{port}/review",
                retries=2,
                retry_delay=0.0,
                output_dir=self.tmp / "secret-output",
            )
            with self.assertRaises(reviewers.RunnerOutputError) as raised:
                reviewers.run_reviewer_command(
                    args, env=self.runner_env(REVIEWER_HTTP_TOKEN=HTTP_TOKEN)
                )
        self.assertEqual(raised.exception.code, "REV-OUTPUT-INVALID")
        self.assertEqual(len(requests), 1)
        self.assertNotIn(HTTP_TOKEN, str(raised.exception))
        self.assertFalse((self.tmp / "secret-output" / "findings.json").exists())

    def test_http_json_timeout_fails_closed(self) -> None:
        def slow(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            time.sleep(0.4)
            return 200, result_document()

        started = time.monotonic()
        with http_server(slow) as (port, _requests):
            args = self.runner_args(
                url=f"http://127.0.0.1:{port}/review",
                timeout=0.05,
                retries=0,
                output_dir=self.tmp / "timeout-output",
            )
            with self.assertRaises(reviewers.RunnerTimeout) as raised:
                reviewers.run_reviewer_command(args, env=self.runner_env())
        self.assertEqual(raised.exception.code, "REV-TIMEOUT")
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertFalse((self.tmp / "timeout-output" / "attestation.json").exists())

    def test_strict_json_provider_output_rejected(self) -> None:
        def duplicate(_call: int, _raw: bytes) -> tuple[int, str]:
            return (
                200,
                '{"schema":"change-harness/reviewer-result/v0.1",'
                '"verdict":"APPROVE","verdict":"REJECT","findings":[]}',
            )

        with http_server(duplicate) as (port, _requests):
            args = self.runner_args(
                url=f"http://127.0.0.1:{port}/review",
                output_dir=self.tmp / "duplicate-output",
            )
            with self.assertRaises(reviewers.RunnerOutputError) as raised:
                reviewers.run_reviewer_command(args, env=self.runner_env())
        self.assertEqual(raised.exception.code, "REV-OUTPUT-INVALID")

        def fenced(_call: int, _raw: bytes) -> tuple[int, str]:
            return 200, "```json\n" + json.dumps(result_document()) + "\n```"

        with http_server(fenced) as (port, _requests):
            args = self.runner_args(
                url=f"http://127.0.0.1:{port}/review",
                output_dir=self.tmp / "fenced-output",
            )
            with self.assertRaises(reviewers.RunnerOutputError):
                reviewers.run_reviewer_command(args, env=self.runner_env())

    def test_workbuddy_bridge_dispatch_env_and_failure_redaction(self) -> None:
        log_path = self.tmp / "bridge-log.json"
        marker_path = self.tmp / "fail-marker"
        bridge = self.tmp / "fake_bridge.py"
        bridge.write_text(
            """#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

LOG_PATH = Path(__LOG_PATH__)
MARKER_PATH = Path(__MARKER_PATH__)
args = sys.argv[1:]
request = json.loads(Path(args[args.index("--request") + 1]).read_text())
output = Path(args[args.index("--output") + 1])
log = {
    "argv": args,
    "request_schema": request.get("schema"),
    "request_repo": request.get("repo"),
    "api_key_env": os.environ.get("WORKBUDDY_API_KEY_ENV"),
    "has_key": bool(os.environ.get("CHANGE_HARNESS_WORKBUDDY_API_KEY")),
    "workbuddy_url": os.environ.get("WORKBUDDY_API_URL"),
    "leaked_kilo_key": "CHANGE_HARNESS_KILO_API_KEY" in os.environ,
}
LOG_PATH.write_text(json.dumps(log))
if MARKER_PATH.exists():
    print(
        "REV-COMMAND-FAILED: transport error "
        + os.environ.get("CHANGE_HARNESS_WORKBUDDY_API_KEY", ""),
        file=sys.stderr,
    )
    raise SystemExit(3)
document = {
    "schema": "change-harness/reviewer-result/v0.1",
    "verdict": "APPROVE",
    "repo": request["repo"],
    "base_sha": request["base_sha"],
    "head_sha": request["head_sha"],
    "tree_sha": request["tree_sha"],
    "findings": [],
}
output.write_text(json.dumps(document))
""".replace("__LOG_PATH__", json.dumps(str(log_path))).replace("__MARKER_PATH__", json.dumps(str(marker_path))),
            encoding="utf-8",
        )
        env = self.runner_env(
            CHANGE_HARNESS_WORKBUDDY_API_KEY=WORKBUDDY_KEY,
            CHANGE_HARNESS_KILO_API_KEY=KILO_KEY,
            WORKBUDDY_API_URL="https://workbuddy.example.invalid",
            WORKBUDDY_ENTERPRISE_ID="ent-1",
            WORKBUDDY_AGENT_ID="agent-1",
        )
        args = self.runner_args(
            provider="workbuddy",
            workbuddy_bridge=bridge,
            output_dir=self.tmp / "workbuddy-output",
        )
        summary = reviewers.run_reviewer_command(args, env=env)
        self.assertTrue(summary["ok"])
        log = json.loads(log_path.read_text())
        self.assertEqual(log["request_schema"], "change-harness/reviewer-request/v0.1")
        self.assertEqual(log["request_repo"], "owner/repo")
        self.assertEqual(log["api_key_env"], "CHANGE_HARNESS_WORKBUDDY_API_KEY")
        self.assertTrue(log["has_key"])
        self.assertEqual(log["workbuddy_url"], "https://workbuddy.example.invalid")
        self.assertFalse(log["leaked_kilo_key"])
        self.assertNotIn(WORKBUDDY_KEY, json.dumps(log["argv"]))
        self.assertNotIn(self.private_key_b64, json.dumps(log["argv"]))
        self.assertTrue((self.tmp / "workbuddy-output" / "attestation.json").is_file())

        missing_env = self.runner_env()
        with self.assertRaises(reviewers.RunnerConfigError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(provider="workbuddy", workbuddy_bridge=bridge),
                env=missing_env,
            )
        self.assertEqual(raised.exception.code, "REV-RUNNER-MISSING")

        marker_path.write_text("fail", encoding="utf-8")
        failing_env = dict(env)
        with self.assertRaises(reviewers.RunnerProviderError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="workbuddy",
                    workbuddy_bridge=bridge,
                    output_dir=self.tmp / "workbuddy-fail-output",
                ),
                env=failing_env,
            )
        self.assertNotIn(WORKBUDDY_KEY, str(raised.exception))
        self.assertEqual(raised.exception.code, "REV-COMMAND-FAILED")
        self.assertFalse((self.tmp / "workbuddy-fail-output" / "findings.json").exists())

    def test_kilo_cloud_gateway_adapter_and_fail_closed(self) -> None:
        def responder(_call: int, raw: bytes) -> tuple[int, dict[str, Any]]:
            body = json.loads(raw)
            self.assertEqual(body["model"], "test/model")
            self.assertEqual(body["messages"][0]["role"], "system")
            self.assertIn("untrusted", body["messages"][0]["content"].lower())
            self.assertIn("BEGIN UNTRUSTED DIFF", body["messages"][1]["content"])
            content = json.dumps(
                result_document(
                    findings=[
                        {
                            "code": "K-1",
                            "severity": "medium",
                            "target": "app.py",
                            "message": "consider edge case",
                            "fix": "add a test",
                        }
                    ]
                )
            )
            return 200, {"choices": [{"message": {"content": content}}]}

        with http_server(responder) as (port, requests):
            env = self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY)
            args = self.runner_args(
                provider="kilo-cloud",
                model="test/model",
                kilo_api_url=f"http://127.0.0.1:{port}/api/v1/chat/completions",
                output_dir=self.tmp / "kilo-output",
            )
            summary = reviewers.run_reviewer_command(args, env=env)
        self.assertEqual(summary["findings_count"], 1)
        self.assertEqual(len(requests), 1)
        self.assertEqual(
            requests[0]["headers"].get("authorization"), f"Bearer {KILO_KEY}"
        )
        self.assertNotIn(KILO_KEY.encode(), requests[0]["body"])
        self.assertTrue((self.tmp / "kilo-output" / "attestation.json").is_file())

        with self.assertRaises(reviewers.RunnerConfigError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="kilo-cloud",
                    kilo_api_url="https://example.invalid/api/v1/chat/completions",
                ),
                env=self.runner_env(),
            )
        self.assertEqual(raised.exception.code, "REV-RUNNER-MISSING")

        def malformed(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            return 401, {"error": f"bad key {KILO_KEY}"}

        with http_server(malformed) as (port, _requests):
            args = self.runner_args(
                provider="kilo-cloud",
                kilo_api_url=f"http://127.0.0.1:{port}/api/v1/chat/completions",
                output_dir=self.tmp / "kilo-bad-output",
            )
            with self.assertRaises(reviewers.RunnerProviderError) as raised:
                reviewers.run_reviewer_command(
                    args, env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY)
                )
        self.assertNotIn(KILO_KEY, str(raised.exception))
        self.assertFalse((self.tmp / "kilo-bad-output" / "findings.json").exists())

    def test_kilo_cloud_timeout_retries_with_per_attempt_diagnostics(self) -> None:
        def stalled(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            time.sleep(0.25)
            return 200, {
                "choices": [
                    {"message": {"content": json.dumps(result_document())}}
                ]
            }

        stderr = io.StringIO()
        started = time.monotonic()
        with http_server(stalled) as (port, requests):
            args = self.runner_args(
                provider="kilo-cloud",
                kilo_api_url=f"http://127.0.0.1:{port}/api/v1/chat/completions",
                timeout=0.25,
                attempt_timeout=0.05,
                retries=2,
                retry_delay=0.0,
                output_dir=self.tmp / "kilo-timeout-output",
            )
            with contextlib.redirect_stderr(stderr):
                with self.assertRaises(reviewers.RunnerTimeout) as raised:
                    reviewers.run_reviewer_command(
                        args,
                        env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY),
                    )
        elapsed = time.monotonic() - started
        self.assertEqual(raised.exception.code, "REV-TIMEOUT")
        self.assertEqual(len(requests), 3)
        self.assertLess(elapsed, 1.5)
        message = raised.exception.message
        for attempt in (1, 2, 3):
            self.assertIn(f"attempt {attempt}/3 outcome=attempt_timeout", message)
            self.assertIn(f"reviewer attempt {attempt}/3 outcome=attempt_timeout", stderr.getvalue())
        self.assertIn("REV-TIMEOUT: Kilo Cloud reviewer timed out", message)
        self.assertIn("elapsed=", message)
        self.assertNotIn(KILO_KEY, message)
        self.assertNotIn(KILO_KEY, stderr.getvalue())
        self.assertFalse((self.tmp / "kilo-timeout-output" / "findings.json").exists())

    def test_kilo_cloud_invalid_json_retries_with_parse_feedback(self) -> None:
        calls: list[dict[str, Any]] = []

        def responder(call: int, raw: bytes) -> tuple[int, dict[str, Any]]:
            calls.append(json.loads(raw))
            if call == 1:
                content = (
                    '{"schema":"change-harness/reviewer-result/v0.1",'
                    '"verdict":"APPROVE","findings":['
                )
            else:
                content = json.dumps(result_document())
            return 200, {
                "id": f"resp-{call}",
                "model": "deepseek/deepseek-v4.1-flash-1214",
                "choices": [
                    {"finish_reason": "stop", "message": {"content": content}}
                ],
            }

        with http_server(responder) as (port, _requests):
            args = self.runner_args(
                provider="kilo-cloud",
                kilo_api_url=f"http://127.0.0.1:{port}/api/v1/chat/completions",
                timeout=1.0,
                attempt_timeout=0.5,
                retries=1,
                retry_delay=0.0,
                output_dir=self.tmp / "kilo-feedback-output",
            )
            summary = reviewers.run_reviewer_command(
                args,
                env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY),
            )
        self.assertTrue(summary["ok"])
        self.assertEqual(len(calls), 2)
        self.assertNotIn("RETRY CORRECTION", calls[0]["messages"][1]["content"])
        second = calls[1]["messages"][1]["content"]
        self.assertIn("RETRY CORRECTION", second)
        self.assertIn("Previous attempt failed strict JSON/schema validation", second)
        self.assertIn("not strict JSON", second)
        self.assertIn("return ONLY one complete JSON object", second)

    def test_kilo_cloud_repairs_control_chars_and_trailing_comma(self) -> None:
        document = result_document(
            verdict="REJECT",
            findings=[
                {
                    "code": "F-1",
                    "severity": "high",
                    "target": "app.py:1",
                    "message": "line one\nline two",
                    "fix": "escape newline",
                }
            ],
        )
        # Real raw newline inside a JSON string plus a trailing comma.
        content = json.dumps(document).replace("\\n", "\n")
        content = content[:-1] + ",}"

        def responder(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            return 200, {
                "choices": [
                    {"finish_reason": "stop", "message": {"content": content}}
                ]
            }

        with http_server(responder) as (port, requests):
            args = self.runner_args(
                provider="kilo-cloud",
                kilo_api_url=f"http://127.0.0.1:{port}/api/v1/chat/completions",
                timeout=1.0,
                attempt_timeout=0.5,
                retries=0,
                retry_delay=0.0,
                output_dir=self.tmp / "kilo-repair-output",
            )
            summary = reviewers.run_reviewer_command(
                args,
                env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY),
            )
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["verdict"], "REJECT")
        self.assertEqual(len(requests), 1)

    def test_kilo_cloud_fallback_model_and_attempts_telemetry(self) -> None:
        bodies: list[dict[str, Any]] = []

        def responder(call: int, raw: bytes) -> tuple[int, dict[str, Any]]:
            bodies.append(json.loads(raw))
            if call == 1:
                return 503, {"error": "upstream"}
            return 200, {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(result_document())},
                    }
                ]
            }

        output_dir = self.tmp / "kilo-fallback-output"
        with http_server(responder) as (port, _requests):
            args = self.runner_args(
                provider="kilo-cloud",
                model="primary-model",
                fallback_model="fallback-model",
                kilo_api_url=f"http://127.0.0.1:{port}/api/v1/chat/completions",
                timeout=1.0,
                attempt_timeout=0.5,
                retries=1,
                retry_delay=0.0,
                output_dir=output_dir,
            )
            summary = reviewers.run_reviewer_command(
                args,
                env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY),
            )
        self.assertTrue(summary["ok"])
        self.assertEqual(
            [body["model"] for body in bodies], ["primary-model", "fallback-model"]
        )
        attempts_path = output_dir / "attempts.json"
        self.assertEqual(summary["attempts_path"], str(attempts_path))
        telemetry = json.loads(attempts_path.read_text(encoding="utf-8"))
        self.assertEqual(
            telemetry["schema"], "change-harness/reviewer-attempts/v0.1"
        )
        self.assertTrue(telemetry["ok"])
        self.assertEqual(telemetry["failure_codes"], {"REV-COMMAND-FAILED": 1})
        self.assertEqual(len(telemetry["attempts"]), 2)
        first, second = telemetry["attempts"]
        self.assertEqual(first["failure_class"], "provider_unavailable")
        self.assertEqual(first["model"], "primary-model")
        self.assertEqual(first["outcome"], "error")
        self.assertEqual(second["failure_class"], "success")
        self.assertEqual(second["model"], "fallback-model")
        self.assertNotIn(KILO_KEY, attempts_path.read_text(encoding="utf-8"))

    def test_oversized_reviewer_diff_is_rejected_before_provider_call(self) -> None:
        large = self.tmp / "large.diff"
        large.write_text(
            "diff --git a/a.py b/a.py\n+"
            + ("x" * (reviewers.MAX_RUNNER_REVIEW_DIFF_BYTES + 100))
            + "\n",
            encoding="utf-8",
        )
        args = self.runner_args(
            diff=str(large),
            provider="http-json",
            url="http://127.0.0.1:1/unreachable",
            output_dir=self.tmp / "oversized-diff-output",
        )
        with self.assertRaises(reviewers.RunnerConfigError) as raised:
            reviewers.run_reviewer_command(
                args,
                env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY),
            )
        message = str(raised.exception)
        self.assertEqual(raised.exception.code, "REV-RUNNER-MISSING")
        self.assertIn("too large for provider prompt", message)
        self.assertIn(str(reviewers.MAX_RUNNER_REVIEW_DIFF_BYTES), message)
        self.assertIn("exclude or split binary/generated assets", message)
        self.assertFalse((self.tmp / "oversized-diff-output" / "findings.json").exists())
        self.assertFalse((self.tmp / "oversized-diff-output" / "attempts.json").exists())

    def test_fallback_model_is_rejected_for_non_kilo_provider(self) -> None:
        args = self.runner_args(
            provider="http-json",
            fallback_model="fallback-model",
            url="http://127.0.0.1:1/unused",
        )
        with self.assertRaises(reviewers.RunnerConfigError) as raised:
            reviewers.run_reviewer_command(
                args,
                env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY),
            )
        self.assertEqual(raised.exception.code, "REV-RUNNER-MISSING")
        self.assertIn("only supported for the kilo-cloud provider", str(raised.exception))

    def test_kilo_cloud_provider_error_survives_later_timeout_attempts(self) -> None:
        calls = 0

        def responder(call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            nonlocal calls
            calls += 1
            if call == 1:
                return 500, {"error": "upstream"}
            time.sleep(0.4)
            return 200, {
                "choices": [
                    {"finish_reason": "stop", "message": {"content": "{}"}}
                ]
            }

        with http_server(responder) as (port, _requests):
            args = self.runner_args(
                provider="kilo-cloud",
                kilo_api_url=f"http://127.0.0.1:{port}/api/v1/chat/completions",
                timeout=1.0,
                attempt_timeout=0.2,
                retries=2,
                retry_delay=0.0,
                output_dir=self.tmp / "kilo-mixed-failures-output",
            )
            with self.assertRaises(reviewers.RunnerProviderError) as raised:
                reviewers.run_reviewer_command(
                    args,
                    env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY),
                )
        self.assertEqual(calls, 3)
        self.assertEqual(raised.exception.code, "REV-COMMAND-FAILED")
        message = raised.exception.message
        self.assertIn("HTTP 500", message)
        self.assertIn("failure_codes=[REV-COMMAND-FAILED=1, REV-TIMEOUT=2]", message)
        self.assertIn("attempt 1/3", message)
        self.assertIn("attempt 3/3", message)
        telemetry = json.loads(
            (self.tmp / "kilo-mixed-failures-output" / "attempts.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertFalse(telemetry["ok"])
        self.assertEqual(
            telemetry["failure_codes"],
            {"REV-COMMAND-FAILED": 1, "REV-TIMEOUT": 2},
        )
        self.assertEqual(
            [item["failure_class"] for item in telemetry["attempts"]],
            ["provider_unavailable", "timeout", "timeout"],
        )
        self.assertNotIn(
            KILO_KEY,
            (self.tmp / "kilo-mixed-failures-output" / "attempts.json").read_text(
                encoding="utf-8"
            ),
        )

    def test_kilo_cloud_http_timeout_covers_headers_and_body(self) -> None:
        payload = json.dumps(
            {
                "choices": [
                    {"message": {"content": json.dumps(result_document())}}
                ]
            }
        )
        with delayed_http_server(
            header_delay=0.3,
            body_delay=0.3,
            payload=payload,
        ) as (port, requests):
            args = self.runner_args(
                provider="kilo-cloud",
                kilo_api_url=f"http://127.0.0.1:{port}/api/v1/chat/completions",
                timeout=0.5,
                attempt_timeout=None,
                retries=0,
                output_dir=self.tmp / "kilo-slow-read-output",
            )
            started = time.monotonic()
            with self.assertRaises(reviewers.RunnerTimeout) as raised:
                reviewers.run_reviewer_command(
                    args,
                    env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY),
                )
        self.assertLess(time.monotonic() - started, 3.0)
        self.assertEqual(raised.exception.code, "REV-TIMEOUT")
        self.assertEqual(len(requests), 1)
        self.assertIn("outcome=total_timeout", raised.exception.message)

    def test_kilo_cloud_gateway_default_model_is_deepseek_v41_flash_1214(self) -> None:
        def responder(_call: int, raw: bytes) -> tuple[int, dict[str, Any]]:
            body = json.loads(raw)
            self.assertEqual(body["model"], "deepseek/deepseek-v4.1-flash-1214")
            content = json.dumps(result_document())
            return 200, {"choices": [{"message": {"content": content}}]}

        with http_server(responder) as (port, _requests):
            env = self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY)
            args = self.runner_args(
                provider="kilo-cloud",
                kilo_api_url=f"http://127.0.0.1:{port}/api/v1/chat/completions",
                output_dir=self.tmp / "kilo-default-output",
            )
            summary = reviewers.run_reviewer_command(args, env=env)
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["verdict"], "APPROVE")
        self.assertEqual(summary["findings_count"], 0)

    def test_kilo_cloud_invalid_json_error_is_bounded_redacted_and_diagnostic(self) -> None:
        long_tail = "x" * 600

        def responder(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            return 200, {
                "id": "resp_bad_json",
                "model": "anthropic/claude-sonnet-4.5",
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {
                            "content": (
                                "not strict JSON " + KILO_KEY + " " + long_tail
                            )
                        },
                    }
                ],
            }

        with http_server(responder) as (port, _requests):
            args = self.runner_args(
                provider="kilo-cloud",
                kilo_api_url=f"http://127.0.0.1:{port}/api/v1/chat/completions",
                output_dir=self.tmp / "kilo-diagnostics-output",
            )
            with self.assertRaises(reviewers.RunnerOutputError) as raised:
                reviewers.run_reviewer_command(
                    args, env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY)
                )
        message = str(raised.exception)
        self.assertEqual(raised.exception.code, "REV-OUTPUT-INVALID")
        self.assertIn("response_id='resp_bad_json'", message)
        self.assertIn("model='anthropic/claude-sonnet-4.5'", message)
        self.assertIn("finish_reason='length'", message)
        self.assertIn("excerpt=", message)
        self.assertIn("not strict JSON", message)
        self.assertNotIn(KILO_KEY, message)
        self.assertNotIn("x" * 300, message)
        self.assertLess(len(message), 1500)

    def test_kilo_cloud_missing_choices_diagnostic_has_metadata(self) -> None:
        def responder(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            return 200, {
                "id": "resp_no_choices",
                "model": "deepseek/deepseek-v4.1-flash-1214",
                "choices": [],
            }

        with http_server(responder) as (port, _requests):
            args = self.runner_args(
                provider="kilo-cloud",
                kilo_api_url=f"http://127.0.0.1:{port}/api/v1/chat/completions",
                output_dir=self.tmp / "kilo-no-choices-output",
            )
            with self.assertRaises(reviewers.RunnerOutputError) as raised:
                reviewers.run_reviewer_command(
                    args, env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY)
                )
        message = str(raised.exception)
        self.assertIn("Kilo Cloud response has no choices", message)
        self.assertIn("response_id='resp_no_choices'", message)
        self.assertIn("model='deepseek/deepseek-v4.1-flash-1214'", message)

    def test_kilo_cloud_cli_mode_invocation_and_missing_command(self) -> None:
        log_path = self.tmp / "kilo-log.json"
        fake_kilo = self.tmp / "kilo"
        fake_kilo.write_text(
            """#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

LOG_PATH = Path(__LOG_PATH__)
args = sys.argv[1:]
records = json.loads(LOG_PATH.read_text()) if LOG_PATH.exists() else []
records.append({"argv": args, "has_key_env": bool(os.environ.get("KILO_API_KEY"))})
LOG_PATH.write_text(json.dumps(records))
if args[:2] == ["cloud", "start"]:
    print(json.dumps({
        "cloudAgentSessionId": "agent_1",
        "kiloSessionId": "ses_" + "a" * 26,
        "messageId": "msg_1",
    }))
elif args[:2] == ["cloud", "result"]:
    print(json.dumps({
        "status": "completed",
        "assistant": {"text": json.dumps({"verdict": "APPROVE", "findings": []})},
    }))
else:
    raise SystemExit(2)
""".replace("__LOG_PATH__", json.dumps(str(log_path))),
            encoding="utf-8",
        )
        fake_kilo.chmod(0o755)
        env = self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY)
        args = self.runner_args(
            provider="kilo-cloud",
            kilo_cloud_command=str(fake_kilo),
            model="test/model",
            output_dir=self.tmp / "kilo-cli-output",
        )
        summary = reviewers.run_reviewer_command(args, env=env)
        self.assertTrue(summary["ok"])
        records = json.loads(log_path.read_text())
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["argv"][:2], ["cloud", "start"])
        self.assertIn("--prompt-stdin", records[0]["argv"])
        self.assertIn("--repo", records[0]["argv"])
        self.assertIn("--repo-type", records[0]["argv"])
        self.assertEqual(records[1]["argv"][:2], ["cloud", "result"])
        self.assertTrue(records[0]["has_key_env"])
        self.assertTrue(records[1]["has_key_env"])
        for record in records:
            self.assertNotIn(KILO_KEY, json.dumps(record["argv"]))

        with self.assertRaises(reviewers.RunnerConfigError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="kilo-cloud",
                    kilo_cloud_command=str(self.tmp / "missing-kilo"),
                ),
                env=self.runner_env(CHANGE_HARNESS_KILO_API_KEY=KILO_KEY),
            )
        self.assertEqual(raised.exception.code, "REV-RUNNER-MISSING")

    def test_workbuddy_code_cli_ndjson_and_bounded_redacted_diagnostics(self) -> None:
        mode_path = self.tmp / "codebuddy-mode.txt"
        fake_cli = self.tmp / "codebuddy-stream"
        fake_cli.write_text(
            """#!/usr/bin/env python3
import json
import sys
from pathlib import Path

if "--version" in sys.argv:
    print("0.0.0-test")
    raise SystemExit(0)
sys.stdin.read()
mode = Path(__MODE_PATH__).read_text(encoding="utf-8").strip()
if mode == "ndjson":
    print("banner: starting")
    print(json.dumps({"type": "assistant", "message": "working"}))
    print(json.dumps({
        "type": "result",
        "subtype": "success",
        "structured_output": {"verdict": "APPROVE", "findings": []},
    }))
elif mode == "bad":
    print("not-json " + __SECRET__ + " " + "x" * 600)
    print("stderr " + __SECRET__, file=sys.stderr)
    raise SystemExit(0)
elif mode == "empty":
    raise SystemExit(0)
else:
    raise SystemExit(2)
""".replace("__MODE_PATH__", json.dumps(str(mode_path))).replace("__SECRET__", json.dumps(WORKBUDDY_KEY)),
            encoding="utf-8",
        )
        fake_cli.chmod(0o755)
        env = self.runner_env(CHANGE_HARNESS_WORKBUDDY_API_KEY=WORKBUDDY_KEY)
        mode_path.write_text("ndjson", encoding="utf-8")
        summary = reviewers.run_reviewer_command(
            self.runner_args(
                provider="workbuddy-code-cli",
                workbuddy_code_command=str(fake_cli),
                output_dir=self.tmp / "codebuddy-ndjson-output",
            ),
            env=env,
        )
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["verdict"], "APPROVE")

        mode_path.write_text("bad", encoding="utf-8")
        with self.assertRaises(reviewers.RunnerOutputError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="workbuddy-code-cli",
                    workbuddy_code_command=str(fake_cli),
                    output_dir=self.tmp / "codebuddy-bad-diag-output",
                ),
                env=env,
            )
        message = str(raised.exception)
        self.assertEqual(raised.exception.code, "REV-OUTPUT-INVALID")
        self.assertIn("exit_code=0", message)
        self.assertIn("cli_version='0.0.0-test'", message)
        self.assertIn("stdout_excerpt=", message)
        self.assertIn("stderr_excerpt=", message)
        self.assertIn("not-json", message)
        self.assertNotIn(WORKBUDDY_KEY, message)
        self.assertNotIn("x" * 300, message)
        self.assertLess(len(message), 1800)

        mode_path.write_text("empty", encoding="utf-8")
        with self.assertRaises(reviewers.RunnerOutputError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="workbuddy-code-cli",
                    workbuddy_code_command=str(fake_cli),
                    output_dir=self.tmp / "codebuddy-empty-output",
                ),
                env=env,
            )
        self.assertIn("WorkBuddy Code CLI response is empty", str(raised.exception))
        self.assertIn("stdout_excerpt=''", str(raised.exception))

    def test_workbuddy_code_cli_personal_headless_mode(self) -> None:
        log_path = self.tmp / "codebuddy-log.json"
        fail_marker = self.tmp / "codebuddy-fail"
        bad_output_marker = self.tmp / "codebuddy-bad-output"
        mismatch_marker = self.tmp / "codebuddy-mismatch"
        tool_error_marker = self.tmp / "codebuddy-tool-error"
        attempt_counter = self.tmp / "codebuddy-attempts.txt"
        fake_cli = self.tmp / "codebuddy"
        script = """#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

LOG_PATH = Path(__LOG_PATH__)
FAIL = Path(__FAIL_PATH__)
BAD_OUTPUT = Path(__BAD_OUTPUT_PATH__)
MISMATCH = Path(__MISMATCH_PATH__)
TOOL_ERROR = Path(__TOOL_ERROR_PATH__)
ATTEMPT_COUNTER = Path(__ATTEMPT_COUNTER_PATH__)
EXPECTED_KEY_HASH = __EXPECTED_KEY_HASH__
args = sys.argv[1:]
prompt = sys.stdin.read()
key_value = os.environ.get("CODEBUDDY_API_KEY", "")
record = {
    "argv": args,
    "stdin_contains_diff": "BEGIN UNTRUSTED DIFF" in prompt,
    "stdin_contains_untrusted_marker": "END UNTRUSTED DIFF" in prompt,
    "stdin_contains_secret": key_value in prompt if key_value else False,
    "api_key_matches": bool(key_value) and __import__("hashlib").sha256(key_value.encode()).hexdigest() == EXPECTED_KEY_HASH,
    "internet": os.environ.get("CODEBUDDY_INTERNET_ENVIRONMENT"),
    "disable_auto_memory": os.environ.get("CODEBUDDY_DISABLE_AUTO_MEMORY"),
    "disable_parent_memory": os.environ.get("CODEBUDDY_DISABLE_PARENT_MEMORY"),
    "disable_background": os.environ.get("CODEBUDDY_CODE_DISABLE_BACKGROUND_TASKS"),
    "managed_vars_present": sorted(
        key for key in os.environ if key.startswith("WORKBUDDY_")
    ),
}
LOG_PATH.write_text(json.dumps(record))
try:
    attempts = int(ATTEMPT_COUNTER.read_text())
except (OSError, ValueError):
    attempts = 0
ATTEMPT_COUNTER.write_text(str(attempts + 1))
if TOOL_ERROR.exists():
    print("Tool Bash not found in agent cli.", file=sys.stderr)
    raise SystemExit(0)
if FAIL.exists():
    print("fatal auth failure " + key_value, file=sys.stderr)
    raise SystemExit(1)
if BAD_OUTPUT.exists():
    print(json.dumps({"type": "result", "subtype": "success", "result": "not json"}))
    raise SystemExit(0)
if MISMATCH.exists():
    print(json.dumps({
        "type": "result",
        "subtype": "success",
        "structured_output": {
            "verdict": "REJECT",
            "repo": "owner/other",
            "findings": [],
        },
    }))
    raise SystemExit(0)
print(json.dumps({
    "type": "result",
    "subtype": "success",
    "session_id": "session-1",
    "structured_output": {
        "verdict": "APPROVE",
        "findings": [{
            "code": "WB-1",
            "severity": "low",
            "target": "app.py:1",
            "message": "minor note",
            "fix": "optional",
        }],
    },
}))
"""
        script = (
            script.replace("__LOG_PATH__", json.dumps(str(log_path)))
            .replace("__FAIL_PATH__", json.dumps(str(fail_marker)))
            .replace("__BAD_OUTPUT_PATH__", json.dumps(str(bad_output_marker)))
            .replace("__MISMATCH_PATH__", json.dumps(str(mismatch_marker)))
            .replace("__TOOL_ERROR_PATH__", json.dumps(str(tool_error_marker)))
            .replace("__ATTEMPT_COUNTER_PATH__", json.dumps(str(attempt_counter)))
            .replace(
                "__EXPECTED_KEY_HASH__",
                json.dumps(hashlib.sha256(WORKBUDDY_KEY.encode()).hexdigest()),
            )
        )
        fake_cli.write_text(script, encoding="utf-8")
        fake_cli.chmod(0o755)
        env = self.runner_env(
            CHANGE_HARNESS_WORKBUDDY_API_KEY=WORKBUDDY_KEY,
            WORKBUDDY_ENTERPRISE_ID="unused-enterprise",
            WORKBUDDY_AGENT_ID="unused-agent",
            WORKBUDDY_SESSION_ID="unused-session",
        )
        args = self.runner_args(
            provider="workbuddy-code-cli",
            workbuddy_code_command=str(fake_cli),
            output_dir=self.tmp / "codebuddy-output",
        )
        summary = reviewers.run_reviewer_command(args, env=env)
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["findings_count"], 1)
        log = json.loads(log_path.read_text())
        argv = log["argv"]
        self.assertIn("-p", argv)
        self.assertIn("-y", argv)
        self.assertEqual(argv[argv.index("--output-format") + 1], "json")
        self.assertIn("--json-schema", argv)
        schema = json.loads(argv[argv.index("--json-schema") + 1])
        self.assertEqual(schema["required"], ["verdict", "findings"])
        self.assertEqual(
            argv[argv.index("--tools") + 1],
            reviewers.WORKBUDDY_CODE_ALLOWED_TOOLS,
        )
        self.assertEqual(
            argv[argv.index("--allowedTools") + 1],
            reviewers.WORKBUDDY_CODE_ALLOWED_TOOLS,
        )
        allowed = argv[argv.index("--allowedTools") + 1].split(",")
        self.assertEqual(allowed, ["Read", "Grep", "Glob", "StructuredOutput"])
        for forbidden in ("Bash", "Edit", "Write", "WebFetch", "WebSearch"):
            self.assertNotIn(forbidden, allowed)
        disallowed = argv[argv.index("--disallowedTools") + 1].split(",")
        for forbidden in ("Bash", "Edit", "Write", "WebFetch", "WebSearch"):
            self.assertIn(forbidden, disallowed)
        self.assertEqual(argv[argv.index("--setting-sources") + 1], "user")
        self.assertTrue(log["stdin_contains_diff"])
        self.assertTrue(log["stdin_contains_untrusted_marker"])
        self.assertFalse(log["stdin_contains_secret"])
        self.assertTrue(log["api_key_matches"])
        self.assertEqual(log["internet"], "internal")
        self.assertEqual(log["disable_auto_memory"], "1")
        self.assertEqual(log["disable_parent_memory"], "1")
        self.assertEqual(log["disable_background"], "1")
        self.assertEqual(log["managed_vars_present"], [])
        serialized_log = json.dumps(log)
        self.assertNotIn(WORKBUDDY_KEY, serialized_log)
        self.assertNotIn(self.private_key_b64, json.dumps(argv))
        self.assertTrue((self.tmp / "codebuddy-output" / "attestation.json").is_file())

        missing_key = self.runner_env()
        with self.assertRaises(reviewers.RunnerConfigError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="workbuddy-code-cli",
                    workbuddy_code_command=str(fake_cli),
                ),
                env=missing_key,
            )
        self.assertEqual(raised.exception.code, "REV-RUNNER-MISSING")

        with self.assertRaises(reviewers.RunnerConfigError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="workbuddy-code-cli",
                    workbuddy_code_command=str(self.tmp / "missing-codebuddy"),
                ),
                env=env,
            )
        self.assertEqual(raised.exception.code, "REV-RUNNER-MISSING")

        fail_marker.write_text("fail", encoding="utf-8")
        with self.assertRaises(reviewers.RunnerProviderError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="workbuddy-code-cli",
                    workbuddy_code_command=str(fake_cli),
                    output_dir=self.tmp / "codebuddy-fail-output",
                ),
                env=env,
            )
        fail_marker.unlink()
        self.assertEqual(raised.exception.code, "REV-COMMAND-FAILED")
        self.assertNotIn(WORKBUDDY_KEY, str(raised.exception))
        self.assertFalse((self.tmp / "codebuddy-fail-output" / "findings.json").exists())

        bad_output_marker.write_text("bad", encoding="utf-8")
        with self.assertRaises(reviewers.RunnerOutputError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="workbuddy-code-cli",
                    workbuddy_code_command=str(fake_cli),
                    output_dir=self.tmp / "codebuddy-bad-output",
                ),
                env=env,
            )
        bad_output_marker.unlink()
        self.assertEqual(raised.exception.code, "REV-OUTPUT-INVALID")

        tool_error_marker.write_text("tool-error", encoding="utf-8")
        attempt_counter.unlink(missing_ok=True)
        with self.assertRaises(reviewers.RunnerProviderError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="workbuddy-code-cli",
                    workbuddy_code_command=str(fake_cli),
                    retries=3,
                    retry_delay=0.0,
                    output_dir=self.tmp / "codebuddy-tool-error-output",
                ),
                env=env,
            )
        tool_error_marker.unlink()
        self.assertEqual(raised.exception.code, "REV-COMMAND-FAILED")
        self.assertFalse(raised.exception.retryable)
        self.assertEqual(attempt_counter.read_text(), "1")
        tool_message = str(raised.exception)
        self.assertIn("tool allowlist/mode is misconfigured or unsupported", tool_message)
        self.assertIn("Tool Bash not found in agent cli.", tool_message)
        self.assertIn("codebuddy-code@2.191.3", tool_message)
        self.assertNotIn(WORKBUDDY_KEY, tool_message)
        self.assertFalse((self.tmp / "codebuddy-tool-error-output" / "attestation.json").exists())

        mismatch_marker.write_text("mismatch", encoding="utf-8")
        with self.assertRaises(reviewers.RunnerBindingError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="workbuddy-code-cli",
                    workbuddy_code_command=str(fake_cli),
                    output_dir=self.tmp / "codebuddy-mismatch-output",
                ),
                env=env,
            )
        mismatch_marker.unlink()
        self.assertEqual(raised.exception.code, "REV-BINDING-MISMATCH")

    def test_signing_mismatch_and_missing_password_leave_no_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as raw_other:
            _other_priv, other_pub, _other_id = generate_keypair(Path(raw_other))

            def responder(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
                return 200, result_document()

            with http_server(responder) as (port, _requests):
                args = self.runner_args(
                    url=f"http://127.0.0.1:{port}/review",
                    public_key=str(other_pub),
                    output_dir=self.tmp / "mismatch-output",
                )
                with self.assertRaises(reviewers.RunnerKeyMismatch) as raised:
                    reviewers.run_reviewer_command(args, env=self.runner_env())
            self.assertEqual(raised.exception.code, "REV-KEY-MISMATCH")
            self.assertFalse((self.tmp / "mismatch-output" / "findings.json").exists())
            self.assertFalse((self.tmp / "mismatch-output" / "attestation.json").exists())

        env_without_password = self.runner_env()
        env_without_password.pop(
            "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY_PASSWORD"
        )
        with http_server(responder) as (port, _requests):
            args = self.runner_args(
                url=f"http://127.0.0.1:{port}/review",
                output_dir=self.tmp / "password-output",
            )
            with self.assertRaises(reviewers.RunnerKeyError) as raised:
                reviewers.run_reviewer_command(args, env=env_without_password)
        self.assertEqual(raised.exception.code, "REV-KEY-MISSING")
        self.assertNotIn(PASSWORD, str(raised.exception))
        self.assertNotIn(self.private_key_b64, str(raised.exception))
        self.assertFalse((self.tmp / "password-output" / "attestation.json").exists())

    def test_cli_run_command_parses_flags_and_never_prints_secrets(self) -> None:
        def responder(_call: int, _raw: bytes) -> tuple[int, dict[str, Any]]:
            return 200, result_document()

        with http_server(responder) as (port, _requests):
            env = self.runner_env(
                CHANGE_HARNESS_KILO_API_KEY=KILO_KEY,
                CHANGE_HARNESS_WORKBUDDY_API_KEY=WORKBUDDY_KEY,
            )
            with mock.patch.dict(os.environ, env, clear=True):
                code, stdout, stderr = run_cli(
                    [
                        "reviewer",
                        "run",
                        "--seat",
                        "primary_reviewer",
                        "--provider",
                        "http-json",
                        "--repo",
                        "owner/repo",
                        "--change-id",
                        "42",
                        "--base",
                        BASE,
                        "--head",
                        HEAD,
                        "--tree",
                        TREE,
                        "--policy-digest",
                        POLICY,
                        "--diff",
                        str(self.diff_path),
                        "--principal",
                        "agent:primary-agent",
                        "--vendor",
                        "vendor-a",
                        "--model-family",
                        "model-a",
                        "--framework",
                        "framework-a",
                        "--context",
                        "context-a",
                        "--public-key",
                        str(self.public_key_path),
                        "--url",
                        f"http://127.0.0.1:{port}/review",
                        "--output-dir",
                        str(self.tmp / "cli-output"),
                        "--timeout",
                        "5",
                        "--retries",
                        "0",
                        "--signing-backend",
                        "node",
                        "--node",
                        str(NODE),
                    ]
                )
        self.assertEqual(code, 0, stderr)
        summary = json.loads(stdout)
        self.assertTrue(summary["ok"])
        self.assertTrue((self.tmp / "cli-output" / "findings.json").is_file())
        combined = stdout + stderr
        for secret in (KILO_KEY, WORKBUDDY_KEY, PASSWORD, self.private_key_b64):
            self.assertNotIn(secret, combined)

        with mock.patch.dict(
            os.environ,
            self.runner_env(),
            clear=True,
        ):
            code, stdout, stderr = run_cli(
                [
                    "reviewer",
                    "run",
                    "--seat",
                    "primary_reviewer",
                    "--provider",
                    "http-json",
                    "--repo",
                    "owner/repo",
                    "--change-id",
                    "42",
                    "--base",
                    BASE,
                    "--head",
                    HEAD,
                    "--tree",
                    TREE,
                    "--diff",
                    str(self.diff_path),
                    "--principal",
                    "agent:primary-agent",
                    "--vendor",
                    "vendor-a",
                    "--model-family",
                    "model-a",
                    "--framework",
                    "framework-a",
                    "--context",
                    "context-a",
                    "--key-id",
                    self.key_id,
                    "--public-key",
                    str(self.public_key_path),
                    "--output-dir",
                    str(self.tmp / "cli-fail-output"),
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("REV-RUNNER-MISSING", stderr)
        self.assertEqual(stdout, "")
        self.assertNotIn(PASSWORD, stderr)
        self.assertNotIn(self.private_key_b64, stderr)


    def test_coze_provider_posts_chat_and_reads_answer_and_signs(self) -> None:
        answer = json.dumps(result_document(verdict="APPROVE", findings=[]))

        def responder(call: int, raw: bytes) -> tuple[int, dict[str, Any]]:
            if call == 1:
                body = json.loads(raw)
                self.assertEqual(body["bot_id"], "coze-bot-123")
                self.assertEqual(body["user_id"], "coze-user-9")
                self.assertIn("BEGIN UNTRUSTED DIFF", body["additional_messages"][0]["content"])
                return 200, {
                    "code": 0,
                    "msg": "",
                    "data": {"id": "chat_1", "conversation_id": "conv_1", "status": "completed"},
                }
            return 200, {
                "code": 0,
                "data": [
                    {"role": "assistant", "type": "answer", "content_type": "text", "content": answer}
                ],
            }

        with http_server(responder) as (port, requests):
            summary = reviewers.run_reviewer_command(
                self.runner_args(
                    provider="coze",
                    coze_bot_id="coze-bot-123",
                    coze_base_url=f"http://127.0.0.1:{port}",
                    coze_user_id="coze-user-9",
                    output_dir=self.tmp / "coze-success-output",
                ),
                env=self.runner_env(CHANGE_HARNESS_COZE_API_KEY=COZE_API_TOKEN_VALUE),
            )
        self.assertTrue(summary["ok"], summary)
        self.assertEqual(summary["verdict"], "APPROVE")
        self.assertEqual(requests[0]["path"], "/v3/chat")
        self.assertEqual(requests[0]["headers"]["authorization"], f"Bearer {COZE_API_TOKEN_VALUE}")
        self.assertTrue(requests[1]["path"].startswith("/v3/chat/message/list?"))
        self.assertIn("chat_id=chat_1", requests[1]["path"])
        self.assertIn("conversation_id=conv_1", requests[1]["path"])

    def test_coze_invalid_json_fails_closed_with_bounded_redacted_diagnostics(self) -> None:
        secret = COZE_API_TOKEN_VALUE
        bad = "not json " + secret + " " + "x" * 600

        def responder(call: int, raw: bytes) -> tuple[int, dict[str, Any]]:
            if call == 1:
                return 200, {"code": 0, "data": {"id": "chat_bad", "conversation_id": "conv_bad", "status": "completed"}}
            return 200, {"code": 0, "data": [{"role": "assistant", "type": "answer", "content_type": "text", "content": bad}]}

        with http_server(responder) as (port, _requests):
            with self.assertRaises(reviewers.RunnerOutputError) as raised:
                reviewers.run_reviewer_command(
                    self.runner_args(
                        provider="coze",
                        coze_bot_id="coze-bot-123",
                        coze_base_url=f"http://127.0.0.1:{port}",
                        output_dir=self.tmp / "coze-bad-output",
                    ),
                    env=self.runner_env(CHANGE_HARNESS_COZE_API_KEY=secret),
                )
        message = str(raised.exception)
        self.assertEqual(raised.exception.code, "REV-OUTPUT-INVALID")
        self.assertIn("chat_id='chat_bad'", message)
        self.assertIn("conversation_id='conv_bad'", message)
        self.assertIn("excerpt=", message)
        self.assertNotIn(secret, message)
        self.assertNotIn("x" * 300, message)
        self.assertLess(len(message), 1600)

    def test_coze_missing_bot_id_or_key_fails_closed(self) -> None:
        with self.assertRaises(reviewers.RunnerConfigError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(provider="coze", output_dir=self.tmp / "coze-missing-output"),
                env=self.runner_env(CHANGE_HARNESS_COZE_API_KEY=COZE_API_TOKEN_VALUE),
            )
        self.assertIn("bot_id", str(raised.exception))
        with self.assertRaises(reviewers.RunnerConfigError) as raised:
            reviewers.run_reviewer_command(
                self.runner_args(
                    provider="coze",
                    coze_bot_id="coze-bot-123",
                    output_dir=self.tmp / "coze-missing-key-output",
                ),
                env=self.runner_env(),
            )
        self.assertIn("CHANGE_HARNESS_COZE_API_KEY", str(raised.exception))


class ReviewerTestCliParserTests(unittest.TestCase):
    def test_reviewer_test_command_flag_does_not_overwrite_top_level_command(self) -> None:
        import importlib

        cli_main = importlib.import_module("change_harness.cli.main")
        parser = cli_main.build_parser()
        args = parser.parse_args(
            [
                "reviewer",
                "test",
                "--seat",
                "primary_reviewer",
                "--command",
                "echo ok",
            ]
        )
        self.assertEqual(args.command, "reviewer")
        self.assertEqual(args.reviewer_command, "test")
        self.assertEqual(args.reviewer_test_command, "echo ok")


if __name__ == "__main__":
    unittest.main()
