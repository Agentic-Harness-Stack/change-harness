from __future__ import annotations

import unittest
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
CI = REPO / ".github" / "workflows" / "ci.yml"
ADMISSION_WORKFLOWS = {
    "verdict": REPO / ".github" / "workflows" / "verdict.yml",
    "enforce": REPO / ".github" / "workflows" / "change-harness-enforce.yml",
}
ADMISSION_STEP = "- name: Resolve admission quorum inputs"
ADMISSION_STEP_END = "- name: Recompute trusted evidence"


def admission_step(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.index(ADMISSION_STEP)
    end = text.index(ADMISSION_STEP_END, start)
    return text[start:end]


class WorkflowSecurityStepsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ci = CI.read_text(encoding="utf-8")

    def test_actionlint_is_pinned(self) -> None:
        self.assertIn("actionlint_1.7.12_linux_amd64.tar.gz", self.ci)
        self.assertIn(
            "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8",
            self.ci,
        )
        self.assertIn("-ignore 'property \"workflow_(sha|repository)\" is not defined'", self.ci)

    def test_gitleaks_is_pinned(self) -> None:
        self.assertIn("gitleaks_8.30.1_linux_x64.tar.gz", self.ci)
        self.assertIn(
            "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb",
            self.ci,
        )
        self.assertIn("--config .gitleaks.toml", self.ci)

    def test_zizmor_is_advisory_and_binary_pinned(self) -> None:
        self.assertIn("zizmor-x86_64-unknown-linux-gnu.tar.gz", self.ci)
        self.assertIn(
            "3e6a301c7a820a2501915f5a9de8c0486da82bdec7965f068477538a98743d43",
            self.ci,
        )
        self.assertIn("--min-severity high", self.ci)
        self.assertIn("zizmor.sarif", self.ci)

    def test_policy_and_supply_chain_checks_are_wired(self) -> None:
        for token in (
            "integration_readiness.py --root . --fail-on-workflow",
            "tools/opa_shadow.py",
            "opa\" test policies/parity",
            "regal\" lint policies/parity",
            "conftest\" test spec/admission/conformance/policy/conftest/r0.json",
            "tools/supply_chain_audit.py",
        ):
            self.assertIn(token, self.ci)


class AttestationStepTests(unittest.TestCase):
    def test_pr_job_never_gets_attestation_write(self) -> None:
        text = CI.read_text(encoding="utf-8")
        self.assertNotIn("id-token: write", text)
        self.assertNotIn("attestations: write", text)
        self.assertNotIn("attest-sbom", text)


class HardenRunnerTests(unittest.TestCase):
    def test_harden_runner_is_deferred_due_to_org_action_policy(self) -> None:
        text = CI.read_text(encoding="utf-8")
        self.assertNotIn("step-security/harden-runner", text)


class AdmissionAuthorTests(unittest.TestCase):
    def test_admission_steps_pass_author_and_ttl(self) -> None:
        for name, path in ADMISSION_WORKFLOWS.items():
            step = admission_step(path)
            with self.subTest(workflow=name):
                self.assertIn("GH_TOKEN: ${{ github.token }}", step)
                self.assertIn('AUTHOR_ARGS=(--author "github:$AUTHOR_LOGIN")', step)
                self.assertIn('AUTHOR_ALIAS=$(PYTHONPATH="$HARNESS/src" python3 -c', step)
                self.assertIn('AUTHOR_ARGS+=(--author "$AUTHOR_ALIAS")', step)
                self.assertIn('"${AUTHOR_ARGS[@]}" \\', step)
                self.assertIn("--max-attestation-ttl-seconds 86400 \\", step)

    def test_admission_steps_resolve_author_from_the_live_pr(self) -> None:
        for name, path in ADMISSION_WORKFLOWS.items():
            step = admission_step(path)
            with self.subTest(workflow=name):
                self.assertIn(
                    'AUTHOR_LOGIN=$(gh api "repos/$GITHUB_REPOSITORY/pulls/$PR_NUMBER" '
                    "--jq .user.login)",
                    step,
                )

    def test_admission_steps_fail_closed_when_author_is_missing(self) -> None:
        for name, path in ADMISSION_WORKFLOWS.items():
            step = admission_step(path)
            with self.subTest(workflow=name):
                self.assertRegex(
                    step,
                    r'if \[ -z "\$AUTHOR_LOGIN" \]; then\s+'
                    r'echo "[^"]*; refusing" >&2\s+exit 1\s+fi',
                )
                self.assertIn("cannot resolve the author of PR $PR_NUMBER; refusing", step)


if __name__ == "__main__":
    unittest.main()
