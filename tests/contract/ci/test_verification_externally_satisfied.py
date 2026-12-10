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

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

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

REPO_ROOT = repo_root()
REPO_PROFILE = REPO_ROOT / "profiles" / "change-harness.json"
SCHEMA_PATH = REPO_ROOT / "spec" / "admission" / "schemas" / "verification-profile.schema.json"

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
        # R0 requires ``static`` + ``docs`` so that declaring ``docs``
        # externally satisfied still leaves ``static`` to verify locally
        # (r99). The shipped profile uses the same shape.
        "R0": ["static", "docs"],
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


def declared(
    *names: str,
    r0: list[str] | None = None,
    r1: list[str] | None = None,
    r0_only: bool = False,
) -> dict:
    """A raw profile document; callers pass it to ``load_profile``.

    ``maxItems: 1`` in the schema is enforced by the JSON Schema, not by
    ``load_profile``: the loader accepts any set, and these tests need two
    phases to model the shipped R0/R2/R3 shape. ``SchemaAcceptanceTests``
    pins the cap.

    ``r0`` overrides R0's required set. r99 made it illegal for a risk to
    have every required phase delegated, so a test that declares ``docs``
    must also give R0 a local phase (``static``) to stay a legal profile --
    which is exactly what the shipped profile does.
    """
    document = json.loads(json.dumps(THREE_PHASE_PROFILE))
    if not r0_only:
        document["externally_satisfied"] = list(names)
    if r0 is not None:
        document["risks"]["R0"] = list(r0)
    if r1 is not None:
        document["risks"]["R1"] = list(r1)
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

    def test_shipped_profile_r0_still_needs_static(self) -> None:
        # r99: R0 is ``static`` + ``docs``, so delegating ``docs`` leaves
        # ``static`` local. Before r99 R0 was ``docs`` alone, and delegating it
        # made R0 pass on zero evidence (Bishop B1 on PR #556).
        planned = plan(self.profile, "verify", "R0")
        report = evaluate(self.profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertEqual(report["missing"], ["static"])
        self.assertFalse(report["passed"], "R0 must not pass on zero evidence")

    def test_shipped_profile_r0_passes_once_static_is_reported(self) -> None:
        planned = plan(self.profile, "verify", "R0")
        report = evaluate(
            self.profile, planned, {"static": PhaseResult("static", True)}
        )

        self.assertEqual(report["missing"], [])
        self.assertTrue(report["passed"])


class ExternallySatisfiedEvaluationTests(unittest.TestCase):
    """Declaring phases external closes the supply gap for R0/R2, and only that."""

    def test_r2_keeps_static_local_when_only_docs_is_declared(self) -> None:
        # R2 requires static+docs+tests; declaring only ``docs`` external
        # leaves static local, and a missing static result is still red.
        profile = load(declared("docs"))
        planned = plan(profile, "verify", "R2")

        report = evaluate(profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertEqual(report["missing"], ["static"])
        self.assertFalse(report["passed"])
        self.assertEqual(report["externally_satisfied"], ["docs"])

    def test_r0_cannot_be_declared_away_entirely(self) -> None:
        # r99 (Bishop B1 on PR #556): R0 in this synthetic profile requires only
        # ``docs``. Declaring that the one required phase is external leaves
        # R0 with an empty authority set, and ``evaluate`` then reports
        # ``passed: true`` with no evidence. The loader refuses the profile.
        # The previous version of this test asserted the opposite -- that is
        # exactly the hole this round closed.
        with self.assertRaises(ValueError) as caught:
            load(declared("docs", r0=["docs"]))
        self.assertIn("R0", str(caught.exception))

    def test_r3_keeps_the_ceiling_block_even_when_phases_are_external(self) -> None:
        # The declaration answers "who ran docs", not "may an R3 change
        # merge". A ceiling is an autonomy decision and must survive.
        profile = load(declared("docs"))
        planned = plan(profile, "verify", "R3")

        self.assertTrue(planned.blocked)
        report = evaluate(profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertFalse(report["passed"])
        self.assertTrue(report["blocked"])
        self.assertIn("autonomy ceiling", report["reason"])
        self.assertEqual(report["missing"], ["static"])

    def test_failed_tests_fail_every_risk_even_with_external_phases(self) -> None:
        profile = load(declared("docs"))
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
        profile = load(declared("docs"))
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

    def test_a_risk_fully_delegated_away_is_refused_at_load(self) -> None:
        # Bishop B1 (r99): if every phase a risk requires is external, the
        # report has nothing left to verify and comes out passed with zero
        # evidence. That is not a delegation, it is an empty risk class. The
        # loader must refuse it rather than let ``evaluate`` rubber-stamp it.
        # Model it with R0 = ["docs"] (the shape PR #556 first shipped).
        with self.assertRaises(ValueError) as caught:
            load(declared("docs", r0=["docs"]))
        self.assertIn("R0", str(caught.exception))

    def test_an_empty_required_set_plus_a_declaration_is_refused(self) -> None:
        # Bishop B2 (r99 round 2), narrowed to what is real. An empty risk class
        # is legitimate on its own (#291). An empty class *plus* an external
        # declaration is a profile contradicting itself: it says "this risk is
        # covered elsewhere" and "this risk has nothing to cover" at once, and
        # ``evaluate`` then reports ``passed: true`` for a risk that verified
        # nothing.
        document = declared("docs")
        document["risks"]["R0"] = []
        with self.assertRaises(ValueError) as caught:
            load(document)
        self.assertIn("R0", str(caught.exception))

    def test_an_empty_required_set_without_a_declaration_still_loads(self) -> None:
        # Negative control, and the reason the guard is scoped this way:
        # ``ch bootstrap`` writes ``risks.R0 = []`` for a project with no docs
        # command, and #291's
        # ``test_bootstrap_without_docs_phase_passes_doctor`` requires that
        # profile to load and pass ``ch doctor``. An empty risk class is a real
        # adopter shape, not an attack.
        profile = load(declared(r0=[], r0_only=True))
        self.assertEqual(profile.risks["R0"], ())
        planned = plan(profile, "verify", "R0")
        report = evaluate(profile, planned, {})
        self.assertTrue(report["passed"])
        self.assertEqual(report["required"], [])

    def test_a_risk_with_remaining_local_phases_is_allowed(self) -> None:
        # Negative control for the rule above: R2/R3 still require ``tests``
        # and ``static`` locally, so declaring ``docs`` stays legal.
        profile = load(declared("docs"))
        self.assertEqual(profile.externally_satisfied, ("docs",))

    def test_a_dotted_test_phase_name_cannot_be_declared_external(self) -> None:
        # Bishop F1 on PR #556. ``NEVER_EXTERNAL`` was an exact-name frozenset,
        # but the schema's phase-name pattern encourages dotted names. A profile
        # that calls its test phase ``tests.unit`` therefore slipped past the
        # guard, and R1 -- the risk whose authority *is* the tests -- came out
        # ``passed: true`` with no test result at all. Reproduced end to end:
        # schema PASS -> loader ACCEPTED -> evaluate passed=True.
        document = {
            "schema": "change-harness/verification-profile/v0.1",
            "project": "adopter",
            "phases": {
                "build": {"command": "make build"},
                "tests.unit": {"command": "pytest -q"},
            },
            "cadences": {"verify": ["build", "tests.unit"]},
            "risks": {"R1": ["build", "tests.unit"]},
            "autonomy_ceiling": "R3",
            "externally_satisfied": ["tests.unit"],
        }
        with self.assertRaises(ValueError) as caught:
            load(document)
        self.assertIn("tests.unit", str(caught.exception))

    def test_test_phase_spellings_are_all_refused(self) -> None:
        # The guard has to hold for every spelling a profile may plausibly use,
        # not just the literal ``tests``. Case and surrounding whitespace are
        # normalisations, not different phases.
        for spelling in ("tests", "tests.unit", "tests.integration", "TESTS", "Tests.Unit"):
            with self.subTest(spelling=spelling):
                with self.assertRaises(ValueError):
                    VerificationProfile(
                        project="direct",
                        # ``build`` stays local so this reaches the
                        # NEVER_EXTERNAL guard rather than being rejected
                        # earlier by "nothing would be verified".
                        phases={"build": Phase("build", "make build"), spelling: Phase(spelling, "make test")},
                        cadences={"verify": ("build", spelling)},
                        risks={"R1": ("build", spelling)},
                        capability={},
                        autonomy_ceiling="R1",
                        externally_satisfied=(spelling,),
                    )

    def test_a_non_test_phase_with_a_similar_name_still_loads(self) -> None:
        # Negative control: the wider guard must not swallow unrelated names.
        # ``tests_unit`` is a different phase; only a ``tests`` prefix at a dot
        # boundary is the merge authority.
        document = {
            "schema": "change-harness/verification-profile/v0.1",
            "project": "adopter",
            "phases": {
                "build": {"command": "make build"},
                "tests_unit": {"command": "pytest -q"},
            },
            "cadences": {"verify": ["build", "tests_unit"]},
            # ``build`` stays local so this exercises the NEVER_EXTERNAL guard
            # alone, not the "nothing left to verify" rule.
            "risks": {"R1": ["build", "tests_unit"]},
            "autonomy_ceiling": "R3",
            "externally_satisfied": ["tests_unit"],
        }
        profile = load(document)
        self.assertEqual(profile.externally_satisfied, ("tests_unit",))

    def test_the_shipped_profile_keeps_a_local_phase_for_every_risk(self) -> None:
        # The real profile must survive the new rule: the whole point is that
        # no risk class is left with nothing to verify.
        profile = load_profile(REPO_PROFILE)
        for risk, required in profile.risks.items():
            with self.subTest(risk=risk):
                local = set(required) - set(profile.externally_satisfied)
                self.assertTrue(
                    local,
                    f"{risk} would be verified by nothing: every required phase "
                    "is declared externally satisfied",
                )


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
        # r99: declare ``docs`` external on a profile whose R0/R2 still require
        # ``static``. The builder omits ``docs`` from phase_results and the
        # verifier must not complain about the omission; it may (and does)
        # complain that the report did not pass, because ``static`` is missing.
        # The assertion below isolates "no complaint about ``docs``".
        vr = _report_module()
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = Path(tmp) / "profile.json"
            profile_path.write_text(
                json.dumps(declared("docs"), indent=2) + "\n",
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

        self.assertEqual(report["externally_satisfied"], ["docs"])
        # ``static`` stays local under r99's rule (no risk may be fully
        # delegated) so the builder reports it missing when nothing supplies
        # it. The verifier accepts the report's own ``missing`` list, and it
        # must never raise "missing phase result: docs" for the delegated one.
        self.assertEqual(report["missing"], ["static"])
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
        self.assertFalse(
            any("docs" in error for error in errors),
            f"verifier demanded the delegated phase: {errors}",
        )
        self.assertTrue(
            any("missing phase result: static" in error for error in errors),
            errors,
        )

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
                ("declared", declared("docs")),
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

        # The builder omits ``docs``. R0 still needs ``static`` (r99), so the
        # report is honestly ``missing: ["static"]``. The point of this test
        # is the wrong result for a delegated phase, so force everything else
        # green and only then forge a red ``docs``.
        self.assertEqual(report["externally_satisfied"], ["docs"])
        self.assertEqual(report["missing"], ["static"])
        clean = json.loads(json.dumps(report))
        clean["missing"] = []
        clean["failed"] = []
        clean["passed"] = True
        clean["phase_results"]["static"] = {"passed": True, "detail": ""}
        self.assertEqual(
            vr.validate_report(
                clean,
                profile=profile,
                cadence="verify",
                risk="R0",
                base="a" * 40,
                head="b" * 40,
                tree="t" * 40,
                artifact_digest="sha256:" + "c" * 64,
            ),
            [],
        )

        # Forge a red result for the externally satisfied phase.
        forged = json.loads(json.dumps(clean))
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
