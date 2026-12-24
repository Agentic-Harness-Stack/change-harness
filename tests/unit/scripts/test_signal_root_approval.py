"""GitHub-native pending root-approval check signal."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def _load():
    spec = importlib.util.spec_from_file_location(
        "signal_root_approval_test", REPO / "scripts" / "ops" / "signal_root_approval.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


SIGNAL = _load()


class FakeClient:
    repo = "acme/demo"

    def __init__(self):
        self.calls = []
        self.check_runs = [
            {"id": 11, "name": SIGNAL.CHECK_NAME, "status": "completed", "conclusion": "action_required"},
            {"id": 12, "name": "other", "status": "completed", "conclusion": "action_required"},
            {"id": 13, "name": SIGNAL.CHECK_NAME, "status": "completed", "conclusion": "success"},
        ]

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "POST":
            return {"id": 99, "name": body["name"], "conclusion": body["conclusion"]}
        if method == "GET":
            return {"check_runs": self.check_runs}
        return {}


class RootApprovalSignalTests(unittest.TestCase):
    def test_awaiting_creates_action_required_check_with_next_command(self):
        client = FakeClient()
        result = SIGNAL.signal_awaiting(client, pr=42, head_sha="a" * 40)
        self.assertEqual(result["state"], "awaiting")
        self.assertEqual(result["check_run_id"], 99)
        method, path, body = client.calls[-1]
        self.assertEqual((method, path), ("POST", "/repos/acme/demo/check-runs"))
        self.assertEqual(body["name"], "change-harness/root-approval")
        self.assertEqual(body["head_sha"], "a" * 40)
        self.assertEqual(body["conclusion"], "action_required")
        self.assertIn("ch root approve 42", body["output"]["summary"])

    def test_present_completes_only_pending_root_approval_checks(self):
        client = FakeClient()
        result = SIGNAL.signal_present(client, head_sha="b" * 40)
        self.assertEqual(result, {"state": "present", "updated": [11]})
        method, path, body = client.calls[-1]
        self.assertEqual(method, "PATCH")
        self.assertEqual(path, "/repos/acme/demo/check-runs/11")
        self.assertEqual(body["conclusion"], "neutral")
        self.assertIn("Root approval artifact found", body["output"]["title"])

    def test_workflows_invoke_signal_before_failing_c0_resolution(self):
        for rel in (".github/workflows/verdict.yml", ".github/workflows/change-harness-enforce.yml"):
            text = (REPO / rel).read_text(encoding="utf-8")
            self.assertIn("scripts/ops/signal_root_approval.py", text, rel)
            self.assertIn("--state awaiting", text, rel)
            self.assertIn("--state present", text, rel)
            self.assertIn("steps.upload-run.outputs.run-id == ''", text, rel)


if __name__ == "__main__":
    unittest.main()
