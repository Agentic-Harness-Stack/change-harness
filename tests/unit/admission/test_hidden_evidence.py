from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = repo_root()
sys.path.insert(0, str(REPO_ROOT / "src"))

from change_harness.verification import hidden_tests  # noqa: E402
from change_harness.verification.hidden_evidence import (  # noqa: E402
    RESULTS_SCHEMA,
    SCHEMA,
    binding_digest,
    load_binding_and_results,
    verify_evidence,
)
from change_harness.verification.verify import digest  # noqa: E402

TEST_IDS = [
    "hidden.suite.Alpha.test_one",
    "hidden.suite.Beta.test_two",
]
SECRET = "ghp_" + "a" * 36
UNSAFE_PATH = "/home/alice/.ssh/id_ed25519"


def make_binding(**overrides: object) -> dict:
    document: dict = {
        "schema": hidden_tests.SCHEMA,
        "repo": "acme/private-hidden-tests",
        "ref": "a" * 40,
        "test_ids": list(TEST_IDS),
    }
    document.update(overrides)
    return document


def make_result(status: str = "pass") -> dict:
    return {"status": status, "duration": 0.25, "detail": ""}


def make_results(ids: list[str] | None = None, status: str = "pass") -> dict:
    selected = TEST_IDS if ids is None else ids
    return {test_id: make_result(status) for test_id in selected}


def make_runner_document(**overrides: object) -> dict:
    document: dict = {
        "schema": RESULTS_SCHEMA,
        "ids": list(TEST_IDS),
        "succeeded": list(TEST_IDS),
        "skipped": [],
        "failures": [],
        "errors": [],
        "deleted": [],
        "tampered": [],
        "path_additions": [],
        "foreign_modules": [],
        "isolated": True,
    }
    document.update(overrides)
    return document


def pin(binding: dict | None = None) -> str:
    return binding_digest(make_binding() if binding is None else binding)


class SchemaTests(unittest.TestCase):
    def test_schema_is_the_evidence_layer_version(self) -> None:
        self.assertEqual(SCHEMA, "change-harness/hidden-evidence/v0.1")

    def test_binding_digest_matches_the_binding_validator(self) -> None:
        self.assertEqual(
            binding_digest(make_binding()),
            hidden_tests.binding_digest(make_binding()),
        )
        self.assertTrue(binding_digest(make_binding()).startswith("sha256:"))

    def test_binding_digest_is_order_independent(self) -> None:
        first = make_binding(test_ids=list(TEST_IDS))
        second = make_binding(test_ids=list(reversed(TEST_IDS)))
        self.assertEqual(binding_digest(first), binding_digest(second))

    def test_binding_digest_rejects_invalid_bindings(self) -> None:
        with self.assertRaises(ValueError):
            binding_digest(make_binding(test_ids=[]))


