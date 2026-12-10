"""Offline conformance replay for gh-aw reviewer claims and the static guard.

Fixtures live in ``spec/integrations/gh-aw/reviewer`` as inert JSON or text.
This test is the verifier: it validates a claim against
``spec/runtime/schemas/gh-aw-reviewer-output.schema.json``, checks signer-side subject binding
and the findings digest, and runs the static workflow guard. It uses no
network, performs no signing, and grants no merge authority.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import hashlib
import importlib.util
import json
import re
import unittest
from pathlib import Path
from typing import Any

ROOT = repo_root()
FIXTURE_ROOT = ROOT / "spec" / "integrations" / "gh-aw" / "reviewer"
SCHEMA_PATH = ROOT / "spec" / "runtime" / "schemas" / "gh-aw-reviewer-output.schema.json"
WORKFLOW_EXAMPLE = ROOT / "examples" / "gh-aw" / "doc-harness-reviewer.md"
GUARD_PATH = ROOT / "tools" / "gh_aw" / "check_workflow.py"

SCHEMA_ID = "change-harness/gh-aw-reviewer-output/v1"
SHA256_PIN = re.compile(r"^sha256:[0-9a-f]{64}$")
RFC3339 = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)
SECRET_MARKERS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_" r"pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
)

# (relative fixture directory, accepted?)
CASES = (
    ("positive", True),
    ("negative/prose-only", False),
    ("negative/extra-field", False),
    ("negative/wrong-enum", False),
    ("negative/authorizes-merge-true", False),
    ("negative/oversized-findings", False),
    ("negative/subject-mismatch", False),
    ("negative/forbidden-workflow", False),
)


class ValidationError(AssertionError):
    """A dependency-free JSON Schema validation failure."""


def _fail(path: str, message: str) -> None:
    raise ValidationError(f"{path}: {message}")


def _is_type(value: object, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    raise ValidationError(f"unsupported schema type: {expected}")


def _type_name(value: object) -> str:
    return "integer(bool)" if isinstance(value, bool) else type(value).__name__


def _validate(instance: object, schema: dict[str, Any], path: str = "$") -> None:
    if "const" in schema and instance != schema["const"]:
        _fail(path, f"expected constant {schema['const']!r}, got {instance!r}")
    if "enum" in schema and instance not in schema["enum"]:
        _fail(path, f"{instance!r} is not one of {schema['enum']!r}")

    expected_type = schema.get("type")
    if expected_type is not None and not _is_type(instance, expected_type):
        _fail(path, f"expected type {expected_type!r}, got {_type_name(instance)}")

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                _fail(path, f"missing required field {key!r}")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in instance:
                if key not in properties:
                    _fail(path, f"unexpected field {key!r}")
        for key, child_schema in properties.items():
            if key in instance:
                _validate(instance[key], child_schema, f"{path}.{key}")

    if isinstance(instance, list):
        max_items = schema.get("maxItems")
        if max_items is not None and len(instance) > max_items:
            _fail(path, f"has {len(instance)} items, maximum is {max_items}")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(instance):
                _validate(item, item_schema, f"{path}[{index}]")

    if isinstance(instance, str):
        min_length = schema.get("minLength")
        if min_length is not None and len(instance) < min_length:
            _fail(path, f"shorter than {min_length} characters")
        max_length = schema.get("maxLength")
        if max_length is not None and len(instance) > max_length:
            _fail(path, f"longer than {max_length} characters")
        pattern = schema.get("pattern")
        if pattern is not None and re.search(pattern, instance) is None:
            _fail(path, f"does not match pattern {pattern!r}")

    if isinstance(instance, int) and not isinstance(instance, bool):
        minimum = schema.get("minimum")
        if minimum is not None and instance < minimum:
            _fail(path, f"is less than minimum {minimum}")


def _validation_errors(instance: object, schema: dict[str, Any]) -> list[str]:
    try:
        _validate(instance, schema)
    except ValidationError as exc:
        return [str(exc)]
    return []


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256_variants(path: Path) -> set[str]:
    raw = path.read_bytes()
    lf = raw.replace(b"\r\n", b"\n")
    return {
        "sha256:" + hashlib.sha256(raw).hexdigest(),
        "sha256:" + hashlib.sha256(lf).hexdigest(),
        "sha256:" + hashlib.sha256(lf.replace(b"\n", b"\r\n")).hexdigest(),
    }


def _canonical_findings_digest(findings: object) -> str:
    canonical = json.dumps(findings, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _load_guard() -> Any:
    spec = importlib.util.spec_from_file_location(
        "gh_aw_conformance_check", GUARD_PATH
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GhAwConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = _load_json(SCHEMA_PATH)
        cls.guard = _load_guard()

    def case_dir(self, relative: str) -> Path:
        directory = FIXTURE_ROOT / relative
        self.assertTrue(
            directory.is_dir(), f"missing conformance fixture directory: {relative}"
        )
        return directory

    def case_files(
        self, relative: str
    ) -> tuple[dict[str, Any], dict[str, Any], Path]:
        directory = self.case_dir(relative)
        expected_path = directory / "expected.json"
        provenance_path = directory / "provenance.json"
        self.assertTrue(
            expected_path.is_file(), f"{relative}: missing expected.json"
        )
        self.assertTrue(
            provenance_path.is_file(), f"{relative}: missing provenance.json"
        )
        expected = _load_json(expected_path)
        provenance = _load_json(provenance_path)
        input_name = expected.get("input")
        self.assertIsInstance(input_name, str, f"{relative}: expected.input missing")
        input_path = directory / input_name
        self.assertTrue(
            input_path.is_file(), f"{relative}: missing input {input_name}"
        )
        return expected, provenance, input_path

    def test_required_fixtures_present(self) -> None:
        """Fail closed when a case directory, input, expected, or provenance is gone."""
        self.assertTrue(SCHEMA_PATH.is_file(), "missing reviewer output schema")
        self.assertTrue(WORKFLOW_EXAMPLE.is_file(), "missing example workflow")
        self.assertTrue(GUARD_PATH.is_file(), "missing static workflow guard")
        for relative, accepted in CASES:
            expected, provenance, input_path = self.case_files(relative)
            self.assertEqual(expected.get("case"), relative.split("/")[-1])
            self.assertIs(expected.get("accepted"), accepted)
            self.assertEqual(
                provenance.get("fixture"), f"gh-aw/reviewer/{relative}"
            )
            self.assertTrue(input_path.is_file())
            if "expected_claim" in expected:
                expected_claim = input_path.parent / expected["expected_claim"]
                self.assertTrue(
                    expected_claim.is_file(),
                    f"{relative}: missing expected claim {expected['expected_claim']}",
                )

    def test_positive_claim_is_schema_valid_and_subject_bound(self) -> None:
        expected, _, input_path = self.case_files("positive")
        claim = _load_json(input_path)
        self.assertEqual(_validation_errors(claim, self.schema), [])
        self.assertIs(claim["authorizes_merge"], False)
        self.assertEqual(claim["recommendation"], expected["expected_recommendation"])
        self.assertEqual(claim["subject_claim"], expected["derived_subject"])
        self.assertEqual(
            len(claim["findings"]), expected["expected_findings_count"]
        )
        self.assertEqual(
            _canonical_findings_digest(claim["findings"]),
            expected["expected_findings_digest"],
        )
        expected_claim_path = input_path.parent / expected["expected_claim"]
        expected_claim = _load_json(expected_claim_path)
        self.assertEqual(_validation_errors(expected_claim, self.schema), [])
        self.assertEqual(expected_claim, claim)

    def test_negative_claims_fail_closed(self) -> None:
        for relative, accepted in CASES:
            if accepted or relative == "negative/forbidden-workflow":
                continue
            with self.subTest(case=relative):
                expected, _, input_path = self.case_files(relative)
                failure = expected["failure"]
                if failure == "not-structured-json":
                    with self.assertRaises(json.JSONDecodeError):
                        _load_json(input_path)
                elif failure == "schema_invalid":
                    claim = _load_json(input_path)
                    errors = _validation_errors(claim, self.schema)
                    self.assertTrue(errors, f"{relative}: expected schema rejection")
                    needle = expected["validator_contains"]
                    self.assertTrue(
                        any(needle in error for error in errors),
                        f"{relative}: {needle!r} not in {errors!r}",
                    )
                elif failure == "subject_mismatch":
                    claim = _load_json(input_path)
                    self.assertEqual(_validation_errors(claim, self.schema), [])
                    derived = expected["derived_subject"]
                    mismatched = [
                        key
                        for key, value in claim["subject_claim"].items()
                        if value != derived[key]
                    ]
                    self.assertEqual(mismatched, expected["mismatched_fields"])
                else:
                    self.fail(f"{relative}: unknown failure kind {failure!r}")

    def test_positive_workflow_example_passes_static_guard(self) -> None:
        self.assertEqual(self.guard.check_source(WORKFLOW_EXAMPLE), [])

    def test_forbidden_workflow_fails_static_guard(self) -> None:
        expected, _, input_path = self.case_files("negative/forbidden-workflow")
        self.assertEqual(input_path.suffix.lower(), ".md")
        errors = self.guard.check_source(input_path)
        self.assertTrue(errors, "forbidden workflow fixture was not rejected")
        combined = "\n".join(errors)
        for needle in expected["expected_error_contains"]:
            self.assertIn(needle, combined, f"static guard missed {needle!r}")

    def test_provenance_pins_and_inputs(self) -> None:
        actual_schema_digests = _sha256_variants(SCHEMA_PATH)
        actual_workflow_digests = _sha256_variants(WORKFLOW_EXAMPLE)
        for relative, accepted in CASES:
            with self.subTest(case=relative):
                expected, provenance, input_path = self.case_files(relative)
                source = provenance["source"]
                self.assertEqual(source["schema_version"], SCHEMA_ID)
                self.assertEqual(source["schema_id"], self.schema["$id"])
                self.assertIn(source["schema_sha256"], actual_schema_digests)
                self.assertRegex(provenance["captured_at"], RFC3339)
                self.assertIs(provenance["sanitized"], True)
                self.assertEqual(
                    provenance["expected"]["result"],
                    "accepted" if accepted else "rejected",
                )
                self.assertEqual(
                    provenance["expected"]["reason_code"],
                    expected.get("reason_code", "accepted"),
                )
                pins = provenance["inputs"]
                self.assertEqual(set(pins), {input_path.name})
                self.assertIn(pins[input_path.name], _sha256_variants(input_path))
                self.assertRegex(pins[input_path.name], SHA256_PIN)
                if accepted:
                    workflow_pin = provenance["pins"]
                    self.assertEqual(
                        workflow_pin["workflow_source"],
                        "examples/gh-aw/doc-harness-reviewer.md",
                    )
                    self.assertIn(
                        workflow_pin["workflow_source_sha256"],
                        actual_workflow_digests,
                    )
                    self.assertIn(
                        workflow_pin["expected_claim_sha256"],
                        _sha256_variants(input_path.parent / workflow_pin["expected_claim"]),
                    )

    def test_fixture_json_is_sanitized(self) -> None:
        for path in sorted(FIXTURE_ROOT.rglob("*.json")):
            text = path.read_text(encoding="utf-8")
            for marker in SECRET_MARKERS:
                self.assertNotRegex(
                    text, marker, f"secret-like material in {path.name}"
                )


if __name__ == "__main__":
    unittest.main()