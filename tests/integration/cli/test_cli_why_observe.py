from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from change_harness.cli import main
from change_harness.policy import load_policy
from change_harness.verification.verify import digest

# `python -m unittest tests.test_<name>` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded
# bootstrap lets the shared `helpers` module resolve in BOTH discovery
# and package-style runs (CI `test` job / `make runtime`). See #317 for
# the layering change that would remove it entirely.
import sys
sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_bundle, make_permit  # noqa: E402

ROOT = repo_root()
POLICY = ROOT / "policies" / "change-harness.policy.json"
PROFILE = ROOT / "profiles" / "change-harness.json"
FUTURE = "2099-01-01T00:00:00Z"


def restricted_profile(directory: Path) -> Path:
    data = json.loads(PROFILE.read_text(encoding="utf-8"))
    data["autonomy_ceiling"] = "R0"
    data["risks"] = {
        key: value for key, value in data["risks"].items() if key in {"R0", "R1"}
    }
    path = directory / "profile-restricted.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def documents(risk: str = "R0") -> tuple[dict, dict]:
    bundle = make_bundle()
    bundle["policy"]["risk_class"] = risk
    permit = make_permit(bundle)
    permit["risk_class"] = risk
    permit["issued_at"] = "2026-01-01T00:00:00Z"
    permit["expires_at"] = FUTURE
    return bundle, permit


def write_documents(
    directory: Path, bundle: dict, permit: dict
) -> tuple[Path, Path]:
    bundle_path = directory / "bundle.json"
    permit_path = directory / "permit.json"
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
    permit_path.write_text(json.dumps(permit), encoding="utf-8")
    return bundle_path, permit_path


def run_raw(argv: list[object]) -> tuple[int, str]:
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout):
        code = main([str(item) for item in argv])
    return code, stdout.getvalue()


def run_cli(argv: list[object]) -> tuple[int, dict]:
    code, output = run_raw(argv)
    return code, json.loads(output)


