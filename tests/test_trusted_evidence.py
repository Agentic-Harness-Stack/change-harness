from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from change_harness.policy import load_policy
from change_harness.test_manifest import TestManifest, manifest_digest
from trusted_evidence import (
    ADMISSION_SCHEMA,
    DEFAULT_ADMISSION_PROFILE,
    admission_shadow,
    evidence_tests_payload,
    hidden_tests_payload,
    hidden_tests_required,
    load_hidden_tests,
    parse_tests,
    validate_hidden_tests,
    validate_test_evidence,
)

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
NOW = datetime(2026, 11, 23, 12, 0, 0, tzinfo=UTC)
REPO = "Agentic-Harness-Stack/change-harness"
CHANGE = "42"


class TrustedEvidenceTests(unittest.TestCase):
    def test_parse_success(self) -> None:
        self.assertEqual(
            parse_tests("Ran 12 tests in 0.1s\n\nOK\n", 0),
            {"collected": 12, "passed": 12, "failed": 0, "skipped": 0},
        )

    def test_parse_all_skipped_is_failure(self) -> None:
        parsed = parse_tests("Ran 3 tests in 0.1s\n\nOK (skipped=3)\n", 0)
        self.assertEqual(parsed["collected"], 3)
        self.assertEqual(parsed["skipped"], 3)
        self.assertEqual(parsed["failed"], 1)

    def test_parse_failure(self) -> None:
        self.assertEqual(
            parse_tests("Ran 12 tests in 0.1s\n\nFAILED (failures=1)\n", 1),
            {"collected": 12, "passed": 0, "failed": 1, "skipped": 0},
        )


class AdmissionShadowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(REPO_ROOT / "policies" / "change-harness.policy.json")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def run_shadow(
        self,
        *,
        risk: str = "R0",
        paths: list[str] | None = None,
        profile_path: Path | str = DEFAULT_ADMISSION_PROFILE,
    ) -> dict:
        return admission_shadow(
            profile_path=profile_path,
            risk=risk,
            repo=REPO,
            change_id=CHANGE,
            base=BASE,
            head=HEAD,
            tree=TREE,
            paths=paths if paths is not None else ["docs/guide.md"],
            policy=self.policy,
            now=NOW,
        )

    def write_profile(self, **overrides: object) -> Path:
        data = json.loads(DEFAULT_ADMISSION_PROFILE.read_text(encoding="utf-8"))
        data.update(overrides)
        path = self.tmp / "profile.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_r0_docs_shadow_passes_without_authority(self) -> None:
        shadow = self.run_shadow()

        self.assertEqual(shadow["schema"], ADMISSION_SCHEMA)
        self.assertTrue(shadow["ok"])
        self.assertEqual(shadow["risk"], "R0")
        self.assertIn("docs", shadow["selected"])
        self.assertEqual(shadow["required"], ["docs"])
        self.assertEqual(shadow["missing"], [])
        self.assertEqual(shadow["reasons"], [])
        self.assertFalse(shadow["authorizes_merge"])
        self.assertEqual(shadow["authority_set_hash"], "")
        self.assertFalse(shadow["verification_passed"])

    def test_verify_cadence_missing_required_phase_fails_closed(self) -> None:
        profile_path = self.write_profile(cadences={"verify": ["static"], "merge": ["static"]})

        shadow = self.run_shadow(profile_path=profile_path)

        self.assertFalse(shadow["ok"])
        self.assertEqual(shadow["risk"], "R0")
        self.assertEqual(shadow["required"], ["docs"])
        self.assertEqual(shadow["missing"], ["docs"])
        self.assertTrue(
            any("missing required phase: docs" in reason for reason in shadow["reasons"])
        )
        self.assertFalse(shadow["authorizes_merge"])

    def test_r1_shadow_is_defined_but_ceiling_blocks(self) -> None:
        shadow = self.run_shadow(risk="R1", paths=["tests/test_trusted_evidence.py"])

        self.assertFalse(shadow["ok"])
        self.assertEqual(shadow["risk"], "R1")
        self.assertEqual(shadow["required"], ["static", "docs", "tests"])
        self.assertEqual(shadow["missing"], [])
        self.assertTrue(
            any("autonomy ceiling" in reason for reason in shadow["reasons"])
        )
        self.assertFalse(
            any("does not define risk R1" in reason for reason in shadow["reasons"])
        )
        self.assertFalse(shadow["authorizes_merge"])

    def test_missing_profile_fails_closed(self) -> None:
        shadow = self.run_shadow(profile_path=self.tmp / "missing-profile.json")

        self.assertFalse(shadow["ok"])
        self.assertEqual(shadow["risk"], "R0")
        self.assertTrue(
            any("could not be computed" in reason for reason in shadow["reasons"])
        )
        self.assertFalse(shadow["authorizes_merge"])
        self.assertEqual(shadow["authority_set_hash"], "")
        self.assertFalse(shadow["verification_passed"])


