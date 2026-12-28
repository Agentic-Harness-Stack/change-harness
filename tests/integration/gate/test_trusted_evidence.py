from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from unittest import mock
from pathlib import Path

REPO_ROOT = repo_root()
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
# `python -m unittest tests.test_<name>` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded
# bootstrap lets the shared `helpers` module resolve in BOTH discovery
# and package-style runs. See #317 for the layering change that would
# remove it entirely.
sys.path.insert(0, str(TESTS_ROOT))
from helpers import (  # noqa: E402
    BASE,
    CHANGE,
    HEAD,
    REPO,
    SUBJECT_PATCH,
    TREE,
    expected_manifest as _expected_manifest,
    subject_evidence as _subject_evidence,
    test_evidence as _test_evidence,
)

import permit_issue
import trusted_evidence
from change_harness.verification.attestation import (
    APPROVE,
    Attestation,
    QuorumPolicy,
    SeatBinding,
    SeatRegistry,
)
from change_harness.policy import load_policy
from change_harness.evidence.test_manifest import manifest_digest
from change_harness.verification.verify import digest
from trusted_evidence import (
    ADMISSION_SCHEMA,
    DEFAULT_ADMISSION_PROFILE,
    admission_gate,
    admission_shadow,
    evidence_tests_payload,
    hidden_tests_payload,
    hidden_tests_required,
    load_attestations,
    load_hidden_tests,
    load_admission_inputs,
    load_quorum_policy,
    parse_tests,
    validate_hidden_tests,
    validate_r1_oracle,
    validate_test_evidence,
    validate_subject_evidence,
    load_subject_evidence,
    subject_paths,
    validate_raw_subject,
)

NOW = datetime(2026, 11, 23, 12, 0, 0, tzinfo=UTC)


