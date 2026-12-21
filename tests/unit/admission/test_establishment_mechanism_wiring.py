"""ADR 0033: the CLI passes the mechanism directory and deployment identity.

The verifier cannot read the record unless the gate tells it where the executing
checkout is, and cannot compare the record's slug unless it is told the
deployment's own resolved name. Both are CLI-to-verifier plumbing; a wiring
test, not a behaviour test, so it asserts exactly the three keys and nothing
more.

``establishments`` is the fourth credential of ADR 0033 and costs no other path
anything: when the gate supplies none of these, ``_attested_admission`` refuses
an attested establishment and no other classification is touched.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import argparse
import os
import sys
import unittest
from pathlib import Path

REPO = repo_root()
sys.path.insert(0, str(REPO / "src"))

from change_harness import cli  # noqa: E402


def _namespace(**over: object) -> argparse.Namespace:
    base = dict(
        root_approval=None,
        root_approval_bundle=None,
        base_tree=None,
        root_key_id=None,
        root_public_key=None,
        root_public_key_digest=None,
        root_approval_paths=[],
        root_approval_pr=None,
        root_approval_policy=None,
        root_approval_schema=None,
        lightweight_policy=None,
        gates=Path("root/gates.lock"),
        head_tree=None,
        establishment_owner=None,
        cosign="cosign",
        repository="LegacyPilot/LegacyPilot",
        establishment_deployment="zeren",
        mechanism_dir=Path("/tmp/action"),
    )
    base.update(over)
    return cli.argparse.Namespace(**base)


def _inputs(**over: object) -> dict:
    return cli._root_approval_inputs(_namespace(**over), {"risk_class": "C0"})


class MechanismWiringTests(unittest.TestCase):
    def test_explicit_mechanism_dir_reaches_the_verifier(self) -> None:
        self.assertEqual(_inputs()["establishment_mechanism_dir"], Path("/tmp/action"))

    def test_absent_mechanism_dir_falls_back_to_the_runner_variable(self) -> None:
        previous = os.environ.pop("GITHUB_ACTION_PATH", None)
        try:
            self.assertIsNone(_inputs(mechanism_dir=None)["establishment_mechanism_dir"])
            os.environ["GITHUB_ACTION_PATH"] = "/tmp/from-runner"
            self.assertEqual(
                _inputs(mechanism_dir=None)["establishment_mechanism_dir"],
                Path("/tmp/from-runner"))
        finally:
            os.environ.pop("GITHUB_ACTION_PATH", None)
            if previous is not None:
                os.environ["GITHUB_ACTION_PATH"] = previous

    def test_repository_and_deployment_are_passed_through(self) -> None:
        inputs = _inputs()
        self.assertEqual(inputs["establishment_repository"], "LegacyPilot/LegacyPilot")
        self.assertEqual(inputs["establishment_deployment"], "zeren")

    def test_a_namespace_without_the_new_options_still_works(self) -> None:
        """Older callers (and every non-attested path) must not see a change."""

        previous = os.environ.pop("GITHUB_ACTION_PATH", None)
        try:
            namespace = _namespace()
            del namespace.mechanism_dir
            del namespace.repository
            del namespace.establishment_deployment
            inputs = cli._root_approval_inputs(namespace, {"risk_class": "C0"})
        finally:
            if previous is not None:
                os.environ["GITHUB_ACTION_PATH"] = previous
        self.assertIsNone(inputs["establishment_mechanism_dir"])
        self.assertIsNone(inputs["establishment_repository"])
        self.assertIsNone(inputs["establishment_deployment"])


if __name__ == "__main__":
    unittest.main()
