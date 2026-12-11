from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness import consumer_config, verification
from change_harness.review import r3_provision

REPO = repo_root()
TOOL = REPO / "tools" / "pptforge_pilot.py"
EXAMPLES = REPO / "examples" / "pptforge"
EXAMPLE_CONFIG = EXAMPLES / "change-harness.yaml"
EXAMPLE_PROFILE = EXAMPLES / "profiles" / "r3.json"

CI = '''\
name: CI

on:
  pull_request:

jobs:
  quality:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.11", "3.12", "3.13"]
    steps:
      - run: python -m ruff check src tests
      - run: python -m mypy src
      - run: python -m pytest
      - run: pptforge build examples/sample_spec.yaml -o /tmp/sample.pptx
  render-preview:
    needs: quality
    continue-on-error: true
    runs-on: ubuntu-latest
    steps:
      - run: echo render
  failure-ticket:
    if: failure()
    runs-on: ubuntu-latest
    steps:
      - run: echo ticket
  close-ticket:
    if: success()
    runs-on: ubuntu-latest
    steps:
      - run: echo close
'''

PYPROJECT = '''\
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "pptforge"
requires-python = ">=3.11"
dependencies = ["python-pptx>=1.0.0", "PyYAML>=6.0"]

[project.optional-dependencies]
dev = ["pytest>=8.0", "ruff>=0.6", "mypy>=1.10"]

[tool.ruff]
line-length = 100

[tool.ruff.lint]
select = ["E", "F"]

[tool.mypy]
python_version = "3.11"

[tool.pytest.ini_options]
testpaths = ["tests"]
'''

BRANCH_PROTECTION = '''\
#!/usr/bin/env bash
set -euo pipefail
read -r -d '' BODY <<'JSON' || true
{
  "required_status_checks": {
    "strict": false,
    "checks": [ { "context": "quality" } ]
  },
  "enforce_admins": true
}
JSON
'''

COMMIT_DATE = "2026-01-02T03:04:05+00:00"


