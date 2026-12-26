from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import contextlib
from pathlib import Path

from unittest import mock

from change_harness import cli
from change_harness.verification import load_profile, plan

REPO = repo_root()
SCRIPT = REPO / "scripts" / "consumer_init.py"


def load_module():
    spec = importlib.util.spec_from_file_location("consumer_init_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


consumer_init = load_module()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def valid_profile(project: str) -> dict:
    return {
        "schema": "change-harness/verification-profile/v0.1",
        "project": project,
        "phases": {"static": {"command": "true", "timeout": 30}},
        "cadences": {
            "verify": ["static"],
            "merge": ["static"],
            "daily": ["merge"],
            "weekly": ["daily"],
        },
        "risks": {"R0": ["static"], "R1": ["static"]},
        "capability": {},
        "autonomy_ceiling": "R0",
    }


def write_existing_config(root: Path, *, layout: str) -> None:
    """A consumer config as a tree created before ADR 0032 would hold it.

    A real pre-existing tree has a full config, not a one-line stub: bootstrap
    would otherwise report it ``skip`` without ever recording the other keys.
    The one new thing is the ``layout:`` key ADR 0032 requires an already-rooted
    tree to carry, so the normal "re-run bootstrap over an existing root" path
    is exercised with the keys a real tree has.
    """
    write(
        root / "change-harness.yaml",
        "schema: change-harness/consumer/v0.1\n"
        "repo: owner/doc-harness\n"
        "mode: shadow\n"
        f"layout: {layout}\n"
        "autonomy: R0\n"
        "author: agent-a\n"
        "reviewers: []\n"
        "root: existing\n"
        "app: existing\n"
        "profile: profiles/change-harness.json\n"
        "runner: github-hosted\n",
    )


def build_fixture(
    root: Path,
    *,
    github: bool = True,
    codeowners: bool = True,
    root_state: str | None = None,
    profile: str | None = None,
) -> None:
    write(root / "packages/core/src/core/__init__.py", "")
    write(root / "packages/core/tests/test_core.py", "")
    write(root / "packages/cli/src/cli/__init__.py", "")
    write(root / "packages/cli/tests/test_cli.py", "")
    write(root / "docs/process/policy.md", "# policy\n")
    write(root / "docs/status.md", "# status\n")
    write(
        root / "Makefile",
        ".PHONY: test lint docs-check\n\n"
        "test:\n\tpython -m unittest\n\n"
        "lint:\n\tpython -m compileall -q src\n\n"
        "docs-check:\n\tpython scripts/check_docs.py\n",
    )
    write(root / "pyproject.toml", "[project]\nname='fixture'\nversion='0.0.0'\n\n[tool.uv]\n")
    write(root / "uv.lock", "")
    if github:
        write(root / ".github/workflows/ci.yml", "name: ci\non: [pull_request]\n")
        if codeowners:
            write(root / ".github/CODEOWNERS", "# existing\n* @owner\n")
    # ADR 0032: a tree that already carries root/ must also record the matching
    # ``layout:`` key -- bootstrap refuses to infer it from the files. The
    # fixture models that real on-disk state, so the tests below exercise the
    # normal path, and the no-guess cases live in ``LayoutAuthorityTests``.
    if root_state == "existing":
        write(root / "root/trust-policy.json", "{}\n")
        write(root / "root/apps.yaml", "schema: change-harness/apps/v0.1\napps: []\n")
        write_existing_config(root, layout="full")
    elif root_state == "lightweight":
        write(root / "root/lightweight-policy.json", "{}\n")
        write(root / "root/apps.yaml", "schema: change-harness/apps/v0.1\napps: []\n")
        write_existing_config(root, layout="lightweight")
    elif root_state == "placeholder":
        write(
            root / "root/apps.yaml",
            "schema: change-harness/apps/v0.1\napps:\n  - slug: REPLACE_WITH_SLUG\n",
        )
    if profile:
        write(root / profile, json.dumps(valid_profile("fixture"), indent=2) + "\n")


def init_git(root: Path, remotes: dict[str, str]) -> None:
    subprocess.run(
        ["git", "init", "-q"], cwd=root, check=True, capture_output=True, text=True
    )
    for name, url in remotes.items():
        subprocess.run(
            ["git", "remote", "add", name, url],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=root,
        capture_output=True,
        text=True,
    )


def payload(result: subprocess.CompletedProcess[str]) -> dict:
    return json.loads(result.stdout)


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and ".git" not in path.parts
    }


class ConsumerInitTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_fixture(self.root)

    def init(self, *extra: str) -> subprocess.CompletedProcess[str]:
        # ADR 0032: a fresh tree with no layout: key is an error, not a guess.
        # These tests exercise the rest of bootstrap, so they state the layout
        # they mean; the layout-specific cases in ``LayoutAuthorityTests`` pin
        # the no-guess behaviour itself.
        return run(
            self.root,
            "--repo",
            "owner/doc-harness",
            "--mode",
            "shadow",
            "--autonomy",
            "R0",
            "--author",
            "agent-a",
            *extra,
        )

    def test_dry_run_writes_nothing(self) -> None:
        before = snapshot(self.root)
        result = self.init("--reviewers", "A,B", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertTrue(data["dry_run"])
        self.assertTrue(all(entry["action"] == "create" for entry in data["files"]))
        self.assertEqual(snapshot(self.root), before)

    def test_bootstrap_writes_thin_callers_config_profile_and_ownership(self) -> None:
        ci_before = (self.root / ".github/workflows/ci.yml").read_bytes()
        codeowners_before = (self.root / ".github/CODEOWNERS").read_bytes()
        result = self.init(
            "--autonomy",
            "R1",
            "--reviewers",
            "A,B",
            "--runner",
            "self-hosted:gpu",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertTrue(data["ok"])

        pr = (self.root / consumer_init.PR_WORKFLOW).read_text(encoding="utf-8")
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(encoding="utf-8")
        self.assertRegex(
            pr,
            r"uses: Agentic-Harness-Stack/change-harness/\.github/workflows/"
            r"change-harness-pr\.yml@[A-Za-z0-9._/-]+",
        )
        self.assertRegex(
            verdict,
            r"uses: Agentic-Harness-Stack/change-harness/\.github/workflows/"
            r"change-harness-enforce\.yml@[A-Za-z0-9._/-]+",
        )
        self.assertNotIn("REPLACE_WITH_PINNED_COMMIT_SHA", pr)
        self.assertNotIn("REPLACE_WITH_PINNED_COMMIT_SHA", verdict)
        self.assertIn("mode: shadow", pr)
        self.assertIn("autonomy: R1", pr)
        self.assertIn("runner: '[\"self-hosted\", \"gpu\"]'", pr)
        self.assertIn("pull_request:", pr)
        self.assertIn("workflow_run:", verdict)
        self.assertIn('workflows: ["change-harness-pr", "reviewer-evidence"]', verdict)
        # ADR 0013 upload half: the caller owns the dispatch trigger and a
        # separate upload job; both jobs are gated on the event name.
        self.assertIn("workflow_dispatch:", verdict)
        self.assertIn("root-approval-upload:", verdict)
        self.assertIn("root_approval_upload: true", verdict)
        self.assertIn(
            "if: github.event_name == 'workflow_run' && "
            "(github.event.workflow_run.conclusion == 'success' || "
            "(github.event.workflow_run.name == 'reviewer-evidence' && "
            "github.event.workflow_run.conclusion == 'failure'))",
            verdict,
        )
        self.assertIn(
            "if: github.event_name == 'workflow_dispatch'", verdict
        )
        self.assertIn("permissions:", pr)
        self.assertNotIn("\n      run:", pr)
        self.assertNotIn("actions/checkout", pr)
        self.assertNotIn("\n      run:", verdict)
        self.assertNotIn("actions/checkout", verdict)
        self.assertIn("secrets:", pr)
        self.assertIn("mechanism_token: ${{ secrets.MECHANISM_TOKEN }}", pr)
        self.assertIn("secrets:", verdict)
        self.assertIn("mechanism_token: ${{ secrets.MECHANISM_TOKEN }}", verdict)

        config = (self.root / "change-harness.yaml").read_text(encoding="utf-8")
        for expected in (
            "repo: owner/doc-harness",
            "mode: shadow",
            "autonomy: R1",
            "author: agent-a",
            "runner: self-hosted:gpu",
            "root: create",
            "app: create",
            "profile: profiles/change-harness.json",
            "reuse:",
            "ref:",
            "packages/core/src",
            "packages/core/tests",
            "docs/process",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, config)

        ownership = (self.root / consumer_init.OWNERSHIP_FILE).read_text(encoding="utf-8")
        self.assertIn("docs/process", ownership)
        self.assertIn("packages/core/src", ownership)
        self.assertIn("REPLACE_WITH_ROOT_PRINCIPAL", ownership)

        self.assertEqual((self.root / ".github/workflows/ci.yml").read_bytes(), ci_before)
        self.assertEqual((self.root / ".github/CODEOWNERS").read_bytes(), codeowners_before)

        profile = load_profile(self.root / "profiles/change-harness.json")
        self.assertEqual(profile.autonomy_ceiling, "R1")
        self.assertEqual(profile.phases["static"].command, "make lint")
        self.assertEqual(profile.phases["tests"].command, "make test")
        self.assertEqual(profile.phases["docs"].command, "make docs-check")
        self.assertTrue(plan(profile, "verify", "R1").ok)

        detected = data["detected"]
        self.assertIn("test", detected["make_targets"])
        self.assertIn("packages/core/src", detected["source_paths"])
        self.assertIn("packages/core/tests", detected["test_paths"])
        self.assertIn("docs/process", detected["truth_paths"])
        self.assertEqual(detected["codeowners"], ".github/CODEOWNERS")

        self.assertTrue(any("git add" in command for command in data["next_commands"]))
        steps = " ".join(data["next_steps"])
        self.assertNotIn("REPLACE_WITH_PINNED_COMMIT_SHA", steps)
        self.assertRegex(steps, r"(?i)pin")
        self.assertIn("GitHub", steps)

    def test_flat_pyproject_package_is_detected_and_passed_to_caller(self) -> None:
        import shutil

        shutil.rmtree(self.root)
        self.root.mkdir(parents=True)
        write(self.root / "mylib/__init__.py", "")
        write(self.root / "tests/test_mylib.py", "")
        write(
            self.root / "pyproject.toml",
            '[build-system]\n'
            'requires=["hatchling"]\n'
            'build-backend="hatchling.build"\n\n'
            '[tool.hatch.build.targets.wheel]\n'
            'packages=["mylib"]\n',
        )
        write(self.root / ".github/workflows/ci.yml", "name: ci\non: [pull_request]\n")

        result = self.init("--reviewers", "A")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertIn("mylib", data["detected"]["source_paths"])

        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(
            encoding="utf-8"
        )
        self.assertIn("source_paths: mylib", verdict)

    def test_python_extras_auto_omits_integration_and_renders_in_caller(self) -> None:
        write(
            self.root / "pyproject.toml",
            "[project]\n"
            "name='fixture'\n"
            "version='0.0.0'\n\n"
            "[project.optional-dependencies]\n"
            'api=["fastapi"]\n'
            'tools=["PyYAML"]\n'
            'adapters=["langgraph"]\n'
            "dev=['pytest']\n",
        )
        result = self.init("--reviewers", "A")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertEqual(
            data["detected"]["python_extras"], ["api", "dev", "tools"]
        )
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(
            encoding="utf-8"
        )
        self.assertIn('python_extras: "api,dev,tools"', verdict)
        self.assertNotIn("adapters", verdict)
        preflight = (self.root / consumer_init.PR_WORKFLOW).read_text(
            encoding="utf-8"
        )
        self.assertIn('python_extras: "api,dev,tools"', preflight)
        self.assertNotIn("adapters", preflight)

    def test_external_tests_rendered_in_caller(self) -> None:
        result = self.init(
            "--reviewers",
            "A",
            "--external-tests",
            "test_nats_publisher,test_conformance.ConformanceTests.test_x",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'external_tests: "test_nats_publisher,test_conformance.ConformanceTests.test_x"',
            verdict,
        )

    def test_external_tests_rendered_in_preflight_caller(self) -> None:
        result = self.init(
            "--reviewers",
            "A",
            "--external-tests",
            "test_nats_publisher,test_conformance.ConformanceTests.test_x",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        preflight = (self.root / consumer_init.PR_WORKFLOW).read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'external_tests: "test_nats_publisher,test_conformance.ConformanceTests.test_x"',
            preflight,
        )

    def test_empty_external_tests_renders_empty_scalar(self) -> None:
        result = self.init("--reviewers", "A")
        self.assertEqual(result.returncode, 0, result.stderr)
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(
            encoding="utf-8"
        )
        self.assertIn("external_tests: \"\"", verdict)

    def test_profile_external_tests_reach_generated_caller(self) -> None:
        profile = valid_profile("fixture")
        profile["external_tests"] = [
            "test_postgres_integration",
            "test_auth_tenant.ProductionMTLSTests",
        ]
        write(
            self.root / "profiles/fixture.json",
            json.dumps(profile, indent=2) + "\n",
        )
        result = self.init("--reviewers", "A", "--profile", "profiles/fixture.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'external_tests: "test_postgres_integration,'
            'test_auth_tenant.ProductionMTLSTests"',
            verdict,
        )
        data = payload(result)
        self.assertTrue(data["warnings"])

    def test_profile_external_tests_merge_with_flag(self) -> None:
        profile = valid_profile("fixture")
        profile["external_tests"] = ["test_postgres_integration"]
        write(
            self.root / "profiles/fixture.json",
            json.dumps(profile, indent=2) + "\n",
        )
        result = self.init(
            "--reviewers",
            "A",
            "--profile",
            "profiles/fixture.json",
            "--external-tests",
            "test_nats_broker,test_postgres_integration",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'external_tests: "test_postgres_integration,test_nats_broker"',
            verdict,
        )
        data = payload(result)
        self.assertTrue(
            any("only in the generated workflow" in item for item in data["warnings"])
        )

    def test_malformed_profile_external_tests_is_not_preserved(self) -> None:
        profile = valid_profile("fixture")
        profile["external_tests"] = "test_postgres_integration"
        write(
            self.root / "profiles/fixture.json",
            json.dumps(profile, indent=2) + "\n",
        )
        result = self.init("--reviewers", "A", "--profile", "profiles/fixture.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        plan_by_path = {entry["path"]: entry for entry in data["files"]}
        # A profile whose external_tests is a bare string is not a usable
        # contract, so it is not preserved as-is.
        self.assertNotEqual(
            plan_by_path["profiles/fixture.json"]["action"], "unchanged"
        )
        # Nothing reaches the gate: the malformed value is never rendered as a
        # declaration that those tests may be skipped.
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(
            encoding="utf-8"
        )
        self.assertIn('external_tests: ""', verdict)

    def test_malformed_profile_external_tests_is_dropped_when_forced(self) -> None:
        profile = valid_profile("fixture")
        profile["external_tests"] = "test_postgres_integration"
        write(
            self.root / "profiles/fixture.json",
            json.dumps(profile, indent=2) + "\n",
        )
        result = self.init(
            "--reviewers",
            "A",
            "--profile",
            "profiles/fixture.json",
            "--force",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        rewritten = json.loads(
            (self.root / "profiles/fixture.json").read_text(encoding="utf-8")
        )
        self.assertNotIn("external_tests", rewritten)

    def test_explicit_python_extras_override(self) -> None:
        write(
            self.root / "pyproject.toml",
            "[project]\n"
            "name='fixture'\n"
            "version='0.0.0'\n\n"
            "[project.optional-dependencies]\n"
            'tools=["PyYAML"]\n'
            'adapters=["langgraph"]\n',
        )
        result = self.init(
            "--reviewers", "A", "--python-extras", "tools,adapters"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertEqual(
            data["detected"]["python_extras"], ["tools", "adapters"]
        )

    def test_undeclared_python_extra_is_rejected(self) -> None:
        result = self.init(
            "--reviewers", "A", "--python-extras", "missing"
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not declared", result.stderr)

    def test_second_run_is_idempotent(self) -> None:
        first = self.init("--reviewers", "A,B")
        self.assertEqual(first.returncode, 0, first.stderr)
        before = snapshot(self.root)
        second = self.init("--reviewers", "A,B")
        self.assertEqual(second.returncode, 0, second.stderr)
        data = payload(second)
        self.assertTrue(
            all(entry["action"] == "unchanged" for entry in data["files"]),
            data["files"],
        )
        self.assertEqual(snapshot(self.root), before)

    def test_existing_custom_workflow_is_preserved_without_force(self) -> None:
        write(self.root / consumer_init.PR_WORKFLOW, "name: mine\n")
        result = self.init()
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        plan_by_path = {entry["path"]: entry for entry in data["files"]}
        self.assertEqual(plan_by_path[consumer_init.PR_WORKFLOW]["action"], "skip")
        self.assertEqual(
            (self.root / consumer_init.PR_WORKFLOW).read_text(encoding="utf-8"),
            "name: mine\n",
        )
        forced = self.init("--force")
        self.assertEqual(forced.returncode, 0, forced.stderr)
        generated = (self.root / consumer_init.PR_WORKFLOW).read_text(encoding="utf-8")
        self.assertIn("Generated by scripts/consumer_init.py", generated)
        self.assertNotIn("REPLACE_WITH_PINNED_COMMIT_SHA", generated)
        self.assertRegex(generated, r"change-harness-pr\.yml@[A-Za-z0-9._/-]+")

    def test_force_dry_run_still_writes_nothing(self) -> None:
        write(self.root / consumer_init.PR_WORKFLOW, "name: mine\n")
        before = snapshot(self.root)
        result = self.init("--force", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        plan_by_path = {entry["path"]: entry for entry in data["files"]}
        self.assertEqual(plan_by_path[consumer_init.PR_WORKFLOW]["action"], "update")
        self.assertEqual(snapshot(self.root), before)

    def test_missing_github_generates_ownership_candidates(self) -> None:
        root = Path(self._tmp.name) / "nogithub"
        root.mkdir()
        build_fixture(root, github=False, codeowners=False)
        result = run(root, "--repo", "owner/doc-harness", "--author", "agent-a")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((root / consumer_init.PR_WORKFLOW).is_file())
        self.assertTrue((root / consumer_init.VERDICT_WORKFLOW).is_file())
        codeowners = (root / consumer_init.CODEOWNERS_CANDIDATE).read_text(encoding="utf-8")
        self.assertIn("/packages/core/src/", codeowners)
        config = (root / "change-harness.yaml").read_text(encoding="utf-8")
        self.assertIn("codeowners: null", config)
        self.assertIn("codeowners: .github/CODEOWNERS", config)
        for relative in (
            consumer_init.DEPENDABOT_FILE,
            consumer_init.PR_TEMPLATE_FILE,
            f"{consumer_init.ISSUE_TEMPLATE_DIR}/bug.yml",
            f"{consumer_init.ISSUE_TEMPLATE_DIR}/feature.yml",
            f"{consumer_init.ISSUE_TEMPLATE_DIR}/config.yml",
        ):
            with self.subTest(relative=relative):
                self.assertTrue((root / relative).is_file())
        self.assertIn(
            'package-ecosystem: "uv"',
            (root / consumer_init.DEPENDABOT_FILE).read_text(encoding="utf-8"),
        )
        for forbidden in (
            ".github/workflows/guardian.yml",
            ".github/workflows/review-gate.yml",
            ".github/reviewers.yml",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertFalse((root / forbidden).exists())

    def test_existing_metadata_is_preserved(self) -> None:
        root = Path(self._tmp.name) / "custom-github"
        root.mkdir()
        build_fixture(root, github=False, codeowners=False)
        template = root / consumer_init.PR_TEMPLATE_FILE
        write(template, "custom template\n")
        result = run(root, "--repo", "owner/doc-harness", "--author", "agent-a")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(template.read_text(encoding="utf-8"), "custom template\n")

    def test_explicit_existing_profile_is_used_and_preserved(self) -> None:
        write(
            self.root / "profiles/custom.json",
            json.dumps(valid_profile("custom"), indent=2) + "\n",
        )
        original = (self.root / "profiles/custom.json").read_bytes()
        result = self.init("--profile", "profiles/custom.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        config = (self.root / "change-harness.yaml").read_text(encoding="utf-8")
        self.assertIn("profile: profiles/custom.json", config)
        self.assertEqual((self.root / "profiles/custom.json").read_bytes(), original)
        data = payload(result)
        plan_by_path = {entry["path"]: entry for entry in data["files"]}
        self.assertEqual(plan_by_path["profiles/custom.json"]["action"], "unchanged")

    def test_force_preserves_a_usable_profile(self) -> None:
        write(
            self.root / "profiles/change-harness.json",
            json.dumps(valid_profile("fixture"), indent=2) + "\n",
        )
        original = (self.root / "profiles/change-harness.json").read_bytes()
        result = self.init("--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (self.root / "profiles/change-harness.json").read_bytes(), original
        )

    def test_force_regenerates_a_placeholder_profile(self) -> None:
        write(
            self.root / "profiles/change-harness.json",
            json.dumps(
                {
                    **valid_profile("fixture"),
                    "phases": {
                        "docs": {
                            "command": "REPLACE_WITH_DOCS_CHECK_COMMAND",
                            "timeout": 30,
                        }
                    },
                    "cadences": {"verify": ["docs"]},
                    "risks": {"R0": ["docs"], "R1": ["docs"]},
                },
                indent=2,
            )
            + "\n",
        )
        result = self.init("--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        repaired = (self.root / "profiles/change-harness.json").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("REPLACE_WITH_DOCS_CHECK_COMMAND", repaired)

    def test_missing_explicit_profile_generates_skeleton(self) -> None:
        result = self.init("--profile", "profiles/custom.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        profile = load_profile(self.root / "profiles/custom.json")
        self.assertIn("tests", profile.phases)

    def test_profile_outside_root_is_rejected(self) -> None:
        outside = self.root.parent / f"{self.root.name}-outside.json"
        result = self.init("--profile", f"../{outside.name}")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(outside.exists())
        self.assertIn("inside the repository root", result.stderr)

    def test_auto_detects_existing_named_profile(self) -> None:
        write(
            self.root / "profiles/doc-harness.json",
            json.dumps(valid_profile("doc-harness"), indent=2) + "\n",
        )
        original = (self.root / "profiles/doc-harness.json").read_bytes()
        result = self.init()
        self.assertEqual(result.returncode, 0, result.stderr)
        config = (self.root / "change-harness.yaml").read_text(encoding="utf-8")
        self.assertIn("profile: profiles/doc-harness.json", config)
        self.assertEqual((self.root / "profiles/doc-harness.json").read_bytes(), original)
        self.assertFalse((self.root / "profiles/change-harness.json").exists())

    def test_root_and_app_defaults_detect_existing(self) -> None:
        root = Path(self._tmp.name) / "existing-root"
        root.mkdir()
        build_fixture(root, root_state="existing")
        result = run(root, "--repo", "owner/doc-harness", "--author", "agent-a")
        self.assertEqual(result.returncode, 0, result.stderr)
        config = (root / "change-harness.yaml").read_text(encoding="utf-8")
        self.assertIn("root: existing", config)
        self.assertIn("app: existing", config)

    def test_lightweight_root_is_detected_as_existing(self) -> None:
        root = Path(self._tmp.name) / "lightweight-root"
        root.mkdir()
        build_fixture(root, root_state="lightweight")
        # The fixture config carries only layout:, and bootstrap must not
        # overwrite it without --force; the recorded layout is read instead.
        result = run(
            root, "--repo", "owner/doc-harness", "--author", "agent-a", "--force"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        config = (root / "change-harness.yaml").read_text(encoding="utf-8")
        self.assertIn("root: existing", config)
        # ADR 0032: the layout is the tree's recorded key, not re-derived.
        self.assertIn("layout: lightweight", config)
        self.assertNotIn("root ceremony", result.stdout + result.stderr)

    def test_root_and_app_defaults_detect_placeholders(self) -> None:
        root = Path(self._tmp.name) / "placeholder-root"
        root.mkdir()
        build_fixture(root, root_state="placeholder")
        result = run(root, "--repo", "owner/doc-harness", "--author", "agent-a")
        self.assertEqual(result.returncode, 0, result.stderr)
        config = (root / "change-harness.yaml").read_text(encoding="utf-8")
        self.assertIn("root: create", config)
        self.assertIn("app: create", config)

    def test_invalid_arguments_are_rejected(self) -> None:
        cases = (
            ("--repo", "owner", "--author", "agent-a"),
            ("--repo", "owner/name", "--author", "agent-a", "--runner", "self-hosted:"),
            ("--repo", "owner/name", "--author", "agent-a", "--mode", "bad"),
            ("--repo", "owner/name", "--author", "agent-a", "--autonomy", "R2"),
        )
        for args in cases:
            with self.subTest(args=args):
                result = run(self.root, *args)
                self.assertNotEqual(result.returncode, 0)

    def test_detects_node_and_go_toolchains(self) -> None:
        root = Path(self._tmp.name) / "nodego"
        root.mkdir()
        write(
            root / "package.json",
            json.dumps(
                {"scripts": {"test": "jest", "build": "tsc", "lint": "eslint ."}}
            ),
        )
        write(root / "go.mod", "module example.com/x\n")
        detection = consumer_init.detect_repository(root)
        self.assertIn("node", detection.languages)
        self.assertIn("go", detection.languages)
        self.assertIn("npm", detection.package_managers)
        self.assertIn("go", detection.package_managers)
        profile = consumer_init.build_profile(root, "owner/app", detection, "R0")
        commands = " ".join(phase["command"] for phase in profile["phases"].values())
        self.assertIn("npm", commands)

        go_root = Path(self._tmp.name) / "go-only"
        go_root.mkdir()
        write(go_root / "go.mod", "module example.com/y\n")
        go_detection = consumer_init.detect_repository(go_root)
        go_profile = consumer_init.build_profile(go_root, "owner/app", go_detection, "R0")
        go_commands = " ".join(
            phase["command"] for phase in go_profile["phases"].values()
        )
        self.assertIn("go test ./...", go_commands)
        self.assertIn("go vet ./...", go_commands)

    def test_infers_repo_from_origin_and_defaults_without_flags(self) -> None:
        init_git(self.root, {"origin": "https://github.com/owner/doc-harness.git"})
        before = snapshot(self.root)
        dry = run(self.root, "--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        data = payload(dry)
        self.assertEqual(data["repo"], "owner/doc-harness")
        self.assertEqual(data["repo_source"], "git")
        self.assertIsNone(data["author"])
        self.assertEqual(data["mode"], "shadow")
        self.assertEqual(data["autonomy"], "R0")
        self.assertEqual(data["reviewers"], [])
        self.assertEqual(snapshot(self.root), before)

        real = run(self.root)
        self.assertEqual(real.returncode, 0, real.stderr)
        config = (self.root / "change-harness.yaml").read_text(encoding="utf-8")
        self.assertIn("repo: owner/doc-harness", config)
        self.assertNotIn("\nauthor:", config)
        self.assertIn("mode: shadow", config)
        self.assertIn("autonomy: R0", config)
        self.assertIn("reviewers: []", config)
        ownership = (self.root / consumer_init.OWNERSHIP_FILE).read_text(encoding="utf-8")
        self.assertIn("REPLACE_WITH_AUTHOR_AGENT", ownership)
        self.assertTrue((self.root / consumer_init.PR_WORKFLOW).is_file())

    def test_infers_repo_from_ssh_origin(self) -> None:
        init_git(self.root, {"origin": "git@github.com:owner/doc-harness.git"})
        result = run(self.root, "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(payload(result)["repo"], "owner/doc-harness")

    def test_infers_repo_from_single_non_origin_remote(self) -> None:
        init_git(
            self.root,
            {"upstream": "ssh://git@github.com/owner/doc-harness.git"},
        )
        result = run(self.root, "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(payload(result)["repo"], "owner/doc-harness")

    def test_no_remote_fails_with_clear_message(self) -> None:
        init_git(self.root, {})
        result = run(self.root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot infer --repo", result.stderr)
        self.assertIn("remote", result.stderr)

    def test_multiple_remotes_without_origin_fails_with_clear_message(self) -> None:
        init_git(
            self.root,
            {
                "one": "https://github.com/owner/one.git",
                "two": "https://github.com/owner/two.git",
            },
        )
        result = run(self.root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("multiple git remotes", result.stderr)

    def test_explicit_repo_works_without_git_and_omits_author(self) -> None:
        result = run(self.root, "--repo", "owner/doc-harness")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertEqual(data["repo_source"], "flag")
        self.assertIsNone(data["author"])
        config = (self.root / "change-harness.yaml").read_text(encoding="utf-8")
        self.assertNotIn("\nauthor:", config)
        self.assertIn("repo: owner/doc-harness", config)

    def test_reviewers_follow_autonomy_not_mode(self) -> None:
        # R0 enforce may run with zero reviewers (human-out-of-the-loop merge).
        r0_enforce = run(
            self.root,
            "--repo",
            "owner/doc-harness",
            "--mode",
            "enforce",
        )
        self.assertEqual(r0_enforce.returncode, 0, r0_enforce.stderr)

        # R1 requires reviewers in both shadow and enforce mode.
        for extra in (("--autonomy", "R1"), ("--autonomy", "R1", "--mode", "enforce")):
            with self.subTest(extra=extra):
                result = run(self.root, "--repo", "owner/doc-harness", *extra)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("reviewers is required", result.stderr)

        ok = run(
            self.root,
            "--repo",
            "owner/doc-harness",
            "--autonomy",
            "R1",
            "--mode",
            "enforce",
            "--reviewers",
            "A,B",
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("reviewers:", (self.root / "change-harness.yaml").read_text(encoding="utf-8"))

    def test_risk_policy_overlay_is_rendered_only_when_supplied(self) -> None:
        # Without --risk-policy the thin callers stay byte-clean (factory policy).
        baseline = run(self.root, "--repo", "owner/doc-harness", "--mode", "enforce")
        self.assertEqual(baseline.returncode, 0, baseline.stderr)
        for name in ("change-harness-pr.yml", "change-harness-verdict.yml"):
            text = (self.root / ".github/workflows" / name).read_text(encoding="utf-8")
            self.assertNotIn("risk_policy", text)

        # With --risk-policy both thin callers pass the overlay path through.
        overlay = run(
            self.root,
            "--repo",
            "owner/doc-harness",
            "--mode",
            "enforce",
            "--risk-policy",
            "root/risk-policy.overlay.json",
            "--force",
        )
        self.assertEqual(overlay.returncode, 0, overlay.stderr)
        for name in ("change-harness-pr.yml", "change-harness-verdict.yml"):
            text = (self.root / ".github/workflows" / name).read_text(encoding="utf-8")
            self.assertIn("risk_policy: root/risk-policy.overlay.json", text)

    def test_parse_github_remote_forms(self) -> None:
        cases = {
            "https://github.com/owner/name.git": "owner/name",
            "https://github.com/owner/name": "owner/name",
            "https://token@github.com/owner/name.git": "owner/name",
            "git@github.com:owner/name.git": "owner/name",
            "ssh://git@github.com/owner/name.git": "owner/name",
            "ssh://github.com/owner/name": "owner/name",
            "https://github.com/owner/name.git/": "owner/name",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(consumer_init.parse_github_remote(url), expected)
        self.assertIsNone(consumer_init.parse_github_remote("https://gitlab.com/owner/name.git"))
        self.assertIsNone(consumer_init.parse_github_remote("not a url"))

    def test_explicit_ref_pins_both_callers_and_config(self) -> None:
        ref = "0123456789abcdef0123456789abcdef01234567"
        result = self.init("--ref", ref)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertEqual(data["ref"], ref)
        self.assertEqual(data["ref_source"], "flag")
        pr = (self.root / consumer_init.PR_WORKFLOW).read_text(encoding="utf-8")
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(encoding="utf-8")
        self.assertIn(f"change-harness-pr.yml@{ref}", pr)
        self.assertIn(f"change-harness-enforce.yml@{ref}", verdict)
        self.assertNotIn("REPLACE_WITH_PINNED_COMMIT_SHA", pr)
        self.assertNotIn("REPLACE_WITH_PINNED_COMMIT_SHA", verdict)
        config = (self.root / "change-harness.yaml").read_text(encoding="utf-8")
        self.assertIn(f"ref: {ref}", config)
        self.assertEqual(config.count("REPLACE_WITH_PINNED_COMMIT_SHA"), 0)

    def test_short_commit_prefix_ref_is_rejected(self) -> None:
        result = self.init("--ref", "078f26e")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("full 40-hex commit SHA", result.stderr)
        self.assertFalse((self.root / consumer_init.PR_WORKFLOW).exists())

    def test_placeholder_ref_is_rejected(self) -> None:
        result = self.init("--ref", "REPLACE_WITH_PINNED_COMMIT_SHA")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--ref", result.stderr)
        self.assertFalse((self.root / consumer_init.PR_WORKFLOW).exists())

    def test_existing_ref_is_preserved_on_rerun(self) -> None:
        ref = "0123456789abcdef0123456789abcdef01234567"
        first = self.init("--ref", ref)
        self.assertEqual(first.returncode, 0, first.stderr)
        before = snapshot(self.root)
        second = self.init()
        self.assertEqual(second.returncode, 0, second.stderr)
        data = payload(second)
        self.assertEqual(data["ref"], ref)
        self.assertEqual(data["ref_source"], "config")
        self.assertTrue(all(entry["action"] == "unchanged" for entry in data["files"]))
        self.assertEqual(snapshot(self.root), before)

    def test_mutable_ref_is_reported_with_pin_guidance(self) -> None:
        result = self.init("--ref", "main")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertEqual(data["ref_source"], "flag")
        steps = " ".join(data["next_steps"]).lower()
        self.assertIn("pin", steps)
        self.assertNotIn("REPLACE_WITH_PINNED_COMMIT_SHA", steps)

    def test_script_does_not_call_the_network(self) -> None:
        source = SCRIPT.read_text(encoding="utf-8")
        for token in ("import urllib", "import requests", "import socket", "api.github.com"):
            with self.subTest(token=token):
                self.assertNotIn(token, source)

    def test_trusted_runner_is_rendered_only_into_the_enforce_caller(self) -> None:
        result = self.init(
            "--reviewers",
            "A,B",
            "--runner",
            "self-hosted:gpu",
            "--trusted-runner",
            "self-hosted:trusted",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        pr = (self.root / consumer_init.PR_WORKFLOW).read_text(encoding="utf-8")
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(encoding="utf-8")
        self.assertIn("runner: '[\"self-hosted\", \"gpu\"]'", pr)
        self.assertNotIn("trusted_runner:", pr)
        self.assertIn("runner: '[\"self-hosted\", \"gpu\"]'", verdict)
        self.assertIn("trusted_runner: '[\"self-hosted\", \"trusted\"]'", verdict)

    def test_invalid_trusted_runner_is_rejected(self) -> None:
        result = self.init("--reviewers", "A,B", "--trusted-runner", "not-a-runner")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--trusted-runner", result.stderr)

    def test_trusted_runner_is_omitted_when_unspecified(self) -> None:
        result = self.init("--reviewers", "A,B", "--runner", "self-hosted:gpu")
        self.assertEqual(result.returncode, 0, result.stderr)
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(encoding="utf-8")
        config = (self.root / "change-harness.yaml").read_text(encoding="utf-8")
        upload = verdict.split("  root-approval-upload:", 1)[1]
        self.assertNotIn("trusted_runner:", verdict)
        self.assertNotIn("runner:", upload)
        self.assertNotIn("trusted_runner", config)

    def test_trusted_runner_is_trimmed_and_forwarded_to_upload_job(self) -> None:
        result = self.init(
            "--reviewers",
            "A,B",
            "--runner",
            "self-hosted:gpu",
            "--trusted-runner",
            "  self-hosted:trusted  ",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertEqual(data["trusted_runner"], "self-hosted:trusted")
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(encoding="utf-8")
        config = (self.root / "change-harness.yaml").read_text(encoding="utf-8")
        upload = verdict.split("  root-approval-upload:", 1)[1]
        self.assertIn("runner: '[\"self-hosted\", \"gpu\"]'", upload)
        self.assertIn("trusted_runner: '[\"self-hosted\", \"trusted\"]'", upload)
        self.assertNotIn("trusted_runner", config)

    def test_existing_trusted_runner_is_preserved_on_forced_rerun(self) -> None:
        first = self.init(
            "--reviewers",
            "A,B",
            "--runner",
            "self-hosted:gpu",
            "--trusted-runner",
            "self-hosted:trusted",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.init("--mode", "enforce", "--force")
        self.assertEqual(second.returncode, 0, second.stderr)
        data = payload(second)
        self.assertEqual(data["trusted_runner"], "self-hosted:trusted")
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(encoding="utf-8")
        self.assertIn("trusted_runner: '[\"self-hosted\", \"trusted\"]'", verdict)
        config = (self.root / "change-harness.yaml").read_text(encoding="utf-8")
        self.assertNotIn("trusted_runner", config)

    def test_explicit_same_downgrades_trusted_runner(self) -> None:
        first = self.init(
            "--reviewers",
            "A,B",
            "--runner",
            "self-hosted:gpu",
            "--trusted-runner",
            "self-hosted:trusted",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.init("--trusted-runner", "same", "--force")
        self.assertEqual(second.returncode, 0, second.stderr)
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(encoding="utf-8")
        config = (self.root / "change-harness.yaml").read_text(encoding="utf-8")
        upload = verdict.split("  root-approval-upload:", 1)[1]
        self.assertEqual(payload(second)["trusted_runner"], "")
        self.assertNotIn("trusted_runner:", verdict)
        self.assertNotIn("runner:", upload)
        self.assertNotIn("trusted_runner", config)

    def test_existing_multi_label_trusted_runner_is_preserved_losslessly(self) -> None:
        first = self.init(
            "--reviewers",
            "A,B",
            "--runner",
            "self-hosted:gpu",
            "--trusted-runner",
            "self-hosted:trusted",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        verdict_path = self.root / consumer_init.VERDICT_WORKFLOW
        old_line = "trusted_runner: '[\"self-hosted\", \"trusted\"]'"
        new_line = "trusted_runner: '[\"self-hosted\", \"linux\", \"trusted\"]'"
        verdict_path.write_text(
            verdict_path.read_text(encoding="utf-8").replace(old_line, new_line),
            encoding="utf-8",
        )
        second = self.init("--force")
        self.assertEqual(second.returncode, 0, second.stderr)
        verdict = verdict_path.read_text(encoding="utf-8")
        self.assertEqual(verdict.count(new_line), 2)
        self.assertEqual(
            payload(second)["trusted_runner"],
            json.dumps(["self-hosted", "linux", "trusted"]),
        )

    def test_explicit_empty_trusted_runner_is_rejected(self) -> None:
        for value in ("", "   "):
            with self.subTest(value=value):
                result = self.init("--reviewers", "A,B", "--trusted-runner", value)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--trusted-runner", result.stderr)
                self.assertIn("same", result.stderr)

    def test_enabling_trusted_runner_on_preserved_pre_split_pin_requires_ref(self) -> None:
        first = self.init("--reviewers", "A,B", "--ref", "a" * 40)
        self.assertEqual(first.returncode, 0, first.stderr)
        blocked = self.init("--trusted-runner", "self-hosted:trusted", "--force")
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("--ref", blocked.stderr)
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(encoding="utf-8")
        self.assertNotIn("trusted_runner:", verdict)
        allowed = self.init(
            "--ref", "b" * 40, "--trusted-runner", "self-hosted:trusted", "--force"
        )
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(encoding="utf-8")
        self.assertIn("trusted_runner: '[\"self-hosted\", \"trusted\"]'", verdict)

    def test_trusted_runner_with_apostrophe_is_valid_yaml(self) -> None:
        result = self.init(
            "--reviewers",
            "A,B",
            "--runner",
            "self-hosted:gpu",
            "--trusted-runner",
            "self-hosted:runner'prod",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(encoding="utf-8")
        self.assertIn("trusted_runner: '[\"self-hosted\", \"runner''prod\"]'", verdict)


    def test_existing_quoted_empty_trusted_runner_is_treated_as_unset(self) -> None:
        first = self.init("--reviewers", "A,B", "--runner", "self-hosted:gpu")
        self.assertEqual(first.returncode, 0, first.stderr)
        verdict_path = self.root / consumer_init.VERDICT_WORKFLOW
        verdict = verdict_path.read_text(encoding="utf-8")
        # Insert a quoted empty selector in the enforce job, a valid fallback.
        marker = "      runner: '[\"self-hosted\", \"gpu\"]'\n"
        verdict = verdict.replace(marker, marker + "      trusted_runner: ''\n", 1)
        verdict_path.write_text(verdict, encoding="utf-8")
        second = self.init("--force")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(payload(second)["trusted_runner"], "")
        rendered = verdict_path.read_text(encoding="utf-8")
        self.assertNotIn("trusted_runner:", rendered)

    def test_malformed_existing_trusted_runner_can_be_cleared_or_replaced(self) -> None:
        first = self.init(
            "--reviewers",
            "A,B",
            "--runner",
            "self-hosted:gpu",
            "--trusted-runner",
            "self-hosted:trusted",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        verdict_path = self.root / consumer_init.VERDICT_WORKFLOW
        good = "trusted_runner: '[\"self-hosted\", \"trusted\"]'"
        verdict_path.write_text(
            verdict_path.read_text(encoding="utf-8").replace(good, "trusted_runner: not-json"),
            encoding="utf-8",
        )
        cleared = self.init("--trusted-runner", "same", "--force")
        self.assertEqual(cleared.returncode, 0, cleared.stderr)
        self.assertNotIn("trusted_runner:", verdict_path.read_text(encoding="utf-8"))
        verdict_path.write_text(
            verdict_path.read_text(encoding="utf-8").replace(
                "      runner: '[\"self-hosted\", \"gpu\"]'\n",
                "      runner: '[\"self-hosted\", \"gpu\"]'\n      trusted_runner: not-json\n",
                1,
            ),
            encoding="utf-8",
        )
        replaced = self.init(
            "--ref",
            payload(first)["ref"],
            "--trusted-runner",
            "self-hosted:trusted",
            "--force",
        )
        self.assertEqual(replaced.returncode, 0, replaced.stderr)
        self.assertIn(good, verdict_path.read_text(encoding="utf-8"))

    def test_comments_on_headers_and_selectors_are_preserved(self) -> None:
        first = self.init(
            "--reviewers",
            "A,B",
            "--runner",
            "self-hosted:gpu",
            "--trusted-runner",
            "self-hosted:trusted",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        verdict_path = self.root / consumer_init.VERDICT_WORKFLOW
        verdict = verdict_path.read_text(encoding="utf-8")
        verdict = verdict.replace("jobs:\n", "jobs: # admission jobs\n", 1)
        verdict = verdict.replace(
            "  change-harness-enforce:\n",
            "  change-harness-enforce: # admission\n",
            1,
        )
        verdict = verdict.replace(
            "      runner: '[\"self-hosted\", \"gpu\"]'\n",
            "      runner: '[\"self-hosted\", \"gpu\"]' # pool\n",
            1,
        )
        verdict = verdict.replace(
            "trusted_runner: '[\"self-hosted\", \"trusted\"]'",
            "trusted_runner: '[\"self-hosted\", \"trusted\"]' # isolated",
        )
        verdict = verdict.replace(
            "    with:\n",
            "    with: # inputs\n",
            1,
        )
        verdict_path.write_text(verdict, encoding="utf-8")
        second = self.init("--force")
        self.assertEqual(second.returncode, 0, second.stderr)
        rendered = verdict_path.read_text(encoding="utf-8")
        self.assertIn("trusted_runner: '[\"self-hosted\", \"trusted\"]'", rendered)
        self.assertEqual(payload(second)["trusted_runner"], "self-hosted:trusted")

    def test_unreadable_upload_selector_requires_explicit_override(self) -> None:
        first = self.init(
            "--reviewers",
            "A,B",
            "--runner",
            "self-hosted:gpu",
            "--trusted-runner",
            "self-hosted:trusted",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        verdict_path = self.root / consumer_init.VERDICT_WORKFLOW
        verdict = verdict_path.read_text(encoding="utf-8")
        enforce_part, upload_part = verdict.split("  root-approval-upload:", 1)
        upload_part = upload_part.replace(
            "trusted_runner: '[\"self-hosted\", \"trusted\"]'",
            "trusted_runner: not-json",
            1,
        )
        verdict_path.write_text(enforce_part + "  root-approval-upload:" + upload_part, encoding="utf-8")
        blocked = self.init("--force")
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("root-approval-upload", blocked.stderr)
        cleared = self.init("--trusted-runner", "same", "--force")
        self.assertEqual(cleared.returncode, 0, cleared.stderr)
        self.assertNotIn("trusted_runner: not-json", verdict_path.read_text(encoding="utf-8"))

    def test_upload_only_trusted_selector_is_preserved_separately(self) -> None:
        first = self.init(
            "--reviewers",
            "A,B",
            "--runner",
            "self-hosted:gpu",
            "--trusted-runner",
            "self-hosted:trusted",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        verdict_path = self.root / consumer_init.VERDICT_WORKFLOW
        lines = verdict_path.read_text(encoding="utf-8").splitlines(keepends=True)
        trimmed: list[str] = []
        removed = False
        for line in lines:
            if not removed and line.lstrip().startswith("trusted_runner:"):
                removed = True
                continue
            trimmed.append(line)
        verdict_path.write_text("".join(trimmed), encoding="utf-8")
        second = self.init("--force")
        self.assertEqual(second.returncode, 0, second.stderr)
        rendered = verdict_path.read_text(encoding="utf-8")
        enforce_part, upload_part = rendered.split("  root-approval-upload:", 1)
        self.assertNotIn("trusted_runner:", enforce_part)
        self.assertIn("trusted_runner: '[\"self-hosted\", \"trusted\"]'", upload_part)
        self.assertEqual(payload(second)["trusted_runner"], "")

    def test_explicit_distribution_ref_allows_enabling_trusted_runner(self) -> None:
        first = self.init("--reviewers", "A,B", "--ref", "a" * 40)
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.init(
            "--distribution-ref",
            "b" * 40,
            "--trusted-runner",
            "self-hosted:trusted",
            "--force",
        )
        self.assertEqual(second.returncode, 0, second.stderr)
        verdict = (self.root / consumer_init.VERDICT_WORKFLOW).read_text(encoding="utf-8")
        self.assertIn("trusted_runner: '[\"self-hosted\", \"trusted\"]'", verdict)
        self.assertIn("@" + "b" * 40, verdict)


class BootstrapWithoutDocsChainTests(unittest.TestCase):
    """bootstrap -> doctor chain for a project that has no docs command (#291).

    #291 changed doctor.REQUIRED_PHASES and added the ``risks`` reference check,
    but shipped no test: ``git show --name-only 141e5aa`` lists only
    ``root/gates.lock`` and ``scripts/doctor.py``. test_doctor.py exercises
    ``run_doctor`` with hand-written profiles, so nothing ever fed a
    bootstrap-generated profile to doctor, and ``check_profile`` had no coverage
    for a risk class naming a phase outside ``phases``. These tests drive the
    real ``ch bootstrap`` and the real ``ch doctor`` in the same tree.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        # A pytest project with no docs command: no Makefile, so
        # ``consumer_init._docs_command`` returns None and bootstrap writes a
        # profile without a ``docs`` phase. That is the exact shape #291 fixed.
        write(
            self.root / "pyproject.toml",
            "[project]\nname='docfix'\nversion='0.0.0'\n\n"
            "[tool.pytest.ini_options]\ntestpaths=['tests']\n",
        )
        write(self.root / "src/docfix/__init__.py", "")
        write(self.root / "tests/test_smoke.py", "def test_smoke():\n    assert True\n")
        self.profile = self.root / "profiles" / "change-harness.json"

    def bootstrap(self) -> dict:
        with contextlib.chdir(self.root):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli.main(
                    [
                        "bootstrap",
                        "--repo",
                        "acme/doc-harness",
                        "--ref",
                        "a" * 40,
                    ]
                )
        self.assertEqual(code, 0, out.getvalue())
        self.assertTrue(self.profile.is_file())
        return json.loads(out.getvalue())

    def doctor(self) -> tuple[int, dict]:
        """Run ``ch doctor`` with no token: the remote layer is skipped."""
        with contextlib.chdir(self.root):
            out = io.StringIO()
            with mock.patch.dict(os.environ, {}, clear=True):
                with contextlib.redirect_stdout(out):
                    code = cli.main(
                        ["doctor", "--repo", "acme/doc-harness", "--token-env", "CH_ABSENT", "--json"]
                    )
        return code, json.loads(out.getvalue())

    @staticmethod
    def check(result: dict, name: str) -> dict:
        return next(item for item in result["checks"] if item["name"] == name)

    def test_bootstrap_without_docs_phase_passes_doctor(self) -> None:
        self.bootstrap()
        generated = json.loads(self.profile.read_text(encoding="utf-8"))
        # Precondition: this is the docs-less profile #291 is about.
        self.assertNotIn("docs", generated["phases"])
        self.assertEqual(generated["risks"]["R0"], [])

        code, result = self.doctor()

        profile_check = self.check(result, "profile")
        self.assertEqual(profile_check["status"], "PASS", profile_check["reason"])
        self.assertNotIn("missing phase", profile_check["reason"])
        self.assertNotIn("unknown phase", profile_check["reason"])
        # Nothing in the tree is wrong and no token was supplied, so the remote
        # layer is skipped: this is the success case for a person who has not
        # set a token up yet.
        self.assertEqual(code, 0)
        failed = [item["name"] for item in result["checks"] if item["status"] == "FAIL"]
        self.assertEqual(failed, [])
        # bootstrap writes no root/ at all, so there is nothing that could
        # inherit factory identity: template-identity is PASS and the local
        # layer passes without a warning the reader cannot act on. (It was
        # WARN before the empty-root case was split out; a consumer never
        # receives root/*.example.*, so that WARN was permanent.)
        template_check = self.check(result, "template-identity")
        self.assertEqual(template_check["status"], "PASS", template_check["reason"])
        self.assertEqual(result["local_status"], "PASS")
        self.assertTrue(result["local_ok"])
        self.assertEqual(result["remote_status"], "SKIP")
        self.assertFalse(result["remote_ok"])

    def test_doctor_rejects_risk_class_referencing_unknown_phase(self) -> None:
        self.bootstrap()
        generated = json.loads(self.profile.read_text(encoding="utf-8"))
        generated["risks"]["R0"] = ["docs"]
        self.profile.write_text(json.dumps(generated, indent=2) + "\n", encoding="utf-8")

        _code, result = self.doctor()

        # docs is absent from phases, so the profile must not be accepted: either
        # the loader rejects the dangling risk reference, or check_profile's own
        # scan reports it. Both mean "a risk class names a phase that does not
        # exist" and neither may be a PASS.
        profile_check = self.check(result, "profile")
        self.assertEqual(profile_check["status"], "FAIL")
        self.assertIn("R0", profile_check["reason"])
        self.assertIn("unknown phase", profile_check["reason"])
        self.assertIn("docs", profile_check["reason"])

    def test_check_profile_reports_unknown_phase_when_the_loader_accepts(self) -> None:
        """The #291 branch itself, independent of the loader's stricter pass."""
        module = cli._load_script("doctor")
        self.assertFalse(self.profile.exists())
        self.bootstrap()

        class FakeProfile:
            phases = {"static": None, "tests": None}
            cadences = {
                "verify": ("static", "tests"),
                "merge": ("static", "tests"),
            }
            risks = {"R0": ("docs",), "R1": ("static", "tests")}

        with mock.patch(
            "change_harness.verification.load_profile", return_value=FakeProfile()
        ):
            status, reason = module.check_profile(self.profile)

        self.assertEqual(status, "FAIL")
        self.assertIn("risk class references unknown phase 'docs'", reason)

    def test_the_check_this_covers_is_the_one_that_broke(self) -> None:
        """Sanity pin: doctor must only require phases bootstrap always writes."""
        module = cli._load_script("doctor")
        self.assertEqual(tuple(module.REQUIRED_PHASES), ("static", "tests"))


class SingleModuleProjectTests(unittest.TestCase):
    """LegacyPilot P0-B: a repo whose whole program is one hello.py is a Python project.

    Before this, ``_has_python`` only swept src/, tests/ and packages/, so a
    fresh repository with a single top-level module was detected as "no
    languages" and every profile command came out as a placeholder.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        write(self.root / "README.md", "# hello\n")
        write(self.root / "hello.py", "def hello():\n    return 'hello'\n")

    def test_single_top_level_module_is_detected_as_python(self) -> None:
        detection = consumer_init.detect_repository(self.root)
        self.assertTrue(detection.tools["python"], detection.as_dict())
        self.assertIn("python", detection.languages)
        self.assertEqual(detection.source_paths, (".",))

    def test_profile_commands_are_not_placeholders(self) -> None:
        detection = consumer_init.detect_repository(self.root)
        profile = consumer_init.build_profile(self.root, "owner/probe", detection, "R0")
        commands = {name: phase["command"] for name, phase in profile["phases"].items()}
        for name, command in commands.items():
            self.assertNotIn("REPLACE_WITH_", command, f"{name} is still a placeholder")
        # The exact broken value LegacyPilot saw in the generated profile.
        self.assertNotEqual(commands["static"], "REPLACE_WITH_STATIC_COMMAND")
        self.assertNotEqual(commands["tests"], "REPLACE_WITH_TEST_COMMAND")
        self.assertIn("python", commands["static"])

    def test_generated_profile_is_loadable_and_runnable_by_the_cli(self) -> None:
        detection = consumer_init.detect_repository(self.root)
        profile = consumer_init.build_profile(self.root, "owner/probe", detection, "R0")
        path = self.root / "profiles/change-harness.json"
        write(path, json.dumps(profile, indent=2) + "\n")
        loaded = load_profile(path)
        planned = plan(loaded, "verify", "R0")
        self.assertTrue(planned.ok, planned)
        report = cli.run_profile(
            loaded,
            cadence="verify",
            risk="R0",
            workdir=self.root,
            out=self.root / "report.json",
            profile_path=path,
        )
        # No "unfilled placeholder" refusal, and no "no tests ran" exit 5.
        self.assertTrue(report["passed"], report.get("runtime"))


class MakeTargetMustActuallyRunTests(unittest.TestCase):
    """A declared ``test:`` target is intent; it is not proof it runs here.

    The generated profile used to take ``make test`` whenever the target name
    existed. A consumer whose Makefile recipe calls ``python3`` therefore got a
    profile that fails on a host with no ``python3`` on PATH, and the profile
    runner reported it as ``phase 'tests' did not pass (exit=2)`` -- a message
    that points at the tests, not at the interpreter.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        write(self.root / "tests/test_probe.py",
              "import unittest\n\n"
              "class Probe(unittest.TestCase):\n"
              "    def test_one(self):\n"
              "        self.assertTrue(True)\n")
        write(self.root / "pyproject.toml",
              '[project]\nname = "probe"\nversion = "0.1.0"\n')

    def test_unrunnable_make_target_falls_back_to_a_working_command(self) -> None:
        # This recipe cannot run where python3 is absent.  Which host the suite
        # runs on decides whether the target is broken, so the test asserts the
        # property that matters on both: whatever comes back must exit zero.
        write(self.root / "Makefile",
              "test:\n\tpython3 -m unittest discover -s tests\n")
        detection = consumer_init.detect_repository(self.root)
        command = consumer_init._tests_command(detection, self.root)

        completed = subprocess.run(
            command, shell=True, cwd=str(self.root), capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=120,
        )
        self.assertEqual(
            completed.returncode, 0,
            "chosen command %r exits %d: %s"
            % (command, completed.returncode,
               (completed.stdout or "") + (completed.stderr or "")),
        )

    def test_runnable_make_target_is_kept(self) -> None:
        # The control: a recipe that works must still be preferred, so the fix
        # cannot be "always ignore Makefiles".
        interpreter = consumer_init._python_invocation()
        write(self.root / "Makefile",
              "test:\n\t%s -m unittest discover -s tests\n" % interpreter)
        detection = consumer_init.detect_repository(self.root)
        self.assertIn("test", detection.make_targets)
        self.assertEqual(
            consumer_init._tests_command(detection, self.root), "make test")

    def test_virtualenv_files_do_not_make_a_repo_python(self) -> None:
        """A committed .venv must not be what decides the language."""
        root = Path(self._tmp.name) / "js-app"
        write(root / "package.json", json.dumps({"name": "x"}))
        write(root / "app.js", "console.log('hi')\n")
        write(root / ".gitignore", ".venv/\n")
        write(root / ".venv/lib/site-packages/dep/__init__.py", "")
        subprocess.run(["git", "init", "-q"], cwd=root, check=True, capture_output=True)
        detection = consumer_init.detect_repository(root)
        self.assertNotIn("python", detection.languages, detection.as_dict())
        self.assertIn("node", detection.languages)


class BootstrapRootPointerTests(unittest.TestCase):
    """LegacyPilot P0-A: bootstrap left the consumer with no root/ and no way to get it.

    The fix points at the shipped scaffold instead of generating trust: the
    root of trust is per deployment (ADR 0007), so only templates are copied.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_fixture(self.root)

    def bootstrap(self, *extra: str) -> dict:
        result = run(
            self.root, "--repo", "owner/probe", "--author", "agent-a", *extra
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return payload(result)

    def test_fresh_consumer_gets_an_actionable_root_step(self) -> None:
        data = self.bootstrap()
        self.assertEqual(data["resolved"]["root"], "create")
        steps = "\n".join(data["next_steps"])
        self.assertRegex(steps, r"init_consumer_root\.py --out \.")
        # The scaffold lives in the harness checkout, and bootstrap writes no
        # scripts/ directory, so the step must say where it is run from.
        self.assertIn("from a change-harness checkout", steps)
        self.assertIn(str(consumer_init.ROOT_TEMPLATE_DIR), steps)
        self.assertIn("docs/operations/start/consumer-root.md", steps)

    def test_next_commands_never_contain_a_consumer_missing_script(self) -> None:
        """Every next_commands entry must run in a tree bootstrap just wrote.

        ``python scripts/init_consumer_root.py --out .`` used to be entry 0 and
        failed with ``Errno 2`` for every new consumer: bootstrap generates no
        scripts/ directory. The scaffold is a harness-side step, so it belongs
        in next_steps, never in the copy-paste list.
        """
        data = self.bootstrap()
        self.assertNotIn(
            "scripts/init_consumer_root.py --out .", data["next_commands"]
        )
        self.assertFalse(any("init_consumer_root" in cmd for cmd in data["next_commands"]))
        for command in data["next_commands"]:
            self.assertNotRegex(
                command,
                r"python3?\s+scripts/",
                f"{command!r} points at a scripts/ directory the consumer does not have",
            )

    def test_next_commands_run_verbatim_in_a_fresh_consumer_tree(self) -> None:
        """Actually execute the printed commands against the bootstrap result."""
        data = self.bootstrap()
        # build_fixture does not init a repository, but every printed command
        # (git add/commit) presupposes one -- a consumer runs them in a clone.
        subprocess.run(
            ["git", "init", "-q"], cwd=self.root, check=True, capture_output=True
        )
        subprocess.run(
            ["git", "config", "user.email", "probe@example.invalid"],
            cwd=self.root,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "probe"],
            cwd=self.root,
            check=True,
            capture_output=True,
        )
        # A push needs a remote and an upstream; two local settings, not
        # something the printed command should carry. Everything else runs as
        # printed, with no added arguments.
        subprocess.run(
            ["git", "config", "push.autoSetupRemote", "true"],
            cwd=self.root,
            check=True,
            capture_output=True,
        )
        remote_base = tempfile.TemporaryDirectory()
        self.addCleanup(remote_base.cleanup)
        remote = Path(remote_base.name) / "remote.git"
        subprocess.run(
            ["git", "init", "-q", "--bare", str(remote)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "remote", "add", "origin", str(remote)],
            cwd=self.root,
            check=True,
            capture_output=True,
        )
        for command in data["next_commands"]:
            completed = subprocess.run(
                command,
                cwd=self.root,
                shell=True,
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                completed.returncode,
                0,
                f"{command!r} failed in a fresh consumer tree: "
                f"{completed.stderr or completed.stdout}",
            )

    def test_scaffold_and_templates_still_exist_in_the_harness(self) -> None:
        self.bootstrap()
        self.assertTrue(
            (consumer_init.HARNESS_REPO_ROOT / "scripts/init_consumer_root.py").is_file()
        )
        self.assertTrue(
            (consumer_init.HARNESS_REPO_ROOT / "root/trustees.example.yaml").is_file()
        )

    def test_next_steps_do_not_claim_bootstrap_generated_trust(self) -> None:
        data = self.bootstrap()
        steps = "\n".join(data["next_steps"])
        self.assertIn("wrote no keys", steps)
        self.assertIn("ADR 0007", steps)

    def test_shadow_bootstrap_points_the_scaffold_at_the_lightweight_layout(self) -> None:
        """P0-H: bootstrap defaults to shadow, the scaffold defaults to full.

        Printing ``--out .`` alone sent every shadow newcomer to the full
        layout, whose ``root/gates.lock`` is not the document the lightweight
        reusable workflows make them sign.
        """
        data = self.bootstrap()
        self.assertEqual(data["mode"], "shadow")
        step = next(
            step for step in data["next_steps"] if "init_consumer_root.py" in step
        )
        self.assertIn(
            f"init_consumer_root.py --out . --mode lightweight", step
        )
        # The printed command must name a path the consumer can execute; a
        # bare `python scripts/...` resolves inside the consumer tree, which
        # has no scripts/ (measured: Errno 2 on D:\scripts\init_consumer_root.py).
        self.assertIn(str(consumer_init.HARNESS_REPO_ROOT), step)
        self.assertIn("lightweight-policy.json", step)

    def test_existing_lightweight_root_is_named_as_the_lightweight_layout(self) -> None:
        """P1 r140: "existing" does not say *which* layout, and the step guessed full.

        A newcomer who ran the shadow scaffold and then re-ran bootstrap was told
        to "confirm trust-policy.json/gates.lock, or lightweight-policy.json" --
        two documents the signer cannot both take. The tree carries exactly one,
        so the step names it.
        """
        (self.root / "root").mkdir(exist_ok=True)
        (self.root / "root" / "lightweight-policy.json").write_text(
            '{"schema": "change-harness/lightweight-policy/v0.1"}\n', encoding="utf-8"
        )
        # ADR 0032: the tree states its layout; bootstrap reads it off disk.
        write_existing_config(self.root, layout="lightweight")
        data = self.bootstrap()
        self.assertEqual(data["resolved"]["root"], "existing")
        steps = "\n".join(data["next_steps"])
        self.assertIn("root/lightweight-policy.json", steps)
        self.assertNotIn("root/trust-policy.json", steps)
        self.assertIn("lightweight layout", steps)

    def test_full_root_with_both_layouts_still_names_the_signed_document(self) -> None:
        """Discriminating direction: a tree that holds *both* layouts.

        The former ``..._full_layout`` test asserted only that a ``trust-policy``
        tree names ``trust-policy`` -- true under any implementation that ever
        says "full", including one that hard-codes "full" and never looks at
        the tree at all. (A full-only tree is what an empty/failed probe also
        produces, so it had no discriminating power.) This one pins the only
        direction that can tell the real probe from a constant: a tree carrying
        the lightweight document must not be told to sign the full one.
        """
        (self.root / "root").mkdir(exist_ok=True)
        (self.root / "root" / "lightweight-policy.json").write_text(
            '{"schema": "change-harness/lightweight-policy/v0.1"}\n', encoding="utf-8"
        )
        (self.root / "root" / "trust-policy.json").write_text("{}\n", encoding="utf-8")
        write_existing_config(self.root, layout="lightweight")
        data = self.bootstrap()
        self.assertEqual(data["resolved"]["root"], "existing")
        steps = "\n".join(data["next_steps"])
        # The lightweight document is present, so the layout is lightweight:
        # the step must not send the adopter to sign the full layout's file.
        self.assertIn("root/lightweight-policy.json", steps)
        self.assertIn("lightweight layout", steps)
        self.assertNotIn("full layout (root/gates.lock)", steps)

    def test_enforce_bootstrap_keeps_the_full_layout_command(self) -> None:
        # ADR 0032: --mode enforce no longer implies the full layout. A full
        # layout is requested explicitly with --layout full.
        data = self.bootstrap("--mode", "enforce", "--layout", "full")
        self.assertEqual(data["mode"], "enforce")
        self.assertEqual(data["layout"], "full")
        step = next(
            step for step in data["next_steps"] if "init_consumer_root.py" in step
        )
        self.assertRegex(step, r"init_consumer_root\.py --out \. ")
        self.assertNotIn("--mode lightweight", step)
        self.assertIn("root/gates.lock", step)

    def test_shadow_next_steps_scaffold_produces_a_filled_in_profile(self) -> None:
        """Run the printed scaffold exactly as printed over a bootstrap tree."""
        data = self.bootstrap()
        step = next(
            step for step in data["next_steps"] if "init_consumer_root.py" in step
        )
        arguments = (
            step.split("init_consumer_root.py ", 1)[1]
            .split(" (", 1)[0]
            .split()
        )
        self.assertEqual(arguments, ["--out", ".", "--mode", "lightweight"])
        result = subprocess.run(
            [
                sys.executable,
                str(consumer_init.HARNESS_REPO_ROOT / "scripts/init_consumer_root.py"),
                "--out",
                ".",
                "--mode",
                "lightweight",
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        scaffold = json.loads(result.stdout)
        self.assertEqual(scaffold["profile_action"], "skip")
        profile = (self.root / "profiles/change-harness.json").read_text(encoding="utf-8")
        self.assertNotIn("REPLACE_WITH_", profile)
        self.assertTrue((self.root / "root/lightweight-policy.json").is_file())

    def test_existing_root_gets_no_copy_step(self) -> None:
        self._tmp2 = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp2.cleanup)
        root = Path(self._tmp2.name)
        build_fixture(root, root_state="existing")
        result = run(root, "--repo", "owner/probe", "--author", "agent-a")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertEqual(data["resolved"]["root"], "existing")
        self.assertNotIn(
            "scripts/init_consumer_root.py --out .", data["next_commands"]
        )


class GitIgnoredProbeTests(unittest.TestCase):
    """The ``.venv`` probe shipped broken twice: wrong arguments and a bad trim.

    ``git check-ignore --no-index -z <paths>`` exits 128 ("-z only makes sense
    with --stdin") and the empty stdout was read as "nothing is ignored"; the
    output was then trimmed with ``lstrip("./")``, a character-set strip that
    turned ``"./.venv"`` into ``"venv"``. Both are pinned here with tests that
    fail if either comes back.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        write(self.root / ".gitignore", ".venv/\nvenv/\nenv/\nbuild/\n")
        write(self.root / "app.js", "console.log('hi')\n")
        write(self.root / ".venv/lib/site-packages/dep/__init__.py", "")
        for name in ("venv", "env", "build"):
            (self.root / name).mkdir()
        subprocess.run(
            ["git", "init", "-q"], cwd=self.root, check=True, capture_output=True
        )

    def test_probe_returns_the_dot_names_verbatim(self) -> None:
        ignored = consumer_init._gitignored_top_level(self.root)
        # Only IGNORED_PROBE_NAMES is probed; "build/" exists here but is not one
        # of the names the sweep asks git about.
        self.assertEqual(ignored, frozenset({".venv", "venv", "env"}))
        # The leading dot is the whole point: ".venv" must never appear as
        # "venv", or the sweep skips the wrong directory and misses the real one.
        self.assertIn(".venv", ignored)

    def test_probe_matches_venv_that_holds_python_files(self) -> None:
        """A committed .venv must not decide the language, and must be skipped.

        No package.json here on purpose: with the broken probe (exit 128, empty
        set) the recursive sweep walked .venv and reported "python"; the fixed
        probe returns the dot name and the language set stays empty.
        """
        write(self.root / "package.json", json.dumps({"name": "x"}))
        self.assertIn(".venv", consumer_init._gitignored_top_level(self.root))
        (self.root / "package.json").unlink()
        detection = consumer_init.detect_repository(self.root)
        self.assertNotIn("python", detection.languages, detection.as_dict())

    def test_non_dot_venv_is_not_confused_with_dot_venv(self) -> None:
        # Only "venv" is ignored here: ".venv" must not be reported.
        root = Path(self._tmp.name) / "only-venv"
        write(root / ".gitignore", "venv/\n")
        write(root / ".venv/lib/site-packages/dep/__init__.py", "")
        (root / "venv").mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True, capture_output=True)
        self.assertEqual(
            consumer_init._gitignored_top_level(root), frozenset({"venv"})
        )

    def test_probe_failure_is_not_silently_an_empty_set(self) -> None:
        """A broken git invocation must raise, not degrade to "nothing ignored"."""
        fake = mock.Mock(returncode=127, stdout="", stderr="boom")
        with mock.patch.object(consumer_init.subprocess, "run", return_value=fake):
            with self.assertRaises(consumer_init.BootstrapError) as caught:
                consumer_init._gitignored_top_level(self.root)
        self.assertIn("127", str(caught.exception))

    def test_probe_outside_a_git_repository_is_an_empty_set(self) -> None:
        # A fresh consumer that has not run ``git init`` yet: git exits 128
        # ("not a git repository"), which is "no ignore state to read", not a
        # broken probe -- and definitely not an exception.
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "not-a-repo"
            (plain / ".venv").mkdir(parents=True)
            self.assertEqual(
                consumer_init._gitignored_top_level(plain), frozenset()
            )

    def test_relative_prefix_strip_keeps_the_leading_dot(self) -> None:
        self.assertEqual(consumer_init._strip_rel_prefix("./.venv"), ".venv")
        self.assertEqual(consumer_init._strip_rel_prefix(".venv/"), ".venv")
        self.assertEqual(consumer_init._strip_rel_prefix("./venv"), "venv")
        self.assertEqual(consumer_init._strip_rel_prefix(" ./src/ "), "src")
        # lstrip("./") turned "./.venv" into "venv"; pin the old behaviour as wrong.
        self.assertNotEqual(consumer_init._strip_rel_prefix("./.venv"), "venv")


class DryRunWithoutRemoteTests(unittest.TestCase):
    """A ``git init`` tree with no remote can still preview its bootstrap.

    LegacyPilot's end-to-end probe hit this first: the very first command a new
    adopter runs, ``ch bootstrap --dry-run``, failed with ``cannot infer --repo:
    no git remote``. A dry run writes nothing and calls nothing, so an
    unresolvable repo must degrade to a visible warning. A real run keeps the
    original fail-closed error, because every generated file records the repo.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        write(self.root / "hello.py", "def hello():\n    return 'hello'\n")
        write(self.root / "README.md", "# consumer\n")
        subprocess.run(
            ["git", "init", "-q", "-b", "main"],
            cwd=self.root,
            check=True,
            capture_output=True,
        )

    def test_dry_run_previews_with_no_remote_and_writes_nothing(self) -> None:
        before = snapshot(self.root)
        result = run(self.root, "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertTrue(data["ok"])
        self.assertTrue(data["dry_run"])
        self.assertIsNone(data["repo"])
        self.assertEqual(data["repo_source"], "unknown")
        self.assertTrue(data["files"])
        self.assertTrue(
            any("no git remote" in warning for warning in data["warnings"]),
            data["warnings"],
        )
        self.assertEqual(snapshot(self.root), before)

    def test_real_run_still_fails_closed_with_no_remote(self) -> None:
        result = run(self.root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot infer --repo", result.stderr)
        self.assertIn("remote", result.stderr)
        self.assertFalse((self.root / "change-harness.yaml").exists())

    def test_dry_run_with_explicit_repo_is_not_degraded(self) -> None:
        result = run(self.root, "--repo", "owner/doc-harness", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = payload(result)
        self.assertEqual(data["repo"], "owner/doc-harness")
        self.assertEqual(data["repo_source"], "flag")
        self.assertFalse(
            any("git remote" in warning for warning in data["warnings"]),
            data["warnings"],
        )

    def test_dry_run_still_rejects_a_malformed_repo(self) -> None:
        # The degradation is only for an *absent* remote, never for a flag the
        # operator typed wrong: that one is still a hard error.
        result = run(self.root, "--repo", "not-a-slug", "--dry-run")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--repo must be owner/name", result.stderr)


class CeilingRaiseTests(unittest.TestCase):
    """R-2: a fresh consumer had no green path at its default ceiling.

    ``ch bootstrap`` writes ``autonomy_ceiling: R0``, and every shipped risk
    map puts a file-changing plan in R1, so the first ``ch verify-profile
    --risk R1`` a new user runs is refused with "risk R1 exceeds autonomy
    ceiling R0" and nothing runs. Bootstrap still does not widen the ceiling
    on its own; it prints the one command that does, so the choice stays with
    the consumer instead of being made for them.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_fixture(self.root)

    def bootstrap(self, *extra: str) -> dict:
        result = run(
            self.root, "--repo", "owner/probe", "--author", "agent-a", *extra
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return payload(result)

    def test_default_ceiling_is_still_r0(self) -> None:
        """The safe default is not widened by this fix."""

        self.bootstrap()
        profile = load_profile(self.root / "profiles/change-harness.json")
        self.assertEqual(profile.autonomy_ceiling, "R0")
        self.assertTrue(plan(profile, "verify", "R1").blocked)
        self.assertIn("autonomy ceiling R0", plan(profile, "verify", "R1").reason)

    def test_next_commands_carry_the_ceiling_raise(self) -> None:
        data = self.bootstrap()
        raise_commands = [
            command for command in data["next_commands"] if "autonomy_ceiling" in command
        ]
        self.assertEqual(len(raise_commands), 1, data["next_commands"])
        self.assertIn("'R1'", raise_commands[0])
        self.assertIn("profiles/change-harness.json", raise_commands[0])

    def test_next_steps_explain_why_the_ceiling_matters(self) -> None:
        data = self.bootstrap()
        steps = " ".join(data["next_steps"])
        self.assertIn("--autonomy R1", steps)
        self.assertIn("autonomy ceiling R0", steps)
        self.assertIn("R1", steps)

    def test_printing_the_raise_command_makes_r1_green(self) -> None:
        """Paste the printed command verbatim; R1 must then be selectable."""

        data = self.bootstrap()
        command = next(
            entry for entry in data["next_commands"] if "autonomy_ceiling" in entry
        )
        completed = subprocess.run(
            command,
            cwd=self.root,
            shell=True,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)
        profile = load_profile(self.root / "profiles/change-harness.json")
        self.assertEqual(profile.autonomy_ceiling, "R1")
        self.assertTrue(plan(profile, "verify", "R1").ok)

    def test_printing_the_raise_command_keeps_the_profile_valid(self) -> None:
        data = self.bootstrap()
        command = next(
            entry for entry in data["next_commands"] if "autonomy_ceiling" in entry
        )
        subprocess.run(command, cwd=self.root, shell=True, check=True, capture_output=True)
        # Raw bytes: ``read_text`` translates newlines, so a text-level
        # assertion could not tell LF from CRLF and would pass either way.
        raw = (self.root / "profiles/change-harness.json").read_bytes()
        self.assertNotIn(b"\r\n", raw, "the raise command rewrote line endings")
        self.assertTrue(raw.endswith(b"\n"))
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "the raise command added a BOM")
        json.loads(raw.decode("utf-8"))

    def test_explicit_r1_gets_no_raise_command(self) -> None:
        """A consumer who already chose R1 is not told to choose it again."""

        data = self.bootstrap("--autonomy", "R1", "--reviewers", "A,B")
        self.assertFalse(
            any("autonomy_ceiling" in command for command in data["next_commands"])
        )
        steps = " ".join(data["next_steps"])
        self.assertNotIn("autonomy_ceiling R0", steps)

    def test_preserved_profile_gets_no_raise_command(self) -> None:
        """A profile bootstrap did not write is not offered for rewriting."""

        profile = valid_profile("fixture")
        write(
            self.root / "profiles/change-harness.json",
            json.dumps(profile, indent=2) + "\n",
        )
        data = self.bootstrap()
        self.assertFalse(
            any("autonomy_ceiling" in command for command in data["next_commands"])
        )

    def test_repo_without_tests_still_gets_the_explanation(self) -> None:
        """The ceiling is not a test-only concern; the hint is never withheld.

        A repository with no detected test command gets R1 phases that select
        nothing extra, but the step and the command are still the ones that
        make ``--risk R1`` selectable, and an operator who later adds tests
        needs the same two lines. Withholding them on a guess about the
        detected toolchain is how the original report became a dead end.
        """

        shutil.rmtree(self.root)
        self.root.mkdir(parents=True)
        write(self.root / "README.md", "# docs only\n")
        data = self.bootstrap()
        self.assertTrue(
            any("autonomy_ceiling" in command for command in data["next_commands"])
        )
        steps = " ".join(data["next_steps"])
        self.assertIn("autonomy ceiling R0", steps)


class LayoutAuthorityTests(unittest.TestCase):
    """ADR 0032: the layout is an explicit input, never derived from --mode.

    Each test turns red against the old ``--mode``-derived behaviour:

    * ``test_mode_no_longer_selects_the_layout`` fails under the removed rule
      (``--mode shadow`` -> lightweight), because it asks for full + shadow.
    * ``test_omitted_layout_on_a_new_tree_is_lightweight`` pins the documented
      default, so dropping to "full" turns it red.
    * ``test_layout_is_written_into_the_config`` fails if the key is not
      recorded, which is what left the tree with no durable layout before.
    * the conflict tests fail if either side is allowed to win silently.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_fixture(self.root)

    def bootstrap(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return run(
            self.root, "--repo", "owner/probe", "--author", "agent-a", *extra
        )

    def config(self) -> str:
        return (self.root / "change-harness.yaml").read_text(encoding="utf-8")

    def test_mode_no_longer_selects_the_layout(self) -> None:
        """full layout + advisory gate is a legal, meaningful combination."""
        data = payload(self.bootstrap("--mode", "shadow", "--layout", "full"))
        self.assertEqual(data["mode"], "shadow")
        self.assertEqual(data["layout"], "full")
        self.assertIn("layout: full", self.config())
        self.assertIn("mode: shadow", self.config())
        step = next(
            step for step in data["next_steps"] if "init_consumer_root.py" in step
        )
        # Full layout: no lightweight scaffold flag, and the full document.
        self.assertNotIn("--mode lightweight", step)
        self.assertIn("root/gates.lock", step)

    def test_lightweight_with_enforce_is_also_legal(self) -> None:
        data = payload(self.bootstrap("--mode", "enforce", "--layout", "lightweight"))
        self.assertEqual(data["mode"], "enforce")
        self.assertEqual(data["layout"], "lightweight")
        step = next(
            step for step in data["next_steps"] if "init_consumer_root.py" in step
        )
        self.assertIn("--mode lightweight", step)
        self.assertIn("root/lightweight-policy.json", step)

    def test_omitted_layout_on_a_new_tree_is_lightweight(self) -> None:
        data = payload(self.bootstrap())
        self.assertEqual(data["layout"], "lightweight")
        self.assertIn("layout: lightweight", self.config())

    def test_layout_is_written_into_the_config(self) -> None:
        self.bootstrap("--layout", "full")
        self.assertIn("layout: full", self.config())
        # The key is what a later ch onboard reads; it must not be a guessable
        # absence.
        self.assertNotIn("layout: lightweight", self.config())

    def test_explicit_layout_conflicting_with_disk_is_a_hard_error(self) -> None:
        (self.root / "root").mkdir()
        (self.root / "root" / "trust-policy.json").write_text("{}\n", encoding="utf-8")
        result = self.bootstrap("--layout", "lightweight")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("contradicts the root already on disk", result.stderr)
        self.assertIn("trust-policy.json", result.stderr)
        # The conflicting layout's files are untouched, not rewritten.
        self.assertTrue((self.root / "root" / "trust-policy.json").is_file())
        self.assertFalse((self.root / "root" / "lightweight-policy.json").exists())

    def test_tree_with_root_and_no_key_is_not_guessed(self) -> None:
        """ADR 0032 point 4: present files are the fact; the tool says how to set it."""
        (self.root / "root").mkdir()
        (self.root / "root" / "lightweight-policy.json").write_text(
            "{}\n", encoding="utf-8"
        )
        result = self.bootstrap()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("has no layout: key", result.stderr)
        self.assertIn("layout: lightweight", result.stderr)

    def test_recorded_key_that_disagrees_with_disk_is_a_hard_error(self) -> None:
        write(self.root / "change-harness.yaml", "layout: full\n")
        (self.root / "root").mkdir()
        (self.root / "root" / "lightweight-policy.json").write_text(
            "{}\n", encoding="utf-8"
        )
        result = self.bootstrap()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("says layout: full but root/ carries", result.stderr)


if __name__ == "__main__":
    unittest.main()
