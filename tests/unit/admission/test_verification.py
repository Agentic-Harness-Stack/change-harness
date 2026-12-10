from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import json
import sys
import tempfile
import unittest
from pathlib import Path

from change_harness.verification import CEILINGS, PhaseResult, evaluate, load_profile, plan
from change_harness.verification.verify_profile import run_profile

PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "demo",
    "phases": {
        "static": {"command": "make lint"},
        "build": {"command": "make build"},
        "unit": {"command": "make test"},
        "runtime": {"command": "make smoke", "junit": "junit.xml"},
        "e2e": {"command": "make e2e", "timeout": 900},
    },
    "cadences": {
        "verify": ["static", "build", "unit", "runtime"],
        "merge": ["static", "build", "unit", "runtime", "e2e"],
        "daily": ["merge"],
        "weekly": ["daily"],
    },
    "risks": {
        "R0": ["static"],
        "R1": ["static", "build", "unit"],
        "R2": ["static", "build", "unit", "runtime", "e2e"],
        "R3": ["static", "build", "unit", "runtime", "e2e"],
        "C0": ["static"],
    },
    "capability": {"build": True, "unit": True, "runtime": True},
    "autonomy_ceiling": "R2",
}


def load() -> object:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "profile.json"
        path.write_text(json.dumps(PROFILE), encoding="utf-8")
        return load_profile(path)


