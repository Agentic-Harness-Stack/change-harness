from __future__ import annotations

import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WORKFLOW = REPO / ".github/workflows/change-harness-enforce.yml"


def job_block(text: str, name: str) -> str:
    marker = f"\n  {name}:\n"
    start = text.index(marker) + 1
    rest = text[start:]
    lines = rest.splitlines(keepends=True)
    collected = [lines[0]]
    for line in lines[1:]:
        if line.startswith("  ") and not line.startswith("    ") and line.rstrip().endswith(":"):
            break
        collected.append(line)
    return "".join(collected)


class TrustedRunnerSplitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_enforce_accepts_optional_trusted_runner_input(self) -> None:
        self.assertIn("      trusted_runner:\n", self.text)
        self.assertIn(
            "description: Optional JSON array of GitHub runner labels for trusted verify, merge, and root-approval jobs; empty uses runner",
            self.text,
        )
        self.assertIn("default: ''", self.text)

    def test_trusted_jobs_use_trusted_runner(self) -> None:
        expression = "runs-on: ${{ fromJSON(inputs.trusted_runner != '' && inputs.trusted_runner || inputs.runner) }}"
        self.assertEqual(self.text.count(expression), 6)
        for name in ("inspect", "classify", "verify", "merge", "reviewer-failure", "root-approval-upload"):
            with self.subTest(job=name):
                self.assertIn(expression, job_block(self.text, name))

    def test_reviewer_failure_uses_equivalent_trusted_runner_expression(self) -> None:
        block = job_block(self.text, "reviewer-failure")
        self.assertIn(
            "runs-on: ${{ fromJSON((inputs.trusted_runner != '' && inputs.trusted_runner) || inputs.runner) }}",
            block,
        )

    def test_test_job_stays_on_untrusted_runner_without_secrets(self) -> None:
        block = job_block(self.text, "test")
        self.assertIn("runs-on: ${{ fromJSON(inputs.runner) }}", block)
        self.assertIn("needs: [draft, classify]", block)
        self.assertIn("risk: ${{ needs.classify.outputs.risk }}", block)
        self.assertIn("tree: ${{ needs.classify.outputs.tree }}", block)
        for forbidden in (
            "onboard_app_private_key",
            "ONBOARD_APP_PRIVATE_KEY",
            "ONBOARD_APP_ID",
            "mechanism_token",
            "create-github-app-token",
            "job.workflow_repository",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, block)
        self.assertIn("name: change-harness-source", block)
        self.assertIn("name: harness-key", block)
        self.assertIn("actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333", block)
        self.assertNotIn("actions/cache/restore", block)
        self.assertNotIn("harness-source-key", self.text)
        self.assertIn("credential-free", block)
        self.assertNotIn("harness_key", self.text)

    def test_inspect_and_classify_are_trusted_and_use_encrypted_source_artifact(self) -> None:
        inspect = job_block(self.text, "inspect")
        classify = job_block(self.text, "classify")
        self.assertIn("Inspect artifact with main OIDC", inspect)
        self.assertIn("name: evidence-sanitized", inspect)
        self.assertNotIn("subject_evidence.py", inspect)
        self.assertIn("Compute authoritative subject evidence and risk (trusted)", classify)
        self.assertIn("subject_evidence.py", classify)
        self.assertIn("name: harness-key", classify)
        self.assertIn("actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9", classify)
        self.assertNotIn("actions/cache/save", classify)
        self.assertNotIn("harness-source-key", self.text)
        self.assertIn("openssl enc -aes-256-cbc", classify)
        self.assertIn("name: subject-evidence", classify)
        self.assertIn("name: change-harness-source", classify)
        self.assertIn("retention-days: 1", classify)
        self.assertIn("Set up Python for trusted classification", classify)
        self.assertIn("Set up Python for trusted verification", job_block(self.text, "verify"))
        self.assertIn("persist-credentials: false", inspect)

    def test_verify_consumes_trusted_classify_outputs(self) -> None:
        self.assertEqual(self.text.count("needs.test.outputs.risk"), 1)
        self.assertNotIn("needs.test.outputs.tree", self.text)
        self.assertNotIn("needs.inspect.outputs", self.text)
        block = job_block(self.text, "verify")
        self.assertIn("needs: [draft, inspect, classify, test]", block)
        self.assertIn("needs.classify.outputs.risk", block)
        self.assertIn("trusted recomputed risk", block)
        self.assertIn("trusted recomputed tree", block)


if __name__ == "__main__":
    unittest.main()
