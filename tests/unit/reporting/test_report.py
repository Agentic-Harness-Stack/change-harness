from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path

from change_harness.report import build_report, conclusion_for
# `python -m unittest tests.test_<name>` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded
# bootstrap lets the shared `helpers` module resolve in BOTH discovery
# and package-style runs. See #317 for the layering change that would
# remove it entirely.
sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_bundle, make_permit  # noqa: E402

NOW = datetime(2026, 11, 22, tzinfo=UTC)


class ConclusionTests(unittest.TestCase):
    def test_failure(self) -> None:
        self.assertEqual(conclusion_for(errors=["x"], signatures_verified=False, consumed=False), ("FAIL", "failure", 1))

    def test_structural_only_is_incomplete(self) -> None:
        self.assertEqual(
            conclusion_for(errors=[], signatures_verified=False, consumed=False),
            ("INCOMPLETE", "action_required", 3),
        )

    def test_pass_unconsumed_is_action_required(self) -> None:
        self.assertEqual(
            conclusion_for(errors=[], signatures_verified=True, consumed=False),
            ("PASS", "action_required", 4),
        )

    def test_pass_consumed_is_success(self) -> None:
        self.assertEqual(
            conclusion_for(errors=[], signatures_verified=True, consumed=True),
            ("PASS", "success", 0),
        )


class ReportTests(unittest.TestCase):
    def test_report_is_not_merge_authority(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        report = build_report(bundle, permit, [], now=NOW)
        self.assertFalse(report["authorizes_merge"])
        self.assertEqual(report["conclusion"], "action_required")
        self.assertEqual(report["verdict"], "INCOMPLETE")
        self.assertTrue(report["external_id"].startswith("chv1:"))
        self.assertTrue(report["report_digest"].startswith("sha256:"))

    def test_consumed_and_signed_can_succeed(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        report = build_report(
            bundle,
            permit,
            [],
            consumption={"checked": True, "state": "CONSUMED", "consumed": True},
            signatures_verified=True,
            now=NOW,
        )
        self.assertEqual(report["verdict"], "PASS")
        self.assertEqual(report["conclusion"], "success")
        self.assertEqual(report["exit_code"], 0)

    def test_external_id_is_stable(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        first = build_report(bundle, permit, [], now=NOW)
        second = build_report(bundle, permit, [], now=NOW)
        self.assertEqual(first["external_id"], second["external_id"])
        self.assertNotEqual(first["report_id"], second["report_id"])

    def test_external_id_binds_decision_and_adjudicator_identity(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        passing = build_report(
            bundle,
            permit,
            [],
            consumption={"checked": True, "state": "CONSUMED", "consumed": True},
            signatures_verified=True,
            now=NOW,
        )
        self.assertEqual(passing["verdict"], "PASS")
        self.assertEqual(passing["inputs"]["verdict"], "PASS")
        self.assertEqual(passing["inputs"]["app_id"], permit["app_id"])
        self.assertEqual(
            passing["inputs"]["installation_id"],
            permit["installation_id"],
        )
        failing = build_report(
            bundle,
            permit,
            ["policy failed"],
            consumption={"checked": True, "state": "CONSUMED", "consumed": True},
            signatures_verified=True,
            now=NOW,
        )
        self.assertEqual(failing["verdict"], "FAIL")
        self.assertNotEqual(failing["external_id"], passing["external_id"])
        other_identity = dict(permit)
        other_identity["app_id"] = int(permit["app_id"]) + 1
        moved = build_report(
            bundle,
            other_identity,
            [],
            consumption={"checked": True, "state": "CONSUMED", "consumed": True},
            signatures_verified=True,
            now=NOW,
        )
        self.assertNotEqual(moved["external_id"], passing["external_id"])


if __name__ == "__main__":
    unittest.main()
