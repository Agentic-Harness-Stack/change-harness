"""Externally satisfied phases: what the gate may accept as already covered.

The P0 this pins (tasks/active/2026-12-04-r96-p0-verdict-phase-supply.md):

``.github/workflows/verdict.yml`` builds the R1/R2/R3 verification report from
``--trusted-tests`` alone. The shipped profile requires ``static`` and ``docs``
for R0/R2/R3, so an R0/R2/R3 change is *structurally* red: the report is
missing phases the same gate never supplies.

The decision is that a profile may declare, explicitly, that some required
phases are covered by a separate CI job. ``evaluate`` then stops demanding a
phase result for those names. Three properties keep that from becoming a
back door, and each has its own test here:

1. The default is empty. Without an explicit declaration the report is exactly
   what it was before, so no existing caller is quietly loosened.
2. ``tests`` can never be declared externally satisfied. Tests are the merge
   authority; a profile that lists them is refused at load time.
3. Fail closed is preserved. A declared phase that *did* run and failed still
   fails the report, and declaring a phase never lifts a risk ceiling.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.verification import (
    Phase,
    PhaseResult,
    VerificationProfile,
    evaluate,
    load_profile,
    plan,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_PROFILE = REPO_ROOT / "profiles" / "change-harness.json"
SCHEMA_PATH = REPO_ROOT / "spec" / "v0.1" / "verification-profile.schema.json"

# The shape the shipped profile uses for R0/R2/R3: three phases, of which only
# ``tests`` is supplied by the trusted gate today.
THREE_PHASE_PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "three-phase",
    "phases": {
        "static": {"command": "python3 -m compileall -q src"},
        "docs": {"command": "make validate"},
        "tests": {"command": "make test"},
    },
    "cadences": {
        "verify": ["static", "docs", "tests"],
        "merge": ["static", "docs", "tests"],
    },
    "risks": {
        "R0": ["docs"],
        "R1": ["tests"],
        "R2": ["static", "docs", "tests"],
        "R3": ["static", "docs", "tests"],
    },
    "capability": {},
    "autonomy_ceiling": "R2",
}


def load(document: dict) -> VerificationProfile:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "profile.json"
        path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        return load_profile(path)


def declared(*names: str) -> dict:
    """A raw profile document; callers pass it to ``load_profile``.

    ``maxItems: 1`` in the schema is enforced by the JSON Schema, not by
    ``load_profile``: the loader accepts any set, and these tests need two
    phases to model the shipped R0/R2/R3 shape. ``SchemaAcceptanceTests``
    pins the cap.
    """
    document = json.loads(json.dumps(THREE_PHASE_PROFILE))
    document["externally_satisfied"] = list(names)
    return document


class ShippedProfileDeclaresTheSupply(unittest.TestCase):
    """The shipped profile names the phase another job covers: `docs`.

    r96 introduced `externally_satisfied`, and r98 turned it on for the real
    profile -- verdict.yml never runs `make validate`, so no report it builds
    can carry a `docs` result and every PR used to come out blocked with
    "missing phase result: docs". `static` is deliberately NOT declared:
    the same job derives it from `compileall`, so it must still be reported.
    """

    def setUp(self) -> None:
        self.profile = load_profile(REPO_PROFILE)

    def test_shipped_profile_declares_only_docs(self) -> None:
        self.assertEqual(self.profile.externally_satisfied, ("docs",))

    def test_shipped_profile_r2_still_needs_static(self) -> None:
        planned = plan(self.profile, "verify", "R2")
        report = evaluate(self.profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertEqual(report["missing"], ["static"])
        self.assertFalse(report["passed"], "compileall must still be reported")

    def test_shipped_profile_r2_passes_once_static_is_reported(self) -> None:
        planned = plan(self.profile, "verify", "R2")
        report = evaluate(
            self.profile,
            planned,
            {"tests": PhaseResult("tests", True), "static": PhaseResult("static", True)},
        )

        self.assertEqual(report["missing"], [])
        self.assertTrue(report["passed"])

    def test_shipped_profile_r0_keeps_the_ceiling(self) -> None:
        # R0 is blocked for a different reason (ceiling), not a missing phase.
        planned = plan(self.profile, "verify", "R0")
        report = evaluate(self.profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertEqual(report["missing"], [])


class ExternallySatisfiedEvaluationTests(unittest.TestCase):
    """Declaring phases external closes the supply gap for R0/R2, and only that."""

    def test_r2_passes_when_static_and_docs_are_declared_external(self) -> None:
        profile = load(declared("static", "docs"))
        planned = plan(profile, "verify", "R2")

        report = evaluate(profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertEqual(report["missing"], [])
        self.assertEqual(report["failed"], [])
        self.assertEqual(report["externally_satisfied"], ["docs", "static"])
        self.assertTrue(report["passed"])

    def test_r0_passes_when_docs_is_declared_external(self) -> None:
        profile = load(declared("docs"))
        planned = plan(profile, "verify", "R0")

        report = evaluate(profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertTrue(report["passed"])
        self.assertEqual(report["missing"], [])

    def test_r3_keeps_the_ceiling_block_even_when_phases_are_external(self) -> None:
        # The declaration answers "who ran static/docs", not "may an R3 change
        # merge". A ceiling is an autonomy decision and must survive.
        profile = load(declared("static", "docs"))
        planned = plan(profile, "verify", "R3")

        self.assertTrue(planned.blocked)
        report = evaluate(profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertFalse(report["passed"])
        self.assertTrue(report["blocked"])
        self.assertIn("autonomy ceiling", report["reason"])
        self.assertEqual(report["missing"], [])

    def test_failed_tests_fail_every_risk_even_with_external_phases(self) -> None:
        profile = load(declared("static", "docs"))
        failing = {"tests": PhaseResult("tests", False, "suite failed")}

        for risk in ("R0", "R1", "R2"):
            with self.subTest(risk=risk):
                planned = plan(profile, "verify", risk)
                report = evaluate(profile, planned, failing)
                self.assertFalse(report["passed"])
                self.assertIn("tests", report["failed"])

    def test_external_phase_that_ran_and_failed_still_fails_the_report(self) -> None:
        # "Externally satisfied" excuses a phase that has no result here. It
        # never excuses a red result that this evaluator was given.
        profile = load(declared("static", "docs"))
        planned = plan(profile, "verify", "R2")

        report = evaluate(
            profile,
            planned,
            {
                "tests": PhaseResult("tests", True),
                "static": PhaseResult("static", False, "compile failed"),
            },
        )

        self.assertFalse(report["passed"])
        self.assertEqual(report["failed"], ["static"])

    def test_undeclared_phases_are_still_required(self) -> None:
        profile = load(declared("docs"))
        planned = plan(profile, "verify", "R2")

        report = evaluate(profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertEqual(report["missing"], ["static"])
        self.assertFalse(report["passed"])

    def test_declaring_a_phase_the_risk_does_not_require_is_harmless(self) -> None:
        profile = load(declared("docs"))
        planned = plan(profile, "verify", "R1")

        report = evaluate(profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertTrue(report["passed"])
        self.assertEqual(report["externally_satisfied"], [])


class DefaultStaysClosedTests(unittest.TestCase):
    """No declaration means the old behaviour, bit for bit."""

    def test_default_profile_requires_every_selected_phase(self) -> None:
        profile = load(THREE_PHASE_PROFILE)
        self.assertEqual(profile.externally_satisfied, ())

        planned = plan(profile, "verify", "R2")
        report = evaluate(profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertEqual(report["missing"], ["docs", "static"])
        self.assertFalse(report["passed"])
        self.assertEqual(report["externally_satisfied"], [])

    def test_constructor_defaults_to_no_external_phases(self) -> None:
        # Callers build VerificationProfile directly; the parameterless form
        # must keep the strict behaviour.
        profile = VerificationProfile(
            project="direct",
            phases={"tests": Phase("tests", "make test")},
            cadences={"verify": ("tests",)},
            risks={},
            capability={},
            autonomy_ceiling="R1",
        )
        self.assertEqual(profile.externally_satisfied, ())


class TestsPhaseCanNeverBeExternalTests(unittest.TestCase):
    """The one field that would turn the gate into a rubber stamp."""

    def test_declaring_tests_external_is_refused_at_load(self) -> None:
        with self.assertRaises(ValueError) as caught:
            load(declared("tests"))
        self.assertIn("tests", str(caught.exception))

    def test_declaring_tests_external_is_refused_by_the_constructor(self) -> None:
        with self.assertRaises(ValueError) as caught:
            VerificationProfile(
                project="direct",
                phases={"tests": Phase("tests", "make test")},
                cadences={"verify": ("tests",)},
                risks={"R1": ("tests",)},
                capability={},
                autonomy_ceiling="R1",
                externally_satisfied=("tests",),
            )
        self.assertIn("tests", str(caught.exception))

    def test_declaring_an_unknown_phase_is_refused(self) -> None:
        with self.assertRaises(ValueError) as caught:
            load(declared("nope"))
        self.assertIn("nope", str(caught.exception))


class SchemaAcceptanceTests(unittest.TestCase):
    """The schema must pass the declaration through, and refuse ``tests``."""

    def setUp(self) -> None:
        # The suite forbids test-to-test imports, so this file carries its own
        # validator rather than importing test_schemas. It covers the keywords
        # this schema actually uses: $ref, type, const, not, if/then, allOf,
        # maxItems, minLength, additionalProperties, required.
        self.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.document = json.loads(REPO_PROFILE.read_text(encoding="utf-8-sig"))

    def _errors(self, instance: object, schema: dict, path: str = "$") -> list[str]:
        if "$ref" in schema:
            node: object = self.schema
            for part in schema["$ref"][2:].split("/"):
                assert isinstance(node, dict)
                node = node[part]
            assert isinstance(node, dict)
            return self._errors(instance, node, path)
        if "const" in schema and instance != schema["const"]:
            return [f"{path}: not {schema['const']!r}"]
        expected = schema.get("type")
        if expected is not None:
            checks = {
                "object": lambda v: isinstance(v, dict),
                "array": lambda v: isinstance(v, list),
                "string": lambda v: isinstance(v, str),
            }
            if expected in checks and not checks[expected](instance):
                return [f"{path}: expected {expected}"]
        if "not" in schema and not self._errors(instance, schema["not"], path):
            return [f"{path}: matched a forbidden 'not'"]
        if "if" in schema and not self._errors(instance, schema["if"], path):
            if "then" in schema:
                found = self._errors(instance, schema["then"], path)
                if found:
                    return found
        errors: list[str] = []
        for sub in schema.get("allOf", []):
            errors.extend(self._errors(instance, sub, path))
        if isinstance(instance, dict):
            for key in schema.get("required", []):
                if key not in instance:
                    errors.append(f"{path}: missing {key}")
            properties = schema.get("properties", {})
            for key, value in instance.items():
                if key in properties:
                    errors.extend(self._errors(value, properties[key], f"{path}.{key}"))
                elif schema.get("additionalProperties") is False:
                    errors.append(f"{path}: unexpected {key}")
        elif isinstance(instance, list):
            if "maxItems" in schema and len(instance) > schema["maxItems"]:
                errors.append(f"{path}: too many items")
            if isinstance(schema.get("items"), dict):
                for index, item in enumerate(instance):
                    errors.extend(self._errors(item, schema["items"], f"{path}[{index}]"))
        elif isinstance(instance, str):
            if len(instance) < schema.get("minLength", 0):
                errors.append(f"{path}: too short")
        return errors

    def assert_valid(self, document: object) -> None:
        self.assertEqual(self._errors(document, self.schema), [])

    def assert_invalid(self, document: object) -> None:
        self.assertNotEqual(self._errors(document, self.schema), [])

    def test_schema_accepts_externally_satisfied_names(self) -> None:
        self.document["externally_satisfied"] = ["docs"]
        self.assert_valid(self.document)

    def test_schema_accepts_an_empty_declaration(self) -> None:
        self.document["externally_satisfied"] = []
        self.assert_valid(self.document)

    def test_schema_refuses_tests_in_externally_satisfied(self) -> None:
        self.document["externally_satisfied"] = ["tests"]
        self.assert_invalid(self.document)

    def test_schema_refuses_a_bare_string(self) -> None:
        self.document["externally_satisfied"] = "static"
        self.assert_invalid(self.document)

    def test_schema_refuses_more_than_one_phase(self) -> None:
        # The declaration names the one CI job that covers a phase. A list is
        # still used so the field can grow without a schema break, but the
        # schema caps it so the field cannot become a write-off for a set.
        self.document["externally_satisfied"] = ["static", "docs"]
        self.assert_invalid(self.document)

    def test_schema_documents_the_field(self) -> None:
        field = self.schema["properties"].get("externally_satisfied")
        self.assertIsNotNone(field, "schema does not declare externally_satisfied")
        self.assertTrue(field.get("description"))


def _trusted() -> dict:
    return {
        "base_sha": "a" * 40,
        "head_sha": "b" * 40,
        "tests": {
            "collected": 3,
            "passed": 3,
            "failed": 0,
            "skipped": 0,
            "missing": [],
            "unexpected": [],
            "removed_test_ids": [],
            "weakened_test_ids": [],
        },
    }


def _report_module():
    import sys

    if str(REPO_ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
    import verification_report as module  # noqa: PLC0415

    return module


class ReportBuilderAndVerifierTests(unittest.TestCase):
    """The builder and the verifier must agree on the authority set.

    ``evaluate`` is only half of the gate. A report that correctly omits an
    externally satisfied phase must also survive ``validate_report``;
    otherwise the builder and the verifier disagree and the verdict stays red
    for a new reason.
    """

    def test_report_omits_declared_phases_and_still_validates(self) -> None:
        vr = _report_module()
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = Path(tmp) / "profile.json"
            profile_path.write_text(
                json.dumps(declared("static", "docs"), indent=2) + "\n",
                encoding="utf-8",
            )
            trusted_path = Path(tmp) / "trusted.json"
            trusted_path.write_text(json.dumps(_trusted()), encoding="utf-8")
            report = vr.build_report(
                profile_path=profile_path,
                cadence="verify",
                risk="R2",
                trusted_tests_path=trusted_path,
                base="a" * 40,
                head="b" * 40,
                tree="t" * 40,
                artifact_digest="sha256:" + "c" * 64,
            )
            profile = load_profile(profile_path)

        self.assertEqual(report["externally_satisfied"], ["docs", "static"])
        self.assertEqual(report["missing"], [])
        errors = vr.validate_report(
            report,
            profile=profile,
            cadence="verify",
            risk="R2",
            base="a" * 40,
            head="b" * 40,
            tree="t" * 40,
            artifact_digest="sha256:" + "c" * 64,
        )
        self.assertEqual(errors, [])

    def test_verifier_still_demands_an_undeclared_required_phase(self) -> None:
        # Negative control: the skip above is limited to declared names. A
        # profile that requires ``static`` and does not declare it must keep
        # producing "missing phase result: static".
        vr = _report_module()
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = Path(tmp) / "profile.json"
            profile_path.write_text(
                json.dumps(declared("docs"), indent=2) + "\n", encoding="utf-8"
            )
            profile = load_profile(profile_path)
            planned = plan(profile, "verify", "R2")
            report = evaluate(profile, planned, {"tests": PhaseResult("tests", True)})
            report.update(
                {
                    "profile": profile.project,
                    "profile_digest": vr.profile_digest(profile),
                    "artifact_digest": "sha256:" + "c" * 64,
                    "base_sha": "a" * 40,
                    "head_sha": "b" * 40,
                    "tree_sha": "t" * 40,
                    "phase_results": {"tests": {"passed": True, "detail": ""}},
                }
            )

        # Hold everything else correct so the only reason left is the phase
        # the profile requires and this report does not supply.
        report["passed"] = True
        report["blocked"] = False
        report["missing"] = []
        report["failed"] = []
        errors = vr.validate_report(
            report,
            profile=profile,
            cadence="verify",
            risk="R2",
            base="a" * 40,
            head="b" * 40,
            tree="t" * 40,
            artifact_digest="sha256:" + "c" * 64,
        )
        self.assertTrue(
            any("missing phase result: static" in error for error in errors),
            errors,
        )

    def test_profile_digest_changes_when_the_declaration_changes(self) -> None:
        vr = _report_module()
        with tempfile.TemporaryDirectory() as tmp:
            digests = []
            for name, document in (
                ("strict", THREE_PHASE_PROFILE),
                ("declared", declared("static", "docs")),
            ):
                path = Path(tmp) / f"{name}.json"
                path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
                digests.append(vr.profile_digest(load_profile(path)))

        self.assertNotEqual(digests[0], digests[1])

    def test_verifier_refuses_a_failed_result_for_an_external_phase(self) -> None:
        """The declaration excuses a missing result, never a red one.

        ``evaluate`` already fails such a report, but the verifier is what a
        consumer runs against somebody else's report, so it must reach the
        same verdict on its own. A bare ``continue`` there was fail-open: a
        report could carry ``static: passed=false`` and still validate.
        """
        vr = _report_module()
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = Path(tmp) / "profile.json"
            profile_path.write_text(
                json.dumps(declared("docs"), indent=2) + "\n", encoding="utf-8"
            )
            trusted_path = Path(tmp) / "trusted.json"
            trusted_path.write_text(json.dumps(_trusted()), encoding="utf-8")
            report = vr.build_report(
                profile_path=profile_path,
                cadence="verify",
                risk="R0",
                trusted_tests_path=trusted_path,
                base="a" * 40,
                head="b" * 40,
                tree="t" * 40,
                artifact_digest="sha256:" + "c" * 64,
            )
            profile = load_profile(profile_path)

        # The builder omits ``docs`` and the verifier accepts the omission.
        self.assertEqual(report["externally_satisfied"], ["docs"])
        self.assertTrue(report["passed"])
        errors = vr.validate_report(
            report,
            profile=profile,
            cadence="verify",
            risk="R0",
            base="a" * 40,
            head="b" * 40,
            tree="t" * 40,
            artifact_digest="sha256:" + "c" * 64,
        )
        self.assertEqual(errors, [])

        # Forge a red result for the externally satisfied phase.
        forged = json.loads(json.dumps(report))
        forged["phase_results"]["docs"] = {"passed": False, "detail": "forged"}
        errors = vr.validate_report(
            forged,
            profile=profile,
            cadence="verify",
            risk="R0",
            base="a" * 40,
            head="b" * 40,
            tree="t" * 40,
            artifact_digest="sha256:" + "c" * 64,
        )
        self.assertIn("verification report phase did not pass: docs", errors)


if __name__ == "__main__":
    unittest.main()