class VerificationProfileTests(unittest.TestCase):
    def test_load_and_plan(self) -> None:
        profile = load()
        planned = plan(profile, "verify", "R1")
        self.assertTrue(planned.ok)
        self.assertEqual(planned.selected, ("static", "build", "unit", "runtime"))
        self.assertEqual(planned.required, ("static", "build", "unit"))

    def test_missing_required_phase_is_blocked(self) -> None:
        profile = load()
        planned = plan(profile, "verify", "R2")
        self.assertFalse(planned.ok)
        self.assertEqual(planned.missing, ("e2e",))

    def test_ceiling_blocks_higher_risk(self) -> None:
        profile = load()
        planned = plan(profile, "merge", "R3")
        self.assertFalse(planned.ok)
        self.assertTrue(planned.blocked)
        self.assertIn("autonomy ceiling", planned.reason)

    def test_c0_is_root_blocked(self) -> None:
        profile = load()
        planned = plan(profile, "verify", "C0")
        self.assertFalse(planned.ok)
        self.assertTrue(planned.blocked)
        self.assertIn("root approval", planned.reason)

    def test_c0_blocked_without_profile_risks_entry(self) -> None:
        # Production profiles do not define C0. The escalation must still
        # resolve to a blocked plan instead of raising "risk is not defined".
        no_c0 = dict(PROFILE)
        no_c0["risks"] = {
            key: value for key, value in PROFILE["risks"].items() if key != "C0"
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.json"
            path.write_text(json.dumps(no_c0), encoding="utf-8")
            profile = load_profile(path)
        planned = plan(profile, "verify", "C0")
        self.assertFalse(planned.ok)
        self.assertTrue(planned.blocked)
        self.assertEqual(planned.required, ())
        self.assertIn("root approval", planned.reason)

    def test_evaluate_pass_and_fail(self) -> None:
        profile = load()
        planned = plan(profile, "verify", "R1")
        results = {
            "static": PhaseResult("static", True),
            "build": PhaseResult("build", True),
            "unit": PhaseResult("unit", True),
            "runtime": PhaseResult("runtime", True),
        }
        passed = evaluate(profile, planned, results)
        self.assertTrue(passed["passed"])
        self.assertFalse(passed["authorizes_merge"])
        results["unit"] = PhaseResult("unit", False, "unit failure")
        failed = evaluate(profile, planned, results)
        self.assertFalse(failed["passed"])
        self.assertEqual(failed["failed"], ["unit"])

    def test_missing_result_is_blocked(self) -> None:
        profile = load()
        planned = plan(profile, "verify", "R1")
        result = evaluate(profile, planned, {"static": PhaseResult("static", True)})
        self.assertFalse(result["passed"])
        self.assertIn("build", result["missing"])

    def test_run_profile_with_artifact(self) -> None:
        profile = load()
        from change_harness.verification import Phase

        for name in profile.phases:
            profile.phases[name] = Phase(name, "echo ok > artifact.txt", 30)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "verification.json"
            report = run_profile(
                profile,
                cadence="verify",
                risk="R1",
                workdir=tmp,
                out=out,
                artifacts=[Path(tmp) / "artifact.txt"],
            )
            self.assertTrue(report["passed"])
            self.assertRegex(report["artifact_digest"], r"^sha256:[0-9a-f]{64}$")

    def test_run_profile_success(self) -> None:
        profile = load()
        from change_harness.verification import Phase

        for name in profile.phases:
            profile.phases[name] = Phase(name, "echo ok", 30)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "verification.json"
            report = run_profile(profile, cadence="verify", risk="R1", workdir=tmp, out=out)
            self.assertTrue(report["passed"])
            self.assertEqual(report["failed"], [])
            self.assertFalse(report["authorizes_merge"])
            self.assertTrue(out.is_file())

    def test_run_profile_failure_is_blocked(self) -> None:
        profile = load()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "verification.json"
            original = profile.phases["unit"]
            from change_harness.verification import Phase

            profile.phases["unit"] = Phase("unit", "exit 1", 30)
            report = run_profile(profile, cadence="verify", risk="R1", workdir=tmp, out=out)
            self.assertFalse(report["passed"])
            self.assertIn("unit", report["failed"])
            profile.phases["unit"] = original

    def test_unknown_phase_is_rejected(self) -> None:
        profile = load()
        with self.assertRaises(ValueError):
            plan(profile, "nope", "R1")
        with self.assertRaises(ValueError):
            plan(profile, "verify", "R9")


REPO_PROFILE = (
    TESTS_ROOT / "fixtures" / "profiles"
    / "change-harness.r1.fixture.json"
)
# The repository's real profile and policy, as a consumer would load them.
REPO_ROOT = repo_root()
REPO_PROFILE_ACTUAL = REPO_ROOT / "profiles" / "change-harness.json"
REPO_POLICY = REPO_ROOT / "policies" / "change-harness.policy.json"


class RepositoryProfileR1Tests(unittest.TestCase):
    """R1 is a tests-only merge gate; stronger phases stay separate checks."""

    def setUp(self) -> None:
        self.profile = load_profile(REPO_PROFILE)

    def test_r1_is_tests_only_and_stronger_risks_require_more(self) -> None:
        self.assertIn("R1", self.profile.risks)
        self.assertEqual(self.profile.risks["R1"], ("tests",))
        self.assertNotIn("static", self.profile.risks["R1"])
        self.assertNotIn("docs", self.profile.risks["R1"])
        for risk in ("R2", "R3"):
            with self.subTest(risk=risk):
                self.assertEqual(
                    self.profile.risks[risk], ("static", "docs", "tests")
                )
        self.assertIn("tests", self.profile.phases)
        self.assertIn("tests", self.profile.cadences["verify"])
        self.assertEqual(self.profile.autonomy_ceiling, "R1")

    def test_r1_plans_tests_only_and_is_not_blocked(self) -> None:
        planned = plan(self.profile, "verify", "R1")

        self.assertEqual(planned.required, ("tests",))
        self.assertEqual(planned.selected, ("static", "docs", "tests"))
        self.assertEqual(planned.missing, ())
        self.assertFalse(planned.blocked)
        self.assertTrue(planned.ok)

    def test_r1_evaluation_passes_with_only_tests_and_never_authorizes(self) -> None:
        planned = plan(self.profile, "verify", "R1")

        report = evaluate(self.profile, planned, {"tests": PhaseResult("tests", True)})

        self.assertTrue(report["passed"])
        self.assertFalse(report["blocked"])
        self.assertFalse(report["authorizes_merge"])
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["failed"], [])
        self.assertEqual(report["optional_not_run"], ["docs", "static"])

    def test_r1_optional_static_failure_still_fails_the_report(self) -> None:
        # Optional means "this risk does not require the phase to run". Once
        # the cadence selected it and it ran, a failure is a failure.
        planned = plan(self.profile, "verify", "R1")
        results = {
            "tests": PhaseResult("tests", True),
            "static": PhaseResult("static", False, "lint failed"),
        }

        report = evaluate(self.profile, planned, results)

        self.assertFalse(report["passed"])
        self.assertEqual(report["failed"], ["static"])
        self.assertEqual(report["optional_failed"], [])
        self.assertEqual(report["optional_not_run"], ["docs"])

    def test_r0_selected_tests_failure_fails_the_report(self) -> None:
        # P0 regression: R0 requires only docs, so ``tests`` is optional. A
        # deliberately broken test phase must still fail the report instead of
        # being swallowed into optional_failed.
        planned = plan(self.profile, "verify", "R0")

        self.assertEqual(planned.required, ("docs",))
        self.assertIn("tests", planned.selected)

        report = evaluate(
            self.profile,
            planned,
            {
                "docs": PhaseResult("docs", True),
                "tests": PhaseResult("tests", False, "boom"),
            },
        )

        self.assertFalse(report["passed"])
        self.assertEqual(report["failed"], ["tests"])
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["optional_failed"], [])

    def test_r0_skipped_optional_phases_stay_advisory(self) -> None:
        planned = plan(self.profile, "verify", "R0")

        report = evaluate(self.profile, planned, {"docs": PhaseResult("docs", True)})

        self.assertTrue(report["passed"])
        self.assertEqual(report["failed"], [])
        self.assertEqual(report["optional_not_run"], ["static", "tests"])

    def test_r1_missing_tests_fail_closed(self) -> None:
        planned = plan(self.profile, "verify", "R1")

        report = evaluate(self.profile, planned, {})

        self.assertFalse(report["passed"])
        self.assertEqual(report["missing"], ["tests"])
        self.assertEqual(report["failed"], [])

    def test_r1_failed_tests_fail_closed(self) -> None:
        planned = plan(self.profile, "verify", "R1")

        report = evaluate(
            self.profile,
            planned,
            {"tests": PhaseResult("tests", False, "boom")},
        )

        self.assertFalse(report["passed"])
        self.assertEqual(report["failed"], ["tests"])
        self.assertEqual(report["missing"], [])

    def test_r0_still_requires_docs(self) -> None:
        self.assertEqual(self.profile.autonomy_ceiling, "R1")
        r0 = plan(self.profile, "verify", "R0")

        self.assertFalse(r0.blocked)
        self.assertTrue(r0.ok)
        self.assertEqual(r0.required, ("docs",))
        report = evaluate(self.profile, r0, {"docs": PhaseResult("docs", True)})
        self.assertTrue(report["passed"])

    def test_r2_r3_require_stronger_phases_and_stay_ceiling_blocked(self) -> None:
        for risk in ("R2", "R3"):
            with self.subTest(risk=risk):
                planned = plan(self.profile, "verify", risk)
                self.assertEqual(planned.required, ("static", "docs", "tests"))
                self.assertEqual(planned.missing, ())
                self.assertTrue(planned.blocked)
                self.assertIn("autonomy ceiling", planned.reason)

                report = evaluate(
                    self.profile,
                    planned,
                    {"tests": PhaseResult("tests", True)},
                )
                self.assertFalse(report["passed"])
                self.assertTrue(report["blocked"])
                self.assertEqual(report["missing"], ["docs", "static"])


