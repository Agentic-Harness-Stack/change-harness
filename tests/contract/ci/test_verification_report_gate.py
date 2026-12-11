from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = repo_root()
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
# `python -m unittest tests.test_<name>` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded
# bootstrap lets the shared `helpers` module resolve in BOTH discovery
# and package-style runs. See #317 for the layering change that would
# remove it entirely.
sys.path.insert(0, str(TESTS_ROOT))

from change_harness.verification import load_profile
from change_harness.verification.verification_report import (
    REPORT_SCHEMA,
    profile_digest,
    validate_report,
)
import trusted_evidence
from trusted_evidence import verify_verification_report
from helpers import (  # noqa: E402
    CHANGE as TE_CHANGE,
    REPO as TE_REPO,
    SUBJECT_PATCH,
    subject_evidence as _subject_evidence,
    test_evidence as _test_evidence,
)
from verification_report import main as report_main

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
ARTIFACT = "sha256:" + "d" * 64
PROFILE_DOC = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "gate-demo",
    "phases": {
        "static": {"command": "true"},
        "docs": {"command": "true"},
        "tests": {"command": "true"},
    },
    "cadences": {
        "verify": ["static", "docs", "tests"],
        "merge": ["static", "docs", "tests"],
    },
    "risks": {
        "R0": ["docs"],
        "R1": ["static", "docs", "tests"],
    },
    "capability": {},
    "autonomy_ceiling": "R1",
}


def trusted_payload(*, collected: int = 2, failed: int = 0) -> dict:
    return {
        "base_sha": BASE,
        "head_sha": HEAD,
        "command": "python -m unittest",
        "tests": {
            "collected": collected,
            "passed": collected - failed,
            "failed": failed,
            "skipped": 0,
            "ran_on_head": True,
            "trusted_test_set": True,
        },
    }


class VerificationReportGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.profile_path = self.tmp / "profile.json"
        self.profile_path.write_text(json.dumps(PROFILE_DOC), encoding="utf-8")
        self.profile = load_profile(self.profile_path)
        self.trusted_path = self.tmp / "trusted-tests.json"
        self.trusted_path.write_text(json.dumps(trusted_payload()), encoding="utf-8")
        self.report_path = self.tmp / "verification.json"

    def build(
        self,
        *,
        phase_results: tuple[str, ...] = ("static=passed", "docs=passed"),
        out: Path | None = None,
        expect_code: int = 0,
    ) -> dict:
        target = out or self.report_path
        argv = [
            "--profile", str(self.profile_path),
            "--cadence", "verify",
            "--risk", "R1",
            "--trusted-tests", str(self.trusted_path),
            "--base", BASE,
            "--head", HEAD,
            "--tree", TREE,
            "--artifact-digest", ARTIFACT,
            "--out", str(target),
        ]
        for item in phase_results:
            argv.extend(["--phase-result", item])
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = report_main(argv)
        self.assertEqual(code, expect_code, stdout.getvalue())
        return json.loads(target.read_text(encoding="utf-8"))

    def validate(self, report: object, **overrides: object) -> list[str]:
        values = {
            "profile": self.profile,
            "cadence": "verify",
            "risk": "R1",
            "base": BASE,
            "head": HEAD,
            "tree": TREE,
            "artifact_digest": ARTIFACT,
            "require_artifact_digest": True,
        }
        values.update(overrides)
        return validate_report(report, **values)  # type: ignore[arg-type]

    def test_real_producer_report_is_bound_to_head_tree_and_profile(self) -> None:
        report = self.build()

        self.assertEqual(report["schema"], REPORT_SCHEMA)
        self.assertEqual(report["profile"], PROFILE_DOC["project"])
        self.assertEqual(report["profile_digest"], profile_digest(self.profile))
        self.assertEqual(self.validate(report), [])

        _loaded, summary, errors = verify_verification_report(
            self.report_path,
            profile_path=self.profile_path,
            risk="R1",
            base=BASE,
            head=HEAD,
            tree=TREE,
        )
        self.assertEqual(errors, [])
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertEqual(summary["head_sha"], HEAD)
        self.assertEqual(summary["tree_sha"], TREE)
        self.assertEqual(summary["profile_digest"], profile_digest(self.profile))

    def test_missing_report_fails_closed(self) -> None:
        report, summary, errors = verify_verification_report(
            None,
            profile_path=self.profile_path,
            risk="R1",
            base=BASE,
            head=HEAD,
            tree=TREE,
        )

        self.assertIsNone(report)
        self.assertIsNone(summary)
        self.assertTrue(any("requires a verification report" in error for error in errors), errors)

    def test_wrong_head_tree_and_artifact_are_rejected(self) -> None:
        report = self.build()

        for name, overrides in (
            ("head", {"head": "e" * 40}),
            ("tree", {"tree": "f" * 40}),
            ("artifact", {"artifact_digest": "sha256:" + "0" * 64}),
        ):
            with self.subTest(name=name):
                errors = self.validate(report, **overrides)
                self.assertTrue(errors, name)

    def test_wrong_profile_is_rejected(self) -> None:
        report = self.build()
        other = dict(PROFILE_DOC)
        other["project"] = "other-project"
        other_path = self.tmp / "other.json"
        other_path.write_text(json.dumps(other), encoding="utf-8")

        errors = self.validate(report, profile=load_profile(other_path))

        self.assertTrue(any("profile" in error for error in errors), errors)

    def test_missing_profile_digest_is_rejected(self) -> None:
        report = self.build()
        report.pop("profile_digest")

        errors = self.validate(report)

        self.assertTrue(any("profile_digest" in error for error in errors), errors)

    def test_phase_mismatch_names_the_offending_phase(self) -> None:
        # Regression guard for the loop-variable rename in validate_report:
        # the error must name `required`, not a stale `failed` from the loop
        # above it.
        report = self.build()
        report["required"] = ["__mismatch_phase__"]

        errors = self.validate(report)

        self.assertTrue(
            any("required phases do not match the profile plan" in error for error in errors),
            errors,
        )
        self.assertFalse(
            any("failed phases do not match the profile plan" in error for error in errors),
            errors,
        )

    def test_malformed_report_is_rejected(self) -> None:
        for document in ({}, [], "not-a-report", {"schema": REPORT_SCHEMA}):
            with self.subTest(document=document):
                self.assertTrue(self.validate(document))

    def test_stale_or_failed_report_is_rejected(self) -> None:
        failed = self.build(phase_results=("static=passed",), expect_code=1)
        self.assertFalse(failed["passed"])
        errors = self.validate(failed)
        self.assertTrue(any("did not pass" in error for error in errors), errors)

        report = self.build()
        report["passed"] = False
        self.assertTrue(self.validate(report))

    def test_unsigned_report_is_rejected_when_signature_is_required(self) -> None:
        self.build()

        _report, _summary, errors = verify_verification_report(
            self.report_path,
            profile_path=self.profile_path,
            risk="R1",
            base=BASE,
            head=HEAD,
            tree=TREE,
            require_signature=True,
        )

        self.assertTrue(any("signature" in error for error in errors), errors)

    def test_signature_bundle_without_a_trusted_key_fails_closed(self) -> None:
        self.build()
        bundle = self.tmp / "verification.bundle"
        bundle.write_bytes(b"not-a-bundle")

        _report, _summary, errors = verify_verification_report(
            self.report_path,
            profile_path=self.profile_path,
            risk="R1",
            base=BASE,
            head=HEAD,
            tree=TREE,
            require_signature=True,
            signature_bundle=bundle,
        )

        self.assertTrue(any("public key" in error for error in errors), errors)

    def test_verify_cli_accepts_real_report_and_rejects_tampering(self) -> None:
        self.build()
        base_args = [
            "--verify",
            "--report", str(self.report_path),
            "--profile", str(self.profile_path),
            "--cadence", "verify",
            "--risk", "R1",
            "--base", BASE,
            "--head", HEAD,
            "--tree", TREE,
            "--artifact-digest", ARTIFACT,
        ]
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(report_main(base_args), 0, stdout.getvalue())

        report = json.loads(self.report_path.read_text(encoding="utf-8"))
        report["tree_sha"] = "9" * 40
        self.report_path.write_text(json.dumps(report), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(report_main(base_args), 1)


class TrustedEvidenceR0CompatibilityTests(unittest.TestCase):
    def test_r0_docs_path_needs_no_verification_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = {
                "repo": TE_REPO,
                "change_id": TE_CHANGE,
                "verdict": "PASS",
                "subject": {
                    "base_sha": BASE,
                    "head_sha": HEAD,
                    "tree_sha": TREE,
                    "patch_digest": SUBJECT_PATCH,
                },
                "ci_oidc": {"verified": True, "repository": TE_REPO},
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
                "--raw", str(raw_path),
                "--subject-evidence", str(subject_path),
                "--repo", TE_REPO,
                "--pr", TE_CHANGE,
                "--base", BASE,
                "--head", HEAD,
                "--policy", str(REPO_ROOT / "policies/change-harness.policy.json"),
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
                    side_effect=AssertionError("git must not run in the R0 path"),
                ),
            ):
                self.assertEqual(trusted_evidence.main(), 0)

            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            self.assertNotIn("verification", evidence)
            self.assertFalse(report_path.exists())


