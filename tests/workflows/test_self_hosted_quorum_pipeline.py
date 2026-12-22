"""Self-hosted reviewer evidence -> verdict artifact collection contracts."""

from __future__ import annotations

import re
import unittest

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

REPO = repo_root()
REVIEWER = REPO / ".github" / "workflows" / "reviewer-evidence.yml"
VERDICT = REPO / ".github" / "workflows" / "verdict.yml"
ENFORCE = REPO / ".github" / "workflows" / "change-harness-enforce.yml"
SEATS = ("primary_reviewer", "adversarial_reviewer", "contracts_reviewer")


class SelfHostedReviewerWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = REVIEWER.read_text(encoding="utf-8")
        self.yaml = yaml.safe_load(self.text) if yaml is not None else None

    def test_same_repo_non_draft_pull_request_contract(self) -> None:
        self.assertIn("name: reviewer-evidence", self.text)
        self.assertNotIn("pull_request_target", self.text)
        self.assertIn("github.event.pull_request.draft == false", self.text)
        self.assertIn("github.event.pull_request.head.repo.fork == false", self.text)
        self.assertIn("github.event.pull_request.head.repo.full_name == github.repository", self.text)
        self.assertIn("vars.CHANGE_HARNESS_SEAT_REGISTRY != ''", self.text)
        if self.yaml is not None:
            on_section = self.yaml.get("on", self.yaml.get(True))
            self.assertEqual(set(on_section), {"pull_request"})
            self.assertEqual(self.yaml["permissions"], {"contents": "read"})
            prepare = self.yaml["jobs"]["prepare"]
            self.assertIn("github.event.pull_request.draft == false", prepare["if"])

    def test_runs_all_three_seats_with_environment_and_uploads_artifacts(self) -> None:
        self.assertEqual(self.text.count("ch reviewer run"), len(SEATS))
        for seat in SEATS:
            self.assertIn(f"--seat {seat}", self.text)
            self.assertIn(f"name: reviewer-evidence-{seat}", self.text)
        if self.yaml is not None:
            for job in SEATS:
                self.assertEqual(self.yaml["jobs"][job]["environment"], "reviewer-attestations")
        self.assertIn("--timeout 540", self.text)
        self.assertIn("--attempt-timeout 180", self.text)
        self.assertIn("--retries 2", self.text)

    def test_uses_trusted_base_checkout_tooling_not_pr_code(self) -> None:
        self.assertIn("ref: ${{ github.event.pull_request.base.sha }}", self.text)
        self.assertNotIn("ref: ${{ github.event.pull_request.head.sha }}", self.text)
        self.assertIn('pip install --no-deps --disable-pip-version-check -e "$GITHUB_WORKSPACE/consumer"', self.text)
        self.assertNotIn("CHANGE_HARNESS_REF", self.text)
        self.assertNotIn("CHANGE_HARNESS_REPO", self.text)
        self.assertNotIn("path: consumer/scripts", self.text)

    def test_policy_path_defaults_to_self_hosted_policy_and_actions_pinned(self) -> None:
        self.assertIn("policies/change-harness.policy.json", self.text)
        for spec in re.findall(r"^\s*-?\s*uses:\s*([^\s#]+)", self.text, flags=re.MULTILINE):
            self.assertRegex(spec.rsplit("@", 1)[-1], r"^[0-9a-f]{40}$")


class VerdictQuorumPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.verdict = VERDICT.read_text(encoding="utf-8")
        self.enforce = ENFORCE.read_text(encoding="utf-8")

    def test_verdict_collects_artifacts_before_quorum_and_prefers_them(self) -> None:
        collect = self.verdict.index("name: Download reviewer attestations for the PR head")
        quorum = self.verdict.index("name: Resolve admission quorum inputs")
        self.assertLess(collect, quorum)
        step = self.verdict[collect:quorum]
        self.assertIn("needs.test.outputs.risk == 'R1'", step)
        self.assertIn("needs.test.outputs.risk == 'R2'", step)
        self.assertIn("needs.test.outputs.risk == 'R3'", step)
        self.assertIn("scripts/ops/collect_reviewer_attestations.py", step)
        self.assertIn('--head-sha "$PR_HEAD_SHA"', step)
        self.assertNotIn("--allow-missing", step)
        quorum_block = self.verdict[quorum : quorum + 7000]
        self.assertIn('ATTESTATIONS="$RUNNER_TEMP/reviewer-attestations.json"', quorum_block)
        self.assertLess(
            quorum_block.index('ATTESTATIONS="$RUNNER_TEMP/reviewer-attestations.json"'),
            quorum_block.index('require CHANGE_HARNESS_ATTESTATIONS'),
        )

    def test_reusable_enforce_uses_shared_collector_with_legacy_missing_mode(self) -> None:
        self.assertIn(
            ".change-harness-runtime/scripts/ops/collect_reviewer_attestations.py",
            self.enforce,
        )
        self.assertIn("--allow-missing", self.enforce)
        self.assertNotIn("gh run download", self.enforce)
        self.assertIn("reviewer attestations collected", self.enforce)
        self.assertIn("reviewer-findings.json", self.enforce)

    def test_workflow_still_uses_pinned_checkout_and_no_write_token_in_review_jobs(self) -> None:
        if yaml is None:
            self.skipTest("PyYAML is not installed")
        doc = yaml.safe_load(REVIEWER.read_text(encoding="utf-8"))
        for seat in SEATS:
            rendered = str(doc["jobs"][seat])
            self.assertNotIn("contents: write", rendered)
            self.assertNotIn("pull-requests: write", rendered)
            self.assertNotIn("checks: write", rendered)
            self.assertNotIn("pull_request.head", rendered)


if __name__ == "__main__":
    unittest.main()
