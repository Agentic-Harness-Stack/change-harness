"""Contract tests for the local v0.2 release acceptance matrix.

The harness must stay useful without credentials: every local fixture runs
offline, live gates stay blocked, and a missing supplied artifact manifest is a
failure rather than a silent skip.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import copy
import importlib.util
import io
import json
import re
import socket
import sys
import tempfile
import urllib.request
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

REPO = repo_root()
TOOL = REPO / "tools" / "v02_release_acceptance.py"
DOC = REPO / "docs" / "operations" / "v0.2-release-acceptance.md"
SECRET_MARKERS = (
    "-----BEGIN",
    "PRIVATE KEY",
    "OPENSSH PRIVATE",
    "SSH-RSA ",
    "SSH-ED25519 ",
    "GHP_",
    "GHO_",
    "GHS_",
    "GITHUB_PAT_",
    "XOXB-",
    "XOXP-",
    "AKIA",
    "REPLACE_WITH",
)
ABSOLUTE_MARKERS = (
    "/tmp/",
    "/var/folders/",
    "/private/var/",
    "/home/",
    "/users/",
    "appdata\\",
    "file://",
)
EXTERNAL_IDS = {
    "live_github_r0_r1_r2_canaries",
    "live_c0_root_approval",
    "live_remote_ui_oauth",
    "live_ruleset_apply",
    "live_publisher_merger_host",
    "live_release_signing",
}


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def iter_strings(value: Any):
    if isinstance(value, str):
        yield value
        return
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from iter_strings(item)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            yield from iter_strings(item)


class V02ReleaseAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.module = load_module("v02_release_acceptance_under_test", TOOL)
        cls.report = cls.module.run_acceptance(include_upgrade_drill=False)

    def check(self, report: dict[str, Any], check_id: str) -> dict[str, Any]:
        return next(
            check for check in report["checks"] if check["id"] == check_id
        )

    def test_local_matrix_passes_and_live_gates_are_blocked(self) -> None:
        report = self.report
        self.assertTrue(report["ok"])
        self.assertEqual(report["result"], "passed")
        self.assertFalse(report["release_ready"])
        self.assertFalse(report["network"])
        self.assertFalse(report["secrets"])
        self.assertFalse(report["live_writes"])
        self.assertFalse(report["private_keys"])
        self.assertEqual(report["summary"]["failed"], 0)
        self.assertEqual(report["summary"]["blocked"], len(EXTERNAL_IDS))
        for check_id in (
            "policy_overlay_r2",
            "reviewer_plan_quorum",
            "c0_grant_positive_negative",
            "publication_merger_fail_closed",
            "docs_pins_trust",
        ):
            with self.subTest(check=check_id):
                self.assertEqual(self.check(report, check_id)["status"], "pass")
        upgrade = self.check(report, "upgrade_drill_local")
        self.assertEqual(upgrade["status"], "skipped")
        self.assertFalse(upgrade["required"])
        self.assertIn("disabled", upgrade["reasons"][0])
        manifest = self.check(report, "artifact_manifest")
        self.assertEqual(manifest["status"], "skipped")
        self.assertFalse(manifest["required"])
        for check_id in EXTERNAL_IDS:
            with self.subTest(external=check_id):
                check = self.check(report, check_id)
                self.assertEqual(check["status"], "blocked")
                self.assertIsNone(check["ok"])
                self.assertFalse(check["required"])
                self.assertTrue(check["evidence"]["live_external"])
        self.assertEqual(
            set(report["release_blockers"]),
            EXTERNAL_IDS | {"upgrade_drill_local", "artifact_manifest"},
        )

    def test_checks_carry_status_reasons_and_digests(self) -> None:
        ids = [check["id"] for check in self.report["checks"]]
        self.assertEqual(len(ids), len(set(ids)))
        for check in self.report["checks"]:
            with self.subTest(check=check["id"]):
                self.assertIn(
                    check["status"], ("pass", "fail", "skipped", "blocked")
                )
                self.assertIsInstance(check["required"], bool)
                self.assertIsInstance(check["reasons"], list)
                self.assertRegex(check["digest"], r"^[0-9a-f]{64}$")
                if check["status"] == "pass":
                    self.assertTrue(check["ok"])
                    self.assertTrue(check["evidence"])
                    self.assertTrue(check["digests"])
                if check["status"] in ("fail", "skipped", "blocked"):
                    self.assertTrue(check["reasons"])

    def test_in_process_matrix_makes_no_network_calls(self) -> None:
        with (
            mock.patch.object(
                socket,
                "create_connection",
                side_effect=AssertionError("network call attempted"),
            ),
            mock.patch.object(
                urllib.request,
                "urlopen",
                side_effect=AssertionError("network call attempted"),
            ),
        ):
            report = self.module.run_acceptance(include_upgrade_drill=False)
        self.assertTrue(report["ok"])
        self.assertFalse(report["network"])

    def test_report_is_deterministic(self) -> None:
        second = self.module.run_acceptance(include_upgrade_drill=False)
        self.assertEqual(
            json.dumps(self.report, sort_keys=True),
            json.dumps(second, sort_keys=True),
        )
        self.assertEqual(
            self.report["digests"]["result"], second["digests"]["result"]
        )

    def test_report_has_no_secret_or_absolute_path(self) -> None:
        text = json.dumps(self.report, sort_keys=True)
        upper = text.upper()
        for marker in SECRET_MARKERS:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, upper)
        self.assertNotIn(str(REPO), text)
        self.assertNotIn(str(Path(tempfile.gettempdir())), text)
        for value in iter_strings(self.report):
            with self.subTest(value=value[:80]):
                self.assertFalse(value.startswith(("/", "\\", "~")))
                self.assertFalse(re.match(r"^[A-Za-z]:[\\/]", value))
                for marker in ABSOLUTE_MARKERS:
                    self.assertNotIn(marker, value.lower())

    def test_artifact_manifest_is_checks_only_when_supplied(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "release-artifacts.json"
            path.write_text(
                json.dumps(
                    {
                        "schema": "change-harness/release-artifact-manifest/v0.1",
                        "artifacts": [
                            {
                                "name": "change_harness-0.2.0-py3-none-any.whl",
                                "sha256": "sha256:" + "a" * 64,
                            },
                            {
                                "name": "change_harness_control_plane-0.2.0-py3-none-any.whl",
                                "sha256": "b" * 64,
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            report = self.module.run_acceptance(
                include_upgrade_drill=False,
                artifact_manifest=path,
            )
        check = self.check(report, "artifact_manifest")
        self.assertEqual(check["status"], "pass")
        self.assertTrue(check["required"])
        self.assertTrue(report["ok"])
        self.assertEqual(check["evidence"]["artifact_count"], 2)
        self.assertEqual(check["evidence"]["digest_entries"], 2)
        self.assertIn("manifest_digest", check["digests"])

    def test_missing_supplied_manifest_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            missing = Path(temporary) / "missing.json"
            report = self.module.run_acceptance(
                include_upgrade_drill=False,
                artifact_manifest=missing,
            )
        check = self.check(report, "artifact_manifest")
        self.assertEqual(check["status"], "fail")
        self.assertTrue(check["required"])
        self.assertFalse(report["ok"])
        self.assertTrue(report["reasons"])

    def test_malformed_or_empty_manifest_fails_closed(self) -> None:
        documents = (
            "{not json",
            json.dumps({"artifacts": []}),
            json.dumps({"artifacts": [{"name": "x", "sha256": "bad"}]}),
            json.dumps({"artifacts": [{"name": "x"}, {"name": "x"}]}),
        )
        for index, text in enumerate(documents):
            with self.subTest(document=index), tempfile.TemporaryDirectory() as temporary:
                path = Path(temporary) / "manifest.json"
                path.write_text(text, encoding="utf-8")
                report = self.module.run_acceptance(
                    include_upgrade_drill=False,
                    artifact_manifest=path,
                )
                check = self.check(report, "artifact_manifest")
                self.assertEqual(check["status"], "fail")
                self.assertFalse(report["ok"])

    def test_policy_check_rejects_effective_r3(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            policies = root / "policies"
            policies.mkdir(parents=True)
            (policies / "universal.policy.json").write_text(
                (REPO / "policies" / "universal.policy.json").read_text(
                    encoding="utf-8"
                ),
                encoding="utf-8",
            )
            phase_b = root / "examples" / "pptforge" / "phase-b"
            phase_b.mkdir(parents=True)
            overlay = json.loads(
                (
                    REPO
                    / "examples"
                    / "pptforge"
                    / "phase-b"
                    / "consumer.policy.json"
                ).read_text(encoding="utf-8")
            )
            overlay["risk_ceiling"] = "R3"
            overlay["r3"] = ["docs/**"]
            (phase_b / "consumer.policy.json").write_text(
                json.dumps(overlay), encoding="utf-8"
            )
            check = self.module._check_policy(root)
        self.assertEqual(check["status"], "fail")
        self.assertTrue(check["reasons"])
        self.assertFalse(check["evidence"]["checks"]["overlay_ceiling_r2"])
        self.assertFalse(check["evidence"]["checks"]["no_r3_override"])

    def test_reviewer_negative_fixtures_are_exercised(self) -> None:
        check = self.module._check_reviewers(REPO)
        self.assertEqual(check["status"], "pass", check["reasons"])
        negative_plan = check["evidence"]["negative_plan"]
        self.assertTrue(all(negative_plan.values()), negative_plan)
        negative_quorum = check["evidence"]["negative_quorum"]
        self.assertTrue(all(negative_quorum.values()), negative_quorum)
        self.assertEqual(
            set(negative_quorum),
            {
                "expired",
                "wrong_binding",
                "forged_signature",
                "reject_verdict",
                "revoked_or_unregistered_seat",
                "missing_seat",
                "duplicate_principal",
                "duplicate_vendor",
            },
        )

    def test_grant_positive_and_negative_cases(self) -> None:
        check = self.module._check_c0_grant()
        self.assertEqual(check["status"], "pass", check["reasons"])
        self.assertTrue(all(check["evidence"]["checks"].values()))
        self.assertIn("authorized", check["evidence"]["positive_reason"])
        for name in (
            "missing_signature",
            "unverified_signature",
            "no_quorum",
            "missing_seat",
            "duplicate_principal",
            "duplicate_key",
            "expired",
            "not_yet_valid",
            "protected_root_path",
            "traversal_to_protected_path",
            "outside_scope",
            "signature_verifier_false",
            "one_seat_c0_scope",
        ):
            with self.subTest(case=name):
                self.assertTrue(check["evidence"]["checks"][name])

    def test_publication_and_merger_fail_closed(self) -> None:
        check = self.module._check_publication_merger()
        self.assertEqual(check["status"], "pass", check["reasons"])
        checks = check["evidence"]["checks"]
        self.assertTrue(all(checks.values()), checks)
        for name in (
            "publisher_host_changed",
            "publisher_audit_down",
            "publisher_host_down",
            "publisher_untrusted_signature",
            "publisher_binding_mismatch",
            "merger_unconsumed",
            "merger_not_pass",
            "merger_expired",
            "merger_binding_mismatch",
            "merger_host_changed",
            "merger_audit_down",
            "merger_verifier_failed",
            "wire_publication_digest_mismatch",
            "wire_merge_digest_mismatch",
        ):
            with self.subTest(case=name):
                self.assertTrue(checks[name])

    def test_cli_json_require_pass_contract(self) -> None:
        output = io.StringIO()
        with mock.patch.object(
            self.module, "run_acceptance", return_value=copy.deepcopy(self.report)
        ):
            with contextlib.redirect_stdout(output):
                code = self.module.main(["--json", "--require-pass"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output.getvalue())["ok"])

        failing = copy.deepcopy(self.report)
        failing["ok"] = False
        failing["result"] = "failed"
        with mock.patch.object(
            self.module, "run_acceptance", return_value=failing
        ):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = self.module.main(["--json", "--require-pass"])
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(output.getvalue())["ok"])

        with mock.patch.object(
            self.module, "run_acceptance", return_value=copy.deepcopy(self.report)
        ):
            with contextlib.redirect_stdout(io.StringIO()):
                code = self.module.main(["--json", "--require-release-ready"])
        self.assertEqual(code, 1)

    def test_doc_states_local_limits(self) -> None:
        text = DOC.read_text(encoding="utf-8")
        for needle in (
            "v02_release_acceptance.py",
            "blocked",
            "skipped",
            "artifact-manifest",
            "not a live",
            "not a release authorization",
            "no network",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
