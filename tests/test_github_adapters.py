"""Contract tests for the GitHub base-ref trusted workflow templates.

These are static tests. The templates are not active workflows and must not be
executed by GitHub Actions. The assertions read the YAML as text and locate
top-level blocks by indentation, so they need no YAML dependency.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = REPO_ROOT / "adapters" / "github"
BASE_REF = TEMPLATES / "base-ref.yml"
CALLER = TEMPLATES / "pptforge-caller.yml"
README = TEMPLATES / "README.md"

FULL_SHA = re.compile(r"@([0-9a-f]{40})(?:\s|$)")
PLACEHOLDER_SHA = "0" * 40
ABSOLUTE_PATH = re.compile(
    r"(?m)(?:^|[\s\"'=:(])/(?:home|Users|tmp|workspace|opt|root)/|^[A-Za-z]:[\\/]"
)


def top_level_block(text: str, key: str) -> list[str]:
    """Return the non-comment entries of a top-level YAML block."""
    lines = text.splitlines()
    try:
        start = lines.index(f"{key}:")
    except ValueError:
        return []
    entries: list[str] = []
    for line in lines[start + 1 :]:
        if line and not line.startswith((" ", "\t")):
            break
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            entries.append(stripped)
    return entries


def input_block(text: str, name: str) -> list[str]:
    """Return the 8-space entries of one workflow_call input."""
    lines = text.splitlines()
    marker = f"      {name}:"
    try:
        start = lines.index(marker)
    except ValueError:
        return []
    entries: list[str] = []
    for line in lines[start + 1 :]:
        if line.strip() and not line.startswith("        "):
            break
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            entries.append(stripped)
    return entries


class GitHubAdapterTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base = BASE_REF.read_text(encoding="utf-8")
        cls.caller = CALLER.read_text(encoding="utf-8")
        cls.readme = README.read_text(encoding="utf-8")
        cls.yaml = cls.base + "\n" + cls.caller

    def test_base_ref_is_a_reusable_workflow(self) -> None:
        self.assertRegex(self.base, r"(?m)^on:\s*$")
        self.assertIn("  workflow_call:", self.base)
        self.assertIn("    inputs:", self.base)
        self.assertIn("    outputs:", self.base)

    def test_required_inputs_and_defaults(self) -> None:
        required = {
            "base-ref": "required: true",
            "head-sha": "required: true",
        }
        for name, assertion in required.items():
            with self.subTest(input=name):
                block = input_block(self.base, name)
                self.assertIn(assertion, block)
                self.assertIn("type: string", block)
        self.assertIn(
            "default: python -m pytest", input_block(self.base, "test-command")
        )
        self.assertIn('default: "3.12"', input_block(self.base, "python-version"))
        self.assertIn("type: string", input_block(self.base, "python-version"))

    def test_permissions_are_contents_read_only(self) -> None:
        for name, text in (("base-ref", self.base), ("caller", self.caller)):
            with self.subTest(file=name):
                self.assertEqual(
                    top_level_block(text, "permissions"), ["contents: read"]
                )

    def test_no_secrets_or_privileged_tokens(self) -> None:
        forbidden = (
            "secrets.",
            "secrets:",
            "token:",
            "github.token",
            "MECHANISM_TOKEN",
            "github-app",
            "check_run",
            "checks:",
            "id-token:",
            "attestations:",
        )
        for marker in forbidden:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.yaml)

    def test_no_private_source_references(self) -> None:
        for marker in ("repository:", "PRIVATE", "private"):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.yaml)
        self.assertIn("Agentic-Harness-Stack/change-harness", self.caller)

    def test_no_absolute_paths(self) -> None:
        self.assertNotRegex(self.yaml, ABSOLUTE_PATH)
        values = re.findall(r"(?m)^\s*(?:path|working-directory|ref):\s*(\S.*)$", self.yaml)
        for value in values:
            self.assertFalse(value.startswith(("/", "\\")), value)
            self.assertNotRegex(value, r"^[A-Za-z]:[\\/]")

    def test_base_and_head_checkouts_use_inputs(self) -> None:
        self.assertIn("ref: ${{ inputs.base-ref }}", self.base)
        self.assertIn("ref: ${{ inputs.head-sha }}", self.base)
        self.assertIn("path: base", self.base)
        self.assertIn("path: head", self.base)
        self.assertIn("working-directory: head", self.base)
        self.assertEqual(self.base.count("persist-credentials: false"), 2)
        self.assertEqual(self.base.count("fetch-depth: 0"), 2)

    def test_overlay_takes_tests_and_config_from_base(self) -> None:
        self.assertIn(
            "for path in tests profiles change-harness.yaml pytest.ini tox.ini conftest.py",
            self.base,
        )
        self.assertIn('cp -R "base/$path" "head/$path"', self.base)
        self.assertIn('rm -rf "head/$path"', self.base)

    def test_test_command_input_is_executed_in_the_head(self) -> None:
        self.assertIn("TEST_COMMAND: ${{ inputs.test-command }}", self.base)
        self.assertIn('bash -euo pipefail -c "$TEST_COMMAND"', self.base)
        self.assertIn("working-directory: head", self.base)

    def test_result_summary_and_artifact_name_are_outputs(self) -> None:
        self.assertIn("value: ${{ jobs.base_ref.outputs.result }}", self.base)
        self.assertIn(
            "value: ${{ jobs.base_ref.outputs.artifact-name }}", self.base
        )
        self.assertIn("result: ${{ steps.summary.outputs.result }}", self.base)
        self.assertIn(
            "artifact-name: ${{ steps.summary.outputs.artifact-name }}", self.base
        )
        self.assertIn("name: ${{ steps.summary.outputs.artifact-name }}", self.base)
        self.assertIn("base-ref-summary.json", self.base)
        self.assertIn("GITHUB_STEP_SUMMARY", self.base)

    def test_caller_pins_the_reusable_workflow_by_placeholder_full_sha(self) -> None:
        expected = (
            "uses: Agentic-Harness-Stack/change-harness/"
            ".github/workflows/base-ref.yml@" + PLACEHOLDER_SHA
        )
        self.assertIn(expected, self.caller)
        refs = FULL_SHA.findall(self.caller)
        self.assertEqual(refs, [PLACEHOLDER_SHA])
        self.assertIn("REPLACE_WITH_PINNED_COMMIT_SHA", self.caller)
        self.assertNotIn("@main", self.caller)
        self.assertNotIn("@v", self.caller)

    def test_caller_uses_base_branch_event_and_head_shas(self) -> None:
        self.assertIn("  pull_request_target:", self.caller)
        self.assertIn(
            "base-ref: ${{ github.event.pull_request.base.sha }}", self.caller
        )
        self.assertIn(
            "head-sha: ${{ github.event.pull_request.head.sha }}", self.caller
        )
        self.assertIn("test-command: python -m pytest", self.caller)

    def test_advisory_and_not_active(self) -> None:
        lowered = self.base.lower()
        self.assertIn("advisory", lowered)
        self.assertNotIn("check_run", lowered)
        self.assertIn("not an active workflow", self.readme.lower())
        self.assertIn("advisory", self.readme.lower())
        self.assertIn("not a required check", self.readme.lower())

    def test_readme_covers_trust_and_pptforge_usage(self) -> None:
        for phrase in (
            "base-ref",
            "pinned sha",
            "full 40-character",
            "secret",
            "pull_request_target",
            "PPTForge",
            "template",
            "network",
            "advisory",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase.lower(), self.readme.lower())


if __name__ == "__main__":
    unittest.main()
