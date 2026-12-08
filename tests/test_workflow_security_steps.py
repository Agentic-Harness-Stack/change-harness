from __future__ import annotations

import unittest
from pathlib import Path

import yaml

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

    def test_zizmor_is_advisory_and_version_pinned(self) -> None:
        self.assertIn(
            "zizmorcore/zizmor-action@bd12b495c90993a4301c73398142281a61499af3",
            self.ci,
        )
        self.assertIn("version: 1.33.1", self.ci)
        self.assertIn("advanced-security: false", self.ci)
        self.assertIn("min-severity: high", self.ci)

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
    def test_attestation_is_main_only_and_pinned(self) -> None:
        document = yaml.safe_load(CI.read_text(encoding="utf-8"))
        review = document["jobs"]["review-security"]
        self.assertNotIn("id-token", review.get("permissions", {}))
        self.assertNotIn("attestations", review.get("permissions", {}))
        attest = document["jobs"]["attest-sbom"]
        self.assertEqual(attest["permissions"]["id-token"], "write")
        self.assertEqual(attest["permissions"]["attestations"], "write")
        self.assertIn("github.event_name == 'push'", attest["if"])
        self.assertIn("review-security", attest["needs"])
        text = CI.read_text(encoding="utf-8")
        self.assertIn(
            "actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8",
            text,
        )


class HardenRunnerTests(unittest.TestCase):
    def test_harden_runner_is_pinned_and_audit_only(self) -> None:
        text = CI.read_text(encoding="utf-8")
        self.assertIn(
            "step-security/harden-runner@a0aec960f8e7f7f2a0335a089fb53d28a4bedeab",
            text,
        )
        self.assertIn("egress-policy: audit", text)
        self.assertIn("disable-sudo: true", text)


if __name__ == "__main__":
    unittest.main()
