"""Regression tests for #1311: base-tree policy and base-harness resolution."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from change_harness.verification import root_approval

_REPO = Path(__file__).resolve().parents[3]
_SCRIPT = _REPO / "scripts" / "build_root_approval.py"
_SPEC = importlib.util.spec_from_file_location("_ch_build_root_approval_base_policy", _SCRIPT)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError(f"cannot load {_SCRIPT}")
bra = importlib.util.module_from_spec(_SPEC)
with contextlib.redirect_stdout(io.StringIO()):
    _SPEC.loader.exec_module(bra)


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return completed.stdout.strip()


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q")
    _git(path, "symbolic-ref", "HEAD", "refs/heads/main")
    _git(path, "config", "user.name", "test")
    _git(path, "config", "user.email", "test@example.com")


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _universal(profile: str, r0: list[str]) -> dict:
    return {
        "schema": "change-harness/policy/v0.1",
        "profile": profile,
        "risk_ceiling": "R3",
        "default_risk": "C0",
        "c0": ["root/**", ".github/workflows/**"],
        "r3": [],
        "r2": [],
        "r1": [],
        "r0": r0,
    }


class BasePolicyResolutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.harness = self.root / "harness"
        _init_repo(self.harness)
        self.universal_v1 = _universal("universal-v1", ["README.md"])
        (self.harness / "policies").mkdir()
        (self.harness / "policies" / "universal.policy.json").write_text(
            json.dumps(self.universal_v1), encoding="utf-8"
        )
        self.ref_v1 = _commit(self.harness, "universal v1")
        self.universal_v2 = _universal("universal-v2", ["README.md", "docs/**"])
        (self.harness / "policies" / "universal.policy.json").write_text(
            json.dumps(self.universal_v2), encoding="utf-8"
        )
        _commit(self.harness, "universal v2")

        self.consumer = self.root / "consumer"
        _init_repo(self.consumer)
        self.overlay = {
            "schema": "change-harness/policy-overlay/v0.1",
            "extends": "universal",
            "r2": ["src/**"],
        }
        (self.consumer / "policies").mkdir()
        self.policy_path = self.consumer / "policies" / "consumer.policy.json"
        self.policy_path.write_text(json.dumps(self.overlay), encoding="utf-8")
        (self.consumer / "src").mkdir()
        (self.consumer / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
        (self.consumer / ".github" / "workflows").mkdir(parents=True)
        (self.consumer / ".github" / "workflows" / "change-harness-pr.yml").write_text(
            "name: change-harness-pr\n"
            "on: [pull_request]\n"
            "jobs:\n"
            "  pr:\n"
            "    uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-pr.yml@"
            + self.ref_v1
            + "\n"
            "    with:\n"
            f"      harness-ref: {self.ref_v1}\n",
            encoding="utf-8",
        )
        self.base_sha = _commit(self.consumer, "base")
        _git(self.consumer, "checkout", "-q", "-b", "head")

        # Resolve the expected digest using the base harness's universal policy.
        self.builtin_v1 = self.root / "builtin-v1"
        self.builtin_v1.mkdir()
        (self.builtin_v1 / "universal.policy.json").write_text(
            json.dumps(self.universal_v1), encoding="utf-8"
        )
        merged = root_approval.load_policy_from_path(
            self.policy_path, builtin_dir=self.builtin_v1
        )
        self.expected_digest = root_approval.policy_digest(merged)

    def _write_head(self, *, policy: dict | None = None, extra_file: bool = False) -> str:
        if policy is not None:
            self.policy_path.write_text(json.dumps(policy), encoding="utf-8")
        if extra_file:
            (self.consumer / "src" / "app.py").write_text("x = 2\n", encoding="utf-8")
        return _commit(self.consumer, "head")

    def _run(self, head: str, **overrides: str):
        out = self.root / "root-approval.json"
        argv = [
            "--repo", "owner/consumer",
            "--base", self.base_sha,
            "--head", head,
            "--repo-dir", str(self.consumer),
            "--base-repo", str(self.harness),
            "--main", "main",
            "--key-id", "root-2026-01",
            "--epoch", "1",
            "--out", str(out),
        ]
        for key, value in overrides.items():
            argv.extend([key, value])
        stdout, stderr = io.StringIO(), io.StringIO()
        rc = None
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            if "policy" not in overrides and not overrides.get("base-policy"):
                # Default call path supplied separately by callers when needed.
                pass
            rc = bra.main(argv)
        return rc, stdout.getvalue(), stderr.getvalue(), out

    def test_head_policy_mismatch_is_rejected_with_both_digests(self) -> None:
        changed = dict(self.overlay, r2=["src/**", "ops/**"])
        head = self._write_head(policy=changed)
        merged_head = root_approval.load_policy_from_path(
            self.policy_path, builtin_dir=self.builtin_v1
        )
        actual_digest = root_approval.policy_digest(merged_head)
        rc, stdout, stderr, out = self._run(head, **{"--policy": str(self.policy_path)})
        self.assertEqual(rc, 1)
        self.assertEqual(stdout, "")
        self.assertFalse(out.exists())
        error = json.loads(stderr)["error"]
        self.assertIn("differs from the base-tree policy", error)
        self.assertIn(f"{self.base_sha}:policies/consumer.policy.json", error)
        self.assertIn("policies/consumer.policy.json", error)
        self.assertIn(self.expected_digest, error)
        self.assertIn(actual_digest, error)
        self.assertNotEqual(self.expected_digest, actual_digest)
        self.assertIn(self.ref_v1, error)

    def test_unchanged_base_policy_uses_base_harness_universal_digest(self) -> None:
        head = self._write_head(extra_file=True)
        merged_v2 = root_approval.load_policy_from_path(self.policy_path)
        latest_digest = root_approval.policy_digest(merged_v2)
        self.assertNotEqual(self.expected_digest, latest_digest)
        rc, stdout, stderr, out = self._run(
            head, **{"--policy": str(self.policy_path)}
        )
        self.assertEqual(rc, 0, stderr)
        payload = json.loads(stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["policy_digest"], self.expected_digest)
        self.assertEqual(payload["base_policy_path"], "policies/consumer.policy.json")
        self.assertEqual(payload["base_harness_ref"], self.ref_v1)
        document = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(document["policy_digest"], self.expected_digest)
        self.assertEqual(document["head_sha"], head)

    def test_overlay_without_base_harness_pin_requires_explicit_ref(self) -> None:
        # Remove the workflow pin from the base tree so the base harness version
        # is unknowable, but build approvals for the same base/head pair via a
        # scratch branch to keep --head equal to HEAD.
        _git(self.consumer, "checkout", "-q", "main")
        (self.consumer / ".github" / "workflows" / "change-harness-pr.yml").write_text(
            "name: change-harness-pr\non: [pull_request]\n", encoding="utf-8"
        )
        base_sha = _commit(self.consumer, "base without pin")
        _git(self.consumer, "checkout", "-q", "-b", "head-no-pin")
        (self.consumer / "src" / "app.py").write_text("x = 3\n", encoding="utf-8")
        head = _commit(self.consumer, "head")
        out = self.root / "root-approval.json"
        stdout, stderr = io.StringIO(), io.StringIO()
        argv = [
            "--repo", "owner/consumer",
            "--base", base_sha,
            "--head", head,
            "--repo-dir", str(self.consumer),
            "--base-repo", str(self.harness),
            "--main", "main",
            "--policy", str(self.policy_path),
            "--key-id", "root-2026-01",
            "--out", str(out),
        ]
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = bra.main(argv)
        self.assertEqual(rc, 1)
        error = json.loads(stderr.getvalue())["error"]
        self.assertIn("cannot determine the base workflow's change-harness universal policy", error)
        self.assertIn("--base-harness-ref", error)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