def _expected_manifest(ids: list[str]) -> TestManifest:
    return TestManifest(
        ids=tuple(sorted(ids)),
        digest="sha256:" + "0" * 64,
        file_count=0,
        files=(),
    )


def _test_evidence(expected: list[str], actual: list[str], **overrides: object) -> dict:
    expected_ids = sorted(expected)
    actual_ids = sorted(actual)
    manifest = _expected_manifest(expected_ids)
    tests = {
        "ran_on_head": True,
        "trusted_test_set": True,
        "collected": len(expected_ids),
        "passed": len(expected_ids),
        "failed": 0,
        "skipped": 0,
        "expected_ids": expected_ids,
        "expected_digest": manifest_digest(manifest),
        "actual_ids": actual_ids,
        "missing_ids": [item for item in expected_ids if item not in actual_ids],
        "unexpected_ids": [item for item in actual_ids if item not in expected_ids],
    }
    tests.update(overrides)
    return {"base_sha": BASE, "head_sha": HEAD, "command": "python -m unittest", "tests": tests}


class TestEvidenceValidationTests(unittest.TestCase):
    def test_matching_ids_are_accepted(self) -> None:
        evidence = _test_evidence(["test_a.A.test_one"], ["test_a.A.test_one"])

        self.assertEqual(
            validate_test_evidence(evidence, base=BASE, head=HEAD),
            [],
        )

    def test_missing_id_is_rejected(self) -> None:
        evidence = _test_evidence(
            ["test_a.A.test_one", "test_a.A.test_two"],
            ["test_a.A.test_one"],
        )

        errors = validate_test_evidence(evidence, base=BASE, head=HEAD)

        self.assertTrue(any("missing expected ids" in error for error in errors), errors)
        self.assertTrue(any("test_a.A.test_two" in error for error in errors), errors)

    def test_unexpected_id_is_rejected(self) -> None:
        evidence = _test_evidence(
            ["test_a.A.test_one"],
            ["test_a.A.test_one", "test_a.A.test_extra"],
        )

        errors = validate_test_evidence(evidence, base=BASE, head=HEAD)

        self.assertTrue(any("unexpected ids" in error for error in errors), errors)
        self.assertTrue(any("test_a.A.test_extra" in error for error in errors), errors)

    def test_empty_actual_ids_are_rejected(self) -> None:
        evidence = _test_evidence(["test_a.A.test_one"], [])

        errors = validate_test_evidence(evidence, base=BASE, head=HEAD)

        self.assertTrue(any("no actual ids" in error for error in errors), errors)

    def test_old_shape_without_ids_is_rejected(self) -> None:
        evidence = _test_evidence(["test_a.A.test_one"], ["test_a.A.test_one"])
        for key in (
            "expected_ids",
            "expected_digest",
            "actual_ids",
            "missing_ids",
            "unexpected_ids",
        ):
            evidence["tests"].pop(key)

        errors = validate_test_evidence(evidence, base=BASE, head=HEAD)

        self.assertTrue(any("expected_ids" in error for error in errors), errors)
        self.assertTrue(any("actual_ids" in error for error in errors), errors)

    def test_expected_digest_mismatch_is_rejected(self) -> None:
        evidence = _test_evidence(["test_a.A.test_one"], ["test_a.A.test_one"])
        evidence["tests"]["expected_digest"] = "sha256:" + "0" * 64

        errors = validate_test_evidence(evidence, base=BASE, head=HEAD)

        self.assertTrue(any("expected_digest" in error for error in errors), errors)

    def test_reported_missing_ids_cannot_be_laundered(self) -> None:
        evidence = _test_evidence(
            ["test_a.A.test_one", "test_a.A.test_two"],
            ["test_a.A.test_one"],
            missing_ids=[],
        )

        errors = validate_test_evidence(evidence, base=BASE, head=HEAD)

        self.assertTrue(any("missing_ids mismatch" in error for error in errors), errors)

    def test_evidence_payload_drops_unpinned_id_fields(self) -> None:
        evidence = _test_evidence(["test_a.A.test_one"], ["test_a.A.test_one"])
        payload = evidence_tests_payload(evidence["tests"])

        self.assertEqual(payload["collected"], 1)
        self.assertNotIn("expected_ids", payload)
        self.assertNotIn("actual_ids", payload)
        self.assertNotIn("expected_digest", payload)


