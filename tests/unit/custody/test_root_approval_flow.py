from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from change_harness.custody import root_approval_flow as flow
from change_harness.root.root_sign import default_bundle_path

REPO = Path(__file__).resolve().parents[3]


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


class RootApprovalFlowTests(unittest.TestCase):
    def _lightweight_root(self, tmp: Path) -> Path:
        root = tmp / "consumer"
        (root / "root").mkdir(parents=True)
        (root / "policies").mkdir()
        (root / "policies/consumer.policy.json").write_text(
            json.dumps({
                "schema": "change-harness/policy-overlay/v0.1",
                "profile": "t",
                "extends": "universal",
                "default_risk": "R1",
                "risk_ceiling": "R2",
                "c0": ["ops/**"],
            }),
            encoding="utf-8",
        )
        (root / "root/lightweight-policy.json").write_text(
            json.dumps({
                "schema": "change-harness/lightweight-policy/v0.1",
                "epoch": 7,
                "root_fingerprint": "aa:bb",
            }),
            encoding="utf-8",
        )
        (root / "root/trustees.yaml").write_text(
            "schema: change-harness/root-trustees/v0.1\n"
            "trustees:\n"
            "- id: root\n"
            "  kind: human\n"
            "  key_id: root-2026\n"
            "  fingerprint: aa:bb\n"
            "  roles: [root, c0-approver]\n"
            "  public_key_file: root/trustees.public.pem\n",
            encoding="utf-8",
        )
        (root / "root/trustees.public.pem").write_text("pub\n", encoding="utf-8")
        return root

    def test_detect_layout_lightweight_and_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._lightweight_root(Path(tmp))
            layout = flow.detect_layout(root)
            self.assertEqual(layout.kind, "lightweight")
            self.assertEqual(layout.key_id, "root-2026")
            self.assertEqual(layout.epoch, 7)
            self.assertEqual(layout.ttl, 86400)
            self.assertEqual(layout.policy, (root / "policies/consumer.policy.json").resolve())
            workflows = root / ".github/workflows"
            workflows.mkdir(parents=True)
            (workflows / "change-harness-verdict.yml").write_text(
                "on:\n  workflow_dispatch:\n    inputs:\n      root_approval_b64: {}\n      root_approval_bundle_b64: {}\n",
                encoding="utf-8",
            )
            self.assertEqual(flow.detect_workflow(root), "change-harness-verdict.yml")

    def test_detect_layout_rejects_ambiguous_and_requires_epoch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._lightweight_root(Path(tmp))
            (root / "root/gates.lock").write_text("epoch: 1\n", encoding="utf-8")
            with self.assertRaisesRegex(flow.FlowError, "ambiguous root layout"):
                flow.detect_layout(root)

    def test_detect_workflow_rejects_ambiguous(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._lightweight_root(Path(tmp))
            workflows = root / ".github/workflows"
            workflows.mkdir(parents=True)
            for name in ("a.yml", "b.yml"):
                (workflows / name).write_text("root_approval_b64 root_approval_bundle_b64\n", encoding="utf-8")
            with self.assertRaisesRegex(flow.FlowError, "multiple root-approval upload workflows"):
                flow.detect_workflow(root)

    def test_pending_approvals_filters_non_c0_and_builds_command(self) -> None:
        class FakeForge:
            def open_pulls(self, _repo: str):
                return [
                    flow.PullSnapshot("o/r", 1, "C0 change", "a" * 40, "b" * 40, "open"),
                    flow.PullSnapshot("o/r", 2, "docs only", "a" * 40, "c" * 40, "open"),
                ]
            def changed_files(self, _repo: str, pr: int):
                return ["ops/deploy.yaml"] if pr == 1 else ["docs/readme.md"]

        with tempfile.TemporaryDirectory() as tmp:
            root = self._lightweight_root(Path(tmp))
            rows = flow.pending_approvals(root, repo="o/r", forge=FakeForge())
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["pr"], 1)
            self.assertEqual(rows[0]["next_action"], "ch root approve 1")
            self.assertEqual(rows[0]["c0_paths"], ["ops/deploy.yaml"])

    def test_sidecar_name_is_canonical(self) -> None:
        self.assertEqual(default_bundle_path(Path("approval/root-approval.json")).name, "root-approval.json.bundle")

    def test_cli_parses_root_approve_and_pending(self) -> None:
        from change_harness.cli.main import build_parser
        parser = build_parser()
        args = parser.parse_args(["root", "approve", "7", "--dry-run"])
        self.assertEqual(args.pr, 7)
        self.assertTrue(args.dry_run)
        args = parser.parse_args(["root", "pending"])
        self.assertEqual(args.root_command, "pending")

    def test_build_document_binds_head_base_tree_and_c0(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._lightweight_root(Path(tmp))
            repo = Path(tmp) / "repo"
            repo.mkdir()
            _git(repo, "init", "-q")
            _git(repo, "config", "user.email", "t@example.invalid")
            _git(repo, "config", "user.name", "T")
            (repo / "ops").mkdir()
            (repo / "ops/deploy.yaml").write_text("a: 1\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-qm", "base")
            base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
            _git(repo, "branch", "-M", "main")
            (repo / "ops/deploy.yaml").write_text("a: 2\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-qm", "head")
            head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
            _git(repo, "update-ref", "refs/remotes/origin/main", base)
            layout = flow.detect_layout(root)
            document, summary = flow.build_document(
                repo="o/r", base=base, head=head, repo_dir=repo,
                layout=layout, main_ref="origin/main", now=datetime(2026, 1, 1, tzinfo=UTC),
            )
            self.assertEqual(document["repo"], "o/r")
            self.assertEqual(document["base_sha"], base)
            self.assertEqual(document["head_sha"], head)
            self.assertEqual(document["epoch"], 7)
            self.assertIn("ops/deploy.yaml", summary["c0_paths"])
            self.assertEqual(document["root_key_id"], "root-2026")


if __name__ == "__main__":
    unittest.main()