class VerificationWorkflowWiringTests(unittest.TestCase):
    def test_consumer_verdict_requires_a_report_for_r1(self) -> None:
        text = (REPO_ROOT / ".github/workflows/change-harness-verdict.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("verification_report.py", text)
        self.assertIn("--verify", text)
        self.assertIn("autonomy", text)
        self.assertIn("R1", text)

    def test_trusted_verdict_passes_and_signs_the_report(self) -> None:
        text = (REPO_ROOT / ".github/workflows/verdict.yml").read_text(encoding="utf-8")

        self.assertIn("--verification-report", text)
        self.assertIn("--verification-report-signature-bundle", text)
        self.assertIn("--require-verification-report-signature", text)

    def test_every_trusted_test_run_prepares_the_same_dependencies(self) -> None:
        """Both suite runners install deps the same way and pass --deps-dir.

        The verdict workflow used to run the trusted suite with no dependency
        hook while enforce installed the consumer's extras. Optional-dependency
        tests then skipped (PyNaCl-gated attestation cases), the zero-skip rule
        failed the tests phase, and the required `change-harness/verdict` check
        went red on every pull request. One shared script plus one flag is what
        keeps the two paths from drifting again.
        """

        script = REPO_ROOT / "scripts" / "ci" / "prepare_test_deps.sh"
        self.assertTrue(script.is_file(), "the shared dependency step is missing")
        script_text = script.read_text(encoding="utf-8")
        # Fail closed when a manifest exists but installs nothing: a silent
        # no-op would resurface as skips, not as an error.
        self.assertIn("dependency install left", script_text)

        for name in ("verdict.yml", "change-harness-enforce.yml", "change-harness-pr.yml"):
            with self.subTest(workflow=name):
                text = (REPO_ROOT / ".github" / "workflows" / name).read_text(
                    encoding="utf-8"
                )
                self.assertIn("prepare_test_deps.sh", text)
                if name == "change-harness-pr.yml":
                    continue
                self.assertIn("--deps-dir", text)


REPO_PROFILES = {
    "change-harness": REPO_ROOT / "tests" / "fixtures" / "profiles"
        / "change-harness.r1.fixture.json",
    "doc-harness": REPO_ROOT / "profiles" / "doc-harness.json",
}


class R1TestsOnlyRepositoryProfileTests(unittest.TestCase):
    """R1 admits on tests only; static/docs stay separate checks."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.report_path = self.tmp / "verification.json"

    def trusted(self, **overrides: object) -> dict:
        tests: dict[str, object] = {
            "collected": 2,
            "passed": 2,
            "failed": 0,
            "skipped": 0,
            "ran_on_head": True,
            "trusted_test_set": True,
        }
        tests.update(overrides)
        return {
            "base_sha": BASE,
            "head_sha": HEAD,
            "command": "python -m unittest",
            "tests": tests,
        }

    def build(
        self,
        *,
        profile_name: str = "change-harness",
        risk: str = "R1",
        trusted: dict | None = None,
        expect_code: int = 0,
    ) -> tuple[dict, Path]:
        profile_path = REPO_PROFILES[profile_name]
        trusted_path = self.tmp / f"trusted-{profile_name}-{risk}.json"
        trusted_path.write_text(
            json.dumps(self.trusted() if trusted is None else trusted),
            encoding="utf-8",
        )
        if self.report_path.exists():
            self.report_path.unlink()
        argv = [
            "--profile",
            str(profile_path),
            "--cadence",
            "verify",
            "--risk",
            risk,
            "--trusted-tests",
            str(trusted_path),
            "--base",
            BASE,
            "--head",
            HEAD,
            "--tree",
            TREE,
            "--artifact-digest",
            ARTIFACT,
            "--out",
            str(self.report_path),
        ]
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = report_main(argv)
        self.assertEqual(code, expect_code, stdout.getvalue())
        report = json.loads(self.report_path.read_text(encoding="utf-8"))
        return report, profile_path

    def validate(self, report: object, profile_path: Path, *, risk: str = "R1") -> list[str]:
        return validate_report(
            report,
            profile=load_profile(profile_path),
            cadence="verify",
            risk=risk,
            base=BASE,
            head=HEAD,
            tree=TREE,
            artifact_digest=ARTIFACT,
            require_artifact_digest=True,
        )

    def test_real_r1_report_passes_with_trusted_tests_only(self) -> None:
        for profile_name in ("change-harness", "doc-harness"):
            with self.subTest(profile=profile_name):
                report, profile_path = self.build(profile_name=profile_name)

                self.assertTrue(report["passed"])
                self.assertFalse(report["blocked"])
                self.assertFalse(report["authorizes_merge"])
                self.assertEqual(report["required"], ["tests"])
                self.assertEqual(report["missing"], [])
                self.assertEqual(report["failed"], [])
                self.assertEqual(sorted(report["phase_results"]), ["tests"])
                self.assertEqual(self.validate(report, profile_path), [])

                _loaded, summary, errors = verify_verification_report(
                    self.report_path,
                    profile_path=profile_path,
                    risk="R1",
                    base=BASE,
                    head=HEAD,
                    tree=TREE,
                )
                self.assertEqual(errors, [])
                self.assertIsNotNone(summary)

    def test_r1_report_fails_closed_on_bad_trusted_tests(self) -> None:
        cases = {
            "failed": self.trusted(failed=1, passed=1, collected=2),
            "skipped": self.trusted(skipped=1, passed=1, collected=2),
            "zero": self.trusted(collected=0, passed=0),
            "missing_ids": self.trusted(missing_ids=["test_x.A.test_one"]),
        }
        for name, trusted in cases.items():
            with self.subTest(name=name):
                report, profile_path = self.build(trusted=trusted, expect_code=1)

                self.assertFalse(report["passed"])
                self.assertIn("tests", report["failed"])
                self.assertTrue(self.validate(report, profile_path))
                _loaded, _summary, errors = verify_verification_report(
                    self.report_path,
                    profile_path=profile_path,
                    risk="R1",
                    base=BASE,
                    head=HEAD,
                    tree=TREE,
                )
                self.assertTrue(errors)

    def test_r1_report_fails_on_wrong_base_or_head(self) -> None:
        for key in ("base_sha", "head_sha"):
            with self.subTest(key=key):
                trusted = self.trusted()
                trusted[key] = "e" * 40
                report, profile_path = self.build(trusted=trusted, expect_code=1)

                self.assertFalse(report["passed"])
                self.assertIn("tests", report["failed"])
                self.assertTrue(self.validate(report, profile_path))

    def test_r2_r3_require_full_phases_and_stay_ceiling_blocked(self) -> None:
        for risk in ("R2", "R3"):
            with self.subTest(risk=risk):
                report, profile_path = self.build(risk=risk, expect_code=1)

                self.assertFalse(report["passed"])
                self.assertTrue(report["blocked"])
                self.assertEqual(report["required"], ["static", "docs", "tests"])
                self.assertEqual(report["missing"], ["docs", "static"])
                errors = self.validate(report, profile_path, risk=risk)
                self.assertTrue(
                    any("blocked" in error for error in errors), errors
                )
                _loaded, _summary, verrors = verify_verification_report(
                    self.report_path,
                    profile_path=profile_path,
                    risk=risk,
                    base=BASE,
                    head=HEAD,
                    tree=TREE,
                )
                self.assertTrue(verrors)


if __name__ == "__main__":
    unittest.main()
