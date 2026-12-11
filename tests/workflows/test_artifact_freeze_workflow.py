"""Static guards for the non-publishing artifact-freeze workflow.

The workflow is allowed to build, hash, inventory, and upload workflow
artifacts. It is not allowed to become a publishing path: no tag or push
command, no registry login, no release or PyPI action, and no write permission.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
WORKFLOW = REPO / ".github" / "workflows" / "artifact-freeze.yml"
LAYOUT = REPO / "docs" / "design" / "architecture" / "repository-layout.md"
GATE = REPO / "scripts" / "check_trust_policy.py"
CHECKOUT_PIN = "3d3c42e5aac5ba805825da76410c181273ba90b1"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class ArtifactFreezeWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.workflow = text(WORKFLOW)

    def test_is_manual_and_has_no_push_or_tag_trigger(self) -> None:
        trigger = self.workflow.split("permissions:", 1)[0]
        self.assertIn("workflow_dispatch:", trigger)
        for forbidden in ("\n  push:", "\n  tags:", "\n  release:"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, trigger)

    def test_permissions_are_read_only(self) -> None:
        self.assertIn("permissions:\n  contents: read", self.workflow)
        for forbidden in (
            "contents: write",
            "packages: write",
            "id-token: write",
            "attestations: write",
            "pull-requests: write",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, self.workflow)

    def test_does_not_reference_secrets_or_tokens(self) -> None:
        self.assertNotIn("secrets.", self.workflow)
        self.assertNotIn("github.token", self.workflow)

    def test_every_checkout_pins_the_requested_one_commit(self) -> None:
        checkouts = re.findall(
            r"uses: actions/checkout@([0-9a-f]+)\n(?:.*\n){0,5}?\s+ref: "
            r"\$\{\{ inputs\.commit \|\| github\.sha \}\}",
            self.workflow,
        )
        self.assertGreaterEqual(len(checkouts), 5)
        self.assertEqual(set(checkouts), {CHECKOUT_PIN}, checkouts)
        self.assertEqual(
            self.workflow.count("uses: actions/checkout@"),
            len(checkouts),
            "every checkout must pin the one requested commit",
        )

    def test_has_bounded_jobs_and_concurrency(self) -> None:
        self.assertIn("concurrency:", self.workflow)
        self.assertGreaterEqual(self.workflow.count("timeout-minutes:"), 6)
        self.assertNotIn("self-hosted", self.workflow)

    def test_uses_the_freeze_tool_and_fails_on_incomplete(self) -> None:
        self.assertIn("tools/artifact_freeze.py build", self.workflow)
        self.assertIn("tools/artifact_freeze.py collect", self.workflow)
        self.assertGreaterEqual(self.workflow.count("--fail-on-incomplete"), 3)
        self.assertIn("name: v0.2-artifact-freeze", self.workflow)

    def test_installs_syft_with_a_pinned_checksum(self) -> None:
        self.assertIn("syft_1.57.2_linux_amd64.tar.gz", self.workflow)
        self.assertIn(
            "ad92bd3ec1b94a3df01d4d0aec199afa9c42b72e86da436ff5f837914d32706b",
            self.workflow,
        )
        self.assertIn('--syft "$RUNNER_TEMP/syft"', self.workflow)

    def test_has_no_publishing_command_or_action(self) -> None:
        forbidden = (
            "git tag",
            "git push",
            "docker push",
            "docker login",
            "docker buildx build --push",
            "helm push",
            "oras push",
            "twine",
            "pypa/gh-action-pypi-publish",
            "gh release",
            "cosign sign",
            "git commit",
        )
        for command in forbidden:
            with self.subTest(command=command):
                self.assertNotIn(command, self.workflow)

    def test_workflow_and_tool_are_pinned_in_the_gate(self) -> None:
        gate = text(GATE)
        self.assertIn('".github/workflows/artifact-freeze.yml"', gate)
        self.assertIn('"tools/artifact_freeze.py"', gate)

    def test_layout_index_documents_the_workflow_and_trigger(self) -> None:
        layout = text(LAYOUT)
        self.assertIn("| `artifact-freeze.yml` | `workflow_dispatch` |", layout)


if __name__ == "__main__":
    unittest.main()