class TrustedEvidenceTests(unittest.TestCase):
    def test_parse_success(self) -> None:
        self.assertEqual(
            parse_tests("Ran 12 tests in 0.1s\n\nOK\n", 0),
            {
                "collected": 12,
                "passed": 12,
                "failed": 0,
                "skipped": 0,
                "summary_seen": True,
            },
        )

    def test_parse_all_skipped_is_failure(self) -> None:
        # A skip is not a failure. The old parser reported ``failed: 1`` here,
        # which made "one test asserted and failed" and "every test skipped"
        # the same number - the zero-skip rule already rejects ``skipped > 0``
        # on its own, and the two reasons must stay tellable apart.
        parsed = parse_tests("Ran 3 tests in 0.1s\n\nOK (skipped=3)\n", 0)
        self.assertEqual(parsed["collected"], 3)
        self.assertEqual(parsed["skipped"], 3)
        self.assertEqual(parsed["failed"], 0)
        self.assertEqual(parsed["passed"], 0)

    def test_parse_failure(self) -> None:
        self.assertEqual(
            parse_tests("Ran 12 tests in 0.1s\n\nFAILED (failures=1)\n", 1),
            {
                "collected": 12,
                "passed": None,
                "failed": 1,
                "skipped": None,
                "summary_seen": True,
            },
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
        # r99: R0 requires ``static`` + ``docs`` so that delegating ``docs``
        # to another CI job still leaves ``static`` to verify here. R0 used to
        # require ``docs`` alone, which made R0 pass on zero evidence once
        # ``docs`` was declared externally satisfied (PR #556 Bishop B1).
        self.assertEqual(shadow["required"], ["static", "docs"])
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
        # The verify cadence in this test is ``["static"]`` only, so ``docs``
        # (r99: R0 = static + docs) is the phase that is required and absent.
        self.assertEqual(shadow["required"], ["static", "docs"])
        self.assertEqual(shadow["missing"], ["docs"])
        self.assertTrue(
            any("missing required phase: docs" in reason for reason in shadow["reasons"])
        )
        self.assertFalse(shadow["authorizes_merge"])

    def test_r1_shadow_is_tests_only_and_cannot_authorize(self) -> None:
        shadow = self.run_shadow(risk="R1", paths=["tests/test_trusted_evidence.py"])

        self.assertFalse(shadow["ok"])
        self.assertEqual(shadow["risk"], "R1")
        self.assertEqual(shadow["required"], ["tests"])
        self.assertEqual(shadow["missing"], [])
        self.assertTrue(
            any("shadow admission cannot authorize" in reason for reason in shadow["reasons"])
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

    def test_skipped_ids_are_named_in_the_error(self) -> None:
        evidence = _test_evidence(
            ["test_a.A.test_one", "test_a.A.test_two"],
            ["test_a.A.test_one", "test_a.A.test_two"],
            skipped=1,
            skipped_ids=["test_a.A.test_two"],
        )

        errors = validate_test_evidence(evidence, base=BASE, head=HEAD)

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

    def test_skipped_zero_with_named_skips_fails_closed(self) -> None:
        """One field, one meaning: `skipped: 0` must not mask named skips.

        This is the exact shape that let a bundle with 27 skipped attestation
        tests read as green: the count said 0 (the `OK (skipped=N)` summary line
        was absent) while `skipped_ids` named every skip.
        """

        evidence = _test_evidence(
            ["test_a.A.test_one", "test_a.A.test_two"],
            ["test_a.A.test_one", "test_a.A.test_two"],
            skipped=0,
            skipped_ids=["test_a.A.test_two"],
        )

        errors = validate_test_evidence(evidence, base=BASE, head=HEAD)

        self.assertTrue(
            any("skipped count does not match skipped_ids" in error for error in errors),
            errors,
        )
        self.assertTrue(any("test_a.A.test_two" in error for error in errors), errors)

    def test_skipped_count_without_ids_is_rejected(self) -> None:
        evidence = _test_evidence(
            ["test_a.A.test_one"],
            ["test_a.A.test_one"],
            skipped=1,
            skipped_ids=[],
        )

        errors = validate_test_evidence(evidence, base=BASE, head=HEAD)

        self.assertTrue(
            any("skipped count does not match skipped_ids" in error for error in errors),
            errors,
        )

    def test_missing_skipped_ids_field_fails_closed(self) -> None:
        evidence = _test_evidence(["test_a.A.test_one"], ["test_a.A.test_one"])
        evidence["tests"].pop("skipped_ids")

        errors = validate_test_evidence(evidence, base=BASE, head=HEAD)

        self.assertTrue(any("missing skipped_ids" in error for error in errors), errors)

    def test_bundle_names_skips_that_came_from_the_trusted_suite(self) -> None:
        """A skip produced by the trusted suite must stay nameable in the bundle.

        The raw evidence rebuilt `skipped` from the summary line only and the
        allowlist dropped `skipped_ids`, so a run blocked on
        "trusted tests skipped cases: ..." carried no artifact from which that
        list could be recovered (#412, night board Q4).
        """

        trusted = {
            "collected": 3,
            "passed": 2,
            "failed": 0,
            "skipped": 1,
            "skipped_ids": ["test_a.A.test_two"],
        }

        payload = evidence_tests_payload(trusted)

        self.assertEqual(payload["skipped_ids"], ["test_a.A.test_two"])
        self.assertEqual(payload["skipped"], len(payload["skipped_ids"]))

    def test_payload_accepts_the_published_bundle_schema(self) -> None:
        """The carried ids must be schema-legal, or real bundles stop validating."""

        schema = json.loads(
            (REPO_ROOT / "spec" / "admission" / "schemas" / "evidence-bundle.schema.json").read_text(
                encoding="utf-8"
            )
        )
        tests_schema = schema["properties"]["tests"]

        payload = evidence_tests_payload(
            {
                "collected": 3,
                "passed": 2,
                "failed": 0,
                "skipped": 1,
                "skipped_ids": ["test_a.A.test_two"],
                "test_files_changed": False,
            }
        )

        # A key the schema does not declare would be dropped by every strict
        # consumer, so the carried ids have to be declared, and nothing else
        # may hitch a ride in the payload.
        self.assertIs(tests_schema.get("additionalProperties"), False)
        self.assertLessEqual(set(payload), set(tests_schema["properties"]))
        self.assertIn("skipped_ids", tests_schema["properties"])
        skipped_schema = tests_schema["properties"]["skipped_ids"]
        self.assertEqual(skipped_schema["type"], "array")
        self.assertEqual(skipped_schema["items"], {"type": "string"})
        for item in payload["skipped_ids"]:
            self.assertIsInstance(item, str)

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

    def test_r1_requires_hidden_tests_outside_ci(self) -> None:
        self.assertTrue(hidden_tests_required({}, risk="R1"))
        self.assertTrue(hidden_tests_required({"GITHUB_ACTIONS": ""}, risk="r1"))
        self.assertFalse(hidden_tests_required({}, risk="R0"))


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



class R1OracleGateTests(unittest.TestCase):
    def valid_tests(self, **overrides: object) -> dict:
        tests = _test_evidence(["test_a.A.test_one"], ["test_a.A.test_one"])["tests"]
        tests.update(overrides)
        return tests

    def test_r1_oracle_accepts_hidden_success_and_no_reduction(self) -> None:
        errors = validate_r1_oracle(
            self.valid_tests(),
            files=[{"path": "tests/test_a.py", "status": "M"}],
            hidden=_hidden_report(["test_a.A.test_one"]),
        )

        self.assertEqual(errors, [])

    def test_r1_oracle_requires_hidden_evidence(self) -> None:
        errors = validate_r1_oracle(
            self.valid_tests(),
            files=[{"path": "tests/test_a.py", "status": "M"}],
            hidden=None,
        )

        self.assertTrue(any("hidden" in error for error in errors), errors)

    def test_r1_oracle_rejects_reported_removed_tests(self) -> None:
        errors = validate_r1_oracle(
            self.valid_tests(removed_test_ids=["test_a.A.test_one"]),
            files=[],
            hidden=_hidden_report(["test_a.A.test_one"]),
        )

        self.assertTrue(any("removed_test_ids" in error for error in errors), errors)

    def test_r1_oracle_rejects_reported_weakened_tests(self) -> None:
        errors = validate_r1_oracle(
            self.valid_tests(weakened_test_ids=["test_a.A.test_one"]),
            files=[],
            hidden=_hidden_report(["test_a.A.test_one"]),
        )

        self.assertTrue(any("weakened_test_ids" in error for error in errors), errors)

    def test_r1_oracle_rejects_missing_integrity_fields(self) -> None:
        tests = self.valid_tests()
        tests.pop("removed_test_ids")
        tests.pop("weakened_test_ids")

        errors = validate_r1_oracle(
            tests,
            files=[],
            hidden=_hidden_report(["test_a.A.test_one"]),
        )

        self.assertTrue(any("removed_test_ids" in error for error in errors), errors)
        self.assertTrue(any("weakened_test_ids" in error for error in errors), errors)

    def test_r1_oracle_rejects_deleted_test_file(self) -> None:
        errors = validate_r1_oracle(
            self.valid_tests(),
            files=[{"path": "tests/test_a.py", "status": "D"}],
            hidden=_hidden_report(["test_a.A.test_one"]),
        )

        self.assertTrue(any("deletes a test file" in error for error in errors), errors)

    def test_r1_oracle_rejects_renamed_test_file_out_of_tests(self) -> None:
        errors = validate_r1_oracle(
            self.valid_tests(),
            files=[
                {
                    "path": "docs/test_a.py",
                    "status": "R100",
                    "previous_filename": "tests/test_a.py",
                }
            ],
            hidden=_hidden_report(["test_a.A.test_one"]),
        )

        self.assertTrue(
            any("moves a test file out of tests" in error for error in errors),
            errors,
        )


class SubjectEvidenceValidationTests(unittest.TestCase):
    def test_valid_subject_evidence_is_accepted(self) -> None:
        self.assertEqual(
            validate_subject_evidence(_subject_evidence(), base=BASE, head=HEAD),
            [],
        )

    def test_wrong_head_is_rejected(self) -> None:
        errors = validate_subject_evidence(
            _subject_evidence(head_sha="f" * 40), base=BASE, head=HEAD
        )

        self.assertTrue(any("head" in error for error in errors), errors)

    def test_wrong_base_is_rejected(self) -> None:
        errors = validate_subject_evidence(
            _subject_evidence(base_sha="f" * 40), base=BASE, head=HEAD
        )

        self.assertTrue(any("base" in error for error in errors), errors)

    def test_malformed_tree_and_patch_are_rejected(self) -> None:
        errors = validate_subject_evidence(
            _subject_evidence(tree_sha="not-a-tree", patch_digest="not-a-digest"),
            base=BASE,
            head=HEAD,
        )

        self.assertTrue(any("tree" in error for error in errors), errors)
        self.assertTrue(any("patch" in error for error in errors), errors)

    def test_files_must_be_valid_entries(self) -> None:
        errors = validate_subject_evidence(
            _subject_evidence(files=[{"path": "", "status": "W"}]),
            base=BASE,
            head=HEAD,
        )

        self.assertTrue(errors)
        self.assertTrue(any("files" in error for error in errors), errors)

    def test_subject_paths_include_previous_filename(self) -> None:
        self.assertEqual(
            subject_paths(_subject_evidence()["files"]),
            ["docs/a.md", "docs/new.md", "docs/old.md"],
        )

    def test_missing_subject_file_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            errors, loaded = load_subject_evidence(
                Path(tmp) / "subject.json", base=BASE, head=HEAD
            )

        self.assertIsNone(loaded)
        self.assertTrue(errors)

    def test_load_accepts_valid_subject_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "subject.json"
            path.write_text(json.dumps(_subject_evidence()), encoding="utf-8")
            errors, loaded = load_subject_evidence(path, base=BASE, head=HEAD)

        self.assertEqual(errors, [])
        self.assertIsNotNone(loaded)

    def test_raw_tree_mismatch_is_rejected(self) -> None:
        subject = _subject_evidence()

        errors = validate_raw_subject(
            {"tree_sha": "f" * 40, "patch_digest": SUBJECT_PATCH}, subject
        )

        self.assertTrue(any("tree" in error for error in errors), errors)

    def test_raw_patch_mismatch_is_rejected(self) -> None:
        subject = _subject_evidence()

        errors = validate_raw_subject(
            {"tree_sha": TREE, "patch_digest": "sha256:" + "f" * 64}, subject
        )

        self.assertTrue(any("patch" in error for error in errors), errors)

    def test_matching_raw_subject_is_accepted(self) -> None:
        subject = _subject_evidence()

        self.assertEqual(
            validate_raw_subject(
                {"tree_sha": TREE, "patch_digest": SUBJECT_PATCH}, subject
            ),
            [],
        )


class TrustedEvidenceArtifactTests(unittest.TestCase):
    def test_main_uses_subject_artifact_without_running_git(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = {
                "repo": REPO,
                "change_id": CHANGE,
                "verdict": "PASS",
                "subject": {
                    "base_sha": BASE,
                    "head_sha": HEAD,
                    "tree_sha": TREE,
                    "patch_digest": SUBJECT_PATCH,
                },
                "ci_oidc": {"verified": True, "repository": REPO},
            }
            raw_path = root / "raw.json"
            subject_path = root / "subject.json"
            test_path = root / "tests.json"
            evidence_path = root / "evidence.json"
            report_path = root / "report.json"
            raw_path.write_text(json.dumps(raw), encoding="utf-8")
            subject_path.write_text(json.dumps(_subject_evidence()), encoding="utf-8")
            test_path.write_text(
                json.dumps(_test_evidence(["test_a.A.test_one"], ["test_a.A.test_one"])),
                encoding="utf-8",
            )
            argv = [
                "trusted-evidence",
                "--raw",
                str(raw_path),
                "--subject-evidence",
                str(subject_path),
                "--repo",
                REPO,
                "--pr",
                CHANGE,
                "--base",
                BASE,
                "--head",
                HEAD,
                "--policy",
                str(REPO_ROOT / "policies" / "change-harness.policy.json"),
                "--test-evidence",
                str(test_path),
                "--out-evidence",
                str(evidence_path),
                "--out-report",
                str(report_path),
            ]

            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.dict(
                    "os.environ",
                    {
                        "GITHUB_ACTIONS": "",
                        "CI": "",
                        "CHANGE_HARNESS_REQUIRE_HIDDEN_TESTS": "",
                    },
                    clear=False,
                ),
                mock.patch.object(
                    trusted_evidence.subprocess,
                    "run",
                    side_effect=AssertionError("git must not run in the CI path"),
                ),
            ):
                self.assertEqual(trusted_evidence.main(), 0)

            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            self.assertEqual(evidence["subject"]["base_sha"], BASE)
            self.assertEqual(evidence["subject"]["head_sha"], HEAD)
            self.assertEqual(evidence["subject"]["tree_sha"], TREE)
            self.assertEqual(evidence["subject"]["patch_digest"], SUBJECT_PATCH)
            self.assertFalse(report_path.exists())

    def test_main_without_subject_evidence_requires_it_in_ci(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = {
                "repo": REPO,
                "change_id": CHANGE,
                "verdict": "PASS",
                "subject": {
                    "base_sha": BASE,
                    "head_sha": HEAD,
                    "tree_sha": TREE,
                    "patch_digest": SUBJECT_PATCH,
                },
                "ci_oidc": {"verified": True, "repository": REPO},
            }
            raw_path = root / "raw.json"
            files_path = root / "files.json"
            test_path = root / "tests.json"
            raw_path.write_text(json.dumps(raw), encoding="utf-8")
            files_path.write_text(
                json.dumps([{"filename": "docs/a.md", "status": "M"}]),
                encoding="utf-8",
            )
            test_path.write_text(
                json.dumps(_test_evidence(["test_a.A.test_one"], ["test_a.A.test_one"])),
                encoding="utf-8",
            )
            argv = [
                "trusted-evidence",
                "--raw",
                str(raw_path),
                "--files",
                str(files_path),
                "--repo",
                REPO,
                "--pr",
                CHANGE,
                "--base",
                BASE,
                "--head",
                HEAD,
                "--policy",
                str(REPO_ROOT / "policies" / "change-harness.policy.json"),
                "--test-evidence",
                str(test_path),
                "--out-evidence",
                str(root / "evidence.json"),
                "--out-report",
                str(root / "report.json"),
            ]

            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}, clear=False),
                mock.patch.object(
                    trusted_evidence.subprocess,
                    "run",
                    side_effect=AssertionError("git must not run in the CI path"),
                ),
            ):
                self.assertEqual(trusted_evidence.main(), 1)

