"""Rejection reports must carry the configured adjudicator App identity."""

from __future__ import annotations

import re
import unittest

from tests.paths import repo_root

REPO = repo_root()


def _step(workflow: str, name: str) -> str:
    marker = f"      - name: {name}\n"
    start = workflow.index(marker)
    rest = workflow[start + len(marker) :]
    match = re.search(r"\n      - name: ", rest)
    return rest if match is None else rest[: match.start()]


class RejectionReportIdentityTests(unittest.TestCase):
    def test_workflows_pass_app_identity_to_trusted_evidence_rejection(self) -> None:
        for name in ("change-harness-enforce.yml", "verdict.yml"):
            workflow = (REPO / ".github/workflows" / name).read_text(encoding="utf-8")
            with self.subTest(workflow=name):
                step = _step(workflow, "Recompute trusted evidence")
                self.assertIn("ADJUDICATOR_APP_ID: ${{ secrets.CHANGE_HARNESS_APP_ID }}", step)
                self.assertIn(
                    "ADJUDICATOR_INSTALLATION_ID: ${{ secrets.CHANGE_HARNESS_INSTALLATION_ID }}",
                    step,
                )
                self.assertIn('IDENTITY_ARGS+=(--app-id "$ADJUDICATOR_APP_ID")', step)
                self.assertIn(
                    'IDENTITY_ARGS+=(--installation-id "$ADJUDICATOR_INSTALLATION_ID")',
                    step,
                )
                self.assertIn('"${IDENTITY_ARGS[@]}"', step)
                self.assertIn("--out-report", step)


if __name__ == "__main__":
    unittest.main()
