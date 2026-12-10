from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
sys.path.insert(0, str(REPO_ROOT / "src"))

from change_harness.verification.hidden_tests import (  # noqa: E402
    PASS_STATUS,
    REPORT_SCHEMA,
    SCHEMA,
    binding_digest,
    compare_results,
    load_binding,
    validate_binding,
)

TEST_IDS = [
    "hidden.suite.Alpha.test_one",
    "hidden.suite.Beta.test_two",
]
SECRET = "ghp_" + "a" * 36


def make_binding(**overrides: object) -> dict:
    document: dict = {
        "schema": SCHEMA,
        "repo": "acme/private-hidden-tests",
        "ref": "a" * 40,
        "test_ids": list(TEST_IDS),
    }
    document.update(overrides)
    return document


def make_result(status: str = PASS_STATUS) -> dict:
    return {"status": status, "duration": 0.25, "detail": ""}


def make_results(ids: list[str] | None = None, status: str = PASS_STATUS) -> dict:
    selected = TEST_IDS if ids is None else ids
    return {test_id: make_result(status) for test_id in selected}


class BindingValidationTests(unittest.TestCase):
    def test_valid_binding_has_no_errors(self) -> None:
        self.assertEqual(validate_binding(make_binding()), [])
        self.assertEqual(
            validate_binding(
                make_binding(runner="self-hosted", expected_minimum=2)
            ),
            [],
        )
        self.assertEqual(
            validate_binding(make_binding(runner_label="self-hosted")),
            [],
        )

    def test_runner_label_alias_and_runner_are_mutually_exclusive(self) -> None:
        errors = validate_binding(
            make_binding(runner="one", runner_label="two")
        )
        self.assertTrue(any("both" in error for error in errors))

    def test_schema_mismatch_is_rejected(self) -> None:
        errors = validate_binding(make_binding(schema="other/v9"))
        self.assertTrue(any("schema" in error for error in errors))

    def test_non_object_binding_is_rejected(self) -> None:
        for value in ([], "binding", 1, None):
            with self.subTest(value=value):
                self.assertTrue(validate_binding(value))

    def test_duplicate_test_ids_are_rejected(self) -> None:
        errors = validate_binding(
            make_binding(test_ids=[TEST_IDS[0], TEST_IDS[0]])
        )
        self.assertTrue(any("duplicate" in error for error in errors))

    def test_empty_or_malformed_test_ids_are_rejected(self) -> None:
        for value in ([], "hidden.suite.Alpha.test_one", [""], [1], [None]):
            with self.subTest(value=value):
                self.assertTrue(validate_binding(make_binding(test_ids=value)))

    def test_single_part_test_ids_are_accepted(self) -> None:
        self.assertEqual(
            validate_binding(make_binding(test_ids=["test_alpha"])),
            [],
        )

    def test_path_like_test_ids_are_rejected(self) -> None:
        for value in (
            "",
            "/tmp/hidden.Tests.test_one",
            "C:\\hidden\\test_one",
            "hidden..test_one",
            "hidden.suite test_one",
            SECRET,
        ):
            with self.subTest(value=value):
                self.assertTrue(validate_binding(make_binding(test_ids=[value])))

    def test_bad_repo_is_rejected(self) -> None:
        for value in (
            "",
            "owner",
            "/owner/name",
            "owner/",
            "owner/name/extra",
            "https://github.com/owner/name",
            "owner\\name",
            "owner/../name",
            "owner/..",
            "../owner/name",
            "C:/tmp/repo",
        ):
            with self.subTest(value=value):
                self.assertTrue(validate_binding(make_binding(repo=value)))

    def test_empty_or_invalid_ref_is_rejected(self) -> None:
        for value in (
            "",
            "   ",
            "/home/operator/hidden-tests",
            "C:\\hidden-tests",
            "~/hidden-tests",
            "main branch",
            "main..next",
            "refs/heads/x@{1}",
            "a" * 40 + "?",
        ):
            with self.subTest(value=value):
                self.assertTrue(validate_binding(make_binding(ref=value)))

    def test_only_full_commit_shas_are_accepted_as_refs(self) -> None:
        for value in ("a" * 40, "b" * 64):
            with self.subTest(value=value):
                self.assertEqual(validate_binding(make_binding(ref=value)), [])
        for value in ("main", "release/1.0", "refs/tags/v1.2.3", "A" * 40):
            with self.subTest(value=value):
                self.assertTrue(validate_binding(make_binding(ref=value)))

    def test_unknown_fields_are_rejected(self) -> None:
        document = make_binding()
        document["test_idz"] = ["hidden.suite.Alpha.test_one"]
        errors = validate_binding(document)
        self.assertTrue(any("unknown field" in error for error in errors))

    def test_expected_minimum_must_be_a_positive_integer_within_the_set(self) -> None:
        for value in (0, -1, True, "2", 3):
            with self.subTest(value=value):
                self.assertTrue(
                    validate_binding(make_binding(expected_minimum=value))
                )
        self.assertEqual(validate_binding(make_binding(expected_minimum=1)), [])

    def test_secret_like_binding_values_are_rejected_without_echoing_them(self) -> None:
        for field in ("repo", "ref", "runner"):
            with self.subTest(field=field):
                errors = validate_binding(make_binding(**{field: SECRET}))
                self.assertTrue(errors)
                self.assertNotIn(SECRET, "\n".join(errors))

    def test_absolute_path_runner_is_rejected(self) -> None:
        for value in ("/tmp/runner", "C:\\runner", "runner/linux", "runner\\linux"):
            with self.subTest(value=value):
                self.assertTrue(validate_binding(make_binding(runner=value)))


class LoadBindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, name: str, content: str) -> Path:
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_loads_a_valid_binding(self) -> None:
        path = self.write("binding.json", json.dumps(make_binding()))
        document, errors = load_binding(path)
        self.assertEqual(errors, [])
        self.assertIsNotNone(document)
        assert document is not None
        self.assertEqual(document["repo"], "acme/private-hidden-tests")
        self.assertEqual(document["test_ids"], TEST_IDS)

    def test_missing_file_fails_closed(self) -> None:
        document, errors = load_binding(self.root / "missing.json")
        self.assertIsNone(document)
        self.assertTrue(errors)

    def test_malformed_json_fails_closed(self) -> None:
        path = self.write("bad.json", "{not json")
        document, errors = load_binding(path)
        self.assertIsNone(document)
        self.assertTrue(errors)

    def test_non_object_json_fails_closed(self) -> None:
        path = self.write("list.json", "[]")
        document, errors = load_binding(path)
        self.assertIsNone(document)
        self.assertTrue(errors)

    def test_invalid_binding_is_not_returned(self) -> None:
        path = self.write(
            "duplicate.json",
            json.dumps(make_binding(test_ids=[TEST_IDS[0], TEST_IDS[0]])),
        )
        document, errors = load_binding(path)
        self.assertIsNone(document)
        self.assertTrue(errors)


class BindingDigestTests(unittest.TestCase):
    def test_digest_is_order_independent_and_format_independent(self) -> None:
        first = make_binding(test_ids=list(TEST_IDS))
        second = make_binding(test_ids=list(reversed(TEST_IDS)))
        self.assertEqual(binding_digest(first), binding_digest(second))
        self.assertTrue(binding_digest(first).startswith("sha256:"))

    def test_digest_changes_when_the_id_set_changes(self) -> None:
        original = make_binding()
        shortened = make_binding(test_ids=[TEST_IDS[0]])
        self.assertNotEqual(binding_digest(original), binding_digest(shortened))

    def test_digest_rejects_invalid_bindings(self) -> None:
        with self.assertRaises(ValueError):
            binding_digest(make_binding(test_ids=[]))


