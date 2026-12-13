from __future__ import annotations

import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
STATUS = REPO / "docs" / "releases" / "status.json"
GATE = REPO / "docs" / "releases" / "v0.3.md"
WORKFLOW = REPO / ".github" / "workflows" / "release.yml"


class ReleaseStatusContractTests(unittest.TestCase):
    def test_v03_is_preview_until_pptforge_deploys(self) -> None:
        status = json.loads(STATUS.read_text(encoding="utf-8"))
        self.assertEqual(status["schema"], "change-harness/release-status/v0.1")
        self.assertEqual(status["version"], "0.3.1")
        self.assertEqual(status["stage"], "preview")
        self.assertIs(status["true_release"], False)
        self.assertEqual(status["true_release_gate"], "pptforge-live-deployment")

    def test_gate_document_names_the_true_release_condition(self) -> None:
        text = GATE.read_text(encoding="utf-8")
        self.assertIn("Not a true release", text)
        self.assertIn("PPTForge can be", text)
        self.assertIn("deployed from this release", text)
        self.assertIn("protection snapshot", text)

    def test_release_workflow_reads_the_status_file(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("docs/releases/status.json", text)
        self.assertIn("--prerelease", text)


if __name__ == "__main__":
    unittest.main()