ATTESTATION_SIGNATURE = "sig:test-only"
ARTIFACT = "sha256:" + "3" * 64
ISSUED = "2026-11-23T06:00:00Z"
EXPIRES = "2026-11-23T18:00:00Z"


def _test_policy() -> dict:
    return load_policy(REPO_ROOT / "policies" / "change-harness.policy.json")


def _evidence_digest(policy: dict, paths: list[str]) -> str:
    return digest(
        {
            "repo": REPO,
            "change_id": CHANGE,
            "base_sha": BASE,
            "head_sha": HEAD,
            "tree_sha": TREE,
            "paths": paths,
        }
    )


def _test_attestation(
    policy: dict,
    *,
    paths: list[str],
    principal: str = "agent-alpha",
    seat: str = "reviewer-1",
    attestation_id: str = "att-alpha",
    **overrides: object,
) -> Attestation:
    values: dict[str, object] = {
        "attestation_id": attestation_id,
        "change_id": CHANGE,
        "repo": REPO,
        "base_sha": BASE,
        "head_sha": HEAD,
        "seat": seat,
        "principal": principal,
        "vendor": f"vendor-{principal}",
        "model_family": f"model-{principal}",
        "framework": f"framework-{principal}",
        "context": f"context-{principal}",
        "verdict": APPROVE,
        "issued_at": ISSUED,
        "expires_at": EXPIRES,
        "signature": ATTESTATION_SIGNATURE,
        "tree_sha": TREE,
        "policy_digest": digest(policy),
        "evidence_bundle_digest": _evidence_digest(policy, paths),
    }
    values.update(overrides)
    return Attestation(**values)