class VerifyEvidencePassTests(unittest.TestCase):
    def test_valid_evidence_passes(self) -> None:
        binding = make_binding()
        results = make_results()
        report = verify_evidence(binding, results, pinned_digest=pin(binding))

        self.assertEqual(
            set(report),
            {
                "schema",
                "binding_digest",
                "results_digest",
                "expected_count",
                "actual_count",
                "missing",
                "failed",
                "extra",
                "ok",
            },
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["schema"], SCHEMA)
        self.assertEqual(report["binding_digest"], binding_digest(binding))
        self.assertEqual(
            report["results_digest"],
            digest({test_id: {"status": "pass"} for test_id in TEST_IDS}),
        )
        self.assertEqual(report["expected_count"], len(TEST_IDS))
        self.assertEqual(report["actual_count"], len(TEST_IDS))
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["failed"], [])
        self.assertEqual(report["extra"], [])

    def test_safe_extra_ids_are_advisory(self) -> None:
        results = make_results()
        results["hidden.suite.Extra.test_ok"] = make_result()
        report = verify_evidence(
            make_binding(), results, pinned_digest=pin()
        )

        self.assertTrue(report["ok"])
        self.assertEqual(report["extra"], ["hidden.suite.Extra.test_ok"])
        self.assertEqual(report["actual_count"], len(TEST_IDS) + 1)

    def test_failed_safe_extra_id_is_advisory(self) -> None:
        results = make_results()
        results["hidden.suite.Extra.test_bad"] = make_result("fail")
        report = verify_evidence(
            make_binding(), results, pinned_digest=pin()
        )

        self.assertTrue(report["ok"])
        self.assertEqual(report["extra"], ["hidden.suite.Extra.test_bad"])
        self.assertEqual(report["failed"], [])

    def test_nested_results_document_under_the_evidence_schema_passes(self) -> None:
        report = verify_evidence(
            make_binding(),
            {"schema": SCHEMA, "results": make_results()},
            pinned_digest=pin(),
        )
        self.assertTrue(report["ok"])

    def test_runner_result_document_passes(self) -> None:
        document = make_runner_document()
        report = verify_evidence(make_binding(), document, pinned_digest=pin())

        self.assertTrue(report["ok"])
        self.assertEqual(report["actual_count"], len(TEST_IDS))
        self.assertEqual(
            report["results_digest"],
            digest({test_id: {"status": "pass"} for test_id in TEST_IDS}),
        )

    def test_safe_extra_runner_ids_are_advisory(self) -> None:
        document = make_runner_document(
            ids=[*TEST_IDS, "hidden.suite.Extra.test_ok"],
            succeeded=[*TEST_IDS, "hidden.suite.Extra.test_ok"],
        )
        report = verify_evidence(make_binding(), document, pinned_digest=pin())

        self.assertTrue(report["ok"])
        self.assertEqual(report["extra"], ["hidden.suite.Extra.test_ok"])

    def test_deleted_extra_id_is_ignored(self) -> None:
        results = make_results()
        results["hidden.suite.Extra.test_old"] = {"deleted": True}
        report = verify_evidence(
            make_binding(), results, pinned_digest=pin()
        )

        self.assertTrue(report["ok"])
        self.assertEqual(report["extra"], [])

    def test_deleted_false_marker_does_not_delete(self) -> None:
        results = make_results()
        results[TEST_IDS[0]] = {"deleted": False, "status": "pass"}
        report = verify_evidence(
            make_binding(), results, pinned_digest=pin()
        )

        self.assertTrue(report["ok"])
        self.assertEqual(report["missing"], [])


