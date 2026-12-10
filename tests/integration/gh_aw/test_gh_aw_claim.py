"""Tests for the untrusted gh-aw reviewer-claim adapter.

The adapter validates a keyless workflow artifact. It must never turn that
artifact into authority: no signature, no permit, no workflow compile, and no
merge. These tests are the executable contract for Phase 0/1.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from change_harness import gh_aw
from change_harness.gh_aw import (
    Finding,
    ReviewerClaim,
    ReviewerClaimError,
    ReviewerSubject,
    SubjectClaim,
    load_reviewer_claim,
    parse_reviewer_claim,
    validate_reviewer_claim,
    validate_subject_claim,
)

ROOT = repo_root()
FIXTURES = ROOT / "tests" / "fixtures" / "gh_aw"
SCHEMA_PATH = ROOT / "spec" / "runtime" / "schemas" / "gh-aw-reviewer-output.schema.json"

SHA_A = "a" * 40
SHA_B = "b" * 40
SHA_C = "c" * 40
SHA_D = "d" * 40
REPO = "Agentic-Harness-Stack/change-harness"


def finding(**overrides: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "severity": "warning",
        "file": "src/change_harness/gh_aw.py",
        "line": 7,
        "rule_id": "GH-AW-001",
        "message": "This is an advisory finding, not authority.",
        "fingerprint": "f" * 64,
    }
    document.update(overrides)
    return document


def claim(**overrides: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "schema": gh_aw.SCHEMA,
        "recommendation": "NO_FINDINGS",
        "findings": [],
        "authorizes_merge": False,
    }
    document.update(overrides)
    return document


def subject(**overrides: Any) -> ReviewerSubject:
    values: dict[str, Any] = {
        "repo": REPO,
        "pr_number": 227,
        "base_sha": SHA_A,
        "head_sha": SHA_B,
        "tree_sha": SHA_C,
    }
    values.update(overrides)
    return ReviewerSubject(**values)


class PositiveClaimTests(unittest.TestCase):
    def test_minimal_claim_parses_without_authority(self) -> None:
        parsed = parse_reviewer_claim(claim())

        self.assertIsInstance(parsed, ReviewerClaim)
        self.assertEqual(parsed.schema, gh_aw.SCHEMA)
        self.assertEqual(parsed.recommendation, "NO_FINDINGS")
        self.assertEqual(parsed.findings, ())
        self.assertIsNone(parsed.subject_claim)
        self.assertFalse(parsed.authorizes_merge)

    def test_claim_with_findings_and_subject_parses(self) -> None:
        parsed = parse_reviewer_claim(
            claim(
                recommendation="REQUEST_CHANGES",
                findings=[finding()],
                subject_claim={
                    "repo": REPO,
                    "pr_number": 227,
                    "base_sha": SHA_A,
                    "head_sha": SHA_B,
                    "tree_sha": SHA_C,
                },
            )
        )

        self.assertEqual(parsed.recommendation, "REQUEST_CHANGES")
        self.assertEqual(len(parsed.findings), 1)
        self.assertIsInstance(parsed.findings[0], Finding)
        self.assertEqual(parsed.findings[0].severity, "warning")
        self.assertEqual(parsed.findings[0].line, 7)
        self.assertIsInstance(parsed.subject_claim, SubjectClaim)
        self.assertEqual(parsed.subject_claim.head_sha, SHA_B)
        self.assertFalse(parsed.authorizes_merge)

    def test_noop_recommendation_is_valid(self) -> None:
        parsed = parse_reviewer_claim(claim(recommendation="NOOP"))
        self.assertEqual(parsed.recommendation, "NOOP")

    def test_valid_fixture_loads_from_disk(self) -> None:
        parsed = load_reviewer_claim(FIXTURES / "reviewer-output.valid.json")

        self.assertEqual(parsed.recommendation, "REQUEST_CHANGES")
        self.assertEqual(len(parsed.findings), 2)
        self.assertEqual(parsed.findings[0].rule_id, "GH-AW-001")
        self.assertEqual(parsed.subject_claim.pr_number, 227)
        self.assertFalse(parsed.authorizes_merge)

    def test_bytes_and_json_text_are_accepted(self) -> None:
        raw = json.dumps(claim(findings=[finding()])).encode("utf-8")

        self.assertEqual(
            parse_reviewer_claim(raw).findings[0].message,
            parse_reviewer_claim(raw.decode("utf-8")).findings[0].message,
        )

    def test_line_zero_and_maximum_message_are_accepted(self) -> None:
        parsed = parse_reviewer_claim(
            claim(findings=[finding(line=0, message="m" * gh_aw.MAX_MESSAGE_LENGTH)])
        )
        self.assertEqual(parsed.findings[0].line, 0)
        self.assertEqual(len(parsed.findings[0].message), gh_aw.MAX_MESSAGE_LENGTH)

    def test_five_hundred_findings_are_accepted(self) -> None:
        findings = [
            finding(line=index, fingerprint=f"{index:064x}")
            for index in range(gh_aw.MAX_FINDINGS)
        ]
        parsed = parse_reviewer_claim(claim(findings=findings))
        self.assertEqual(len(parsed.findings), gh_aw.MAX_FINDINGS)

    def test_to_dict_round_trips_without_authority(self) -> None:
        document = claim(
            recommendation="REQUEST_CHANGES",
            findings=[finding()],
            subject_claim={"repo": REPO, "pr_number": 227},
        )
        parsed = parse_reviewer_claim(document)

        self.assertEqual(parsed.to_dict(), document)
        self.assertFalse(parsed.to_dict()["authorizes_merge"])

    def test_validate_reviewer_claim_accepts_parsed_claim(self) -> None:
        parsed = parse_reviewer_claim(claim())
        self.assertIs(validate_reviewer_claim(parsed), parsed)

    def test_constants_match_the_committed_schema(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        properties = schema["properties"]

        self.assertEqual(properties["schema"]["const"], gh_aw.SCHEMA)
        self.assertEqual(
            tuple(properties["recommendation"]["enum"]), gh_aw.RECOMMENDATIONS
        )
        self.assertEqual(properties["findings"]["maxItems"], gh_aw.MAX_FINDINGS)
        self.assertEqual(
            tuple(properties["findings"]["items"]["properties"]["severity"]["enum"]),
            gh_aw.SEVERITIES,
        )
        self.assertEqual(
            properties["findings"]["items"]["properties"]["message"]["maxLength"],
            gh_aw.MAX_MESSAGE_LENGTH,
        )
        self.assertEqual(properties["authorizes_merge"]["const"], False)


class MalformedClaimTests(unittest.TestCase):
    def assert_rejected(self, payload: object) -> None:
        with self.assertRaises(ReviewerClaimError):
            parse_reviewer_claim(payload)

    def test_non_object_payloads_are_rejected(self) -> None:
        for payload in (None, [], "looks good", 1, True, 1.5):
            with self.subTest(payload=payload):
                self.assert_rejected(payload)

    def test_malformed_json_is_rejected(self) -> None:
        for payload in ("", "{", "not json", '{"schema": }', b"\xff\xfe"):
            with self.subTest(payload=payload):
                self.assert_rejected(payload)

    def test_prose_fixture_is_rejected(self) -> None:
        with self.assertRaises(ReviewerClaimError):
            load_reviewer_claim(FIXTURES / "reviewer-output.prose.txt")

    def test_duplicate_json_keys_are_rejected(self) -> None:
        text = (
            '{"schema": "change-harness/gh-aw-reviewer-output/v1",'
            ' "recommendation": "NOOP", "findings": [],'
            ' "authorizes_merge": false, "findings": []}'
        )
        self.assert_rejected(text)

    def test_oversized_payload_is_rejected_before_parsing(self) -> None:
        self.assert_rejected(b" " * (gh_aw.MAX_CLAIM_BYTES + 1))

    def test_unknown_top_level_fields_are_rejected(self) -> None:
        for key in ("verdict", "evidence_digest", "signature", "extra"):
            with self.subTest(key=key):
                self.assert_rejected(claim(**{key: "APPROVE"}))

    def test_required_top_level_fields_are_rejected_when_missing(self) -> None:
        for key in ("schema", "recommendation", "findings", "authorizes_merge"):
            with self.subTest(key=key):
                document = claim()
                document.pop(key)
                self.assert_rejected(document)

    def test_wrong_schema_is_rejected(self) -> None:
        for value in ("change-harness/gh-aw-reviewer-output/v2", "", None):
            with self.subTest(value=value):
                self.assert_rejected(claim(schema=value))

    def test_recommendation_must_be_an_exact_enum_member(self) -> None:
        for value in ("APPROVE", "approve", "PASS", "NO_FINDINGS ", "", None, False):
            with self.subTest(value=value):
                self.assert_rejected(claim(recommendation=value))


class AuthorityClaimTests(unittest.TestCase):
    def test_authorizes_merge_true_is_rejected(self) -> None:
        with self.assertRaises(ReviewerClaimError):
            parse_reviewer_claim(claim(authorizes_merge=True))

    def test_authorizes_merge_truthy_non_boolean_is_rejected(self) -> None:
        for value in (1, 0, "false", None, [], {}):
            with self.subTest(value=value):
                with self.assertRaises(ReviewerClaimError):
                    parse_reviewer_claim(claim(authorizes_merge=value))

    def test_invalid_authority_fixture_is_rejected(self) -> None:
        with self.assertRaises(ReviewerClaimError):
            load_reviewer_claim(FIXTURES / "reviewer-output.invalid-authority.json")

    def test_direct_construction_cannot_authorize_a_merge(self) -> None:
        with self.assertRaises(ReviewerClaimError):
            ReviewerClaim(
                schema=gh_aw.SCHEMA,
                recommendation="NO_FINDINGS",
                findings=(),
                authorizes_merge=True,  # type: ignore[arg-type]
            )

    def test_module_exposes_no_authority_operations(self) -> None:
        for name in (
            "sign",
            "attest",
            "compile",
            "merge",
            "approve",
            "issue_permit",
            "build_permit",
        ):
            with self.subTest(name=name):
                self.assertFalse(hasattr(gh_aw, name))


class FindingValidationTests(unittest.TestCase):
    def assert_rejected(self, finding_document: object) -> None:
        with self.assertRaises(ReviewerClaimError):
            parse_reviewer_claim(claim(findings=[finding_document]))

    def test_findings_must_be_a_list_of_objects(self) -> None:
        for value in ({}, "finding", None, [None], ["text"]):
            with self.subTest(value=value):
                with self.assertRaises(ReviewerClaimError):
                    parse_reviewer_claim(claim(findings=value))

    def test_more_than_five_hundred_findings_are_rejected(self) -> None:
        findings = [
            finding(line=index, fingerprint=f"{index:064x}")
            for index in range(gh_aw.MAX_FINDINGS + 1)
        ]
        with self.assertRaises(ReviewerClaimError):
            parse_reviewer_claim(claim(findings=findings))

    def test_unknown_finding_fields_are_rejected(self) -> None:
        for key in ("authorizes_merge", "verdict", "suggestion", "extra"):
            with self.subTest(key=key):
                self.assert_rejected(finding(**{key: "x"}))

    def test_required_finding_fields_are_rejected_when_missing(self) -> None:
        for key in ("severity", "file", "line", "message"):
            with self.subTest(key=key):
                document = finding()
                document.pop(key)
                self.assert_rejected(document)

    def test_severity_must_be_an_exact_enum_member(self) -> None:
        for value in ("ERROR", "critical", "note", "", None, True):
            with self.subTest(value=value):
                self.assert_rejected(finding(severity=value))

    def test_line_must_be_a_non_negative_integer(self) -> None:
        for value in (-1, 1.0, "7", True, False, None):
            with self.subTest(value=value):
                self.assert_rejected(finding(line=value))

    def test_message_must_be_bounded_and_non_empty(self) -> None:
        for value in ("", "m" * (gh_aw.MAX_MESSAGE_LENGTH + 1), None, 7):
            with self.subTest(value=value):
                self.assert_rejected(finding(message=value))

    def test_file_must_be_a_non_empty_string(self) -> None:
        for value in ("", None, 7, ["src/app.py"]):
            with self.subTest(value=value):
                self.assert_rejected(finding(file=value))

    def test_optional_text_fields_must_be_strings(self) -> None:
        for key in ("rule_id", "fingerprint"):
            for value in (7, None, ["x"], {"x": 1}):
                with self.subTest(key=key, value=value):
                    self.assert_rejected(finding(**{key: value}))

    def test_identical_findings_are_rejected(self) -> None:
        duplicate = finding()
        with self.assertRaises(ReviewerClaimError):
            parse_reviewer_claim(claim(findings=[duplicate, dict(duplicate)]))

    def test_duplicate_fingerprints_are_rejected(self) -> None:
        first = finding(fingerprint="f" * 64)
        second = finding(message="A different message.", fingerprint="f" * 64)
        with self.assertRaises(ReviewerClaimError):
            parse_reviewer_claim(claim(findings=[first, second]))

    def test_duplicate_locations_with_same_message_are_rejected(self) -> None:
        first = finding(fingerprint="1" * 64)
        second = finding(fingerprint="2" * 64)
        with self.assertRaises(ReviewerClaimError):
            parse_reviewer_claim(claim(findings=[first, second]))

    def test_distinct_findings_at_the_same_line_are_accepted(self) -> None:
        parsed = parse_reviewer_claim(
            claim(
                findings=[
                    finding(message="First distinct finding."),
                    finding(message="Second distinct finding.", fingerprint="e" * 64),
                ]
            )
        )
        self.assertEqual(len(parsed.findings), 2)


class SubjectClaimTests(unittest.TestCase):
    def mismatched(self, claimed: dict[str, Any], authoritative: ReviewerSubject) -> None:
        with self.assertRaises(ReviewerClaimError):
            parse_reviewer_claim(
                claim(subject_claim=claimed),
                subject=authoritative,
            )

    def test_matching_subject_is_accepted(self) -> None:
        parsed = parse_reviewer_claim(
            claim(
                subject_claim={
                    "repo": REPO,
                    "pr_number": 227,
                    "base_sha": SHA_A,
                    "head_sha": SHA_B,
                    "tree_sha": SHA_C,
                }
            ),
            subject=subject(),
        )
        self.assertEqual(parsed.subject_claim.tree_sha, SHA_C)

    def test_partial_claim_subject_is_accepted_when_authoritative(self) -> None:
        parsed = parse_reviewer_claim(
            claim(subject_claim={"head_sha": SHA_B}),
            subject=subject(),
        )
        self.assertEqual(parsed.subject_claim.head_sha, SHA_B)

    def test_subject_can_be_supplied_as_a_mapping(self) -> None:
        parsed = parse_reviewer_claim(
            claim(subject_claim={"pr_number": 227}),
            subject={"repo": REPO, "pr_number": 227},
        )
        self.assertEqual(parsed.subject_claim.pr_number, 227)

    def test_each_subject_field_mismatch_fails(self) -> None:
        cases = {
            "repo": "other/repo",
            "pr_number": 228,
            "base_sha": SHA_D,
            "head_sha": SHA_D,
            "tree_sha": SHA_D,
        }
        for field, value in cases.items():
            with self.subTest(field=field):
                self.mismatched({field: value}, subject())

    def test_claimed_field_missing_from_authoritative_subject_fails(self) -> None:
        self.mismatched(
            {"tree_sha": SHA_C},
            ReviewerSubject(repo=REPO, pr_number=227),
        )

    def test_subject_claim_must_match_the_schema_shape(self) -> None:
        for value in ("repo", [], None, 7):
            with self.subTest(value=value):
                with self.assertRaises(ReviewerClaimError):
                    parse_reviewer_claim(claim(subject_claim=value))

    def test_unknown_subject_claim_fields_are_rejected(self) -> None:
        for key in ("workflow", "run_id", "authorizes_merge", "extra"):
            with self.subTest(key=key):
                with self.assertRaises(ReviewerClaimError):
                    parse_reviewer_claim(claim(subject_claim={key: "x"}))

    def test_pr_number_must_be_a_positive_integer(self) -> None:
        for value in (0, -1, 1.0, True, "227", None):
            with self.subTest(value=value):
                with self.assertRaises(ReviewerClaimError):
                    parse_reviewer_claim(claim(subject_claim={"pr_number": value}))

    def test_sha_fields_must_be_lowercase_hex(self) -> None:
        for value in ("A" * 40, "a" * 39, "a" * 41, "g" * 40, "", None, 1):
            with self.subTest(value=value):
                with self.assertRaises(ReviewerClaimError):
                    parse_reviewer_claim(claim(subject_claim={"head_sha": value}))

    def test_explicit_subject_validation_helper(self) -> None:
        parsed = parse_reviewer_claim(
            claim(subject_claim={"head_sha": SHA_B}),
        )
        validate_subject_claim(parsed, subject())
        with self.assertRaises(ReviewerClaimError):
            validate_subject_claim(parsed, subject(head_sha=SHA_D))

    def test_authoritative_subject_rejects_unknown_fields(self) -> None:
        with self.assertRaises(ReviewerClaimError):
            ReviewerSubject.from_mapping({"repo": REPO, "run_id": "1"})

    def test_authoritative_subject_requires_an_actual_value(self) -> None:
        with self.assertRaises(ReviewerClaimError):
            ReviewerSubject()

    def test_authoritative_subject_rejects_unknown_type(self) -> None:
        with self.assertRaises(TypeError):
            parse_reviewer_claim(claim(), subject="repo")  # type: ignore[arg-type]


class FileLoadingTests(unittest.TestCase):
    def test_missing_file_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(OSError):
                load_reviewer_claim(Path(tmp) / "missing.json")

    def test_oversized_file_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "huge.json"
            path.write_bytes(b" " * (gh_aw.MAX_CLAIM_BYTES + 1))
            with self.assertRaises(ReviewerClaimError):
                load_reviewer_claim(path)


if __name__ == "__main__":
    unittest.main()
