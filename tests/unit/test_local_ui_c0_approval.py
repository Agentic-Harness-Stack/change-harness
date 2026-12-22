from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from change_harness.local_ui.api import UiContext, _c0_approval_summary


class C0ApprovalSummaryTests(unittest.TestCase):
    def _summary(self, trustees_yaml: str | None, *, c0_blocked: bool = False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            if trustees_yaml is not None:
                (root / "root").mkdir()
                (root / "root" / "trustees.yaml").write_text(trustees_yaml, encoding="utf-8")
            context = UiContext(root=root, repo="local/test", config=None)
            return _c0_approval_summary(context, {"c0_blocked": c0_blocked, "assurance": "triple"})

    def test_single_owner_is_detected_without_user_selection(self) -> None:
        summary = self._summary(
            "schema: change-harness/root-trustees/v0.1\n"
            "threshold: 1\n"
            "trustees:\n"
            "  - key_id: owner\n"
            "    roles: [root]\n"
        )
        self.assertEqual(summary["mode"], "single-owner")
        self.assertEqual(summary["label"], "单所有者审批")
        self.assertEqual(summary["trustees"], 1)
        self.assertIn("独立 GitHub 身份", summary["summary"])
        self.assertFalse(summary["live"])

    def test_multi_custodian_is_detected_but_not_live(self) -> None:
        summary = self._summary(
            "schema: change-harness/root-trustees/v0.1\n"
            "threshold: 2\n"
            "trustees:\n"
            "  - key_id: a\n"
            "  - key_id: b\n"
            "  - key_id: c\n"
        )
        self.assertEqual(summary["mode"], "multi-custodian")
        self.assertEqual(summary["threshold"], 2)
        self.assertEqual(summary["state"], "needs_verification")
        self.assertFalse(summary["live"])
        self.assertIn("不启用正式保护", " ".join(summary["requirements"]))
        self.assertNotIn("non-live", " ".join(summary["requirements"]))

    def test_missing_root_defaults_to_single_owner_blocker(self) -> None:
        summary = self._summary(None)
        self.assertEqual(summary["mode"], "single-owner")
        self.assertIsNone(summary["source"])
        self.assertIn("身份隔离", " ".join(summary["blockers"]))

    def test_policy_profile_overrides_trustee_count_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "root").mkdir()
            (root / "root" / "trustees.yaml").write_text(
                "schema: change-harness/root-trustees/v0.1\nthreshold: 2\ntrustees:\n"
                "  - key_id: a\n  - key_id: b\n  - key_id: c\n",
                encoding="utf-8",
            )
            (root / "policies").mkdir()
            (root / "policies" / "consumer.policy.json").write_text(
                '{"schema":"change-harness/policy/v0.1","profile":"x","c0":[],"r3":[],'
                '"r2":[],"r1":[],"r0":[],"default_risk":"C0","c0_profile":"single-owner"}\n',
                encoding="utf-8",
            )
            context = UiContext(root=root, repo="local/test", config=None)
            summary = _c0_approval_summary(context, {"c0_blocked": False})
        self.assertEqual(summary["mode"], "single-owner")
        self.assertEqual(summary["policy_source"], "policies/consumer.policy.json")
        self.assertTrue(summary["detected_multi"])
        self.assertIn("多托管人", " ".join(summary["blockers"]))

    def test_multi_custodian_policy_with_non_independent_root_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "root").mkdir()
            (root / "root" / "trustees.yaml").write_text(
                "schema: change-harness/root-trustees/v0.1\nthreshold: 1\ntrustees:\n  - key_id: a\n",
                encoding="utf-8",
            )
            (root / "policies").mkdir()
            (root / "policies" / "consumer.policy.json").write_text(
                '{"schema":"change-harness/policy/v0.1","profile":"x","c0":[],"r3":[],'
                '"r2":[],"r1":[],"r0":[],"default_risk":"C0","c0_profile":"multi-custodian"}\n',
                encoding="utf-8",
            )
            context = UiContext(root=root, repo="local/test", config=None)
            summary = _c0_approval_summary(context, {"c0_blocked": False})
        self.assertEqual(summary["mode"], "multi-custodian")
        self.assertEqual(summary["state"], "blocked")
        self.assertIn("不满足", " ".join(summary["blockers"]))

    def test_dual_assurance_marks_c0_blocked(self) -> None:
        summary = self._summary(None, c0_blocked=True)
        self.assertEqual(summary["state"], "blocked")
        self.assertIn("双席（dual）评审", " ".join(summary["blockers"]))

    def test_malformed_trustees_never_echo_raw_error_or_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "root").mkdir()
            (root / "root" / "trustees.yaml").write_text("trustees: [unterminated\n", encoding="utf-8")
            context = UiContext(root=root, repo="local/test", config=None)
            summary = _c0_approval_summary(context, {"c0_blocked": False, "assurance": "triple"})
            rendered = " ".join(
                [summary["summary"], *summary["requirements"], *summary["blockers"]]
            )
        self.assertEqual(summary["state"], "blocked")
        self.assertIn("无法读取 root/trustees.yaml", rendered)
        self.assertNotIn(tmp, rendered)
        self.assertNotIn("could not be read", rendered)
        self.assertNotIn("Traceback", rendered)


if __name__ == "__main__":
    unittest.main()