class VerifyEvidenceFailureTests(unittest.TestCase):
    def test_missing_expected_test_fails(self) -> None:
        report = verify_evidence(
            make_binding(),
            make_results(ids=TEST_IDS[:1]),
            pinned_digest=pin(),
        )

        self.assertFalse(report["ok"])
        self.assertEqual(report["missing"], [TEST_IDS[1]])
        self.assertEqual(report["failed"], [])

    def test_failed_expected_test_fails(self) -> None:
        results = make_results()
        results[TEST_IDS[0]] = make_result("fail")
        report = verify_evidence(make_binding(), results, pinned_digest=pin())

        self.assertFalse(report["ok"])
        self.assertEqual(report["failed"], [TEST_IDS[0]])

    def test_skipped_or_string_status_is_not_pass(self) -> None:
        for status in ("skipped", "passed", "pass"):
            with self.subTest(status=status):
                results = make_results()
                results[TEST_IDS[0]] = status
                report = verify_evidence(
                    make_binding(), results, pinned_digest=pin()
                )
                self.assertFalse(report["ok"])
                self.assertEqual(report["failed"], [TEST_IDS[0]])

    def test_deleted_expected_test_is_missing_never_pass(self) -> None:
        for marker in (
            {"deleted": True},
            {"deleted": True, "status": "pass"},
        ):
            with self.subTest(marker=marker):
                results = make_results()
                results[TEST_IDS[0]] = marker
                report = verify_evidence(
                    make_binding(), results, pinned_digest=pin()
                )
                self.assertFalse(report["ok"])
                self.assertEqual(report["missing"], [TEST_IDS[0]])
                self.assertEqual(report["failed"], [])

    def test_status_deleted_string_is_not_a_deleted_marker(self) -> None:
        results = make_results()
        results[TEST_IDS[0]] = {"status": "deleted"}
        report = verify_evidence(make_binding(), results, pinned_digest=pin())

        self.assertFalse(report["ok"])
        self.assertEqual(report["failed"], [TEST_IDS[0]])
        self.assertEqual(report["missing"], [])

    def test_bare_deleted_string_is_not_a_deleted_marker(self) -> None:
        results = make_results()
        results[TEST_IDS[0]] = "deleted"
        report = verify_evidence(make_binding(), results, pinned_digest=pin())

        self.assertFalse(report["ok"])
        self.assertEqual(report["failed"], [TEST_IDS[0]])
        self.assertEqual(report["missing"], [])

    def test_non_boolean_deleted_markers_fail_closed(self) -> None:
        for marker in (1, 0, "true", "false", None, [], {}):
            with self.subTest(marker=marker):
                results = make_results()
                results[TEST_IDS[0]] = {"deleted": marker}
                report = verify_evidence(
                    make_binding(), results, pinned_digest=pin()
                )
                self.assertFalse(report["ok"])
                self.assertIn("boolean", " ".join(report["errors"]))

    def test_deleted_runner_id_is_missing(self) -> None:
        document = make_runner_document(
            ids=list(TEST_IDS),
            succeeded=[TEST_IDS[1]],
            deleted=[TEST_IDS[0]],
        )
        report = verify_evidence(make_binding(), document, pinned_digest=pin())

        self.assertFalse(report["ok"])
        self.assertEqual(report["missing"], [TEST_IDS[0]])
        self.assertEqual(report["failed"], [])

    def test_mixed_results_and_runner_outcome_lists_fail_closed(self) -> None:
        for key, value in (
            ("ids", list(TEST_IDS)),
            ("succeeded", list(TEST_IDS)),
            ("skipped", []),
            ("failures", [TEST_IDS[0]]),
            ("errors", []),
            ("deleted", [TEST_IDS[0]]),
        ):
            with self.subTest(key=key):
                document = {
                    "schema": SCHEMA,
                    "results": make_results(),
                    key: value,
                }
                report = verify_evidence(
                    make_binding(), document, pinned_digest=pin()
                )
                self.assertFalse(report["ok"])
                self.assertIn("mix", " ".join(report["errors"]))

    def test_runner_document_requires_isolated_true(self) -> None:
        for document in (
            {
                key: value
                for key, value in make_runner_document().items()
                if key != "isolated"
            },
            make_runner_document(isolated=False),
            make_runner_document(isolated="true"),
        ):
            with self.subTest(document=document):
                report = verify_evidence(
                    make_binding(), document, pinned_digest=pin()
                )
                self.assertFalse(report["ok"])
                self.assertIn("isolated", " ".join(report["errors"]))

    def test_result_document_without_a_shape_fails_closed(self) -> None:
        for document in (
            {"schema": RESULTS_SCHEMA},
            {"schema": SCHEMA},
        ):
            with self.subTest(document=document):
                report = verify_evidence(
                    make_binding(), document, pinned_digest=pin()
                )
                self.assertFalse(report["ok"])
                self.assertTrue(report["errors"])

    def test_bare_mapping_with_reserved_metadata_fails_closed(self) -> None:
        for key, value in (
            ("tampered", ["TestCase.run"]),
            ("path_additions", [UNSAFE_PATH]),
            ("foreign_modules", ["sitecustomize"]),
            ("isolated", False),
            ("error", "runner " + UNSAFE_PATH),
            ("ids", list(TEST_IDS)),
            ("succeeded", list(TEST_IDS)),
            ("skipped", []),
            ("failures", []),
            ("errors", []),
            ("deleted", []),
            ("results", make_results()),
        ):
            with self.subTest(key=key):
                results = make_results()
                results[key] = value
                report = verify_evidence(
                    make_binding(), results, pinned_digest=pin()
                )
                rendered = json.dumps(report, sort_keys=True)
                self.assertFalse(report["ok"])
                self.assertIn("schema", " ".join(report["errors"]))
                self.assertNotIn(UNSAFE_PATH, rendered)
                self.assertNotIn("TestCase.run", rendered)

    def test_nested_results_metadata_is_checked(self) -> None:
        for overrides in (
            {"tampered": ["TestCase.run"]},
            {"path_additions": [UNSAFE_PATH]},
            {"foreign_modules": ["sitecustomize"]},
            {"isolated": False},
            {"error": "runner " + UNSAFE_PATH},
        ):
            with self.subTest(overrides=overrides):
                document = {
                    "schema": SCHEMA,
                    "results": make_results(),
                    **overrides,
                }
                report = verify_evidence(
                    make_binding(), document, pinned_digest=pin()
                )
                rendered = json.dumps(report, sort_keys=True)
                self.assertFalse(report["ok"])
                self.assertNotIn(UNSAFE_PATH, rendered)
                self.assertNotIn("TestCase.run", rendered)

    def test_runner_failure_for_an_expected_id_fails(self) -> None:
        document = make_runner_document(
            ids=list(TEST_IDS),
            succeeded=[TEST_IDS[1]],
            failures=[TEST_IDS[0]],
        )
        report = verify_evidence(make_binding(), document, pinned_digest=pin())

        self.assertFalse(report["ok"])
        self.assertEqual(report["failed"], [TEST_IDS[0]])

    def test_missing_pinned_digest_fails(self) -> None:
        report = verify_evidence(make_binding(), make_results())
        self.assertFalse(report["ok"])
        self.assertIn("pinned_digest", " ".join(report["errors"]))

    def test_malformed_pinned_digest_fails(self) -> None:
        for value in ("", "deadbeef", "sha256:xyz", "sha256:" + "A" * 64, 1):
            with self.subTest(value=value):
                report = verify_evidence(
                    make_binding(), make_results(), pinned_digest=value
                )
                self.assertFalse(report["ok"])
                self.assertIn("malformed", " ".join(report["errors"]))

    def test_pinned_digest_mismatch_fails(self) -> None:
        report = verify_evidence(
            make_binding(),
            make_results(),
            pinned_digest="sha256:" + "0" * 64,
        )
        self.assertFalse(report["ok"])
        self.assertIn("pinned", " ".join(report["errors"]))

    def test_invalid_binding_fails(self) -> None:
        for binding in (
            make_binding(schema="other/v9"),
            make_binding(test_ids=[]),
            make_binding(test_ids=[TEST_IDS[0], TEST_IDS[0]]),
            [],
            None,
        ):
            with self.subTest(binding=binding):
                report = verify_evidence(
                    binding, make_results(), pinned_digest=pin()
                )
                self.assertFalse(report["ok"])
                self.assertTrue(report["errors"])

    def test_results_must_be_a_mapping(self) -> None:
        report = verify_evidence(
            make_binding(), [make_result()], pinned_digest=pin()
        )
        self.assertFalse(report["ok"])
        self.assertTrue(report["errors"])

    def test_non_string_result_ids_fail_closed(self) -> None:
        results = make_results()
        results[1] = make_result()
        report = verify_evidence(make_binding(), results, pinned_digest=pin())
        self.assertFalse(report["ok"])
        self.assertTrue(report["errors"])

    def test_wrong_results_schema_fails(self) -> None:
        document = {"schema": "change-harness/other/v9", "results": make_results()}
        report = verify_evidence(make_binding(), document, pinned_digest=pin())

        self.assertFalse(report["ok"])
        self.assertIn("schema", " ".join(report["errors"]))

    def test_untrusted_runner_metadata_fails_without_echoing_values(self) -> None:
        for overrides in (
            {"tampered": ["TestCase.run"]},
            {"path_additions": [UNSAFE_PATH]},
            {"foreign_modules": ["sitecustomize"]},
            {"isolated": False},
            {"error": "runner failed at " + UNSAFE_PATH},
        ):
            with self.subTest(overrides=overrides):
                document = make_runner_document(**overrides)
                report = verify_evidence(
                    make_binding(), document, pinned_digest=pin()
                )
                rendered = json.dumps(report, sort_keys=True)
                self.assertFalse(report["ok"])
                self.assertNotIn(UNSAFE_PATH, rendered)
                self.assertNotIn("TestCase.run", rendered)