class CompareResultsTests(unittest.TestCase):
    def test_every_expected_test_passes(self) -> None:
        report = compare_results(make_binding(), make_results())
        self.assertTrue(report["ok"])
        self.assertEqual(report["schema"], REPORT_SCHEMA)
        self.assertEqual(report["binding_digest"], binding_digest(make_binding()))
        self.assertEqual(report["expected_count"], len(TEST_IDS))
        self.assertEqual(report["actual_count"], len(TEST_IDS))
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["failed"], [])
        self.assertEqual(report["extra"], [])
        self.assertNotIn("errors", report)

    def test_missing_expected_test_fails(self) -> None:
        report = compare_results(make_binding(), make_results(ids=TEST_IDS[:1]))
        self.assertFalse(report["ok"])
        self.assertEqual(report["missing"], [TEST_IDS[1]])
        self.assertEqual(report["failed"], [])

    def test_failed_expected_test_fails(self) -> None:
        actual = make_results()
        actual[TEST_IDS[0]] = make_result("fail")
        report = compare_results(make_binding(), actual)
        self.assertFalse(report["ok"])
        self.assertEqual(report["failed"], [TEST_IDS[0]])

    def test_skipped_or_passed_spelling_is_not_pass(self) -> None:
        for status in ("skipped", "passed"):
            with self.subTest(status=status):
                actual = make_results()
                actual[TEST_IDS[0]] = make_result(status)
                report = compare_results(make_binding(), actual)
                self.assertFalse(report["ok"])
                self.assertEqual(report["failed"], [TEST_IDS[0]])

    def test_malformed_actual_entry_fails_closed(self) -> None:
        for value in ("pass", {"detail": "no status"}, {"status": None}, None):
            with self.subTest(value=value):
                actual = make_results()
                actual[TEST_IDS[0]] = value
                report = compare_results(make_binding(), actual)
                self.assertFalse(report["ok"])
                self.assertEqual(report["failed"], [TEST_IDS[0]])

    def test_extra_ids_are_advisory(self) -> None:
        actual = make_results()
        actual["hidden.suite.Extra.test_extra"] = make_result()
        report = compare_results(make_binding(), actual)
        self.assertTrue(report["ok"])
        self.assertEqual(report["extra"], ["hidden.suite.Extra.test_extra"])
        self.assertEqual(report["actual_count"], len(TEST_IDS) + 1)

    def test_unsafe_extra_ids_are_not_echoed(self) -> None:
        actual = make_results()
        actual["/home/alice/.ssh/id_ed25519"] = make_result()
        actual[SECRET] = make_result()
        report = compare_results(make_binding(), actual)
        rendered = json.dumps(report)
        self.assertNotIn("/home/alice", rendered)
        self.assertNotIn(SECRET, rendered)
        self.assertEqual(report["extra"], [])

    def test_failure_of_an_extra_id_is_advisory(self) -> None:
        actual = make_results()
        actual["hidden.suite.Extra.test_extra"] = make_result("fail")
        report = compare_results(make_binding(), actual)
        self.assertTrue(report["ok"])
        self.assertEqual(report["extra"], ["hidden.suite.Extra.test_extra"])
        self.assertEqual(report["failed"], [])

    def test_changed_expected_set_fails(self) -> None:
        actual = make_results(ids=[TEST_IDS[0]])
        actual["hidden.suite.Other.test_replacement"] = make_result()
        report = compare_results(make_binding(), actual)
        self.assertFalse(report["ok"])
        self.assertEqual(report["missing"], [TEST_IDS[1]])
        self.assertEqual(
            report["extra"], ["hidden.suite.Other.test_replacement"]
        )

    def test_actual_results_must_be_a_mapping(self) -> None:
        report = compare_results(make_binding(), [make_result()])
        self.assertFalse(report["ok"])
        self.assertTrue(report["errors"])

    def test_non_string_actual_ids_fail_closed(self) -> None:
        actual = make_results()
        actual[1] = make_result()
        report = compare_results(make_binding(), actual)
        self.assertFalse(report["ok"])
        self.assertTrue(report["errors"])

    def test_invalid_binding_never_passes(self) -> None:
        report = compare_results(make_binding(test_ids=[]), make_results())
        self.assertFalse(report["ok"])
        self.assertEqual(report["expected_count"], 0)
        self.assertTrue(report["errors"])

    def test_report_does_not_copy_details_durations_or_secrets(self) -> None:
        marker = "/home/operator/.ssh/id_ed25519 " + SECRET
        actual = make_results()
        actual[TEST_IDS[0]] = {
            "status": "fail",
            "duration": 99.5,
            "detail": marker,
        }
        report = compare_results(make_binding(), actual)
        self.assertFalse(report["ok"])
        payload = json.dumps(report, sort_keys=True)
        self.assertIn(TEST_IDS[0], report["failed"])
        self.assertNotIn(marker, payload)
        self.assertNotIn("/home/operator", payload)
        self.assertNotIn(SECRET, payload)
        self.assertNotIn("duration", payload)
        self.assertNotIn("detail", payload)

    def test_report_is_deterministic_across_id_order(self) -> None:
        first = compare_results(make_binding(), make_results())
        second = compare_results(
            make_binding(test_ids=list(reversed(TEST_IDS))),
            dict(reversed(list(make_results().items()))),
        )
        self.assertEqual(
            json.dumps(first, sort_keys=True),
            json.dumps(second, sort_keys=True),
        )


if __name__ == "__main__":
    unittest.main()