def _test_registry(*attestations: Attestation) -> SeatRegistry:
    return SeatRegistry(
        {
            (attestation.seat, attestation.principal): SeatBinding(
                attestation.seat,
                attestation.principal,
                attestation.vendor,
                attestation.model_family,
                attestation.framework,
                attestation.context,
            )
            for attestation in attestations
        }
    )


def _test_quorum() -> QuorumPolicy:
    return QuorumPolicy(
        required_seats=1,
        require_distinct_vendor=True,
        require_distinct_model_family=True,
        require_distinct_framework=True,
        require_distinct_context=True,
    )


def _test_verification() -> dict:
    return {
        "schema": "change-harness/verification-report/v0.1",
        "risk": "R1",
        "cadence": "verify",
        "passed": True,
        "base_sha": BASE,
        "head_sha": HEAD,
        "tree_sha": TREE,
        "artifact_digest": ARTIFACT,
        "required": ["static", "docs", "tests"],
        "missing": [],
        "failed": [],
        "blocked": False,
        "authorizes_merge": False,
    }


def _test_signature(attestation: Attestation) -> bool:
    return attestation.signature == ATTESTATION_SIGNATURE


class AdmissionGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = _test_policy()
        self.paths = ["tests/test_foo.py"]
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        data = json.loads(DEFAULT_ADMISSION_PROFILE.read_text(encoding="utf-8"))
        data["autonomy_ceiling"] = "R1"
        self.profile_path = self.tmp / "profile-r1.json"
        self.profile_path.write_text(json.dumps(data), encoding="utf-8")

    def run_gate(
        self,
        *,
        attestations: tuple[Attestation, ...] | None = None,
        registry: SeatRegistry | None = None,
        quorum_policy: QuorumPolicy | None = None,
        verification: dict | None = None,
        registry_verified: bool = True,
        signature_verifier=_test_signature,
    ) -> dict:
        if attestations is None:
            attestations = (_test_attestation(self.policy, paths=self.paths),)
        if registry is None:
            registry = _test_registry(*attestations)
        return admission_gate(
            profile_path=self.profile_path,
            risk="R1",
            repo=REPO,
            change_id=CHANGE,
            base=BASE,
            head=HEAD,
            tree=TREE,
            paths=self.paths,
            policy=self.policy,
            now=NOW,
            attestations=attestations,
            registry=registry,
            quorum_policy=quorum_policy or _test_quorum(),
            signature_verifier=signature_verifier,
            registry_verified=registry_verified,
            verification=(
                verification if verification is not None else _test_verification()
            ),
        )

    def test_r1_gate_with_test_registry_and_attestations_passes(self) -> None:
        record = self.run_gate()

        self.assertTrue(record["ok"], record["reasons"])
        self.assertEqual(record["schema"], ADMISSION_SCHEMA)
        self.assertEqual(record["risk"], "R1")
        self.assertTrue(record["authority_set_hash"].startswith("sha256:"))
        self.assertTrue(record["verification_passed"])
        self.assertFalse(record["authorizes_merge"])

    def test_r1_gate_requires_verified_signed_registry(self) -> None:
        record = self.run_gate(registry_verified=False)

        self.assertFalse(record["ok"])
        self.assertEqual(record["authority_set_hash"], "")
        self.assertTrue(
            any("signed seat registry" in reason for reason in record["reasons"])
        )

    def test_r1_gate_without_attestations_fails(self) -> None:
        record = self.run_gate(
            attestations=(),
            registry=SeatRegistry({}),
        )

        self.assertFalse(record["ok"])
        self.assertTrue(
            any("attestations" in reason for reason in record["reasons"])
        )

    def test_r1_gate_without_verification_fails(self) -> None:
        record = self.run_gate(verification={})

        self.assertFalse(record["ok"])
        self.assertTrue(
            any("verification" in reason for reason in record["reasons"])
        )

    def test_r1_author_like_registered_reviewer_passes(self) -> None:
        author = _test_attestation(
            self.policy,
            paths=self.paths,
            principal="author",
            seat="reviewer-author",
            attestation_id="att-author",
        )
        record = self.run_gate(
            attestations=(author,),
            registry=_test_registry(author),
        )

        self.assertTrue(record["ok"], record["reasons"])

    def test_r1_gate_rejects_unverified_signature(self) -> None:
        record = self.run_gate(signature_verifier=lambda attestation: False)

        self.assertFalse(record["ok"])
        self.assertTrue(
            any("shortfall" in reason or "rejected" in reason for reason in record["reasons"])
        )


