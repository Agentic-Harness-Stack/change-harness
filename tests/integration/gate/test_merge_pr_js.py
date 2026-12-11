from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

NODE = shutil.which("node")
REPO = repo_root()


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def merge_tree_supported() -> bool:
    version = subprocess.run(
        ["git", "--version"], capture_output=True, text=True, check=False
    ).stdout
    parts = version.split()
    if len(parts) < 3:
        return False
    major, minor = parts[2].split(".")[:2]
    return (int(major), int(minor)) >= (2, 38)


class MergePrNodeTests(unittest.TestCase):
    """Run the Node unit tests for gate/github/merge_pr.mjs under make test."""

    @unittest.skipUnless(NODE, "node is not installed")
    def test_node_unit_tests_pass(self) -> None:
        root = repo_root()
        process = subprocess.run(
            [NODE, "--test", "gate/github/tests/merge_pr.test.mjs"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        self.assertEqual(
            process.returncode,
            0,
            process.stdout + process.stderr,
        )



@unittest.skipUnless(NODE and merge_tree_supported(), "node and git >= 2.38 are required")
class MergePrCandidateGateTests(unittest.TestCase):
    """Exercise the default non-R0 predicted-tree path through the Node CLI."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test")
        (self.repo / "base.txt").write_text("base\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-b", "feature")
        (self.repo / "feature.txt").write_text("feature\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "feature")
        self.head = git(self.repo, "rev-parse", "HEAD")
        self.head_tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        git(self.repo, "checkout", "main")

    def write_fixtures(self, *, base: str, result_tree: str) -> tuple[Path, Path]:
        permit_id = "permit-candidate-integration"
        evidence = "sha256:" + "1" * 64
        policy = "sha256:" + "2" * 64
        issued = datetime.now(UTC)
        issued_at = issued.isoformat().replace("+00:00", "Z")
        expires = (
            issued + timedelta(minutes=9)
        ).isoformat().replace("+00:00", "Z")
        inputs = {
            "repo": "example/repo",
            "permit_id": permit_id,
            "change_id": "1",
            "head_sha": self.head,
            "base_sha": base,
            "head_tree_sha": self.head_tree,
            "result_tree_sha": result_tree,
            "evidence_bundle_digest": evidence,
            "policy_digest": policy,
        }
        report = {
            "verdict": "PASS",
            "conclusion": "success",
            "verification": {"signatures_verified": True},
            "consumption": {"consumed": True},
            "authorizes_merge": False,
            "external_id": "chv1:test",
            "report_digest": "sha256:" + "3" * 64,
            "inputs": inputs,
        }
        permit = {
            "permit_id": permit_id,
            "repo": "example/repo",
            "change_id": "1",
            "head_sha": self.head,
            "base_sha": base,
            "head_tree_sha": self.head_tree,
            "result_tree_sha": result_tree,
            "evidence_bundle_digest": evidence,
            "policy_digest": policy,
            "risk_class": "R1",
            "issued_at": issued_at,
            "expires_at": expires,
        }
        report_path = self.repo / "report.json"
        permit_path = self.repo / "permit.json"
        report_path.write_text(json.dumps(report), encoding="utf-8")
        permit_path.write_text(json.dumps(permit), encoding="utf-8")
        return report_path, permit_path

    def run_gate(self, report_path: Path, permit_path: Path) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env["CH_PYTHON"] = sys.executable
        return subprocess.run(
            [
                NODE,
                str(REPO / "gate" / "github" / "merge_pr.mjs"),
                "--repo",
                "example/repo",
                "--pr",
                "1",
                "--report",
                str(report_path),
                "--permit",
                str(permit_path),
                "--dry-run",
            ],
            cwd=self.repo,
            capture_output=True,
            text=True,
            env=env,
            check=False,
            timeout=120,
        )

    def test_r1_default_candidate_check_passes_for_the_authorized_tree(self) -> None:
        report_path, permit_path = self.write_fixtures(
            base=self.base, result_tree=self.head_tree
        )
        result = self.run_gate(report_path, permit_path)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["requires_candidate_tree"])
        self.assertEqual(payload["candidate_tree_sha"], self.head_tree)

    def test_r1_default_candidate_check_refuses_a_moved_base(self) -> None:
        (self.repo / "other.txt").write_text("other\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "move main")
        moved_base = git(self.repo, "rev-parse", "HEAD")
        report_path, permit_path = self.write_fixtures(
            base=moved_base, result_tree=self.head_tree
        )
        result = self.run_gate(report_path, permit_path)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("candidate tree mismatch", result.stderr)


if __name__ == "__main__":
    unittest.main()
