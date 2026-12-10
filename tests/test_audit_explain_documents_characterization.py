"""Behaviour contracts for the document-check block of the audit gate (#321).

Laid down before extracting ``_document_errors`` from ``explain_decision``.
It pins that block at two levels:

* the helper contract -- which artefacts are compared, in what order reasons
  are appended, how ``verify_documents`` results/errors/exceptions become the
  reason chain, and that the caller's list is mutated in place, not replaced;
* the end-to-end ``explain_decision`` document -- those reasons still reach
  the sorted chain and the ``verification`` block unchanged.

Every expected value was captured from the implementation on a clean tree;
a refactor that changes any of them must update these tests consciously.
Fixtures are file-local: no sibling-test imports, no ``sys.path`` injection,
no bare ``assert``, nothing written outside ``TemporaryDirectory``.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from change_harness.audit import (
    AuditError,
    _document_errors,
    _reason,
    explain_decision,
)

NOW = datetime(2026, 11, 22, tzinfo=UTC)
VERIFY = "change_harness.cli.audit.verify_documents"
SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


def artefact(change_id: str = "1", **overrides: object) -> dict:
    doc: dict = {"change_id": change_id, "schema": "fixture/v0.1"}
    doc.update(overrides)
    return doc


def minimal_policy(**overrides: object) -> dict:
    doc: dict = {
        "schema": "change-harness/policy/v0.1",
        "default_risk": "R1",
        "c0": ["secrets/**"],
        "r0": ["docs/**"],
        "r1": [],
        "r2": [],
        "r3": [],
    }
    doc.update(overrides)
    return doc


class DocumentErrorsContractTests(unittest.TestCase):
    """Helper-level edges: the extracted block's exact observable contract."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def write(self, name: str, obj: object) -> Path:
        path = self.directory / name
        path.write_text(json.dumps(obj), encoding="utf-8", newline="\n")
        return path

    def codes(self, reasons: list[dict[str, str]]) -> list[tuple[str, str]]:
        return [(item["severity"], item["code"]) for item in reasons]

    def test_no_artefacts_is_a_clean_noop(self) -> None:
        reasons: list[dict[str, str]] = []
        with patch(VERIFY) as mocked:
            document_error, structural = _document_errors(
                "1", None, None, NOW, reasons
            )
            mocked.assert_not_called()
        self.assertFalse(document_error)
        self.assertEqual(structural, [])
        self.assertEqual(reasons, [])

    def test_a_single_artefact_skips_structural_verification(self) -> None:
        for bundle, permit in ((artefact(), None), (None, artefact())):
            with self.subTest(bundle=bundle is not None, permit=permit is not None):
                reasons: list[dict[str, str]] = []
                with patch(VERIFY) as mocked:
                    document_error, structural = _document_errors(
                        "1", bundle, permit, NOW, reasons
                    )
                    mocked.assert_not_called()
                self.assertFalse(document_error)
                self.assertEqual(structural, [])
                self.assertEqual(reasons, [])

    def test_matching_change_ids_add_no_mismatch_reason(self) -> None:
        reasons: list[dict[str, str]] = []
        with patch(VERIFY, return_value=[]):
            document_error, structural = _document_errors(
                "1", artefact(), artefact(), NOW, reasons
            )
        self.assertFalse(document_error)
        self.assertEqual(structural, [])
        self.assertEqual(
            [code for _, code in self.codes(reasons)], []
        )

    def test_bundle_change_id_mismatch_is_reported_with_both_ids(self) -> None:
        reasons: list[dict[str, str]] = []
        with patch(VERIFY, return_value=[]):
            document_error, structural = _document_errors(
                "1", artefact("2"), artefact(), NOW, reasons
            )
        self.assertTrue(document_error)
        self.assertEqual(structural, [])
        self.assertEqual(
            self.codes(reasons), [("error", "document.change_mismatch")]
        )
        message = reasons[0]["message"]
        self.assertIn("bundle change_id '2'", message)
        self.assertIn("requested change '1'", message)

    def test_permit_change_id_mismatch_is_reported(self) -> None:
        reasons: list[dict[str, str]] = []
        with patch(VERIFY, return_value=[]):
            document_error, structural = _document_errors(
                "1", artefact(), artefact("9"), NOW, reasons
            )
        self.assertTrue(document_error)
        self.assertEqual(structural, [])
        self.assertEqual(
            self.codes(reasons), [("error", "document.change_mismatch")]
        )
        self.assertIn("permit change_id '9'", reasons[0]["message"])

    def test_both_mismatches_keep_bundle_then_permit_order(self) -> None:
        reasons: list[dict[str, str]] = []
        with patch(VERIFY, return_value=[]):
            document_error, structural = _document_errors(
                "1", artefact("2"), artefact("3"), NOW, reasons
            )
        self.assertTrue(document_error)
        self.assertEqual(structural, [])
        self.assertEqual(
            self.codes(reasons),
            [
                ("error", "document.change_mismatch"),
                ("error", "document.change_mismatch"),
            ],
        )
        self.assertIn("bundle change_id '2'", reasons[0]["message"])
        self.assertIn("permit change_id '3'", reasons[1]["message"])

    def test_existing_reasons_are_preserved_and_new_ones_appended(self) -> None:
        existing = _reason("fixture.preexisting", "info", "kept")
        reasons: list[dict[str, str]] = [existing]
        with patch(VERIFY, return_value=["broken link"]):
            _document_errors("1", artefact("2"), artefact(), NOW, reasons)
        self.assertIs(reasons[0], existing)
        self.assertEqual(
            [code for _, code in self.codes(reasons)],
            [
                "fixture.preexisting",
                "document.change_mismatch",
                "verify.error",
            ],
        )

    def test_structural_errors_become_verify_error_reasons(self) -> None:
        errors = ["first structural error", "second structural error"]
        reasons: list[dict[str, str]] = []
        with patch(VERIFY, return_value=errors) as mocked:
            document_error, structural = _document_errors(
                "1", artefact(), artefact(), NOW, reasons
            )
            mocked.assert_called_once()
            self.assertEqual(mocked.call_args.kwargs, {"now": NOW})
        self.assertFalse(document_error)
        self.assertEqual(structural, errors)
        self.assertEqual(
            self.codes(reasons),
            [("error", "verify.error"), ("error", "verify.error")],
        )
        self.assertEqual(
            [item["message"] for item in reasons], errors
        )

    def test_malformed_verify_is_wrapped_in_audit_error(self) -> None:
        reasons: list[dict[str, str]] = []
        with patch(VERIFY, side_effect=TypeError("boom")):
            with self.assertRaises(AuditError) as caught:
                _document_errors("1", artefact(), artefact(), NOW, reasons)
        self.assertIn(
            "evidence bundle or permit is malformed: boom", str(caught.exception)
        )
        self.assertEqual(reasons, [])