class RepositoryProfileFollowsItsPolicyTests(unittest.TestCase):
    """The repository profile must be able to verify the risk its policy emits.

    This is the failure that made #553's verdict red:

        verification plan is blocked: risk R3 exceeds autonomy ceiling R2

    Two separate properties, both read from the repository's own files:

    1. every risk above R0 that the profile *declares phases for* must be
       plannable - declaring "R3 needs static+docs+tests" and then refusing
       every R3 change is a self-contradiction, and it is what happened;
    2. C0 must be nameable as a ceiling, because a policy that emits C0 makes
       it reachable and a ceiling set that cannot express it rejects the
       profile describing such a policy.

    Deliberately NOT written as "plan every risk the policy currently emits":
    this policy emits R1/R2/C0, never R3, so that form passed with the ceiling
    back at R2 and proved nothing. Verified by mutation (see the PR body).
    """

    def setUp(self) -> None:
        self.profile = load_profile(REPO_PROFILE_ACTUAL)

    def test_every_declared_risk_is_plannable(self) -> None:
        declared = [risk for risk in self.profile.risks if risk != "C0"]
        self.assertIn("R3", declared, "precondition: the profile declares R3 phases")
        for risk in declared:
            with self.subTest(risk=risk):
                planned = plan(self.profile, "verify", risk)
                self.assertFalse(
                    planned.blocked,
                    f"profile declares phases for {risk} but refuses to plan it: {planned.reason}",
                )
                self.assertTrue(planned.ok)

    def test_ceiling_admits_every_declared_risk(self) -> None:
        # The ceiling is the one field that can make the declarations above
        # unreachable, so it is asserted directly rather than inferred from
        # whatever the policy happens to emit today.
        from change_harness.verification import _RISK_RANK

        ceiling = self.profile.autonomy_ceiling
        self.assertIn(ceiling, CEILINGS)
        for risk in ("R1", "R2", "R3"):
            with self.subTest(risk=risk):
                self.assertGreaterEqual(
                    _RISK_RANK[ceiling],
                    _RISK_RANK[risk],
                    f"autonomy_ceiling {ceiling} is below declared risk {risk}",
                )

    def test_ceiling_set_can_name_c0(self) -> None:
        self.assertIn("C0", CEILINGS)

    def test_c0_is_still_root_blocked_not_planned(self) -> None:
        planned = plan(self.profile, "verify", "C0")
        self.assertTrue(planned.blocked)
        self.assertEqual(planned.required, ())
        self.assertIn("root approval", planned.reason)


