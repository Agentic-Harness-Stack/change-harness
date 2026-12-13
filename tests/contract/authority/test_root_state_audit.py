from __future__ import annotations

import importlib.util
import unittest

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
TOOL = REPO / "tests" / "contract" / "authority" / "root_state_audit.py"


def _load():
    spec = importlib.util.spec_from_file_location("_root_state_audit_test", TOOL)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {TOOL}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RootStateAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.report = _load().build_report(REPO)

    def test_current_state_is_historical_without_active_signer(self) -> None:
        self.assertEqual(self.report["state"], "historical-root-no-active-signer")
        self.assertTrue(self.report["public_root_present"])
        self.assertTrue(self.report["trust_policy_signed_bundle_present"])
        self.assertFalse(self.report["signer_available"])
        self.assertFalse(self.report["c0_lock_present"])

    def test_public_root_fingerprint_is_consistent(self) -> None:
        self.assertEqual(self.report["fingerprint"], self.report["trustees_fingerprint"])
        self.assertEqual(self.report["fingerprint"], self.report["policy_root_fingerprint"])
        self.assertEqual(self.report["profile"]["mode"], "solo")
        self.assertEqual(self.report["profile"]["threshold"], 1)

    def test_current_authority_is_still_r0(self) -> None:
        self.assertEqual(self.report["current_authority_mode"], "R0-only-preview")
        self.assertEqual(self.report["current_risk_ceiling"], "R0")
        self.assertFalse(self.report["external_anchor_present"])
        self.assertFalse(self.report["consumer_readoption_present"])
        self.assertEqual(self.report["errors"], [])


if __name__ == "__main__":
    unittest.main()