class UnsafeExtraTests(unittest.TestCase):
    def test_unsafe_extra_ids_fail_closed_and_are_not_echoed(self) -> None:
        results = make_results()
        results["hidden.suite.Extra.test_ok"] = make_result()
        results[UNSAFE_PATH] = make_result()
        results[SECRET] = make_result()
        report = verify_evidence(make_binding(), results, pinned_digest=pin())

        rendered = json.dumps(report, sort_keys=True)
        self.assertFalse(report["ok"])
        self.assertEqual(report["extra"], ["hidden.suite.Extra.test_ok"])
        self.assertNotIn(UNSAFE_PATH, rendered)
        self.assertNotIn(SECRET, rendered)
        self.assertIn("unsafe", " ".join(report["errors"]))

    def test_unsafe_runner_extra_ids_fail_closed_and_are_not_echoed(self) -> None:
        document = make_runner_document(
            ids=[*TEST_IDS, UNSAFE_PATH, SECRET],
            succeeded=[*TEST_IDS, UNSAFE_PATH, SECRET],
        )
        report = verify_evidence(make_binding(), document, pinned_digest=pin())

        rendered = json.dumps(report, sort_keys=True)
        self.assertFalse(report["ok"])
        self.assertEqual(report["extra"], [])
        self.assertNotIn(UNSAFE_PATH, rendered)
        self.assertNotIn(SECRET, rendered)


class LoaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write_json(self, name: str, document: object) -> Path:
        path = self.root / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_loads_a_binding_and_normalised_mapping(self) -> None:
        binding_path = self.write_json("binding.json", make_binding())
        results_path = self.write_json("results.json", make_results())

        binding, results = load_binding_and_results(binding_path, results_path)

        self.assertEqual(binding, make_binding())
        self.assertEqual(
            results,
            {test_id: {"status": "pass"} for test_id in TEST_IDS},
        )
        assert binding is not None and results is not None
        report = verify_evidence(
            binding, results, pinned_digest=binding_digest(binding)
        )
        self.assertTrue(report["ok"])

    def test_loads_a_runner_document(self) -> None:
        binding_path = self.write_json("binding.json", make_binding())
        results_path = self.write_json(
            "results.json", make_runner_document()
        )

        binding, results = load_binding_and_results(binding_path, results_path)

        self.assertIsNotNone(binding)
        self.assertEqual(
            results,
            {test_id: {"status": "pass"} for test_id in TEST_IDS},
        )

    def test_missing_binding_fails_closed(self) -> None:
        results_path = self.write_json("results.json", make_results())
        binding, results = load_binding_and_results(
            self.root / "missing.json", results_path
        )
        self.assertIsNone(binding)
        self.assertIsNone(results)

    def test_invalid_binding_fails_closed(self) -> None:
        binding_path = self.write_json(
            "binding.json", make_binding(schema="other/v9")
        )
        results_path = self.write_json("results.json", make_results())
        binding, results = load_binding_and_results(binding_path, results_path)
        self.assertIsNone(binding)
        self.assertIsNone(results)

    def test_missing_or_malformed_results_fail_closed(self) -> None:
        binding_path = self.write_json("binding.json", make_binding())
        malformed_path = self.root / "malformed.json"
        malformed_path.write_text("{not json", encoding="utf-8")
        for results_path in (self.root / "missing.json", malformed_path):
            with self.subTest(results_path=results_path.name):
                binding, results = load_binding_and_results(
                    binding_path, results_path
                )
                self.assertIsNotNone(binding)
                self.assertIsNone(results)

    def test_wrong_results_schema_fails_closed(self) -> None:
        binding_path = self.write_json("binding.json", make_binding())
        results_path = self.write_json(
            "results.json",
            {"schema": "change-harness/other/v9", "results": make_results()},
        )
        binding, results = load_binding_and_results(binding_path, results_path)
        self.assertIsNotNone(binding)
        self.assertIsNone(results)

    def test_results_must_be_a_json_object(self) -> None:
        binding_path = self.write_json("binding.json", make_binding())
        results_path = self.write_json("results.json", [make_result()])
        binding, results = load_binding_and_results(binding_path, results_path)
        self.assertIsNotNone(binding)
        self.assertIsNone(results)

    def test_loader_does_not_write_files(self) -> None:
        binding_path = self.write_json("binding.json", make_binding())
        results_path = self.write_json("results.json", make_results())
        with (
            mock.patch.object(
                Path,
                "write_text",
                side_effect=AssertionError("write_text called"),
            ),
            mock.patch.object(
                Path,
                "write_bytes",
                side_effect=AssertionError("write_bytes called"),
            ),
        ):
            binding, results = load_binding_and_results(
                binding_path, results_path
            )
        self.assertIsNotNone(binding)
        self.assertIsNotNone(results)

    def test_loader_paths_do_not_leak_into_the_report(self) -> None:
        binding_path = self.write_json("binding.json", make_binding())
        results_path = self.write_json("results.json", make_results())
        binding, results = load_binding_and_results(binding_path, results_path)
        assert binding is not None and results is not None
        report = verify_evidence(
            binding, results, pinned_digest=binding_digest(binding)
        )
        rendered = json.dumps(report, sort_keys=True)
        self.assertNotIn(str(self.root), rendered)
        self.assertNotIn(binding_path.name, rendered)
        self.assertNotIn(results_path.name, rendered)


