from __future__ import annotations

import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
CI = REPO / ".github" / "workflows" / "ci.yml"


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
            "conftest\" test spec/conformance/conftest/r0.json",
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


if __name__ == "__main__":
    unittest.main()