class PermitIssueGateTests(unittest.TestCase):
    def _bundle(
        self,
        risk: str,
        *,
        admission: dict | None = None,
        verification: dict | None = None,
    ) -> dict:
        return {
            "policy": {"risk_class": risk},
            "admission": admission,
            "verification": verification,
        }

    def _admission(self, *, authority: str, verification_passed: bool = True) -> dict:
        return {
            "ok": True,
            "verification_passed": verification_passed,
            "authority_set_hash": authority,
            "accepted_principals": ["agent:alpha"],
            "required_seats": 1,
        }

    def _verification(self) -> dict:
        return {
            "report_digest": "sha256:" + "7" * 64,
            "artifact_digest": "sha256:" + "8" * 64,
        }

    def test_r1_bundle_without_admission_is_rejected(self) -> None:
        self.assertTrue(
            permit_issue.validate_gate_bundle(self._bundle("R1"))
        )

    def test_r1_shadow_or_empty_authority_is_rejected(self) -> None:
        errors = permit_issue.validate_gate_bundle(
            self._bundle(
                "R1",
                admission=self._admission(authority=""),
                verification=self._verification(),
            )
        )
        self.assertTrue(
            any("authority_set_hash" in error for error in errors), errors
        )

    def test_r1_complete_bundle_is_accepted(self) -> None:
        errors = permit_issue.validate_gate_bundle(
            self._bundle(
                "R1",
                admission=self._admission(authority="sha256:" + "a" * 64),
                verification=self._verification(),
            )
        )
        self.assertEqual(errors, [])

    def test_r1_bundle_without_quorum_is_rejected(self) -> None:
        admission = self._admission(authority="sha256:" + "a" * 64)
        admission.pop("accepted_principals")
        admission.pop("required_seats")
        errors = permit_issue.validate_gate_bundle(
            self._bundle(
                "R1",
                admission=admission,
                verification=self._verification(),
            )
        )
        self.assertTrue(
            any("admission_quorum" in error for error in errors), errors
        )

    def test_r1_admission_quorum_is_validated(self) -> None:
        quorum = {
            "verdict_digest": "sha256:" + "b" * 64,
            "authority_set_hash": "sha256:" + "a" * 64,
            "attestation_set_digest": "sha256:" + "c" * 64,
            "registry_digest": "sha256:" + "d" * 64,
            "accepted_principals": ["agent:alpha"],
            "required_seats": 1,
        }
        bundle = self._bundle(
            "R1",
            admission=self._admission(authority="sha256:" + "a" * 64),
            verification=self._verification(),
        )
        bundle["admission_quorum"] = quorum
        self.assertEqual(permit_issue.validate_gate_bundle(bundle), [])

        quorum["authority_set_hash"] = "sha256:" + "e" * 64
        errors = permit_issue.validate_gate_bundle(bundle)
        self.assertTrue(any("does not match admission" in error for error in errors), errors)

    def test_r0_legacy_bundle_is_accepted(self) -> None:
        self.assertEqual(
            permit_issue.validate_gate_bundle(self._bundle("R0")), []
        )