class ExplainDocumentBehaviourTests(unittest.TestCase):
    """End-to-end: extraction must not change the advisory document."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def write(self, name: str, obj: object) -> Path:
        path = self.directory / name
        path.write_text(json.dumps(obj), encoding="utf-8", newline="\n")
        return path

    def explain(self, **kwargs: object) -> dict:
        policy = self.write("policy.json", minimal_policy())
        return explain_decision(
            "1", policy_path=policy, paths=["docs/notes.md"], **kwargs
        )

    def test_policy_only_explain_still_has_no_document_checks(self) -> None:
        doc = self.explain()
        self.assertEqual(doc["result"], "EXPLAINED")
        self.assertEqual(doc["exit_code"], 0)
        self.assertFalse(doc["verification"]["structural_checked"])
        self.assertTrue(doc["verification"]["structural_ok"])
        self.assertEqual(doc["verification"]["errors"], [])
        codes = [item["code"] for item in doc["reasons"]]
        self.assertNotIn("document.change_mismatch", codes)
        self.assertNotIn("verify.error", codes)

    def test_change_id_mismatch_reaches_the_sorted_reason_chain(self) -> None:
        bundle = self.write("bundle.json", artefact("2"))
        doc = self.explain(bundle_path=bundle)
        severities = [item["severity"] for item in doc["reasons"]]
        self.assertEqual(
            severities,
            sorted(severities, key=lambda value: SEVERITY_ORDER[value]),
        )
        mismatches = [
            item for item in doc["reasons"]
            if item["code"] == "document.change_mismatch"
        ]
        self.assertEqual(len(mismatches), 1)
        self.assertEqual(mismatches[0]["severity"], "error")
        self.assertIn("bundle change_id '2'", mismatches[0]["message"])
        self.assertIn("requested change '1'", mismatches[0]["message"])

    def test_structural_errors_reach_the_verification_block(self) -> None:
        bundle = self.write("bundle.json", artefact())
        permit = self.write("permit.json", artefact())
        doc = self.explain(
            bundle_path=bundle, permit_path=permit, now=NOW.isoformat()
        )
        self.assertTrue(doc["verification"]["structural_checked"])
        self.assertFalse(doc["verification"]["structural_ok"])
        errors = doc["verification"]["errors"]
        self.assertTrue(errors)
        verify_reasons = [
            item["message"]
            for item in doc["reasons"]
            if item["code"] == "verify.error"
        ]
        self.assertEqual(sorted(verify_reasons), sorted(errors))
        severities = [item["severity"] for item in doc["reasons"]]
        self.assertEqual(
            severities,
            sorted(severities, key=lambda value: SEVERITY_ORDER[value]),
        )


if __name__ == "__main__":
    unittest.main()
