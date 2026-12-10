"""``admission_cli`` must fail closed on malformed lightweight trust anchors.

The product CLI (``src/change_harness/cli/main.py``) already widened its
exception handlers to cover ``TypeError`` / ``AttributeError`` from
``load_live_bindings_lightweight``. ``admission_cli.py`` is the admission-only
entrypoint that the gate pins (see ``scripts/check_trust_policy.py``'s
``GATE_SCRIPT_FILES``), and it was left with the older narrow handlers when the
CLI was split. A malformed lightweight policy therefore still escapes as a
traceback there, before ``--report-out`` is written.

``load_live_bindings_lightweight`` raises TypeError when ``epoch`` is not an
int, and AttributeError when the JSON top level is not an object because it
calls ``policy.get("epoch")``. Both are trust-anchor failures, not bugs in the
caller, so the report must carry them as verification errors.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
sys.path.insert(0, str(REPO / "src"))

from change_harness import admission_cli  # noqa: E402


MALFORMED_POLICIES: dict[str, object] = {
    "epoch_is_string": {"epoch": "7"},
    "epoch_is_bool": {"epoch": True},
    "epoch_missing": {},
    "top_level_list": ["not", "an", "object"],
    "top_level_string": "not-an-object",
}


class AdmissionLiveTrustFailClosedTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def _write_policy(self, document: object) -> Path:
        path = self.directory / "lightweight.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def _args(self, policy: Path) -> argparse.Namespace:
        # Use the real parser so every optional root-approval attribute has
        # its declared default; a hand-built namespace silently omits them.
        return admission_cli.build_parser().parse_args(
            [
                "verify",
                "--bundle", str(self.directory / "bundle.json"),
                "--permit", str(self.directory / "permit.json"),
                "--lightweight-policy", str(policy),
            ]
        )

    def test_malformed_lightweight_shapes_become_verification_errors(self) -> None:
        for shape, document in MALFORMED_POLICIES.items():
            with self.subTest(shape=shape):
                args = self._args(self._write_policy(document))
                bindings, errors = admission_cli._live_trust_bindings(args)
                self.assertIsNone(bindings)
                self.assertEqual(len(errors), 1)
                self.assertIn("live trust anchors unavailable", errors[0])

    def test_valid_lightweight_policy_still_loads(self) -> None:
        args = self._args(self._write_policy({"epoch": 7}))
        bindings, errors = admission_cli._live_trust_bindings(args)
        self.assertEqual(errors, [])
        self.assertEqual(bindings["epoch"], 7)

    def test_root_approval_inputs_degrade_to_no_epoch(self) -> None:
        for shape, document in MALFORMED_POLICIES.items():
            with self.subTest(shape=shape):
                args = self._args(self._write_policy(document))
                result = admission_cli._root_approval_inputs(
                    args, {"risk_class": "C0"}
                )
                self.assertIsInstance(result, dict)

    def test_verify_writes_report_instead_of_raising(self) -> None:
        bundle = self.directory / "bundle.json"
        bundle.write_text("{}", encoding="utf-8")
        permit = self.directory / "permit.json"
        permit.write_text('{"risk_class": "R0"}', encoding="utf-8")
        policy = self._write_policy({"epoch": "7"})
        report_path = self.directory / "report.json"
        captured: dict[str, list[str]] = {}

        def fake_build_report(_bundle, _permit, errors, **_kwargs):
            captured["errors"] = list(errors)
            return {"ok": False, "exit_code": 2, "errors": list(errors)}

        with patch.object(
            admission_cli, "verify_documents", return_value=[]
        ), patch.object(
            admission_cli, "build_report", side_effect=fake_build_report
        ), contextlib.redirect_stdout(io.StringIO()):
            exit_code = admission_cli.main(
                [
                    "verify",
                    "--bundle", str(bundle),
                    "--permit", str(permit),
                    "--lightweight-policy", str(policy),
                    "--report-out", str(report_path),
                ]
            )

        self.assertNotEqual(exit_code, 0)
        self.assertTrue(report_path.is_file())
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertFalse(report["ok"])
        self.assertTrue(
            any("live trust anchors unavailable" in e for e in captured["errors"]),
            "binding failure must reach the report",
        )


if __name__ == "__main__":
    unittest.main()