def load_module():
    spec = importlib.util.spec_from_file_location("pptforge_pilot_under_test", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    files: dict[str, tuple[int, int, str]] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if relative.parts and relative.parts[0] == ".git":
            continue
        data = path.read_bytes()
        stat = path.stat()
        files[str(relative)] = (
            stat.st_mtime_ns,
            stat.st_size,
            hashlib.sha256(data).hexdigest(),
        )
    return files


class PilotInspectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.root = base / "repo"
        self.root.mkdir()
        self._state = base / "state"
        self._env = mock.patch.dict(
            os.environ, {"CHANGE_HARNESS_STATE": str(self._state)}
        )
        self._env.start()
        self.addCleanup(self._env.stop)
        self.write("pyproject.toml", PYPROJECT)
        self.write(".github/workflows/ci.yml", CI)
        self.write("ops/branch-protection.sh", BRANCH_PROTECTION)
        self.write("docs/README.md", "# Fixture\n")
        self.write("tests/test_sample.py", "def test_sample():\n    assert True\n")
        self.write("src/pptforge/__init__.py", "VERSION = '0.1.0'\n")
        self.write("examples/sample_spec.yaml", "pages: []\n")
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.git(
            "remote",
            "add",
            "origin",
            "https://github.com/acme/pptforge-fixture.git",
        )
        self.git("add", "-A")
        env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "Pilot Fixture",
            "GIT_AUTHOR_EMAIL": "pilot@example.invalid",
            "GIT_COMMITTER_NAME": "Pilot Fixture",
            "GIT_COMMITTER_EMAIL": "pilot@example.invalid",
            "GIT_AUTHOR_DATE": COMMIT_DATE,
            "GIT_COMMITTER_DATE": COMMIT_DATE,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.git(
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-q",
            "--no-verify",
            "-m",
            "fixture",
            env=env,
        )
        self.head = self.git("rev-parse", "HEAD").stdout.strip()

    def write(self, relative: str, text: str) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if relative.endswith(".sh"):
            path.chmod(0o755)

    def git(
        self, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=True,
            env=env,
        )

    def inspect(self):
        return self.module.inspect_pilot(self.root)

    def test_report_identifies_commit_and_is_json_serializable(self) -> None:
        report = self.inspect()
        serialized = json.dumps(report)
        self.assertTrue(serialized)
        self.assertEqual(report["schema"], "change-harness/pptforge-pilot-inspection/v0.1")
        self.assertEqual(report["repo"], "acme/pptforge-fixture")
        self.assertEqual(report["repo_source"], "git-remote")
        self.assertIsNotNone(report["commit"])
        self.assertEqual(report["commit"]["sha"], self.head)
        self.assertEqual(report["commit"]["short"], self.head[:12])
        self.assertEqual(report["commit"]["date"], COMMIT_DATE.replace("+00:00", "Z"))

    def test_reports_language_tooling_and_workflow_matrix(self) -> None:
        report = self.inspect()
        language = report["language"]
        self.assertEqual(language["primary"], "python")
        self.assertEqual(language["package"], "pptforge")
        self.assertEqual(language["requires_python"], ">=3.11")
        self.assertTrue(language["has_source_directory"])
        self.assertTrue(language["has_tests_directory"])
        tooling = report["tooling"]
        for name in ("ruff", "mypy", "pytest"):
            self.assertIn(name, tooling["detected"])
        self.assertEqual(tooling["build_backend"], "hatchling.build")
        self.assertEqual(
            tooling["workflow_matrices"]["quality"]["python-version"],
            ["3.11", "3.12", "3.13"],
        )
        tasks = {task["job"]: task for task in tooling["workflow_tasks"]}
        self.assertTrue(
            {"ruff", "mypy", "pytest", "pptforge"} <= set(tasks["quality"]["tools"])
        )

    def test_adoption_preserves_quality_matrix_and_adds_gate(self) -> None:
        report = self.inspect()
        self.assertIn("quality", report["existing_required_checks"]["checks"])
        self.assertIn(
            "ops/branch-protection.sh",
            report["existing_required_checks"]["sources"],
        )
        plan = report["adoption"]
        required = [item["name"] for item in plan["required"]]
        self.assertIn("change-harness/verdict", required)
        self.assertIn("quality", required)
        for version in ("3.11", "3.12", "3.13"):
            self.assertIn(f"quality ({version})", required)
        self.assertIn("render-preview", [item["name"] for item in plan["advisory"]])
        self.assertEqual(plan["retire_from_required"], [])
        self.assertEqual(plan["conflicts"], [])
        self.assertIn(".github/workflows/ci.yml", plan["preserved_workflows"])
        self.assertEqual(plan["repo"], "acme/pptforge-fixture")
        for entry in plan["required"] + plan["advisory"]:
            workflow = entry.get("workflow")
            if workflow is not None:
                self.assertFalse(str(workflow).startswith("/"))

    def test_non_git_repository_reports_no_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "plain"
            root.mkdir()
            (root / "docs").mkdir()
            (root / "docs" / "README.md").write_text("# Plain\n", encoding="utf-8")
            report = self.module.inspect_pilot(root)
        self.assertIsNone(report["commit"])
        self.assertEqual(report["repo"], "local/plain")
        self.assertEqual(report["repo_source"], "directory-name")
        self.assertFalse(report["r3"]["ready"])

    def test_r3_preflight_is_blocked_without_root_kit(self) -> None:
        report = self.inspect()
        section = report["r3"]
        self.assertFalse(section["ready"])
        self.assertEqual(section["status"], "BLOCKED")
        self.assertIn("root kit", section["expected"])
        self.assertTrue(section["blockers"])
        for identifier in (
            "config",
            "authority",
            "review_policy",
            "seat_registry",
            "standing_grant",
            "hidden_tests",
            "canary",
        ):
            self.assertIn(identifier, section["blocker_ids"])

    def test_pilot_checklist_classifies_r0_r1_r2_and_refuses_c0(self) -> None:
        items = {item["id"]: item for item in self.inspect()["pilot_checklist"]}
        self.assertEqual(sorted(items), ["C0", "R0", "R1", "R2"])
        self.assertEqual(items["R0"]["risk"], "R0")
        self.assertEqual(items["R1"]["risk"], "R1")
        self.assertEqual(items["R2"]["risk"], "R2")
        self.assertEqual(items["C0"]["risk"], "C0")
        self.assertEqual(items["C0"]["decision"], "ESCALATE")
        self.assertEqual(items["C0"]["outcome"], "refused_without_root")
        for item in items.values():
            self.assertEqual(item["status"], "classified")
            self.assertTrue(item["source"].startswith("policy.classify"))

    def test_report_has_no_absolute_paths(self) -> None:
        report = self.inspect()
        serialized = json.dumps(report)
        self.assertNotIn(str(self.root), serialized)
        self.assertNotIn(str(self.root.resolve()), serialized)
        self.assertNotIn(str(self._state), serialized)
        self.assertNotIn(str(Path.home()), serialized)

    def test_inspection_is_read_only_and_makes_no_network_calls(self) -> None:
        before = snapshot(self.root)
        real_run = subprocess.run
        network_verbs = {"fetch", "clone", "pull", "push", "ls-remote"}

        def guarded_run(command, *args, **kwargs):
            if isinstance(command, (list, tuple)) and command and command[0] == "git":
                for verb in network_verbs:
                    if verb in command[1:]:
                        raise AssertionError(f"network git verb used: {verb}")
            return real_run(command, *args, **kwargs)

        with (
            mock.patch.object(self.module.subprocess, "run", side_effect=guarded_run),
            mock.patch(
                "socket.create_connection",
                side_effect=AssertionError("network call attempted"),
            ),
            mock.patch(
                "urllib.request.urlopen",
                side_effect=AssertionError("network call attempted"),
            ),
        ):
            report = self.inspect()
        self.assertTrue(report["read_only"])
        self.assertFalse(report["writes"])
        self.assertFalse(report["network"])
        self.assertEqual(snapshot(self.root), before)

    def test_cli_exit_codes_and_require_ready(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.module.main(["--repo", str(self.root), "--json"])
        self.assertEqual(code, 0)
        report = json.loads(stdout.getvalue())
        self.assertEqual(report["r3"]["status"], "BLOCKED")

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.module.main(
                ["--repo", str(self.root), "--json", "--require-ready"]
            )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout.getvalue())["r3"]["status"], "BLOCKED")

        human = io.StringIO()
        with contextlib.redirect_stdout(human):
            code = self.module.main(["--repo", str(self.root)])
        self.assertEqual(code, 0)
        self.assertIn("R3 preflight: BLOCKED", human.getvalue())

        with (
            mock.patch.object(
                self.module, "inspect_pilot", return_value={"r3": {"ready": True}}
            ),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            code = self.module.main(
                ["--repo", str(self.root), "--json", "--require-ready"]
            )
        self.assertEqual(code, 0)


class PPTForgeExampleKitTests(unittest.TestCase):
    """The copyable example must parse as the final-state R3 consumer kit."""

    def test_example_config_is_final_r3_enforce(self) -> None:
        config = consumer_config.load_config(
            EXAMPLE_CONFIG, require_repository=False
        )
        self.assertEqual(config.repository, "acme/pptforge")
        self.assertEqual(config.mode, "enforce")
        self.assertEqual(config.autonomy, "R3")
        self.assertEqual(config.profile, "profiles/r3.json")
        self.assertEqual(
            [reviewer.seat for reviewer in config.reviewers],
            [
                "primary_reviewer",
                "adversarial_reviewer",
                "contracts_reviewer",
            ],
        )
        checks = list(config.required_checks)
        self.assertEqual(
            checks[:3],
            ["quality (3.11)", "quality (3.12)", "quality (3.13)"],
        )
        self.assertIn("base-ref", checks)
        self.assertIn("change-harness/verdict", checks)
        self.assertNotIn("render-preview", checks)
        self.assertTrue(config.merge_queue_enabled)
        self.assertFalse(config.can_admins_bypass)
        self.assertTrue(config.block_force_push)
        self.assertTrue(config.block_deletion)
        self.assertTrue(config.require_linear_history)

    def test_example_profile_parses_as_r3_verification_profile(self) -> None:
        raw = json.loads(EXAMPLE_PROFILE.read_text(encoding="utf-8"))
        self.assertEqual(
            raw["schema"], "change-harness/verification-profile/v0.1"
        )
        profile = verification.load_profile(EXAMPLE_PROFILE)
        self.assertEqual(profile.project, "pptforge")
        self.assertEqual(profile.autonomy_ceiling, "R3")
        for phase in ("static", "format", "build", "tests", "render"):
            self.assertIn(phase, profile.phases)
        required = set(profile.risks["R3"])
        self.assertEqual(
            required, {"static", "format", "build", "tests", "render"}
        )
        self.assertLessEqual(required, set(profile.cadences["merge"]))
        plan = verification.plan(profile, "merge", "R3")
        self.assertTrue(plan.ok, plan.missing)
        self.assertFalse(plan.blocked)

    def test_example_verification_provider_is_base_ref_with_hidden_disabled(
        self,
    ) -> None:
        document = {
            "schema": "change-harness/verification-provider/v0.1",
            "provider": "base-ref",
            "command": "python -m pytest",
            "workflow": ".github/workflows/base-ref.yml",
            "hidden_suite": "disabled",
        }
        self.assertEqual(document, dict(r3_provision.DEFAULT_VERIFICATION))
        self.assertIsNone(r3_provision.validate_verification_provider(document))
        text = EXAMPLE_CONFIG.read_text(encoding="utf-8")
        for line in (
            "schema: change-harness/verification-provider/v0.1",
            "provider: base-ref",
            "command: python -m pytest",
            "workflow: .github/workflows/base-ref.yml",
            "hidden_suite: disabled",
        ):
            with self.subTest(line=line):
                self.assertIn(line, text)

    def test_example_and_profile_have_no_secrets_or_placeholders(self) -> None:
        markers = (
            "-----BEGIN",
            "PRIVATE KEY",
            "ghp_",
            "gho_",
            "ghs_",
            "github_pat_",
            "xoxb-",
            "xoxp-",
            "AKIA",
            "REPLACE_WITH",
            "0" * 40,
        )
        for path in (EXAMPLE_CONFIG, EXAMPLE_PROFILE):
            text = path.read_text(encoding="utf-8")
            upper = text.upper()
            for marker in markers:
                with self.subTest(file=path.name, marker=marker):
                    self.assertNotIn(marker.upper(), upper)

    def test_example_uses_final_state_wording(self) -> None:
        text = EXAMPLE_CONFIG.read_text(encoding="utf-8").lower()
        self.assertIn("render-preview", text)
        self.assertIn("advisory", text)
        self.assertIn("hidden suite stays disabled", text)
        self.assertNotIn("shadow", text)


if __name__ == "__main__":
    unittest.main()
