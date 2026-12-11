from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
SCRIPT = REPO / "scripts" / "pilot_preflight.py"

LIVE = {
    "root/trustees.yaml": "trustees: []\n",
    "root/authority.yaml": "schema: change-harness/authority/v0.1\n",
    "root/apps.yaml": "schema: change-harness/apps/v0.1\n",
    "root/gates.lock": "schema: change-harness/gates-lock/v0.1\n",
    "root/trust-policy.json": "{}\n",
    "root/trust-policy.bundle": "{}\n",
    "root/trusted-evidence.pub": "-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n",
    "root/trusted-permit.pub": "-----BEGIN PUBLIC KEY-----\nBBBB\n-----END PUBLIC KEY-----\n",
    "root/trustees.public.pem": "-----BEGIN PUBLIC KEY-----\nCCCC\n-----END PUBLIC KEY-----\n",
}


def load_module():
    spec = importlib.util.spec_from_file_location("pilot_preflight_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


class PilotPreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, relative: str, text: str) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_missing_root_files_are_reported(self) -> None:
        problems = self.module.check_root_files(self.root)
        self.assertTrue(problems)
        self.assertIn("root/trustees.yaml", problems[0])

    def test_self_hosted_tree_is_refused(self) -> None:
        self.write("root/self-hosted.json", "{}\n")
        self.assertTrue(self.module.check_not_self_hosted(self.root))

    def test_placeholders_are_reported(self) -> None:
        self.write("root/trustees.yaml", "id: REPLACE_WITH_YOUR_TRUSTEE_ID\n")
        self.assertTrue(self.module.check_placeholders(self.root))

    def test_preflight_fails_on_an_empty_tree(self) -> None:
        report = self.module.preflight(self.root)
        self.assertFalse(report["ok"])
        self.assertIn("root-files", report["checks"])

    def test_live_files_present_still_fails_without_a_valid_policy(self) -> None:
        for name, text in LIVE.items():
            self.write(name, text)
        report = self.module.preflight(self.root)
        self.assertFalse(report["ok"])
        self.assertIn("gate-pins", report["checks"])


if __name__ == "__main__":
    unittest.main()
