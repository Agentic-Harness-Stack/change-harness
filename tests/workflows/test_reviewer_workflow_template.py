"""Contract tests for the GitHub Actions cloud reviewer workflow template."""

from __future__ import annotations

import re
import unittest

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

try:
    import yaml
except ImportError:  # pragma: no cover - test extras install PyYAML
    yaml = None

REPO = repo_root()
TEMPLATE = REPO / "templates" / "hosts" / "reviewers" / "github-reviewer.yml"
README = REPO / "templates" / "hosts" / "reviewers" / "README.md"
RUNBOOK = REPO / "docs" / "operations" / "r1" / "reviewer-runner.md"
SEATS = ("primary_reviewer", "adversarial_reviewer", "contracts_reviewer")
PINNED_SHA = re.compile(r"^[0-9a-f]{40}$")


class ReviewerWorkflowTemplateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = TEMPLATE.read_text(encoding="utf-8")

    def test_same_repository_pull_request_only(self) -> None:
        self.assertNotIn("pull_request_target", self.text)
        self.assertIn("on:\n  pull_request:\n", self.text)
        self.assertIn(
            "github.event.pull_request.head.repo.full_name == github.repository",
            self.text,
        )
        self.assertIn("github.event.pull_request.head.repo.fork == false", self.text)
        self.assertIn("github.event.pull_request.draft == false", self.text)
        if yaml is not None:
            document = yaml.safe_load(self.text)
            on_section = document.get("on", document.get(True))
            self.assertIsInstance(on_section, dict)
            self.assertEqual(set(on_section), {"pull_request"})
            prepare = document["jobs"]["prepare"]
            self.assertIn("github.event.pull_request.head.repo.full_name", prepare["if"])
            self.assertIn("github.repository", prepare["if"])

    def test_ubuntu_runner_and_minimal_permissions(self) -> None:
        self.assertIn("runs-on: ubuntu-latest", self.text)
        self.assertIn("permissions:\n  contents: read", self.text)
        self.assertNotIn("contents: write", self.text)
        self.assertNotIn("pull-requests: write", self.text)
        self.assertNotIn("id-token: write", self.text)
        self.assertNotIn("actions: write", self.text)
        self.assertNotIn("pull-requests: write", self.text)
        self.assertNotIn("packages: write", self.text)
        if yaml is not None:
            document = yaml.safe_load(self.text)
            self.assertEqual(document["permissions"], {"contents": "read"})
            for name, job in document["jobs"].items():
                with self.subTest(job=name):
                    self.assertEqual(job["runs-on"], "ubuntu-latest")
                    if name == "prepare":
                        self.assertNotIn("environment", job)
                    else:
                        self.assertEqual(job["environment"], "reviewer-attestations")

    def test_checkout_base_only_and_fetch_diff_without_executing_pr_code(self) -> None:
        self.assertIn(
            "ref: ${{ github.event.pull_request.base.sha }}",
            self.text,
        )
        self.assertNotIn(
            "ref: ${{ github.event.pull_request.head.sha }}",
            self.text,
        )
        self.assertIn('git -C "$CONSUMER" fetch --no-tags origin "$HEAD_SHA"', self.text)
        self.assertIn(
            "scripts/reviewer_diff.py", self.text
        )
        self.assertIn('--out "$RUNNER_TEMP/review-request/change.diff"', self.text)
        self.assertNotIn("diff --no-ext-diff --no-textconv --binary", self.text)
        self.assertIn('rev-parse "$HEAD_SHA^{tree}"', self.text)
        self.assertGreaterEqual(
            self.text.count("persist-credentials: false"),
            self.text.count("actions/checkout@"),
        )
        if yaml is not None:
            document = yaml.safe_load(self.text)
            for job_name, job in document["jobs"].items():
                for step in job.get("steps", []):
                    uses = step.get("uses", "")
                    if not uses.startswith("actions/checkout@"):
                        continue
                    with self.subTest(job=job_name, uses=uses):
                        if "repository" in step["with"]:
                            self.assertEqual(
                                step["with"].get("ref"),
                                "${{ vars.CHANGE_HARNESS_REF }}",
                            )
                        else:
                            self.assertEqual(
                                step["with"]["ref"],
                                "${{ github.event.pull_request.base.sha }}",
                            )
                        self.assertFalse(step["with"].get("persist-credentials", True))

    def test_all_actions_are_sha_pinned(self) -> None:
        uses = re.findall(r"^\s*-?\s*uses:\s*([^\s#]+)", self.text, flags=re.MULTILINE)
        self.assertTrue(uses)
        for spec in uses:
            with self.subTest(uses=spec):
                self.assertIn("@", spec)
                ref = spec.rsplit("@", 1)[1]
                self.assertRegex(ref, PINNED_SHA)

    def test_invokes_runner_and_uploads_signed_evidence(self) -> None:
        self.assertEqual(self.text.count("ch reviewer run"), len(SEATS))
        for seat in SEATS:
            self.assertIn(f"--seat {seat}", self.text)
        self.assertIn('--request "$RUNNER_TEMP/review-request/request.json"', self.text)
        self.assertIn('--diff "$RUNNER_TEMP/review-request/change.diff"', self.text)
        self.assertIn('--output-dir "$RUNNER_TEMP/reviewer-output"', self.text)
        self.assertIn("--provider \"$REVIEWER_PROVIDER\"", self.text)
        self.assertEqual(self.text.count("--signing-backend node"), len(SEATS))
        self.assertNotIn("path: ${{ runner.temp }}/change-harness-tools", self.text)
        self.assertIn("name: reviewer-request", self.text)
        self.assertIn("actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9", self.text)
        self.assertIn("actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333", self.text)
        self.assertIn("${{ runner.temp }}/reviewer-output/findings.json", self.text)
        self.assertIn("${{ runner.temp }}/reviewer-output/attestation.json", self.text)
        for seat in SEATS:
            self.assertIn(f"name: reviewer-evidence-{seat}", self.text)

    def test_surfaces_reviewer_verdict_and_findings(self) -> None:
        self.assertEqual(self.text.count("name: Surface reviewer verdict and findings"), len(SEATS))
        self.assertEqual(self.text.count("::warning title=Reviewer"), len(SEATS) * 3)
        self.assertIn("::warning title=Reviewer produced no findings", self.text)
        self.assertIn("Signed reviewer verdict is REJECT", self.text)
        self.assertIn('"- [\\(.severity // "info")]', self.text)
        self.assertNotIn('"- [${.severity', self.text)
        self.assertIn("::warning title=Reviewer findings summary failed", self.text)

    def test_prepare_binds_evidence_bundle_digest_via_subject_evidence(self) -> None:
        self.assertIn('scripts/subject_evidence.py', self.text)
        self.assertIn('--baseline merge-base', self.text)
        self.assertIn('--reviewer-binding-out "$RUNNER_TEMP/reviewer-binding.json"', self.text)
        self.assertIn('--binding-repo "$REPO"', self.text)
        self.assertIn('--binding-change-id "$PR_NUMBER"', self.text)
        self.assertIn('--binding-base-sha "$BASE_SHA"', self.text)
        self.assertIn('--binding-head-sha "$HEAD_SHA"', self.text)
        self.assertIn(
            '"evidence_bundle_digest": binding["evidence_bundle_digest"]',
            self.text,
        )

    def test_uploads_normalized_flat_attestations(self) -> None:
        self.assertEqual(self.text.count("name: Normalize signed reviewer evidence"), len(SEATS))
        self.assertEqual(
            self.text.count('payload["signature"] = signature.get("sig", "")'), len(SEATS)
        )
        self.assertEqual(
            self.text.count('payload["key_id"] = signature["keyid"]'), len(SEATS)
        )
        self.assertIn(
            'json.dumps(document, sort_keys=True, indent=2)',
            self.text,
        )

    def test_prepare_uses_canonical_policy_digest(self) -> None:
        self.assertIn("from change_harness.policy import load_policy", self.text)
        self.assertIn("from change_harness.verification.verify import digest", self.text)
        self.assertNotIn('sha256:$(sha256sum "$CONSUMER/$POLICY_PATH"', self.text)

    def test_runner_uses_bounded_retries_and_per_attempt_timeout(self) -> None:
        self.assertEqual(self.text.count('--timeout "$REVIEWER_TIMEOUT"'), len(SEATS))
        self.assertEqual(
            self.text.count('--attempt-timeout "$REVIEWER_ATTEMPT_TIMEOUT"'), len(SEATS)
        )
        self.assertEqual(self.text.count('--retries "$REVIEWER_RETRIES"'), len(SEATS))
        self.assertEqual(
            self.text.count('--retry-delay "$REVIEWER_RETRY_DELAY"'), len(SEATS)
        )
        self.assertEqual(self.text.count('MODEL_ARGS+=(--model "$REVIEWER_MODEL")'), len(SEATS))
        self.assertEqual(
            self.text.count(
                'FALLBACK_MODEL_ARGS+=(--fallback-model "$REVIEWER_FALLBACK_MODEL")'
            ),
            len(SEATS),
        )
        self.assertEqual(self.text.count("    timeout-minutes: 15"), len(SEATS))
        self.assertEqual(
            self.text.count("name: Upload reviewer attempt diagnostics"), len(SEATS)
        )
        self.assertEqual(
            self.text.count("name: reviewer-attempts-"), len(SEATS)
        )
        for suffix in ("PRIMARY", "ADVERSARIAL", "CONTRACTS"):
            with self.subTest(seat=suffix):
                self.assertIn(
                    f"REVIEWER_TIMEOUT: ${{{{ vars.CHANGE_HARNESS_REVIEWER_TIMEOUT_{suffix} || '540' }}}}",
                    self.text,
                )
                self.assertIn(
                    f"REVIEWER_ATTEMPT_TIMEOUT: ${{{{ vars.CHANGE_HARNESS_REVIEWER_ATTEMPT_TIMEOUT_{suffix} || '180' }}}}",
                    self.text,
                )
                self.assertIn(
                    f"REVIEWER_RETRIES: ${{{{ vars.CHANGE_HARNESS_REVIEWER_RETRIES_{suffix} || '2' }}}}",
                    self.text,
                )
                self.assertIn(
                    f"REVIEWER_RETRY_DELAY: ${{{{ vars.CHANGE_HARNESS_REVIEWER_RETRY_DELAY_{suffix} || '5' }}}}",
                    self.text,
                )
                self.assertIn(
                    f"REVIEWER_MODEL: ${{{{ vars.CHANGE_HARNESS_REVIEWER_MODEL_{suffix} || '' }}}}",
                    self.text,
                )
                self.assertIn(
                    f"REVIEWER_FALLBACK_MODEL: ${{{{ vars.CHANGE_HARNESS_REVIEWER_FALLBACK_MODEL_{suffix} || '' }}}}",
                    self.text,
                )

    def test_environment_secret_references(self) -> None:
        self.assertIn("environment: reviewer-attestations", self.text)
        for seat in SEATS:
            name = f"CHANGE_HARNESS_REVIEWER_{seat.upper()}_PRIVATE_KEY"
            with self.subTest(secret=name):
                self.assertIn(f"{name}: ${{{{ secrets.{name} }}}}", self.text)
        self.assertIn(
            "CHANGE_HARNESS_KILO_API_KEY: ${{ secrets.CHANGE_HARNESS_KILO_API_KEY }}",
            self.text,
        )
        self.assertIn(
            "CHANGE_HARNESS_WORKBUDDY_API_KEY: ${{ secrets.CHANGE_HARNESS_WORKBUDDY_API_KEY }}",
            self.text,
        )
        # Every environment-secret reference must be one of the documented
        # reviewer/provider keys, and must be sourced from secrets (never vars).
        secret_refs = set(re.findall(r"secrets\.([A-Za-z0-9_]+)", self.text))
        allowed = {
            f"CHANGE_HARNESS_REVIEWER_{seat.upper()}_PRIVATE_KEY" for seat in SEATS
        }
        allowed.update(
            f"CHANGE_HARNESS_REVIEWER_{seat.upper()}_PRIVATE_KEY_PASSWORD"
            for seat in SEATS
        )
        allowed.update(
            {
                "CHANGE_HARNESS_KILO_API_KEY",
                "CHANGE_HARNESS_WORKBUDDY_API_KEY",
                "CHANGE_HARNESS_COZE_API_KEY",
            }
        )
        self.assertTrue(secret_refs)
        self.assertEqual(secret_refs - allowed, set())

    def test_workbuddy_code_cli_provider_is_pinned_and_mapped(self) -> None:
        self.assertIn("CHANGE_HARNESS_REVIEWER_PROVIDER_PRIMARY || 'workbuddy-code-cli'", self.text)
        self.assertIn("@tencent-ai/codebuddy-code@2.191.3", self.text)
        self.assertIn(
            "actions/setup-node@8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce",
            self.text,
        )
        self.assertIn("CODEBUDDY_INTERNET_ENVIRONMENT: internal", self.text)
        self.assertIn(
            "CODEBUDDY_API_KEY: ${{ secrets.CHANGE_HARNESS_WORKBUDDY_API_KEY }}",
            self.text,
        )
        self.assertIn("codebuddy --version", self.text)
        if yaml is not None:
            primary = yaml.safe_load(self.text)["jobs"]["primary_reviewer"]
            self.assertIn(
                "workbuddy-code-cli",
                primary["env"]["REVIEWER_PROVIDER"],
            )
            steps = "\n".join(str(step) for step in primary["steps"])
            self.assertIn("@tencent-ai/codebuddy-code@2.191.3", steps)
            self.assertNotIn("WORKBUDDY_ENTERPRISE_ID", steps)
            self.assertNotIn("WORKBUDDY_AGENT_ID", steps)

    def test_template_docs_list_required_secrets_and_fail_closed_providers(self) -> None:
        readme = README.read_text(encoding="utf-8")
        for token in (
            "CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY",
            "CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY_PASSWORD",
            "CHANGE_HARNESS_KILO_API_KEY",
            "CHANGE_HARNESS_WORKBUDDY_API_KEY",
            "workbuddy",
            "workbuddy-code-cli",
            "kilo-cloud",
            "@tencent-ai/codebuddy-code@2.191.3",
            "CODEBUDDY_API_KEY",
            "CODEBUDDY_INTERNET_ENVIRONMENT",
            "-y",
        ):
            self.assertIn(token, readme)
        runbook = RUNBOOK.read_text(encoding="utf-8")
        for token in (
            "ch reviewer run",
            "CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY",
            "CHANGE_HARNESS_KILO_API_KEY",
            "CHANGE_HARNESS_WORKBUDDY_API_KEY",
            "workbuddy-code-cli",
            "@tencent-ai/codebuddy-code@2.191.3",
            "CODEBUDDY_API_KEY",
            "CODEBUDDY_INTERNET_ENVIRONMENT=internal",
            "kilo cloud start",
            "kilo cloud result",
            "fail closed",
            "pull_request_target",
        ):
            self.assertIn(token, runbook)

    def test_secrets_jobs_do_not_reference_pr_head_or_run_pr_code(self) -> None:
        if yaml is None:
            self.skipTest("PyYAML is not installed")
        document = yaml.safe_load(self.text)
        for name, job in document["jobs"].items():
            if "environment" not in job:
                continue
            with self.subTest(job=name):
                rendered = str(job)
                self.assertNotIn("pull_request.head", rendered)
                for step in job.get("steps", []):
                    run = str(step.get("run", ""))
                    self.assertNotIn("consumer/scripts", run)
                    self.assertNotIn("git -C \"$CONSUMER\"", run)
                self.assertNotIn("pull_request_target", rendered)


if __name__ == "__main__":
    unittest.main()