class AdmissionGateInputTests(unittest.TestCase):
    def test_load_attestations_round_trip(self) -> None:
        policy = _test_policy()
        attestation = _test_attestation(policy, paths=["tests/test_foo.py"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "attestations.json"
            path.write_text(json.dumps([attestation.__dict__]), encoding="utf-8")
            errors, loaded = load_attestations(path)

        self.assertEqual(errors, [])
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].principal, "agent-alpha")

    def test_load_attestations_rejects_unknown_fields(self) -> None:
        policy = _test_policy()
        document = _test_attestation(policy, paths=["tests/test_foo.py"]).__dict__
        document["unexpected"] = True
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "attestations.json"
            path.write_text(json.dumps([document]), encoding="utf-8")
            errors, loaded = load_attestations(path)

        self.assertTrue(errors)
        self.assertEqual(loaded, ())

    def test_load_quorum_policy_is_reviewer_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quorum.json"
            path.write_text(
                json.dumps(
                    {
                        "required_seats": 1,
                        "require_distinct_vendor": True,
                    }
                ),
                encoding="utf-8",
            )
            errors, policy = load_quorum_policy(path)

        self.assertEqual(errors, [])
        self.assertIsNotNone(policy)
        self.assertEqual(policy.required_seats, 1)
        self.assertTrue(policy.require_distinct_vendor)

    def test_load_quorum_policy_defaults_independence_to_true(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quorum.json"
            path.write_text(json.dumps({"required_seats": 2}), encoding="utf-8")
            errors, policy = load_quorum_policy(path)

        self.assertEqual(errors, [])
        assert policy is not None
        self.assertTrue(policy.require_distinct_vendor)
        self.assertTrue(policy.require_distinct_model_family)
        self.assertTrue(policy.require_distinct_framework)
        self.assertTrue(policy.require_distinct_context)

    def test_load_quorum_policy_requires_required_seats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quorum.json"
            path.write_text(json.dumps({"require_distinct_vendor": True}), encoding="utf-8")
            errors, policy = load_quorum_policy(path)

        self.assertTrue(errors)
        self.assertIsNone(policy)

    def test_load_quorum_policy_rejects_author_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quorum.json"
            path.write_text(
                json.dumps(
                    {
                        "required_seats": 1,
                        "author_principal": "author",
                    }
                ),
                encoding="utf-8",
            )
            errors, policy = load_quorum_policy(path)

        self.assertTrue(errors)
        self.assertIsNone(policy)


class AdmissionMainGateTests(unittest.TestCase):
    def test_r1_main_without_signed_registry_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = {
                "repo": REPO,
                "change_id": CHANGE,
                "verdict": "PASS",
                "subject": {
                    "base_sha": BASE,
                    "head_sha": HEAD,
                    "tree_sha": TREE,
                    "patch_digest": SUBJECT_PATCH,
                },
                "ci_oidc": {"verified": True, "repository": REPO},
            }
            raw_path = root / "raw.json"
            subject_path = root / "subject.json"
            test_path = root / "tests.json"
            hidden_path = root / "hidden.json"
            report_path = root / "report.json"
            raw_path.write_text(json.dumps(raw), encoding="utf-8")
            subject_path.write_text(
                json.dumps(
                    _subject_evidence(
                        files=[{"path": "tests/test_foo.py", "status": "M"}]
                    )
                ),
                encoding="utf-8",
            )
            test_path.write_text(
                json.dumps(
                    _test_evidence(
                        ["test_foo.Foo.test_one"], ["test_foo.Foo.test_one"]
                    )
                ),
                encoding="utf-8",
            )
            hidden_path.write_text(
                json.dumps(_hidden_report(["test_foo.Foo.test_one"])),
                encoding="utf-8",
            )
            argv = [
                "trusted-evidence",
                "--raw",
                str(raw_path),
                "--subject-evidence",
                str(subject_path),
                "--repo",
                REPO,
                "--pr",
                CHANGE,
                "--base",
                BASE,
                "--head",
                HEAD,
                "--policy",
                str(REPO_ROOT / "policies" / "change-harness.policy.json"),
                "--test-evidence",
                str(test_path),
                "--hidden-tests",
                str(hidden_path),
                "--out-evidence",
                str(root / "evidence.json"),
                "--out-report",
                str(report_path),
            ]

            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.dict(
                    "os.environ",
                    {
                        "GITHUB_ACTIONS": "",
                        "CI": "",
                        "CHANGE_HARNESS_REQUIRE_HIDDEN_TESTS": "",
                    },
                    clear=False,
                ),
                mock.patch.object(
                    trusted_evidence.subprocess,
                    "run",
                    side_effect=AssertionError("git must not run in the CI path"),
                ),
            ):
                self.assertEqual(trusted_evidence.main(), 1)

            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertTrue(
                any("signed seat registry" in error for error in report["verification"]["errors"])
            )

    def test_c0_main_produces_evidence_without_r1_gate(self) -> None:
        # The evidence producer no longer runs the R1+ admission gate for C0:
        # it emits a C0 evidence bundle with no admission/verification/quorum.
        # The fail-closed human-approval check lives in verify_documents and is
        # covered independently by test_verify_documents_characterization.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = {
                "repo": REPO,
                "change_id": CHANGE,
                "verdict": "PASS",
                "subject": {
                    "base_sha": BASE,
                    "head_sha": HEAD,
                    "tree_sha": TREE,
                    "patch_digest": SUBJECT_PATCH,
                },
                "ci_oidc": {"verified": True, "repository": REPO},
            }
            raw_path = root / "raw.json"
            subject_path = root / "subject.json"
            report_path = root / "report.json"
            evidence_path = root / "evidence.json"
            raw_path.write_text(json.dumps(raw), encoding="utf-8")
            subject_path.write_text(
                json.dumps(
                    _subject_evidence(
                        files=[{"path": "src/change_harness/keyless.py", "status": "M"}]
                    )
                ),
                encoding="utf-8",
            )
            test_path = root / "tests.json"
            test_path.write_text(
                json.dumps(
                    _test_evidence(
                        ["test_keyless.Keyless.test_one"],
                        ["test_keyless.Keyless.test_one"],
                    )
                ),
                encoding="utf-8",
            )
            argv = [
                "trusted-evidence",
                "--raw", str(raw_path),
                "--subject-evidence", str(subject_path),
                "--repo", REPO,
                "--pr", CHANGE,
                "--base", BASE,
                "--head", HEAD,
                "--policy",
                str(REPO_ROOT / "policies" / "universal.policy.json"),
                "--test-evidence", str(test_path),
                "--out-evidence", str(evidence_path),
                "--out-report", str(report_path),
            ]

            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.dict(
                    "os.environ",
                    {
                        "GITHUB_ACTIONS": "",
                        "CI": "",
                        "CHANGE_HARNESS_REQUIRE_HIDDEN_TESTS": "",
                    },
                    clear=False,
                ),
                mock.patch.object(
                    trusted_evidence.subprocess,
                    "run",
                    side_effect=AssertionError("git must not run in the CI path"),
                ),
            ):
                self.assertEqual(trusted_evidence.main(), 0)

            self.assertTrue(evidence_path.exists())
            self.assertFalse(report_path.exists())
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            self.assertEqual(evidence["policy"]["risk_class"], "C0")
            self.assertNotIn("admission", evidence)
            self.assertNotIn("verification", evidence)
            self.assertNotIn("admission_quorum", evidence)