HIDDEN_SCHEMA = "change-harness/hidden-tests/v0.1"


def _hidden_report(
    expected: list[str],
    actual: list[str] | None = None,
    *,
    head: str = HEAD,
    ok: bool = True,
    **overrides: object,
) -> dict:
    expected_ids = sorted(expected)
    actual_ids = sorted(expected if actual is None else actual)
    report = {
        "schema": HIDDEN_SCHEMA,
        "head": head,
        "expected_ids": expected_ids,
        "expected_digest": manifest_digest(_expected_manifest(expected_ids)),
        "actual_ids": actual_ids,
        "actual_digest": manifest_digest(_expected_manifest(actual_ids)) if actual_ids else "",
        "missing_ids": [item for item in expected_ids if item not in actual_ids],
        "unexpected_ids": [item for item in actual_ids if item not in expected_ids],
        "collected": len(actual_ids),
        "passed": len(actual_ids) if ok else 0,
        "failed": 0 if ok else 1,
        "skipped": 0,
        "ok": ok,
        "authorizes_merge": False,
    }
    report.update(overrides)
    return report


class HiddenTestsEvidenceValidationTests(unittest.TestCase):
    def test_valid_hidden_report_is_accepted(self) -> None:
        report = _hidden_report(["test_hidden.HiddenTests.test_one"])

        self.assertEqual(validate_hidden_tests(report, head=HEAD), [])

    def test_missing_report_is_required_in_ci(self) -> None:
        errors, loaded = load_hidden_tests(None, head=HEAD, required=True)

        self.assertIsNone(loaded)
        self.assertTrue(any("required" in error for error in errors), errors)

    def test_hidden_report_is_required_under_ci_environment(self) -> None:
        self.assertTrue(hidden_tests_required({"GITHUB_ACTIONS": "true"}))
        self.assertTrue(hidden_tests_required({"CI": "1"}))
        self.assertFalse(hidden_tests_required({}))


    def test_missing_report_path_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            errors, loaded = load_hidden_tests(
                Path(tmp) / "hidden-tests.json", head=HEAD, required=True
            )

        self.assertIsNone(loaded)
        self.assertTrue(errors)

    def test_report_is_optional_outside_ci(self) -> None:
        self.assertEqual(load_hidden_tests(None, head=HEAD, required=False), ([], None))

    def test_wrong_head_is_rejected(self) -> None:
        report = _hidden_report(["test_hidden.HiddenTests.test_one"], head="e" * 40)

        errors = validate_hidden_tests(report, head=HEAD)

        self.assertTrue(any("head" in error for error in errors), errors)

    def test_failed_hidden_tests_are_rejected(self) -> None:
        report = _hidden_report(["test_hidden.HiddenTests.test_one"], ok=False)

        errors = validate_hidden_tests(report, head=HEAD)

        self.assertTrue(any("failed" in error for error in errors), errors)
        self.assertTrue(any("not ok" in error for error in errors), errors)

    def test_skipped_hidden_tests_are_rejected(self) -> None:
        report = _hidden_report(["test_hidden.HiddenTests.test_one"], skipped=1)

        errors = validate_hidden_tests(report, head=HEAD)

        self.assertTrue(any("skipped" in error for error in errors), errors)

    def test_missing_expected_id_is_rejected(self) -> None:
        report = _hidden_report(
            ["test_hidden.HiddenTests.test_one", "test_hidden.HiddenTests.test_two"],
            ["test_hidden.HiddenTests.test_one"],
        )

        errors = validate_hidden_tests(report, head=HEAD)

        self.assertTrue(any("missing expected ids" in error for error in errors), errors)

    def test_unexpected_actual_id_is_rejected(self) -> None:
        report = _hidden_report(
            ["test_hidden.HiddenTests.test_one"],
            ["test_hidden.HiddenTests.test_one", "test_hidden.HiddenTests.test_extra"],
        )

        errors = validate_hidden_tests(report, head=HEAD)

        self.assertTrue(any("unexpected ids" in error for error in errors), errors)

    def test_self_reported_missing_ids_cannot_be_laundered(self) -> None:
        report = _hidden_report(
            ["test_hidden.HiddenTests.test_one", "test_hidden.HiddenTests.test_two"],
            ["test_hidden.HiddenTests.test_one"],
            missing_ids=[],
        )

        errors = validate_hidden_tests(report, head=HEAD)

        self.assertTrue(any("missing_ids mismatch" in error for error in errors), errors)

    def test_self_reported_unexpected_ids_cannot_be_laundered(self) -> None:
        report = _hidden_report(
            ["test_hidden.HiddenTests.test_one"],
            ["test_hidden.HiddenTests.test_one", "test_hidden.HiddenTests.test_extra"],
            unexpected_ids=[],
        )

        errors = validate_hidden_tests(report, head=HEAD)

        self.assertTrue(any("unexpected_ids mismatch" in error for error in errors), errors)

    def test_expected_digest_mismatch_is_rejected(self) -> None:
        report = _hidden_report(["test_hidden.HiddenTests.test_one"])
        report["expected_digest"] = "sha256:" + "0" * 64

        errors = validate_hidden_tests(report, head=HEAD)

        self.assertTrue(any("expected_digest" in error for error in errors), errors)

    def test_actual_digest_mismatch_is_rejected(self) -> None:
        report = _hidden_report(["test_hidden.HiddenTests.test_one"])
        report["actual_digest"] = "sha256:" + "0" * 64

        errors = validate_hidden_tests(report, head=HEAD)

        self.assertTrue(any("actual_digest" in error for error in errors), errors)

    def test_authorizing_hidden_report_is_rejected(self) -> None:
        report = _hidden_report(
            ["test_hidden.HiddenTests.test_one"], authorizes_merge=True
        )

        errors = validate_hidden_tests(report, head=HEAD)

        self.assertTrue(any("authorize" in error for error in errors), errors)

    def test_zero_collected_hidden_report_is_rejected(self) -> None:
        report = _hidden_report(["test_hidden.HiddenTests.test_one"])
        report.update(
            {
                "expected_ids": [],
                "actual_ids": [],
                "expected_digest": "",
                "actual_digest": "",
                "collected": 0,
                "passed": 0,
            }
        )

        errors = validate_hidden_tests(report, head=HEAD)

        self.assertTrue(any("collected" in error for error in errors), errors)

    def test_payload_recomputes_digests_and_binds_head(self) -> None:
        report = _hidden_report(["test_hidden.HiddenTests.test_one"])
        report["expected_digest"] = "sha256:" + "0" * 64

        payload = hidden_tests_payload(report, head=HEAD)

        self.assertEqual(payload["head_sha"], HEAD)
        self.assertEqual(
            payload["expected_digest"],
            manifest_digest(_expected_manifest(report["expected_ids"])),
        )
        self.assertEqual(payload["actual_digest"], payload["expected_digest"])
        self.assertTrue(payload["report_digest"].startswith("sha256:"))
        self.assertEqual(payload["collected"], 1)
        self.assertEqual(payload["passed"], 1)
        self.assertEqual(payload["failed"], 0)
        self.assertEqual(payload["skipped"], 0)
        self.assertEqual(
            set(payload),
            {
                "report_digest",
                "head_sha",
                "collected",
                "passed",
                "failed",
                "skipped",
                "expected_digest",
                "actual_digest",
            },
        )



if __name__ == "__main__":
    unittest.main()