class DeterminismTests(unittest.TestCase):
    def test_report_is_deterministic_across_input_order(self) -> None:
        first_binding = make_binding(test_ids=list(TEST_IDS))
        second_binding = make_binding(test_ids=list(reversed(TEST_IDS)))
        first_results = make_results()
        second_results = dict(reversed(list(make_results().items())))

        first = verify_evidence(
            first_binding, first_results, pinned_digest=pin(first_binding)
        )
        second = verify_evidence(
            second_binding, second_results, pinned_digest=pin(second_binding)
        )

        self.assertEqual(
            json.dumps(first, sort_keys=True),
            json.dumps(second, sort_keys=True),
        )

    def test_results_digest_ignores_details_and_durations(self) -> None:
        first = verify_evidence(make_binding(), make_results(), pinned_digest=pin())
        second_results = {
            test_id: {
                "status": "pass",
                "duration": 99.5,
                "detail": UNSAFE_PATH + " " + SECRET,
            }
            for test_id in TEST_IDS
        }
        second = verify_evidence(
            make_binding(), second_results, pinned_digest=pin()
        )

        self.assertEqual(first["results_digest"], second["results_digest"])
        rendered = json.dumps(second, sort_keys=True)
        self.assertNotIn(UNSAFE_PATH, rendered)
        self.assertNotIn(SECRET, rendered)

    def test_results_digest_changes_with_status(self) -> None:
        passing = verify_evidence(
            make_binding(), make_results(), pinned_digest=pin()
        )
        failed_results = make_results()
        failed_results[TEST_IDS[0]] = make_result("fail")
        failed = verify_evidence(
            make_binding(), failed_results, pinned_digest=pin()
        )
        self.assertNotEqual(
            passing["results_digest"], failed["results_digest"]
        )

    def test_failure_spellings_normalise_to_the_same_digest(self) -> None:
        first_results = make_results()
        first_results[TEST_IDS[0]] = make_result("fail")
        second_results = make_results()
        second_results[TEST_IDS[0]] = make_result("error")
        first = verify_evidence(
            make_binding(), first_results, pinned_digest=pin()
        )
        second = verify_evidence(
            make_binding(), second_results, pinned_digest=pin()
        )
        self.assertEqual(first["results_digest"], second["results_digest"])


class NoNetworkTests(unittest.TestCase):
    def test_verification_does_not_touch_the_network(self) -> None:
        def refuse(*args: object, **kwargs: object) -> None:
            raise AssertionError("network access attempted")

        with (
            mock.patch.object(socket, "socket", side_effect=refuse),
            mock.patch.object(socket, "create_connection", side_effect=refuse),
        ):
            report = verify_evidence(
                make_binding(), make_results(), pinned_digest=pin()
            )
        self.assertTrue(report["ok"])


class NoAbsolutePathLeakTests(unittest.TestCase):
    def test_invalid_path_like_binding_ids_are_not_echoed(self) -> None:
        binding = make_binding(test_ids=[UNSAFE_PATH])
        report = verify_evidence(
            binding,
            make_results(),
            pinned_digest="sha256:" + "0" * 64,
        )
        rendered = json.dumps(report, sort_keys=True)
        self.assertFalse(report["ok"])
        self.assertNotIn(UNSAFE_PATH, rendered)

    def test_unknown_binding_fields_are_not_echoed(self) -> None:
        binding = make_binding()
        binding[UNSAFE_PATH] = "value"
        report = verify_evidence(binding, make_results(), pinned_digest=pin())
        rendered = json.dumps(report, sort_keys=True)
        self.assertFalse(report["ok"])
        self.assertNotIn(UNSAFE_PATH, rendered)


if __name__ == "__main__":
    unittest.main()
