from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import os
import socket
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

REPO = repo_root()
TOOL = REPO / "tools" / "gitlab_sandbox.py"
DOC = REPO / "docs" / "operations" / "providers" / "gitlab-self-hosted.md"


def load_module():
    spec = importlib.util.spec_from_file_location(
        "gitlab_sandbox_under_test", TOOL
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


class GitLabSandboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.workspace = Path(self._tmp.name)

    def body(self, payload: dict | None = None) -> bytes:
        return self.module._json_body(
            payload or self.module._merge_request_payload()
        )

    def fixture(self, name: str, **kwargs):
        return self.module._fixture_pair(self.workspace / name, **kwargs)

    def test_webhook_positive_normalizes_merge_request(self) -> None:
        event = self.module.parse_webhook(
            self.module._merge_request_headers(),
            self.body(),
            self.module.FIXTURE_TOKEN,
            expected_project=self.module.FIXTURE_PROJECT,
        )
        self.assertEqual(event.provider, "gitlab")
        self.assertEqual(event.repo, self.module.FIXTURE_PROJECT)
        self.assertEqual(event.change_id, self.module.FIXTURE_CHANGE_ID)
        self.assertEqual(event.base_sha, self.module.FIXTURE_BASE_SHA)
        self.assertEqual(event.head_sha, self.module.FIXTURE_HEAD_SHA)
        self.assertEqual(event.actor, self.module.FIXTURE_ACTOR)
        self.assertEqual(event.labels, ("sandbox",))
        self.assertTrue(event.raw_digest.startswith("sha256:"))

    def test_webhook_token_failure_is_rejected_without_leak(self) -> None:
        missing = self.module._merge_request_headers()
        missing.pop("X-Gitlab-Token")
        for headers in (
            missing,
            self.module._merge_request_headers("wrong-sandbox-token"),
            self.module._merge_request_headers(""),
        ):
            with self.subTest(headers=headers):
                with self.assertRaises(self.module.GitLabSandboxError) as caught:
                    self.module.parse_webhook(
                        headers,
                        self.body(),
                        self.module.FIXTURE_TOKEN,
                        expected_project=self.module.FIXTURE_PROJECT,
                    )
                message = str(caught.exception)
                self.assertNotIn(self.module.FIXTURE_TOKEN, message)
                self.assertNotIn("wrong-sandbox-token", message)

    def test_webhook_header_and_action_validation(self) -> None:
        for action in ("open", "update", "reopen"):
            payload = self.module._merge_request_payload()
            payload["object_attributes"]["action"] = action
            event = self.module.parse_webhook(
                self.module._merge_request_headers(),
                self.body(payload),
                self.module.FIXTURE_TOKEN,
                expected_project=self.module.FIXTURE_PROJECT,
            )
            self.assertEqual(event.head_sha, self.module.FIXTURE_HEAD_SHA)

        for action in ("merge", "close", "approved", "unapproved"):
            payload = self.module._merge_request_payload()
            payload["object_attributes"]["action"] = action
            with self.subTest(ignored=action):
                event = self.module.parse_webhook(
                    self.module._merge_request_headers(),
                    self.body(payload),
                    self.module.FIXTURE_TOKEN,
                    expected_project=self.module.FIXTURE_PROJECT,
                )
                self.assertTrue(event.ignored)
                self.assertEqual(event.action, action)

        missing = self.module._merge_request_headers()
        missing.pop("X-Gitlab-Event")
        unknown = self.module._merge_request_payload()
        unknown["object_attributes"]["action"] = "not_a_lifecycle_action"
        rejected = [
            (missing, self.body()),
            (
                self.module._merge_request_headers(event="Push Hook"),
                self.body(),
            ),
            (self.module._merge_request_headers(), self.body(unknown)),
        ]
        for headers, body in rejected:
            with self.subTest(headers=headers, body=body[:20]):
                with self.assertRaises(self.module.GitLabSandboxError):
                    self.module.parse_webhook(
                        headers,
                        body,
                        self.module.FIXTURE_TOKEN,
                        expected_project=self.module.FIXTURE_PROJECT,
                    )

    def test_malformed_project_is_rejected(self) -> None:
        for value in (
            "other/project",
            "project",
            "group//project",
            "group/../project",
            42,
        ):
            payload = self.module._merge_request_payload()
            payload["project"]["path_with_namespace"] = value
            with self.subTest(project=value):
                with self.assertRaises(self.module.GitLabSandboxError):
                    self.module.parse_webhook(
                        self.module._merge_request_headers(),
                        self.body(payload),
                        self.module.FIXTURE_TOKEN,
                        expected_project=self.module.FIXTURE_PROJECT,
                    )

    def test_malformed_sha_is_rejected(self) -> None:
        cases = [
            ("base_sha", "bad"),
            ("head_sha", ""),
            ("head_sha", "0" * 39),
            ("head_sha", "z" * 40),
            ("head_sha", None),
        ]
        for field, value in cases:
            payload = self.module._merge_request_payload()
            payload["object_attributes"]["diff_refs"][field] = value
            with self.subTest(field=field, value=value):
                with self.assertRaises(self.module.GitLabSandboxError):
                    self.module.parse_webhook(
                        self.module._merge_request_headers(),
                        self.body(payload),
                        self.module.FIXTURE_TOKEN,
                        expected_project=self.module.FIXTURE_PROJECT,
                    )
        payload = self.module._merge_request_payload()
        payload["object_attributes"]["last_commit"]["id"] = (
            self.module.FIXTURE_OTHER_SHA
        )
        with self.assertRaises(self.module.GitLabSandboxError):
            self.module.parse_webhook(
                self.module._merge_request_headers(),
                self.body(payload),
                self.module.FIXTURE_TOKEN,
                expected_project=self.module.FIXTURE_PROJECT,
            )

    def test_protected_variable_model_is_secret_free(self) -> None:
        model = self.module.protected_variables_model()
        names = [item["name"] for item in model["variables"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN", names)
        self.assertIn("CHANGE_HARNESS_GITLAB_API_TOKEN", names)
        self.assertIn("CHANGE_HARNESS_TEST_COMMAND", names)
        self.assertEqual(model["values"], "not read")
        for item in model["variables"]:
            with self.subTest(variable=item["name"]):
                self.assertIs(item["protected"], True)
                if item["credential"]:
                    self.assertIs(item["masked"], True)
        rendered = json.dumps(model, sort_keys=True)
        self.assertNotIn(self.module.FIXTURE_TOKEN, rendered)
        self.assertNotIn("-----BEGIN", rendered)

    def test_status_maps_verdicts_to_gitlab_states(self) -> None:
        event = self.module.parse_webhook(
            self.module._merge_request_headers(),
            self.body(),
            self.module.FIXTURE_TOKEN,
            expected_project=self.module.FIXTURE_PROJECT,
        )
        for verdict, expected in (
            ("pass", "success"),
            ("fail", "failed"),
            ("unknown", "failed"),
        ):
            decision = self.module.build_decision(verdict, "R1")
            status = self.module.commit_status(event, decision)
            with self.subTest(verdict=verdict):
                self.assertEqual(status["state"], expected)
                self.assertIn(
                    status["state"], self.module.GITLAB_VALID_STATES
                )
                self.assertEqual(status["sha"], event.head_sha)
                self.assertEqual(status["name"], self.module.CHECK_NAME)
                self.assertNotIn(
                    self.module.FIXTURE_TOKEN, json.dumps(status)
                )
                if verdict == "unknown":
                    self.assertNotEqual(status["state"], "success")
                    self.assertTrue(self.module.status_blocking(status))

    def test_c0_is_blocking_even_with_a_pass_verdict(self) -> None:
        event = self.module.parse_webhook(
            self.module._merge_request_headers(),
            self.body(),
            self.module.FIXTURE_TOKEN,
            expected_project=self.module.FIXTURE_PROJECT,
        )
        status = self.module.commit_status(
            event, self.module.build_decision("pass", "C0")
        )
        self.assertEqual(status["state"], "failed")
        self.assertNotEqual(status["state"], "success")
        self.assertIn("C0", status["description"])
        self.assertTrue(self.module.status_blocking(status))

    def test_decision_from_report_classifies_evidence(self) -> None:
        digest = "a" * 64
        passed = self.module.decision_from_report(
            {
                "ok": True,
                "ran": True,
                "exit_code": 0,
                "reasons": [],
                "digests": {"base": digest},
            }
        )
        self.assertEqual(passed.verdict, "pass")
        self.assertEqual(passed.risk, "R1")
        self.assertIn("sha256:" + digest, passed.evidence_digests)

        failed = self.module.decision_from_report(
            {
                "ok": False,
                "ran": True,
                "exit_code": 1,
                "reasons": ["the test command exited with code 1"],
            }
        )
        self.assertEqual(failed.verdict, "fail")

        for report in (
            {"ok": False, "ran": True, "timed_out": True, "exit_code": None},
            {
                "ok": False,
                "ran": True,
                "exit_code": 0,
                "duplicate": True,
            },
            {"ok": False, "ran": False, "exit_code": None},
            {
                "ok": False,
                "ran": True,
                "exit_code": 0,
                "digest_mismatch": True,
            },
        ):
            with self.subTest(report=report):
                decision = self.module.decision_from_report(report)
                self.assertEqual(decision.verdict, "unknown")

        with self.assertRaises(self.module.GitLabSandboxError):
            self.module.decision_from_report([])
        with self.assertRaises(self.module.GitLabSandboxError):
            self.module.decision_from_report({}, risk="not-a-risk")

    def test_matrix_is_complete_deterministic_and_clean(self) -> None:
        created: list[str] = []
        real_mkdtemp = tempfile.mkdtemp

        def tracking_mkdtemp(*args, **kwargs):
            path = real_mkdtemp(*args, **kwargs)
            created.append(path)
            return path

        secret = "matrix-do-not-leak-secret"
        with (
            mock.patch.object(
                self.module.tempfile,
                "mkdtemp",
                side_effect=tracking_mkdtemp,
            ),
            mock.patch.object(
                socket,
                "create_connection",
                side_effect=AssertionError("network call attempted"),
            ),
            mock.patch.object(
                urllib.request,
                "urlopen",
                side_effect=AssertionError("network call attempted"),
            ),
            mock.patch.dict(
                os.environ,
                {
                    "CHANGE_HARNESS_GITLAB_API_TOKEN": secret,
                    "GITLAB_WEBHOOK_TOKEN": secret,
                },
            ),
        ):
            first = self.module.run_matrix()
            second = self.module.run_matrix()

        self.assertEqual(
            json.dumps(first, sort_keys=True),
            json.dumps(second, sort_keys=True),
        )
        self.assertTrue(first["ok"])
        self.assertEqual(first["result"], "passed")
        self.assertFalse(first["network"])
        self.assertFalse(first["secrets"])
        matrix = first["matrix"]
        ids = {case["id"] for case in matrix["cases"]}
        self.assertTrue(
            {
                "webhook_positive",
                "webhook_token_failure",
                "webhook_malformed_project",
                "webhook_malformed_sha",
                "protected_variables",
                "sandbox_positive",
                "failing_head",
                "test_deletion",
                "test_tamper",
                "timeout",
                "replay_duplicate",
                "symlink_and_absolute_overlay",
                "status_pass",
                "status_fail",
                "status_unknown",
                "status_c0",
            }
            <= ids
        )
        for case in matrix["cases"]:
            with self.subTest(case=case["id"]):
                self.assertTrue(case["ok"], case["reason"])
        self.assertEqual(matrix["failed"], 0)
        if os.name == "posix":
            self.assertEqual(matrix["skipped"], 0)
        else:
            self.assertLessEqual(matrix["skipped"], 1)
        by_id = {case["id"]: case for case in matrix["cases"]}
        self.assertEqual(by_id["timeout"]["observed"], "timed_out")
        self.assertEqual(
            by_id["replay_duplicate"]["observed"], "duplicate"
        )
        self.assertEqual(
            by_id["symlink_and_absolute_overlay"]["observed"], "rejected"
        )
        self.assertEqual(by_id["failing_head"]["observed"], "fail")
        self.assertEqual(by_id["test_deletion"]["observed"], "pass")
        self.assertEqual(by_id["test_tamper"]["observed"], "pass")
        self.assertEqual(
            by_id["status_c0"]["evidence"]["commit_status"]["state"],
            "failed",
        )
        self.assertEqual(
            by_id["status_unknown"]["evidence"]["commit_status"]["state"],
            "failed",
        )
        for key in ("matrix", "protected_variables", "result"):
            with self.subTest(digest=key):
                self.assertRegex(
                    first["digests"][key], r"^[0-9a-f]{64}$"
                )
        rendered = json.dumps(first, sort_keys=True)
        self.assertNotIn(secret, rendered)
        self.assertNotIn(self.module.FIXTURE_TOKEN, rendered)
        self.assertNotIn("generated_at", rendered)
        self.assertNotIn("duration", rendered)
        for path in created:
            self.assertNotIn(path, rendered)
            self.assertFalse(Path(path).exists())

    def test_fixture_mode_builds_status_and_c0_blocks(self) -> None:
        base, head = self.fixture("fixture-pass")
        report = self.module.run_fixture(
            base, head, self.module.POSITIVE_COMMAND
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["mode"], "fixture")
        self.assertEqual(report["decision"]["verdict"], "pass")
        self.assertEqual(report["commit_status"]["state"], "success")
        self.assertFalse(report["status_blocking"])
        self.assertFalse(report["network"])
        self.assertFalse(report["secrets"])
        self.assertIn("tests", report["sandbox"]["overlay"]["from_base"])
        self.assertIn(
            "change-harness.yaml",
            report["sandbox"]["overlay"]["from_base"],
        )
        rendered = json.dumps(report, sort_keys=True)
        self.assertNotIn(str(self.workspace), rendered)
        self.assertNotIn(self.module.FIXTURE_TOKEN, rendered)

        c0 = self.module.run_fixture(
            base, head, self.module.POSITIVE_COMMAND, risk="C0"
        )
        self.assertFalse(c0["ok"])
        self.assertEqual(c0["decision"]["verdict"], "pass")
        self.assertEqual(c0["commit_status"]["state"], "failed")
        self.assertTrue(c0["status_blocking"])

        failing_base, failing_head = self.fixture(
            "fixture-failing", head_value=8
        )
        failing = self.module.run_fixture(
            failing_base, failing_head, self.module.POSITIVE_COMMAND
        )
        self.assertFalse(failing["ok"])
        self.assertEqual(failing["decision"]["verdict"], "fail")
        self.assertEqual(failing["commit_status"]["state"], "failed")

        replay = self.module.run_fixture(
            base,
            head,
            self.module.POSITIVE_COMMAND,
            replay_result=report["sandbox"],
        )
        self.assertFalse(replay["ok"])
        self.assertTrue(replay["sandbox"]["duplicate"])

    def test_fixture_mode_refuses_absolute_overlay(self) -> None:
        base, head = self.fixture("fixture-overlay")
        with self.assertRaises(self.module.GitLabSandboxError) as caught:
            self.module.run_fixture(
                base,
                head,
                self.module.POSITIVE_COMMAND,
                overlay_paths=["/etc"],
            )
        message = str(caught.exception)
        self.assertIn("relative", message)
        self.assertNotIn(str(self.workspace), message)

    def test_cli_json_require_pass_and_error_codes(self) -> None:
        base, head = self.fixture("cli-pass")
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.module.main(
                [
                    "--base",
                    str(base),
                    "--head",
                    str(head),
                    "--test-command",
                    self.module.POSITIVE_COMMAND,
                    "--json",
                    "--require-pass",
                ]
            )
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(stdout.getvalue())["ok"])

        failing_base, failing_head = self.fixture(
            "cli-fail", head_value=8
        )
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.module.main(
                [
                    "--base",
                    str(failing_base),
                    "--head",
                    str(failing_head),
                    "--test-command",
                    self.module.POSITIVE_COMMAND,
                    "--json",
                ]
            )
        self.assertEqual(code, 0)
        self.assertFalse(json.loads(stdout.getvalue())["ok"])
        with contextlib.redirect_stdout(io.StringIO()):
            code = self.module.main(
                [
                    "--base",
                    str(failing_base),
                    "--head",
                    str(failing_head),
                    "--test-command",
                    self.module.POSITIVE_COMMAND,
                    "--json",
                    "--require-pass",
                ]
            )
        self.assertEqual(code, 1)

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.module.main(
                [
                    "--base",
                    str(base),
                    "--head",
                    str(head),
                    "--test-command",
                    self.module.POSITIVE_COMMAND,
                    "--overlay-path",
                    "/etc",
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("relative", stderr.getvalue())

    def test_cli_matrix_require_pass(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.module.main(
                ["--matrix", "--json", "--require-pass"]
            )
        self.assertEqual(code, 0)
        report = json.loads(stdout.getvalue())
        self.assertEqual(report["mode"], "matrix")
        self.assertTrue(report["ok"])
        self.assertEqual(report["matrix"]["failed"], 0)


class GitLabSandboxDocumentationTests(unittest.TestCase):
    def test_document_describes_the_local_matrix_and_live_blockers(self) -> None:
        text = DOC.read_text(encoding="utf-8")
        lowered = text.lower()
        for phrase in (
            "local gitlab sandbox",
            "evidence matrix",
            "webhook token",
            "protected",
            "c0",
            "unknown",
            "failing head",
            "test deletion",
            "test tamper",
            "timeout",
            "replay",
            "duplicate",
            "malformed project",
            "malformed sha",
            "symlink",
            "absolute",
            "no absolute temporary paths",
            "result_digest",
            "--require-pass",
            "no network",
            "live gitlab",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, lowered)

    def test_document_contains_no_fixture_secret_or_key_markers(self) -> None:
        text = DOC.read_text(encoding="utf-8")
        self.assertNotIn("sandbox-fixture-token", text)
        for marker in ("-----BEGIN", "AKIA", "ghp_", "REPLACE_WITH"):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, text)


if __name__ == "__main__":
    unittest.main()
