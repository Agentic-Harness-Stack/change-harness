"""Unit tests for cloud reviewer runner input resolution and finding binding."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from change_harness.review import reviewers

REPO_ROOT = repo_root()
BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
POLICY = "sha256:" + "d" * 64
EVIDENCE = "sha256:" + "e" * 64
PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAESldSi/08p2KiXOvKL98SrXU2Qrwf
/Y99bXveujJVfKlHfwxehFQaKu3gZXKcT2YqK0T/2PVM4EklvepYP6vBmQ==
-----END PUBLIC KEY-----
"""

ARG_DEFAULTS: dict[str, Any] = {
    "root": None,
    "seat": None,
    "provider": None,
    "request": None,
    "repo": None,
    "change_id": None,
    "base": None,
    "head": None,
    "tree": None,
    "policy_digest": None,
    "evidence_digest": None,
    "grant_id": None,
    "diff": None,
    "output_dir": None,
    "findings": None,
    "attestation": None,
    "principal": None,
    "vendor": None,
    "model_family": None,
    "framework": None,
    "context": None,
    "key_id": None,
    "public_key": None,
    "url": None,
    "token_env": None,
    "model": None,
    "kilo_api_url": None,
    "kilo_cloud_command": None,
    "workbuddy_bridge": None,
    "timeout": None,
    "attempt_timeout": None,
    "retries": None,
    "retry_delay": None,
    "expires_minutes": None,
    "signing_backend": None,
    "cosign": None,
    "node": None,
    "json": False,
}


def write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def args(**overrides: Any) -> SimpleNamespace:
    return SimpleNamespace(**{**ARG_DEFAULTS, **overrides})