class VerifyProfilePlaceholderSweepTests(unittest.TestCase):
    """F: the placeholder sweep must cover the whole plan before phase one.

    With a real ``static`` and a placeholder ``build``, the old guard checked
    each phase as the loop reached it: static executed and produced evidence,
    and only then was build rejected -- while the message said nothing ran.
    """

    def test_no_phase_executes_when_a_later_phase_is_a_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "static_proof.txt"
            profile = {
                "schema": "change-harness/verification-profile/v0.1",
                "project": "probe",
                "phases": {
                    "static": {
                        "command": f'"{sys.executable}" -c "open(r\'{marker}\',\'w\').write(\'x\')"',
                        "timeout": 60,
                    },
                    "build": {
                        "command": "REPLACE_WITH_BUILD_COMMAND",
                        "timeout": 60,
                    },
                },
                "cadences": {"verify": ["static", "build"], "merge": ["static", "build"]},
                "risks": {"R0": ["static"], "R1": ["static", "build"]},
                "capability": {"build": True},
                "autonomy_ceiling": "R1",
            }
            path = root / "profile.json"
            path.write_text(json.dumps(profile), encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                run_profile(
                    load_profile(path),
                    cadence="verify",
                    risk="R1",
                    workdir=root,
                    out=root / "report.json",
                    profile_path=path,
                )
            self.assertIn("build", str(caught.exception))
            self.assertIn("REPLACE_WITH_BUILD_COMMAND", str(caught.exception))
            self.assertFalse(
                marker.exists(),
                "static ran before the build placeholder was rejected",
            )
            self.assertFalse((root / "phases").exists(), "phase evidence was written")


if __name__ == "__main__":
    unittest.main()