def git(repo: Path, *args: str) -> None:
    env = dict(os.environ)
    env.update(
        {
            "GIT_AUTHOR_NAME": "Audit Test",
            "GIT_AUTHOR_EMAIL": "audit@example.com",
            "GIT_COMMITTER_NAME": "Audit Test",
            "GIT_COMMITTER_EMAIL": "audit@example.com",
        }
    )
    subprocess.run(
        ["git", *args],
        cwd=repo,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def init_repo(repo: Path) -> None:
    if shutil.which("git") is None:
        raise unittest.SkipTest("git is not available")
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-q", "-b", "main")
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")


def commit_change(repo: Path, relative: str, content: str, branch: str) -> None:
    git(repo, "checkout", "-q", "-b", branch)
    target = repo / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", f"add {relative}")


class WhyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def test_why_golden_explained(self) -> None:
        bundle, permit = documents("R0")
        bundle_path, permit_path = write_documents(self.directory, bundle, permit)
        policy_digest = digest(load_policy(POLICY))

        code, result = run_cli(
            [
                "why",
                "1",
                "--bundle",
                bundle_path,
                "--permit",
                permit_path,
                "--policy",
                POLICY,
                "--path",
                "docs/x.md",
            ]
        )

        expected = {
            "schema": "change-harness/why/v0.1",
            "mode": "explain",
            "change": "1",
            "ok": True,
            "result": "EXPLAINED",
            "read_only": True,
            "authorizes_merge": False,
            "inputs": {
                "bundle": str(bundle_path),
                "permit": str(permit_path),
                "policy": str(POLICY),
                "profile": None,
                "bundle_digest": digest(bundle),
                "permit_digest": digest(permit),
                "policy_digest": policy_digest,
            },
            "declared": {"bundle_risk": "R0", "permit_risk": "R0"},
            "policy": {
                "risk": "R0",
                "risk_matches_declared": True,
                "c0": False,
                "decision": "ALLOW_POLICY_ONLY",
                "profile": "change-harness",
                "autonomy": "R3-unrestricted",
                "paths": ["docs/x.md"],
                "matched_paths": ["docs/x.md"],
                "policy_digest": policy_digest,
            },
            "verification": {
                "structural_checked": True,
                "structural_ok": True,
                "errors": [],
            },
            "profile": None,
            "reasons": [
                {
                    "code": "merge.not_authorized",
                    "severity": "info",
                    "message": "explainability output does not authorize a merge",
                },
                {
                    "code": "policy.decision",
                    "severity": "info",
                    "message": "recomputed R0: ALLOW_POLICY_ONLY",
                },
                {
                    "code": "policy.risk_match",
                    "severity": "info",
                    "message": "declared and recomputed risk agree on R0",
                },
            ],
            "exit_code": 0,
        }
        self.assertEqual(code, 0)
        self.assertEqual(result, expected)
        self.assertFalse(result["authorizes_merge"])

    def test_why_output_is_deterministic(self) -> None:
        bundle, permit = documents("R0")
        bundle_path, permit_path = write_documents(self.directory, bundle, permit)
        argv = [
            "why",
            "1",
            "--bundle",
            bundle_path,
            "--permit",
            permit_path,
            "--policy",
            POLICY,
            "--path",
            "docs/x.md",
        ]
        first_code, first = run_raw(argv)
        second_code, second = run_raw(argv)
        self.assertEqual(first_code, second_code)
        self.assertEqual(first, second)

    def test_why_risk_mismatch_is_not_merge_authority(self) -> None:
        bundle, permit = documents("R0")
        bundle_path, permit_path = write_documents(self.directory, bundle, permit)
        code, result = run_cli(
            [
                "why",
                "1",
                "--bundle",
                bundle_path,
                "--permit",
                permit_path,
                "--policy",
                POLICY,
                "--path",
                "tests/test_new.py",
            ]
        )
        self.assertEqual(code, 1)
        self.assertEqual(result["result"], "MISMATCH")
        self.assertFalse(result["ok"])
        self.assertFalse(result["authorizes_merge"])
        self.assertEqual(result["policy"]["risk"], "R1")
        self.assertEqual(result["declared"], {"bundle_risk": "R0", "permit_risk": "R0"})
        self.assertIn(
            "policy.risk_mismatch",
            [reason["code"] for reason in result["reasons"]],
        )

    def test_why_structural_failure_is_invalid(self) -> None:
        bundle, permit = documents("R0")
        bundle["verdict"] = "FAIL"
        bundle_path, permit_path = write_documents(self.directory, bundle, permit)
        code, result = run_cli(
            [
                "why",
                "1",
                "--bundle",
                bundle_path,
                "--permit",
                permit_path,
                "--policy",
                POLICY,
                "--path",
                "docs/x.md",
            ]
        )
        self.assertEqual(code, 1)
        self.assertEqual(result["result"], "INVALID")
        self.assertFalse(result["verification"]["structural_ok"])
        self.assertIn("verify.error", [reason["code"] for reason in result["reasons"]])
        self.assertFalse(result["authorizes_merge"])

    def test_why_change_id_mismatch_is_invalid(self) -> None:
        bundle, permit = documents("R0")
        bundle_path, permit_path = write_documents(self.directory, bundle, permit)
        code, result = run_cli(
            [
                "why",
                "2",
                "--bundle",
                bundle_path,
                "--permit",
                permit_path,
                "--policy",
                POLICY,
                "--path",
                "docs/x.md",
            ]
        )
        self.assertEqual(code, 1)
        self.assertEqual(result["result"], "INVALID")
        self.assertIn(
            "document.change_mismatch",
            [reason["code"] for reason in result["reasons"]],
        )

    def test_why_malformed_bundle_json(self) -> None:
        malformed = self.directory / "bundle.json"
        malformed.write_text("{not json", encoding="utf-8")
        code, result = run_cli(
            ["why", "1", "--bundle", malformed, "--policy", POLICY, "--path", "docs/x.md"]
        )
        self.assertEqual(code, 2)
        self.assertFalse(result["ok"])
        self.assertEqual(result["result"], "INVALID_INPUT")
        self.assertFalse(result["authorizes_merge"])
        self.assertIn("not valid JSON", result["errors"][0])

    def test_why_missing_bundle_file(self) -> None:
        missing = self.directory / "absent.json"
        code, result = run_cli(
            ["why", "1", "--bundle", missing, "--policy", POLICY, "--path", "docs/x.md"]
        )
        self.assertEqual(code, 2)
        self.assertFalse(result["authorizes_merge"])
        self.assertIn("not found", result["errors"][0])

    def test_why_requires_a_path_source(self) -> None:
        code, result = run_cli(["why", "1", "--policy", POLICY])
        self.assertEqual(code, 2)
        self.assertFalse(result["authorizes_merge"])
        self.assertIn("no changed paths", result["errors"][0])

    def test_why_profile_block_is_blocked(self) -> None:
        profile = restricted_profile(self.directory)
        code, result = run_cli(
            [
                "why",
                "1",
                "--policy",
                POLICY,
                "--profile",
                profile,
                "--path",
                "tests/test_new.py",
            ]
        )
        self.assertEqual(code, 1)
        self.assertEqual(result["result"], "BLOCKED")
        self.assertFalse(result["authorizes_merge"])
        self.assertTrue(result["profile"]["blocked"])
        self.assertIn(
            "profile.plan_blocked",
            [reason["code"] for reason in result["reasons"]],
        )

    def test_why_uses_repo_diff_paths(self) -> None:
        repo = self.directory / "repo"
        init_repo(repo)
        git(repo, "checkout", "-q", "-b", "change")
        (repo / "docs").mkdir()
        (repo / "docs" / "x.md").write_text("docs\n", encoding="utf-8")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_new.py").write_text("pass\n", encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "change")
        code, result = run_cli(
            [
                "why",
                "1",
                "--policy",
                POLICY,
                "--repo",
                repo,
                "--base",
                "main",
                "--head",
                "HEAD",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(result["result"], "EXPLAINED")
        self.assertEqual(result["policy"]["risk"], "R1")
        self.assertEqual(
            result["policy"]["paths"], ["docs/x.md", "tests/test_new.py"]
        )
        self.assertIn(
            "paths.git_diff",
            [reason["code"] for reason in result["reasons"]],
        )


class ObserveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def test_observe_reports_blocked_without_merge(self) -> None:
        repo = self.directory / "repo"
        init_repo(repo)
        commit_change(repo, "tests/test_new.py", "pass\n", "change")
        before = {
            str(path.relative_to(repo)): path.read_bytes()
            for path in repo.rglob("*")
            if path.is_file() and ".git" not in path.parts
        }
        profile = restricted_profile(self.directory)

        code, result = run_cli(
            [
                "observe",
                "--repo",
                repo,
                "--policy",
                POLICY,
                "--profile",
                profile,
                "--base",
                "main",
            ]
        )

        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["authorizes_merge"])
        self.assertFalse(result["executes_merge"])
        self.assertFalse(result["external_actions"])
        self.assertTrue(result["read_only"])
        self.assertEqual(result["git"]["changed_paths"], ["tests/test_new.py"])
        self.assertEqual(result["git"]["changed_count"], 1)
        self.assertEqual(result["policy"]["risk"], "R1")
        self.assertTrue(result["profile"]["blocked"])
        self.assertIn(
            "profile.plan_blocked",
            [reason["code"] for reason in result["status_reasons"]],
        )

        after = {
            str(path.relative_to(repo)): path.read_bytes()
            for path in repo.rglob("*")
            if path.is_file() and ".git" not in path.parts
        }
        self.assertEqual(before, after)

    def test_observe_docs_only_is_ok(self) -> None:
        repo = self.directory / "repo"
        init_repo(repo)
        commit_change(repo, "docs/note.md", "note\n", "change")
        code, result = run_cli(
            [
                "observe",
                "--repo",
                repo,
                "--policy",
                POLICY,
                "--profile",
                PROFILE,
                "--base",
                "main",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["policy"]["risk"], "R0")
        self.assertEqual(result["git"]["changed_paths"], ["docs/note.md"])
        self.assertFalse(result["profile"]["blocked"])
        self.assertTrue(result["gate"]["profile_ok"])
        self.assertFalse(result["authorizes_merge"])

    def test_observe_policy_ceiling_blocks_undefined_profile_risk(self) -> None:
        repo = self.directory / "repo"
        init_repo(repo)
        # Use an explicitly allowlisted R2 product module. An arbitrary new
        # src/change_harness/*.py now fails closed to C0 (see
        # test_policy.PolicyTests.test_change_unknown_src_module_fails_closed_to_c0),
        # which takes the "C0 requires root approval" branch instead of the
        # "risk not defined in profile" branch this test is about.
        commit_change(
            repo, "src/change_harness/cli/main.py", "value = 1\n", "change"
        )
        profile = restricted_profile(self.directory)
        code, result = run_cli(
            [
                "observe",
                "--repo",
                repo,
                "--policy",
                POLICY,
                "--profile",
                profile,
                "--base",
                "main",
            ]
        )
        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["policy"]["risk"], "R2")
        self.assertTrue(result["policy"]["over_ceiling"])
        self.assertTrue(result["gate"]["over_ceiling"])
        self.assertFalse(result["profile"]["available"])
        self.assertFalse(result["authorizes_merge"])
        self.assertIn(
            "policy.risk_over_ceiling",
            [reason["code"] for reason in result["status_reasons"]],
        )

    def test_observe_non_git_directory(self) -> None:
        code, result = run_cli(["observe", "--repo", self.directory])
        self.assertEqual(code, 2)
        self.assertFalse(result["authorizes_merge"])
        self.assertIn("not a git worktree", result["errors"][0])

    def test_observe_missing_repo(self) -> None:
        code, result = run_cli(
            ["observe", "--repo", self.directory / "absent"]
        )
        self.assertEqual(code, 2)
        self.assertFalse(result["authorizes_merge"])
        self.assertIn("not found", result["errors"][0])

    def test_observe_malformed_policy(self) -> None:
        repo = self.directory / "repo"
        init_repo(repo)
        policy = self.directory / "policy.json"
        policy.write_text("{broken", encoding="utf-8")
        code, result = run_cli(
            ["observe", "--repo", repo, "--policy", policy]
        )
        self.assertEqual(code, 2)
        self.assertFalse(result["authorizes_merge"])
        self.assertIn("not valid JSON", result["errors"][0])

    def test_observe_missing_policy_degrades_to_attention(self) -> None:
        repo = self.directory / "repo"
        init_repo(repo)
        code, result = run_cli(["observe", "--repo", repo, "--base", "main"])
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "ATTENTION")
        self.assertIsNone(result["policy"])
        self.assertFalse(result["authorizes_merge"])
        self.assertIn(
            "policy.missing",
            [reason["code"] for reason in result["status_reasons"]],
        )


if __name__ == "__main__":
    unittest.main()