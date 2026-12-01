"""The App private key must never travel through workflow inputs.

A private key passed as a reusable-workflow ``input`` is visible to any step in the
caller's job, including workflow code from a pull request branch. ``workflow_call`` has a
dedicated ``secrets:`` block for exactly this reason.

This guards the specific regression: an earlier revision declared
``onboard_app_private_key`` as an input and used it in six places (one job in
``change-harness-pr``, four in ``change-harness-enforce``, one in
``change-harness-verify``), which would hand read access to the private harness to any
collaborator who could open a pull request.
"""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

WORKFLOWS = (
    "change-harness-pr.yml",
    "change-harness-enforce.yml",
    "change-harness-verify.yml",
)

ROOT = Path(__file__).resolve().parents[1]
APP_TOKEN_ACTION = "create-github-app-token"


def _load(name: str) -> dict:
    return yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(
        encoding="utf-8"))


def _workflow_call(doc: dict) -> dict:
    on_block = doc.get(True) if True in doc else doc.get("on")
    return (on_block or {}).get("workflow_call", {})


class AppCredentialIsASecretTests(unittest.TestCase):
    def test_private_key_is_never_an_input(self) -> None:
        for name in WORKFLOWS:
            with self.subTest(workflow=name):
                inputs = _workflow_call(_load(name)).get("inputs") or {}
                leaks = [key for key in inputs if "app_private_key" in key
                         or "app_id" in key]
                self.assertEqual(
                    leaks, [],
                    f"{name} exposes App credentials as inputs: {leaks}")

    def test_private_key_is_declared_as_a_secret(self) -> None:
        for name in WORKFLOWS:
            with self.subTest(workflow=name):
                secrets = _workflow_call(_load(name)).get("secrets") or {}
                self.assertIn("onboard_app_private_key", secrets)
                self.assertIn("onboard_app_id", secrets)

    def test_every_minting_step_reads_the_key_from_secrets(self) -> None:
        found = 0
        for name in WORKFLOWS:
            doc = _load(name)
            for job_name, job in doc.get("jobs", {}).items():
                for step in job.get("steps") or []:
                    if not isinstance(step, dict):
                        continue
                    if APP_TOKEN_ACTION not in str(step.get("uses", "")):
                        continue
                    found += 1
                    with self.subTest(workflow=name, job=job_name):
                        with_block = step.get("with") or {}
                        self.assertNotIn(
                            "inputs.", str(with_block.get("private-key", "")),
                            f"{name}/{job_name} reads the key from inputs")
                        self.assertNotIn(
                            "inputs.", str(with_block.get("app-id", "")),
                            f"{name}/{job_name} reads app-id from inputs")
        # Guard against the loop silently finding nothing.
        self.assertGreaterEqual(found, 6)

    def test_minting_is_not_attempted_for_pull_request_events(self) -> None:
        for name in WORKFLOWS:
            doc = _load(name)
            for job_name, job in doc.get("jobs", {}).items():
                for step in job.get("steps") or []:
                    if not isinstance(step, dict):
                        continue
                    if APP_TOKEN_ACTION not in str(step.get("uses", "")):
                        continue
                    with self.subTest(workflow=name, job=job_name):
                        self.assertIn(
                            "pull_request", str(step.get("if", "")),
                            f"{name}/{job_name} mints a token on pull_request")

    def test_no_workflow_still_references_the_removed_inputs(self) -> None:
        for name in WORKFLOWS:
            text = (ROOT / ".github" / "workflows" / name).read_text(
                encoding="utf-8")
            with self.subTest(workflow=name):
                self.assertNotIn("inputs.onboard_app_private_key", text)
                self.assertNotIn("inputs.onboard_app_id", text)


if __name__ == "__main__":
    unittest.main()