def public_key_id(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def base_env(tmp: Path, **overrides: str) -> dict[str, str]:
    diff = write_text(tmp / "change.diff", "diff --git a/a.py b/a.py\n+print(1)\n")
    pub = write_text(tmp / "agent.pub", PUBLIC_KEY)
    env = {
        "CH_REVIEW_SEAT": "primary_reviewer",
        "CH_REVIEW_PROVIDER": "http-json",
        "CH_REVIEW_REPO": "Agentic-Harness-Stack/change-harness",
        "CH_REVIEW_CHANGE_ID": "42",
        "CH_REVIEW_BASE_SHA": BASE,
        "CH_REVIEW_HEAD_SHA": HEAD,
        "CH_REVIEW_TREE_SHA": TREE,
        "CH_REVIEW_POLICY_DIGEST": POLICY,
        "CH_REVIEW_EVIDENCE_DIGEST": EVIDENCE,
        "CH_REVIEW_DIFF": str(diff),
        "CH_REVIEW_PRINCIPAL": "agent:primary-agent",
        "CH_REVIEW_VENDOR": "vendor-a",
        "CH_REVIEW_MODEL_FAMILY": "model-a",
        "CH_REVIEW_FRAMEWORK": "framework-a",
        "CH_REVIEW_CONTEXT": "context-a",
        "CH_REVIEW_PUBLIC_KEY": str(pub),
        "CH_REVIEW_OUTPUT_DIR": str(tmp / "reviewer-output"),
    }
    env.update(overrides)
    return env


def make_request(**overrides: Any) -> reviewers.ReviewerRunRequest:
    values: dict[str, Any] = {
        "repo": "Agentic-Harness-Stack/change-harness",
        "change_id": "42",
        "base_sha": BASE,
        "head_sha": HEAD,
        "tree_sha": TREE,
        "diff": "diff --git a/a.py b/a.py\n+print(1)\n",
        "policy_digest": POLICY,
        "evidence_bundle_digest": EVIDENCE,
    }
    values.update(overrides)
    return reviewers.ReviewerRunRequest(**values)


def make_metadata(**overrides: Any) -> reviewers.ReviewerSeatMetadata:
    values: dict[str, Any] = {
        "seat": "primary_reviewer",
        "principal": "agent:primary-agent",
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "context-a",
        "key_id": public_key_id(PUBLIC_KEY.encode("utf-8")),
    }
    values.update(overrides)
    return reviewers.ReviewerSeatMetadata(**values)


class RunnerResolutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_environment_inputs_resolve_with_defaults(self) -> None:
        env = base_env(
            self.tmp,
            CH_REVIEW_TIMEOUT_SECONDS="12.5",
            CH_REVIEW_RETRIES="2",
            CH_REVIEW_RETRY_DELAY_SECONDS="0.25",
            CHANGE_HARNESS_REVIEWER_TTL_MINUTES="90",
            CHANGE_HARNESS_REVIEWER_SIGNING_BACKEND="node",
        )

        resolved = reviewers.resolve_reviewer_run(args(root=self.tmp), env=env)

        self.assertEqual(resolved.metadata.seat, "primary_reviewer")
        self.assertEqual(resolved.provider, "http-json")
        self.assertEqual(resolved.request.repo, "Agentic-Harness-Stack/change-harness")
        self.assertEqual(resolved.request.change_id, "42")
        self.assertEqual(resolved.request.base_sha, BASE)
        self.assertEqual(resolved.request.head_sha, HEAD)
        self.assertEqual(resolved.request.tree_sha, TREE)
        self.assertEqual(resolved.request.policy_digest, POLICY)
        self.assertEqual(resolved.request.evidence_bundle_digest, EVIDENCE)
        self.assertIn("+print(1)", resolved.request.diff)
        self.assertEqual(resolved.metadata.principal, "agent:primary-agent")
        self.assertEqual(resolved.metadata.vendor, "vendor-a")
        self.assertEqual(resolved.metadata.model_family, "model-a")
        self.assertEqual(resolved.metadata.framework, "framework-a")
        self.assertEqual(resolved.metadata.context, "context-a")
        self.assertEqual(
            resolved.metadata.key_id,
            public_key_id(PUBLIC_KEY.encode("utf-8")),
        )
        self.assertEqual(resolved.timeout, 12.5)
        self.assertIsNone(resolved.attempt_timeout)
        self.assertEqual(resolved.retries, 2)
        self.assertEqual(resolved.retry_delay, 0.25)
        self.assertEqual(resolved.ttl.total_seconds(), 90 * 60)
        self.assertEqual(resolved.signing_backend, "node")
        self.assertEqual(resolved.findings_path, self.tmp / "reviewer-output" / "findings.json")
        self.assertEqual(
            resolved.attestation_path,
            self.tmp / "reviewer-output" / "attestation.json",
        )

    def test_seat_prefixed_metadata_env_is_supported(self) -> None:
        env = base_env(self.tmp)
        for key in (
            "CH_REVIEW_PRINCIPAL",
            "CH_REVIEW_VENDOR",
            "CH_REVIEW_MODEL_FAMILY",
            "CH_REVIEW_FRAMEWORK",
            "CH_REVIEW_CONTEXT",
            "CH_REVIEW_PUBLIC_KEY",
            "CH_REVIEW_KEY_ID",
        ):
            env.pop(key, None)
        env.update(
            {
                "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRINCIPAL": "agent:seat",
                "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_VENDOR": "vendor-seat",
                "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_MODEL_FAMILY": "model-seat",
                "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_FRAMEWORK": "framework-seat",
                "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_CONTEXT": "context-seat",
                "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_KEY_ID": "1" * 64,
            }
        )

        resolved = reviewers.resolve_reviewer_run(args(root=self.tmp), env=env)

        self.assertEqual(resolved.metadata.principal, "agent:seat")
        self.assertEqual(resolved.metadata.vendor, "vendor-seat")
        self.assertEqual(resolved.metadata.model_family, "model-seat")
        self.assertEqual(resolved.metadata.framework, "framework-seat")
        self.assertEqual(resolved.metadata.context, "context-seat")
        self.assertEqual(resolved.metadata.key_id, "1" * 64)

    def test_cli_flags_override_request_document_and_environment(self) -> None:
        pub = write_text(self.tmp / "pub.pem", PUBLIC_KEY)
        request_diff = "diff --git a/request.py b/request.py\n+request\n"
        cli_diff = write_text(
            self.tmp / "cli.diff", "diff --git a/cli.py b/cli.py\n+cli\n"
        )
        request_file = write_text(
            self.tmp / "request.json",
            json.dumps(
                {
                    "schema": "change-harness/reviewer-request/v0.1",
                    "repo": "owner/request",
                    "change_id": "request-id",
                    "base_sha": "1" * 40,
                    "head_sha": HEAD,
                    "tree_sha": TREE,
                    "policy_digest": POLICY,
                    "evidence_bundle_digest": EVIDENCE,
                    "grant_id": "grant-1",
                    "diff": request_diff,
                    "reviewer": {
                        "seat": "primary_reviewer",
                        "principal": "agent:request",
                        "vendor": "vendor-request",
                        "model_family": "model-request",
                        "framework": "framework-request",
                        "context": "context-request",
                        "key_id": public_key_id(PUBLIC_KEY.encode("utf-8")),
                    },
                }
            ),
        )
        env = {
            "CH_REVIEW_SEAT": "primary_reviewer",
            "CH_REVIEW_PROVIDER": "workbuddy",
            "CH_REVIEW_TIMEOUT_SECONDS": "99",
            "CH_REVIEW_PUBLIC_KEY": str(pub),
            "CH_REVIEW_OUTPUT_DIR": str(self.tmp / "env-output"),
        }
        resolved = reviewers.resolve_reviewer_run(
            args(
                request=request_file,
                provider="kilo-cloud",
                repo="owner/cli",
                base="2" * 40,
                diff=cli_diff,
                output_dir=self.tmp / "cli-output",
                findings=self.tmp / "custom-findings.json",
                timeout=42,
                retries=0,
                expires_minutes=30,
            ),
            env=env,
        )

        self.assertEqual(resolved.provider, "kilo-cloud")
        self.assertEqual(resolved.request.repo, "owner/cli")
        self.assertEqual(resolved.request.change_id, "request-id")
        self.assertEqual(resolved.request.base_sha, "2" * 40)
        self.assertEqual(resolved.request.head_sha, HEAD)
        self.assertEqual(resolved.request.tree_sha, TREE)
        self.assertEqual(resolved.request.grant_id, "grant-1")
        self.assertIn("+cli", resolved.request.diff)
        self.assertNotIn("+request", resolved.request.diff)
        self.assertEqual(resolved.metadata.principal, "agent:request")
        self.assertEqual(resolved.metadata.vendor, "vendor-request")
        self.assertEqual(resolved.timeout, 42.0)
        self.assertEqual(resolved.retries, 0)
        self.assertEqual(resolved.ttl.total_seconds(), 30 * 60)
        self.assertEqual(resolved.findings_path, self.tmp / "custom-findings.json")
        self.assertEqual(
            resolved.attestation_path,
            self.tmp / "cli-output" / "attestation.json",
        )

    def test_roster_supplies_metadata_and_public_key(self) -> None:
        root = self.tmp / "consumer"
        write_text(
            root / "root" / "seat-roster.json",
            json.dumps(
                {
                    "primary-agent": {
                        "seat": "primary_reviewer",
                        "principal": "agent:primary-agent",
                        "vendor": "vendor-a",
                        "model_family": "model-a",
                        "framework": "framework-a",
                        "context": "context-a",
                    }
                }
            ),
        )
        write_text(root / "root" / "reviewer-pubkeys" / "primary-agent.pub", PUBLIC_KEY)
        diff = write_text(self.tmp / "roster.diff", "diff --git a/a b/a\n+x\n")
        env = {
            "CH_REVIEW_SEAT": "primary_reviewer",
            "CH_REVIEW_PROVIDER": "kilo-cloud",
            "CH_REVIEW_REPO": "owner/repo",
            "CH_REVIEW_CHANGE_ID": "7",
            "CH_REVIEW_BASE_SHA": BASE,
            "CH_REVIEW_HEAD_SHA": HEAD,
            "CH_REVIEW_TREE_SHA": TREE,
            "CH_REVIEW_DIFF": str(diff),
        }

        resolved = reviewers.resolve_reviewer_run(args(root=root), env=env)

        self.assertEqual(resolved.metadata.principal, "agent:primary-agent")
        self.assertEqual(resolved.metadata.context, "context-a")
        self.assertEqual(
            resolved.metadata.key_id,
            public_key_id(PUBLIC_KEY.encode("utf-8")),
        )
        self.assertEqual(
            resolved.metadata.public_key_bytes,
            PUBLIC_KEY.encode("utf-8"),
        )

        env["CH_REVIEW_KEY_ID"] = "0" * 64
        with self.assertRaises(reviewers.RunnerKeyMismatch) as raised:
            reviewers.resolve_reviewer_run(args(root=root), env=env)
        self.assertEqual(raised.exception.code, "REV-KEY-MISMATCH")

    def test_missing_or_invalid_inputs_fail_closed(self) -> None:
        env = base_env(self.tmp)
        cases: list[tuple[dict[str, Any], dict[str, str], str]] = [
            (args(), {**env, "CH_REVIEW_SEAT": ""}, "REV-RUNNER-MISSING"),
            (args(), {**env, "CH_REVIEW_PROVIDER": "bogus"}, "REV-RUNNER-MISSING"),
            (args(), {**env, "CH_REVIEW_BASE_SHA": "not-a-sha"}, "REV-RUNNER-MISSING"),
            (args(), {**env, "CH_REVIEW_DIFF": str(self.tmp / "missing.diff")}, "REV-RUNNER-MISSING"),
            (args(), {**env, "CH_REVIEW_TIMEOUT_SECONDS": "0"}, "REV-RUNNER-MISSING"),
            (args(timeout=601), env, "REV-RUNNER-MISSING"),
            (args(attempt_timeout=0), env, "REV-RUNNER-MISSING"),
            (args(timeout=5, attempt_timeout=6), env, "REV-RUNNER-MISSING"),
            (
                args(),
                {**env, "CH_REVIEW_ATTEMPT_TIMEOUT_SECONDS": "30", "CH_REVIEW_TIMEOUT_SECONDS": "10"},
                "REV-RUNNER-MISSING",
            ),
            (args(retries=6), env, "REV-RUNNER-MISSING"),
            (args(retry_delay=31), env, "REV-RUNNER-MISSING"),
            (args(expires_minutes=0), env, "REV-RUNNER-MISSING"),
            (args(findings=self.tmp / "same.json", output_dir=self.tmp, attestation=self.tmp / "same.json"), env, "REV-RUNNER-MISSING"),
            (args(token_env="not a var"), env, "REV-RUNNER-MISSING"),
        ]
        for case_args, case_env, code in cases:
            with self.subTest(args=case_args, env=case_env.get("CH_REVIEW_PROVIDER")):
                with self.assertRaises(reviewers.ReviewerRunnerError) as raised:
                    reviewers.resolve_reviewer_run(case_args, env=case_env)
                self.assertEqual(raised.exception.code, code)

    def test_request_document_strict_structure_and_seat_binding(self) -> None:
        env = base_env(self.tmp)
        duplicate = write_text(
            self.tmp / "duplicate.json",
            '{"schema":"change-harness/reviewer-request/v0.1",'
            '"repo":"owner/repo","repo":"owner/other"}',
        )
        with self.assertRaises(reviewers.RunnerConfigError) as raised:
            reviewers.resolve_reviewer_run(args(request=duplicate), env=env)
        self.assertIn("duplicate JSON key", raised.exception.message)

        wrong_schema = write_text(
            self.tmp / "schema.json",
            json.dumps({"schema": "wrong/v9"}),
        )
        with self.assertRaises(reviewers.RunnerConfigError):
            reviewers.resolve_reviewer_run(args(request=wrong_schema), env=env)

        mismatch = write_text(
            self.tmp / "seat.json",
            json.dumps(
                {
                    "schema": "change-harness/reviewer-request/v0.1",
                    "reviewer": {"seat": "contracts_reviewer"},
                }
            ),
        )
        with self.assertRaises(reviewers.RunnerConfigError) as raised:
            reviewers.resolve_reviewer_run(args(request=mismatch), env=env)
        self.assertIn("does not match --seat", raised.exception.message)

        bad_reviewer = write_text(
            self.tmp / "reviewer.json",
            json.dumps(
                {
                    "schema": "change-harness/reviewer-request/v0.1",
                    "reviewer": "not-an-object",
                }
            ),
        )
        with self.assertRaises(reviewers.RunnerConfigError):
            reviewers.resolve_reviewer_run(args(request=bad_reviewer), env=env)

    def test_attempt_timeout_resolves_from_cli_and_environment(self) -> None:
        env = base_env(self.tmp, CH_REVIEW_TIMEOUT_SECONDS="5")
        resolved = reviewers.resolve_reviewer_run(
            args(attempt_timeout=1.5), env=env
        )
        self.assertEqual(resolved.attempt_timeout, 1.5)

        env = base_env(
            self.tmp,
            CH_REVIEW_TIMEOUT_SECONDS="5",
            CH_REVIEW_ATTEMPT_TIMEOUT_SECONDS="2.5",
        )
        resolved = reviewers.resolve_reviewer_run(args(), env=env)
        self.assertEqual(resolved.attempt_timeout, 2.5)

    def test_run_reviewer_seat_rejects_invalid_attempt_timeout(self) -> None:
        request = make_request()
        metadata = make_metadata()
        for attempt_timeout in (0.0, 6.0):
            with self.subTest(attempt_timeout=attempt_timeout):
                with self.assertRaises(reviewers.RunnerConfigError) as raised:
                    reviewers.run_reviewer_seat(
                        seat="primary_reviewer",
                        provider="http-json",
                        request=request,
                        metadata=metadata,
                        env={},
                        output_dir=self.tmp / "attempt-output",
                        timeout=5.0,
                        attempt_timeout=attempt_timeout,
                        retries=0,
                    )
                self.assertEqual(raised.exception.code, "REV-RUNNER-MISSING")

    def test_workbuddy_code_cli_provider_is_accepted(self) -> None:
        env = base_env(self.tmp, CH_REVIEW_PROVIDER="workbuddy-code-cli")
        resolved = reviewers.resolve_reviewer_run(args(), env=env)
        self.assertEqual(resolved.provider, "workbuddy-code-cli")
        self.assertIn("workbuddy-code-cli", reviewers.RUNNER_PROVIDERS)

    def test_missing_private_key_is_reported_without_leaking_values(self) -> None:
        secret_value = "base64-secret-key-material-value"
        env = base_env(self.tmp, CHANGE_HARNESS_KILO_API_KEY="kilo-secret-value-123")
        request = make_request()
        metadata = make_metadata()
        with self.assertRaises(reviewers.RunnerKeyError) as raised:
            reviewers.run_reviewer_seat(
                seat="primary_reviewer",
                provider="http-json",
                request=request,
                metadata=metadata,
                env=env,
                output_dir=self.tmp / "out",
                url="https://example.invalid/review",
                retries=0,
            )
        message = str(raised.exception)
        self.assertIn("CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY", message)
        self.assertNotIn(secret_value, message)
        self.assertNotIn("kilo-secret-value-123", message)


class RunnerFindingNormalizationTests(unittest.TestCase):
    def test_normalizes_findings_and_fills_missing_binding(self) -> None:
        request = make_request()
        document = {
            "schema": "change-harness/reviewer-result/v0.1",
            "verdict": "REJECT",
            "findings": [
                {
                    "rule_id": "SEC-1",
                    "severity": "error",
                    "path": "src/app.py",
                    "line": 12,
                    "message": "unsafe parse",
                    "fix": "validate input",
                },
                {
                    "code": "STYLE-2",
                    "target": "README.md",
                    "message": "typo",
                    "severity": "warning",
                },
            ],
        }

        result = reviewers.normalize_runner_findings(document, request)

        self.assertEqual(result["schema"], "change-harness/reviewer-result/v0.1")
        self.assertEqual(result["verdict"], "REJECT")
        self.assertEqual(result["repo"], request.repo)
        self.assertEqual(result["base_sha"], BASE)
        self.assertEqual(result["head_sha"], HEAD)
        self.assertEqual(result["tree_sha"], TREE)
        self.assertEqual(
            result["findings"],
            [
                {
                    "code": "SEC-1",
                    "severity": "high",
                    "target": "src/app.py:12",
                    "message": "unsafe parse",
                    "fix": "validate input",
                },
                {
                    "code": "STYLE-2",
                    "severity": "medium",
                    "target": "README.md",
                    "message": "typo",
                    "fix": "",
                },
            ],
        )

    def test_binding_mismatch_is_rejected(self) -> None:
        request = make_request()
        for field, value in (
            ("repo", "owner/other"),
            ("base_sha", "1" * 40),
            ("head_sha", "2" * 40),
            ("tree_sha", "3" * 40),
        ):
            with self.subTest(field=field):
                document = {"verdict": "APPROVE", "findings": [], field: value}
                with self.assertRaises(reviewers.RunnerBindingError) as raised:
                    reviewers.normalize_runner_findings(document, request)
                self.assertEqual(raised.exception.code, "REV-BINDING-MISMATCH")

    def test_malformed_findings_and_verdict_are_rejected(self) -> None:
        request = make_request()
        cases = [
            {"verdict": "approve", "findings": []},
            {"verdict": "APPROVE"},
            {"verdict": "APPROVE", "findings": {}},
            {"verdict": "APPROVE", "findings": ["not-object"]},
            {"verdict": "APPROVE", "findings": [{"severity": "high"}]},
            {"verdict": "APPROVE", "findings": [{"severity": "urgent", "message": "x"}]},
            {"verdict": "APPROVE", "findings": [{"severity": 1, "message": "x"}]},
            {"verdict": "APPROVE", "findings": [{"message": "x" * 9000}]},
        ]
        for document in cases:
            with self.subTest(document=document):
                with self.assertRaises(reviewers.RunnerOutputError):
                    reviewers.normalize_runner_findings(document, request)

    def test_secret_material_in_findings_is_rejected_without_echo(self) -> None:
        request = make_request()
        secret = "wb_secret_key_1234567890abcdef"
        document = {
            "verdict": "REJECT",
            "findings": [
                {
                    "code": "LEAK",
                    "severity": "critical",
                    "target": "a.py",
                    "message": f"provider echoed {secret}",
                }
            ],
        }
        with self.assertRaises(reviewers.RunnerOutputError) as raised:
            reviewers.normalize_runner_findings(document, request, secrets=[secret])
        self.assertNotIn(secret, str(raised.exception))
        self.assertIn("secret material", str(raised.exception))

    def test_findings_are_bounded(self) -> None:
        request = make_request()
        findings = [{"message": "m"} for _ in range(reviewers.MAX_RUNNER_FINDINGS + 1)]
        with self.assertRaises(reviewers.RunnerOutputError):
            reviewers.normalize_runner_findings(
                {"verdict": "APPROVE", "findings": findings}, request
            )


if __name__ == "__main__":
    unittest.main()