WORKFLOW = REPO_ROOT / ".github" / "workflows" / "verdict.yml"


def _job_block(text: str, job: str) -> str:
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line == f"  {job}:":
            start = index
            break
    if start is None:
        raise AssertionError(f"job {job!r} not found")
    end = len(lines)
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if line.startswith("  ") and not line.startswith("    ") and line.strip().endswith(":"):
            end = index
            break
    return "\n".join(lines[start:end])


class VerdictWorkflowBoundaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_verify_job_has_no_pr_refs_or_diff_work(self) -> None:
        block = _job_block(self.text, "verify")

        for token in (
            "git fetch",
            "git diff",
            "git cat-file",
            "refs/pull",
            "pull_request.head",
            "head.sha",
            "files.json",
            "diff_paths.py",
            "--files",
        ):
            self.assertNotIn(token, block, token)

        self.assertIn("name: subject-evidence", block)
        self.assertIn("--subject-evidence", block)

    def test_test_job_computes_and_uploads_subject_evidence(self) -> None:
        block = _job_block(self.text, "test")

        self.assertNotIn("environment:", block)
        self.assertIn("scripts/subject_evidence.py", block)
        self.assertIn("name: subject-evidence", block)
        self.assertIn("--base", block)
        self.assertIn("--head", block)

def admission_document(**overrides: object) -> dict:
    document = {
        "schema": "change-harness/admission-inputs/v0.1",
        "subject": {
            "repo": REPO,
            "change_id": CHANGE,
            "base_sha": BASE,
            "head_sha": HEAD,
        },
        "ok": True,
        "required_seats": 1,
        "missing_seats": 0,
        "authority_set_hash": "sha256:" + "1" * 64,
        "accepted_principals": ["agent:alpha"],
        "attestation_set_digest": "sha256:" + "3" * 64,
        "registry": {
            "digest": "sha256:" + "2" * 64,
            "version": 1,
            "epoch": 1,
            "signature_key_id": "root-key",
            "signature_verified": True,
        },
        "rejections": [],
    }
    document.update(overrides)
    return document


class AdmissionInputsBindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, document: dict) -> Path:
        path = self.root / "admission-inputs.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def load(self, path: Path | None, required: bool = False):
        return load_admission_inputs(
            path,
            repo=REPO,
            change_id=CHANGE,
            base=BASE,
            head=HEAD,
            required=required,
        )

    def test_valid_document_binds_registry_and_authority(self) -> None:
        errors, payload = self.load(self.write(admission_document()))
        self.assertEqual(errors, [])
        assert payload is not None
        self.assertEqual(payload["registry_digest"], "sha256:" + "2" * 64)
        self.assertEqual(payload["registry_signature_key_id"], "root-key")
        self.assertEqual(payload["authority_set_hash"], "sha256:" + "1" * 64)
        self.assertEqual(payload["accepted_principals"], ["agent:alpha"])
        self.assertTrue(payload["verdict_digest"].startswith("sha256:"))

    def test_directory_path_is_rejected_with_clear_diagnostic(self) -> None:
        errors, payload = self.load(Path("."))
        self.assertTrue(
            any("path is a directory" in error and "admission inputs invalid" in error for error in errors),
            errors,
        )
        self.assertFalse(any("Errno" in error or "Is a directory" in error for error in errors), errors)
        self.assertIsNone(payload)

    def test_missing_file_path_is_rejected_with_clear_diagnostic(self) -> None:
        missing = self.root / "missing-admission-inputs.json"
        errors, payload = self.load(missing)
        self.assertTrue(
            any("path is missing" in error and str(missing) in error for error in errors),
            errors,
        )
        self.assertIsNone(payload)

    def test_missing_input_fails_when_required(self) -> None:
        errors, payload = self.load(None, required=True)
        self.assertTrue(errors)
        self.assertIsNone(payload)

    def test_missing_input_is_allowed_when_optional(self) -> None:
        errors, payload = self.load(None, required=False)
        self.assertEqual(errors, [])
        self.assertIsNone(payload)

    def test_subject_mismatch_fails(self) -> None:
        document = admission_document(subject={"repo": REPO, "change_id": CHANGE, "base_sha": BASE, "head_sha": "d" * 40})
        errors, payload = self.load(self.write(document))
        self.assertTrue(any("base/head" in error for error in errors), errors)
        self.assertIsNone(payload)

    def test_unsigned_registry_fails(self) -> None:
        registry = admission_document()["registry"] | {"signature_verified": False}
        errors, payload = self.load(self.write(admission_document(registry=registry)))
        self.assertTrue(any("not verified" in error for error in errors), errors)
        self.assertIsNone(payload)

    def test_failed_verdict_is_rejected(self) -> None:
        errors, payload = self.load(self.write(admission_document(ok=False)))
        self.assertTrue(errors)
        self.assertIsNone(payload)

    def test_missing_seats_is_rejected(self) -> None:
        errors, payload = self.load(self.write(admission_document(missing_seats=1)))
        self.assertTrue(any("missing seats" in error for error in errors), errors)
        self.assertIsNone(payload)

    def test_invalid_digest_is_rejected(self) -> None:
        errors, payload = self.load(self.write(admission_document(attestation_set_digest="sha256:short")))
        self.assertTrue(any("attestation set digest" in error for error in errors), errors)
        self.assertIsNone(payload)

    def test_unreadable_document_is_rejected(self) -> None:
        path = self.root / "broken.json"
        path.write_text("{not json", encoding="utf-8")
        errors, payload = self.load(path, required=True)
        self.assertTrue(errors)
        self.assertIsNone(payload)


if __name__ == "__main__":
    unittest.main()
