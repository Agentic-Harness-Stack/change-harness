"""Read-only characterization of ``scripts/trusted_evidence.py::main`` (#321, part 4).

``main`` is the trusted verifier entry point: 368 lines of argparse wiring,
subject/raw/test-evidence validation, risk-class dispatch, C0 short-circuit,
admission shadow/gate, and the final evidence-bundle/failure-report emission.
It is the largest uncharacterized decision surface left in the gate scripts
(module coverage was 72% with 94 partially-covered branches before this file).

This file pins the *current* observable behaviour without changing a single
production line:

* the exact per-field fail-closed error strings and their accumulation order,
* the R0 legacy report checks, the C0 "no report is required" short-circuit,
  and the R1+ report/oracle/quorum requirements,
* the admission shadow and the (injected) gate/registry/attestation ports,
* the success evidence-bundle shape, the failure-report shape, and both
  stdout payloads.

Isolation discipline (same as #374 / #379 / #390):

* one new ``tests/`` file, zero production changes;
* the gate script is loaded through ``importlib.util.spec_from_file_location``
  under a private module name, so the module-level ``__main__`` guard never
  fires and ``sys.modules['trusted_evidence']`` / ``sys.path`` stay untouched;
* no test-to-test imports, no ``helpers.py`` dependency, no fixture name that
  the #322 ratchet reserves (``_test_evidence`` / ``_subject_evidence`` /
  ``_expected_manifest``), no bare ``assert`` statements;
* every external port is injected in-file: git through a stub ``subprocess``
  object, cosign/registry/attestation/quorum through ``mock.patch.object``;
* all I/O is confined to ``tempfile.TemporaryDirectory``; no network, no
  repository writes, no environment leakage (``os.environ`` is cleared per
  case and restored afterwards).
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_REPO_ROOT = repo_root()
_POLICY_PATH = _REPO_ROOT / "policies" / "change-harness.policy.json"
#: The consumer floor. Code paths are C0 here (explicit list or fail-closed
#: default), so tests that need a real-classifier C0 path select this explicitly.
_UNIVERSAL_POLICY_PATH = _REPO_ROOT / "policies" / "universal.policy.json"

# Load the gate script as a stand-alone module. A distinct name keeps the
# ``if __name__ == "__main__"`` guard inert and avoids sharing state with the
# suite's regular ``import trusted_evidence`` path.
_SPEC = importlib.util.spec_from_file_location(
    "_characterized_trusted_evidence",
    _REPO_ROOT / "scripts" / "trusted_evidence.py",
)
te = importlib.util.module_from_spec(_SPEC)
if _SPEC.loader is None:  # defensive; never expected for a real .py file
    raise ImportError("cannot build a loader for scripts/trusted_evidence.py")
_SPEC.loader.exec_module(te)

# ---------------------------------------------------------------------------
# In-file fixtures (deliberately NOT named after the reserved helpers names).
# ---------------------------------------------------------------------------

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
REPO = "Agentic-Harness-Stack/change-harness"
CHANGE = "42"
PATCH = "sha256:" + "e" * 64
SUBJECT_SCHEMA = "change-harness/subject-evidence/v0.1"
TEST_ID = "test_a.A.test_one"

_ABSENT = object()   # do not write the file and do not pass the flag
_DEFAULT = object()  # write the canonical valid document and pass the flag


def _subject_doc(*, files: object = None, **overrides: object) -> dict:
    doc: dict = {
        "schema": SUBJECT_SCHEMA,
        "base_sha": BASE,
        "head_sha": HEAD,
        "tree_sha": TREE,
        "patch_digest": PATCH,
        "files": [{"path": "docs/a.md", "status": "M"}] if files is None else files,
    }
    doc.update(overrides)
    return doc


def _raw_doc(**overrides: object) -> dict:
    doc: dict = {
        "repo": REPO,
        "change_id": CHANGE,
        "verdict": "PASS",
        "subject": {
            "base_sha": BASE,
            "head_sha": HEAD,
            "tree_sha": TREE,
            "patch_digest": PATCH,
        },
        "ci_oidc": {"verified": True, "repository": REPO},
    }
    doc.update(overrides)
    return doc


def _manifest_for(ids: list[str]) -> object:
    return te.TestManifest(
        ids=tuple(sorted(ids)),
        digest="sha256:" + "0" * 64,
        file_count=0,
        files=(),
    )


def _test_doc() -> dict:
    ids = [TEST_ID]
    tests = {
        "ran_on_head": True,
        "trusted_test_set": True,
        "collected": 1,
        "passed": 1,
        "failed": 0,
        "skipped": 0,
        "expected_ids": ids,
        "expected_digest": te.manifest_digest(_manifest_for(ids)),
        "actual_ids": ids,
        "missing_ids": [],
        "unexpected_ids": [],
        "skipped_ids": [],
        "base_test_ids": ids,
        "head_test_ids": ids,
        "removed_test_ids": [],
        "weakened_test_ids": [],
    }
    return {
        "base_sha": BASE,
        "head_sha": HEAD,
        "command": "python -m unittest",
        "tests": tests,
    }


def _report_doc(**overrides: object) -> dict:
    doc: dict = {
        "schema": "change-harness/verification-report/v0.1",
        "risk": "R0",
        "cadence": "verify",
        "passed": True,
        "authorizes_merge": False,
    }
    doc.update(overrides)
    return doc


class _GitStub:
    """In-memory replacement for the module's ``subprocess`` name.

    Rebinding only ``te.subprocess`` keeps the real ``_git_subject`` code
    exercised without touching the process-global ``subprocess`` module.
    """

    CalledProcessError = subprocess.CalledProcessError

    def __init__(self, *, tree: str = TREE, diff: bytes = b"diff", fail: bool = False):
        self.tree = tree
        self.diff = diff
        self.fail = fail
        self.calls: list[list[str]] = []

    def run(self, argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess:
        self.calls.append(list(argv))
        if self.fail:
            raise OSError("git must not run")
        if "rev-parse" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=self.tree + "\n")
        return subprocess.CompletedProcess(argv, 0, stdout=self.diff)


def _write(path: Path, value: object, default: object) -> bool:
    """Materialize one input document; return whether the flag should be added."""

    if value is _ABSENT:
        return False
    if value is None:
        return True  # flag present, file absent -> read fails closed
    if value is _DEFAULT:
        value = default
    if isinstance(value, str):
        path.write_text(value, encoding="utf-8")
    else:
        path.write_text(json.dumps(value), encoding="utf-8")
    return True


class _MainCase(unittest.TestCase):
    """Shared harness: run ``te.main()`` against an isolated temporary tree."""

    def _run(
        self,
        *,
        raw: object = _DEFAULT,
        tests: object = _DEFAULT,
        subject: object = _DEFAULT,
        files: object = _ABSENT,
        verification_report: object = _ABSENT,
        hidden: object = _ABSENT,
        admission_inputs: object = _ABSENT,
        seat_registry: object = _ABSENT,
        attestations: object = _ABSENT,
        quorum_policy: object = _ABSENT,
        attestation_public_keys_dir: object = _ABSENT,
        admission_profile: object = _ABSENT,
        verification_report_public_key: object = _ABSENT,
        verification_report_public_key_digest: object = _ABSENT,
        verification_report_signature_bundle: object = _ABSENT,
        require_verification_report_signature: bool = False,
        extra_argv: tuple[str, ...] = (),
        drop_argv: tuple[str, ...] = (),
        env: dict[str, str] | None = None,
        patches: dict[str, object] | None = None,
        git: _GitStub | None = None,
        policy_path: str | Path | None = None,
    ) -> SimpleNamespace:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_path = root / "raw.json"
            tests_path = root / "tests.json"
            out_evidence = root / "out_evidence.json"
            out_report = root / "out_report.json"

            _write(raw_path, raw, _raw_doc())
            _write(tests_path, tests, _test_doc())

            argv: list[str] = [
                "trusted-evidence",
                "--raw", str(raw_path),
                "--repo", REPO,
                "--pr", CHANGE,
                "--base", BASE,
                "--head", HEAD,
                "--policy", str(policy_path or _POLICY_PATH),
                "--test-evidence", str(tests_path),
                "--out-evidence", str(out_evidence),
                "--out-report", str(out_report),
            ]

            optional = (
                ("--subject-evidence", "subject.json", subject, _subject_doc()),
                ("--files", "files.json", files, [{"path": "docs/a.md", "status": "M"}]),
                ("--verification-report", "report.json", verification_report, _report_doc()),
                ("--hidden-tests", "hidden.json", hidden, {}),
                ("--admission-inputs", "inputs.json", admission_inputs, {}),
                ("--seat-registry", "registry.json", seat_registry, {}),
                ("--attestations", "attestations.json", attestations, {}),
                ("--quorum-policy", "quorum.json", quorum_policy, {}),
                ("--attestation-public-keys-dir", "keys", attestation_public_keys_dir, {}),
                ("--admission-profile", "profile.json", admission_profile, {}),
                ("--verification-report-public-key", "pub.pem", verification_report_public_key, "key"),
                ("--verification-report-public-key-digest", "digest.txt",
                 verification_report_public_key_digest, "sha256:" + "1" * 64),
                ("--verification-report-signature-bundle", "bundle.json",
                 verification_report_signature_bundle, {}),
            )
            for flag, name, value, default in optional:
                path = root / name
                if _write(path, value, default):
                    argv += [flag, str(path)]

            if require_verification_report_signature:
                argv += ["--require-verification-report-signature"]
            argv += list(extra_argv)
            for flag in drop_argv:
                if flag in argv:
                    idx = argv.index(flag)
                    del argv[idx: idx + 2]

            stdout = io.StringIO()
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(sys, "argv", argv))
                stack.enter_context(mock.patch.dict("os.environ", env or {}, clear=True))
                stack.enter_context(contextlib.redirect_stdout(stdout))
                stack.enter_context(
                    mock.patch.object(te, "subprocess", git or _GitStub(fail=True))
                )
                for name, replacement in (patches or {}).items():
                    stack.enter_context(mock.patch.object(te, name, replacement))
                rc = te.main()

            out_text = stdout.getvalue().strip()
            report = json.loads(out_report.read_text(encoding="utf-8")) if out_report.exists() else None
            evidence = json.loads(out_evidence.read_text(encoding="utf-8")) if out_evidence.exists() else None
            errors = report["verification"]["errors"] if report else None
            return SimpleNamespace(
                rc=rc,
                report=report,
                evidence=evidence,
                stdout=json.loads(out_text) if out_text else None,
                errors=errors,
                report_written=out_report.exists(),
                evidence_written=out_evidence.exists(),
            )


# ---------------------------------------------------------------------------
# A. Input selection / argparse edges.
# ---------------------------------------------------------------------------


class InputSelectionTests(_MainCase):
    def test_missing_subject_and_files_lists_exactly_one_reason_first(self) -> None:
        res = self._run(subject=_ABSENT, files=_ABSENT)
        self.assertEqual(res.rc, 1)
        self.assertEqual(res.errors[0], "either --subject-evidence or --files is required")
        self.assertTrue(res.report_written)
        self.assertFalse(res.evidence_written)

    def test_files_only_in_ci_requires_subject_evidence(self) -> None:
        res = self._run(subject=_ABSENT, files=_DEFAULT, env={"GITHUB_ACTIONS": "true"})
        self.assertEqual(res.rc, 1)
        self.assertIn("subject evidence is required in CI", res.errors)
        self.assertIn("hidden test evidence is required in CI but was not provided", res.errors)

    def test_files_only_outside_ci_uses_git_fallback_and_fails_closed(self) -> None:
        res = self._run(subject=_ABSENT, files=_DEFAULT)
        self.assertEqual(res.rc, 1)
        self.assertFalse(any(e.startswith("file list invalid") for e in res.errors))
        self.assertIn("trusted verifier could not resolve the head tree", res.errors)
        self.assertIn("trusted verifier could not compute the patch digest", res.errors)

    def test_files_invalid_json_is_reported_verbatim(self) -> None:
        res = self._run(subject=_ABSENT, files="{not-json")
        self.assertEqual(res.rc, 1)
        self.assertTrue(any(e.startswith("file list invalid:") for e in res.errors))

    def test_subject_evidence_invalid_json_fails_closed(self) -> None:
        res = self._run(subject="{not-json")
        self.assertEqual(res.rc, 1)
        self.assertTrue(any(e.startswith("subject evidence invalid:") for e in res.errors))

    def test_subject_evidence_schema_mismatch_is_rejected(self) -> None:
        res = self._run(subject=_subject_doc(schema="wrong/v9"))
        self.assertEqual(res.rc, 1)
        self.assertIn("subject evidence schema mismatch", res.errors)

    def test_subject_evidence_base_mismatch_is_rejected(self) -> None:
        res = self._run(subject=_subject_doc(base_sha="f" * 40))
        self.assertEqual(res.rc, 1)
        self.assertIn("subject evidence base mismatch", res.errors)

    def test_subject_evidence_head_mismatch_is_rejected(self) -> None:
        res = self._run(subject=_subject_doc(head_sha="f" * 40))
        self.assertEqual(res.rc, 1)
        self.assertIn("subject evidence head mismatch", res.errors)

    def test_subject_evidence_empty_files_is_rejected(self) -> None:
        res = self._run(subject=_subject_doc(files=[]))
        self.assertEqual(res.rc, 1)
        self.assertIn("subject evidence files must not be empty", res.errors)

    def test_git_fallback_success_reaches_a_clean_r0_bundle(self) -> None:
        stub = _GitStub(tree=TREE, diff=b"patch-bytes")
        res = self._run(subject=_ABSENT, files=_DEFAULT, git=stub)
        self.assertEqual(res.rc, 0, res.errors)
        self.assertEqual(res.evidence["subject"]["tree_sha"], TREE)
        self.assertIn("rev-parse", " ".join(" ".join(c) for c in stub.calls))

    def test_git_fallback_empty_tree_fails_closed(self) -> None:
        res = self._run(subject=_ABSENT, files=_DEFAULT, git=_GitStub(tree="", diff=b"x"))
        self.assertEqual(res.rc, 1)
        self.assertIn("trusted verifier could not resolve the head tree", res.errors)

    def test_git_fallback_unavailable_patch_fails_closed(self) -> None:
        res = self._run(subject=_ABSENT, files=_DEFAULT, git=_GitStub(fail=True))
        self.assertEqual(res.rc, 1)
        self.assertIn("trusted verifier could not compute the patch digest", res.errors)


# ---------------------------------------------------------------------------
# B. Raw evidence / OIDC validation: one field at a time, exact single reason.
# ---------------------------------------------------------------------------


class RawEvidenceTests(_MainCase):
    def _single(self, **overrides: object) -> list[str]:
        res = self._run(raw=_raw_doc(**overrides))
        self.assertEqual(res.rc, 1)
        return res.errors

    def test_repo_mismatch(self) -> None:
        self.assertEqual(self._single(repo="other/repo"), ["raw evidence repo mismatch"])

    def test_subject_missing(self) -> None:
        self.assertEqual(self._single(subject="nope"), ["raw evidence subject is missing"])

    def test_base_sha_mismatch(self) -> None:
        doc = _raw_doc()
        doc["subject"] = dict(doc["subject"], base_sha="f" * 40)
        res = self._run(raw=doc)
        self.assertEqual(res.rc, 1)
        self.assertEqual(res.errors, ["raw evidence base/head mismatch"])

    def test_head_sha_mismatch(self) -> None:
        doc = _raw_doc()
        doc["subject"] = dict(doc["subject"], head_sha="f" * 40)
        res = self._run(raw=doc)
        self.assertEqual(res.rc, 1)
        self.assertEqual(res.errors, ["raw evidence base/head mismatch"])

    def test_tree_digest_mismatch_against_subject_artifact(self) -> None:
        doc = _raw_doc()
        doc["subject"] = dict(doc["subject"], tree_sha="d" * 40)
        res = self._run(raw=doc)
        self.assertEqual(res.rc, 1)
        self.assertIn("raw evidence tree does not match subject evidence", res.errors)

    def test_patch_digest_mismatch_against_subject_artifact(self) -> None:
        doc = _raw_doc()
        doc["subject"] = dict(doc["subject"], patch_digest="sha256:" + "d" * 64)
        res = self._run(raw=doc)
        self.assertEqual(res.rc, 1)
        self.assertIn("raw evidence patch does not match subject evidence", res.errors)

    def test_verdict_not_pass(self) -> None:
        self.assertEqual(
            self._single(verdict="FAIL"), ["raw evidence verdict is not PASS"]
        )

    def test_change_id_mismatch(self) -> None:
        self.assertEqual(
            self._single(change_id="999"), ["raw evidence change_id mismatch"]
        )

    def test_oidc_not_verified(self) -> None:
        self.assertEqual(
            self._single(ci_oidc={"verified": False, "repository": REPO}),
            ["raw evidence lacks verified OIDC provenance"],
        )

    def test_oidc_repository_mismatch(self) -> None:
        self.assertEqual(
            self._single(ci_oidc={"verified": True, "repository": "other/repo"}),
            ["raw evidence OIDC repository mismatch"],
        )

    def test_oidc_missing_block_is_treated_as_unverified(self) -> None:
        doc = _raw_doc()
        del doc["ci_oidc"]
        res = self._run(raw=doc)
        self.assertEqual(res.rc, 1)
        self.assertIn("raw evidence lacks verified OIDC provenance", res.errors)


# ---------------------------------------------------------------------------
# C. Risk-class dispatch and verification-report handling.
# ---------------------------------------------------------------------------


def _paths(*names: str) -> list[dict]:
    return [{"path": name, "status": "M"} for name in names]


def _r2_decision() -> dict:
    # Inject R2 so the R1+ admission-gate branches are exercised without
    # relying on the old C0 path: C0 now takes the root-approval branch and
    # never reaches the R1+ gate.
    return {
        "schema": "change-harness/shadow-decision/v0.1",
        "profile": None,
        "autonomy": None,
        "risk": "R2",
        "c0": False,
        "decision": "ALLOW_POLICY_ONLY",
        "evidence_required": True,
        "paths": ["root/gates.lock"],
        "matched_paths": ["root/gates.lock"],
        "policy_digest": "x",
    }


class RiskDispatchTests(_MainCase):
    def test_r0_with_test_path_is_rejected_when_classifier_returns_r0(self) -> None:
        # The guard is policy-dependent: with the shipped policy a tests/ path
        # classifies as R1, so inject R0 to pin the defensive branch itself.
        fake = {"risk": "R0", "policy_digest": "x", "matched_paths": [],
                "schema": "change-harness/shadow-decision/v0.1", "c0": False}
        res = self._run(
            subject=_subject_doc(files=_paths("tests/test_probe.py")),
            patches={"classify": mock.Mock(return_value=fake)},
        )
        self.assertEqual(res.rc, 1)
        self.assertIn("test files changed in a behavior-bearing change", res.errors)

    def test_r0_legacy_report_schema_mismatch(self) -> None:
        res = self._run(verification_report=_report_doc(schema="wrong/v9"))
        self.assertEqual(res.rc, 1)
        self.assertEqual(res.errors, ["verification report schema mismatch"])

    def test_r0_legacy_report_risk_mismatch(self) -> None:
        res = self._run(verification_report=_report_doc(risk="R2"))
        self.assertEqual(res.rc, 1)
        self.assertEqual(res.errors, ["verification report risk mismatch"])

    def test_r0_legacy_report_not_passing(self) -> None:
        res = self._run(verification_report=_report_doc(passed=False))
        self.assertEqual(res.rc, 1)
        self.assertEqual(res.errors, ["verification report is not passing"])

    def test_r0_legacy_report_authorizing_merge(self) -> None:
        res = self._run(verification_report=_report_doc(authorizes_merge=True))
        self.assertEqual(res.rc, 1)
        self.assertEqual(res.errors, ["verification report must not authorize merge"])

    def test_r0_legacy_report_invalid_json(self) -> None:
        res = self._run(verification_report="{not-json")
        self.assertEqual(res.rc, 1)
        self.assertTrue(any(e.startswith("verification report invalid:") for e in res.errors))

    def test_r0_valid_report_adds_verification_summary(self) -> None:
        report = _report_doc(
            cadence="verify", artifact_digest="sha256:" + "3" * 64,
        )
        res = self._run(verification_report=report)
        self.assertEqual(res.rc, 0, res.errors)
        verification = res.evidence["verification"]
        self.assertEqual(verification["report_digest"], te.digest(report))
        self.assertEqual(verification["cadence"], "verify")
        self.assertEqual(verification["risk"], "R0")
        self.assertIs(verification["passed"], True)
        self.assertEqual(verification["artifact_digest"], "sha256:" + "3" * 64)

    def test_c0_never_requires_a_verification_report(self) -> None:
        # C0 takes the root-approval branch: the evidence is produced without
        # a verification report, admission, or quorum. The human approval is
        # enforced later in verify_documents, not in the evidence producer.
        res = self._run(
            subject=_subject_doc(files=_paths("root/gates.lock")),
            policy_path=_UNIVERSAL_POLICY_PATH,
        )
        self.assertEqual(res.rc, 0, res.errors)
        self.assertNotIn("verification", res.evidence)
        self.assertNotIn("admission", res.evidence)
        self.assertNotIn("admission_quorum", res.evidence)
        self.assertEqual(res.evidence["policy"]["risk_class"], "C0")

    def test_r1_requires_report_hidden_oracle_and_quorum_inputs(self) -> None:
        res = self._run(subject=_subject_doc(files=_paths("tests/test_probe.py")))
        self.assertEqual(res.rc, 1)
        self.assertIn("R1 change requires a verification report", res.errors)
        self.assertIn(
            "hidden test evidence is required in CI but was not provided", res.errors
        )
        self.assertIn("R1 change requires hidden test evidence", res.errors)
        self.assertIn(
            "admission quorum inputs are required for this risk class", res.errors
        )

    def test_r2_requires_report_and_quorum_inputs(self) -> None:
        res = self._run(
            subject=_subject_doc(files=_paths("src/change_harness/audit.py"))
        )
        self.assertEqual(res.rc, 1)
        self.assertIn("R2 change requires a verification report", res.errors)
        self.assertIn(
            "admission quorum inputs are required for this risk class", res.errors
        )

    def test_r3_requires_report_and_quorum_inputs(self) -> None:
        # R3 comes from the classifier, and this repository's policy no longer
        # emits it for any path it ships (docs moved to C0, gate/** is not in
        # `c0` but `docs/design/probe.md` used to be the R3 sample here). The
        # branch under test is "an R3 change must carry a report", so the
        # classifier is injected - the same way the R0 test above injects it
        # rather than depending on which tier the shipped policy happens to
        # assign.
        fake = {"risk": "R3", "policy_digest": "x", "matched_paths": ["docs/design/probe.md"],
                "schema": "change-harness/shadow-decision/v0.1", "c0": False}
        res = self._run(
            subject=_subject_doc(files=_paths("docs/design/probe.md")),
            patches={"classify": mock.Mock(return_value=fake)},
        )
        self.assertEqual(res.rc, 1)
        self.assertIn("R3 change requires a verification report", res.errors)

    def test_r1_signature_required_without_public_key_fails_closed(self) -> None:
        report = _report_doc(
            risk="R1", cadence="verify", artifact_digest="sha256:" + "3" * 64,
        )
        res = self._run(
            subject=_subject_doc(files=_paths("tests/test_probe.py")),
            verification_report=report,
            require_verification_report_signature=True,
        )
        self.assertEqual(res.rc, 1)
        self.assertIn(
            "verification report signature requires a public key", res.errors
        )


# ---------------------------------------------------------------------------
# D. Test evidence document validation.
# ---------------------------------------------------------------------------


class TestEvidenceTests(_MainCase):
    def test_invalid_json_short_circuits_before_validate_test_evidence(self) -> None:
        res = self._run(tests="{not-json")
        self.assertEqual(res.rc, 1)
        self.assertEqual(len(res.errors), 1)
        self.assertTrue(res.errors[0].startswith("trusted test evidence invalid:"))
        # The failing ``tests`` stub is installed defensively but never
        # validated: the validation call sits after json.loads in the try body.
        self.assertNotIn("trusted tests failed", res.errors)

    def test_non_object_json_array_is_rejected(self) -> None:
        res = self._run(tests="[]")
        self.assertEqual(res.rc, 1)
        self.assertTrue(any(
            "trusted test evidence invalid: trusted test evidence must be a JSON object"
            in e for e in res.errors
        ))

    def test_tests_block_not_a_dict_is_rejected(self) -> None:
        doc = _test_doc()
        doc["tests"] = []
        res = self._run(tests=doc)
        self.assertEqual(res.rc, 1)
        self.assertIn("trusted test evidence tests block is missing", res.errors)

    def test_command_not_a_string_yields_an_empty_argv(self) -> None:
        doc = _test_doc()
        doc["command"] = 123
        res = self._run(tests=doc)
        self.assertEqual(res.rc, 0, res.errors)
        self.assertEqual(res.evidence["execution"]["commands"][0]["argv"], [])

    def test_base_head_mismatch_is_rejected(self) -> None:
        doc = _test_doc()
        doc["head_sha"] = "f" * 40
        res = self._run(tests=doc)
        self.assertEqual(res.rc, 1)
        self.assertIn("trusted test evidence base/head mismatch", res.errors)

    def test_failed_tests_are_rejected(self) -> None:
        doc = _test_doc()
        doc["tests"]["failed"] = 1
        res = self._run(tests=doc)
        self.assertEqual(res.rc, 1)
        self.assertIn("trusted tests failed", res.errors)

    def test_missing_expected_digest_is_rejected(self) -> None:
        doc = _test_doc()
        del doc["tests"]["expected_digest"]
        res = self._run(tests=doc)
        self.assertEqual(res.rc, 1)
        self.assertIn("trusted test evidence is missing expected_digest", res.errors)

    def test_skipped_count_mismatch_is_rejected(self) -> None:
        doc = _test_doc()
        doc["tests"]["skipped"] = 1
        res = self._run(tests=doc)
        self.assertEqual(res.rc, 1)
        self.assertTrue(any("skipped count does not match skipped_ids" in e for e in res.errors))

    def test_unexpected_actual_id_is_rejected(self) -> None:
        doc = _test_doc()
        doc["tests"]["actual_ids"] = [TEST_ID, "test_a.A.test_extra"]
        res = self._run(tests=doc)
        self.assertEqual(res.rc, 1)
        self.assertTrue(any("reported unexpected ids" in e for e in res.errors))


# ---------------------------------------------------------------------------
# E. Admission shadow / gate ports (all external trust checks injected).
# ---------------------------------------------------------------------------


class AdmissionTests(_MainCase):
    def test_r0_admission_shadow_failure_is_surfaced_with_its_reasons(self) -> None:
        shadow = {
            "schema": te.ADMISSION_SCHEMA,
            "ok": False,
            "reasons": ["probe reason one", "probe reason two"],
            "authorizes_merge": False,
            "authority_set_hash": "h",
            "risk": "R0",
        }
        res = self._run(patches={"admission_shadow": mock.Mock(return_value=shadow)})
        self.assertEqual(res.rc, 1)
        self.assertEqual(
            res.errors,
            ["admission shadow did not pass: probe reason one; probe reason two"],
        )

    def test_admission_profile_load_failure_fails_closed(self) -> None:
        res = self._run(admission_profile=None)
        self.assertEqual(res.rc, 1)
        self.assertTrue(any(
            e.startswith("admission shadow did not pass:") for e in res.errors
        ))

    def test_gate_missing_registry_attestations_and_quorum_policy(self) -> None:
        res = self._run(
            subject=_subject_doc(files=_paths("root/gates.lock")),
            patches={
                "classify": mock.Mock(return_value=_r2_decision()),
                "verify_verification_report": mock.Mock(
                    return_value=(None, None, [])
                ),
            },
        )
        self.assertEqual(res.rc, 1)
        self.assertTrue(any(
            "R2 change requires a signed seat registry, reviewer "
            "attestations, and a quorum policy" in e for e in res.errors
        ))

    def _gate_patches(self, *, signature_errors: list[str] | None = None,
                      admission: dict | None = None) -> dict[str, object]:
        admission = admission or {
            "ok": True,
            "reasons": [],
            "authority_set_hash": "authority-hash",
        }
        return {
            "classify": mock.Mock(return_value=_r2_decision()),
            "verify_signed_registry": mock.Mock(return_value=signature_errors or []),
            "load_seat_registry": mock.Mock(return_value=object()),
            "load_attestations": mock.Mock(return_value=([], ())),
            "load_quorum_policy": mock.Mock(return_value=([], object())),
            "cosign_attestation_verifier": mock.Mock(return_value=lambda _a: True),
            "admission_gate": mock.Mock(return_value=admission),
            "verify_verification_report": mock.Mock(return_value=(None, None, [])),
        }

    def test_gate_requires_attestation_public_keys_dir(self) -> None:
        res = self._run(
            subject=_subject_doc(files=_paths("root/gates.lock")),
            seat_registry={}, attestations={}, quorum_policy={},
            patches=self._gate_patches(),
        )
        self.assertEqual(res.rc, 1)
        self.assertIn(
            "--attestation-public-keys-dir is required for "
            "attestation signature verification",
            res.errors,
        )

    def test_gate_registry_signature_errors_are_surfaced(self) -> None:
        res = self._run(
            subject=_subject_doc(files=_paths("root/gates.lock")),
            seat_registry={}, attestations={}, quorum_policy={},
            patches=self._gate_patches(signature_errors=["probe: bad signature"]),
        )
        self.assertEqual(res.rc, 1)
        self.assertIn("probe: bad signature", res.errors)

    def test_gate_admission_failure_is_surfaced_with_its_reasons(self) -> None:
        patches = self._gate_patches(admission={
            "ok": False, "reasons": ["quorum shortfall"], "authority_set_hash": "h",
        })
        res = self._run(
            subject=_subject_doc(files=_paths("root/gates.lock")),
            seat_registry={}, attestations={}, quorum_policy={},
            attestation_public_keys_dir={},
            patches=patches,
        )
        self.assertEqual(res.rc, 1)
        self.assertIn("admission gate did not pass: quorum shortfall", res.errors)

    def test_gate_authority_set_hash_mismatch_is_rejected(self) -> None:
        patches = self._gate_patches()
        patches["load_admission_inputs"] = mock.Mock(
            return_value=([], {"authority_set_hash": "different-hash"})
        )
        res = self._run(
            subject=_subject_doc(files=_paths("root/gates.lock")),
            seat_registry={}, attestations={}, quorum_policy={},
            attestation_public_keys_dir={},
            admission_inputs={},
            patches=patches,
        )
        self.assertEqual(res.rc, 1)
        self.assertIn(
            "admission inputs authority_set_hash does not match the "
            "gate decision",
            res.errors,
        )

    def test_gate_seat_registry_load_failure_is_surfaced(self) -> None:
        patches = self._gate_patches()
        patches["load_seat_registry"] = mock.Mock(
            side_effect=te.SeatRegistryError("probe: corrupt registry")
        )
        res = self._run(
            subject=_subject_doc(files=_paths("root/gates.lock")),
            seat_registry={}, attestations={}, quorum_policy={},
            attestation_public_keys_dir={},
            patches=patches,
        )
        self.assertEqual(res.rc, 1)
        self.assertIn("seat registry invalid: probe: corrupt registry", res.errors)

    def test_gate_full_success_writes_admission_quorum_into_bundle(self) -> None:
        patches = self._gate_patches()
        payload = {"authority_set_hash": "authority-hash"}
        patches["load_admission_inputs"] = mock.Mock(return_value=([], payload))
        res = self._run(
            subject=_subject_doc(files=_paths("root/gates.lock")),
            seat_registry={}, attestations={}, quorum_policy={},
            attestation_public_keys_dir={},
            admission_inputs={},
            patches=patches,
        )
        self.assertEqual(res.rc, 0, res.errors)
        self.assertEqual(res.evidence["admission_quorum"], payload)
        self.assertEqual(res.evidence["policy"]["risk_class"], "R2")


# ---------------------------------------------------------------------------
# F. Hidden-test evidence edges.
# ---------------------------------------------------------------------------


class HiddenEvidenceTests(_MainCase):
    def test_invalid_hidden_json_is_reported(self) -> None:
        res = self._run(hidden="{not-json")
        self.assertEqual(res.rc, 1)
        self.assertTrue(any(e.startswith("hidden test evidence invalid:") for e in res.errors))

    def test_missing_hidden_file_fails_closed(self) -> None:
        res = self._run(hidden=None)
        self.assertEqual(res.rc, 1)
        self.assertTrue(any(e.startswith("hidden test evidence invalid:") for e in res.errors))

    def test_hidden_report_with_wrong_head_is_rejected(self) -> None:
        res = self._run(hidden={"schema": te.HIDDEN_TESTS_SCHEMA, "head": "f" * 40})
        self.assertEqual(res.rc, 1)
        self.assertIn("hidden test evidence head mismatch", res.errors)

    def test_valid_hidden_report_is_written_into_the_bundle(self) -> None:
        ids = [TEST_ID]
        hidden = {
            "schema": te.HIDDEN_TESTS_SCHEMA,
            "ok": True,
            "authorizes_merge": False,
            "head": HEAD,
            "failed": 0,
            "skipped": 0,
            "collected": 1,
            "expected_ids": ids,
            "actual_ids": ids,
            "missing_ids": [],
            "unexpected_ids": [],
        }
        res = self._run(hidden=hidden)
        self.assertEqual(res.rc, 0, res.errors)
        payload = res.evidence["hidden_tests"]
        self.assertEqual(payload["head_sha"], HEAD)
        self.assertEqual(payload["collected"], 1)
        self.assertEqual(payload["passed"], 1)
        self.assertEqual(payload["expected_digest"], te._ids_digest(ids))
        self.assertEqual(payload["actual_digest"], te._ids_digest(ids))
        self.assertEqual(payload["report_digest"], te.digest(hidden))


# ---------------------------------------------------------------------------
# G. Output contracts: success bundle, failure report, stdout.
# ---------------------------------------------------------------------------


class OutputContractTests(_MainCase):
    def test_success_bundle_has_exactly_the_expected_top_level_keys(self) -> None:
        res = self._run()
        self.assertEqual(res.rc, 0, res.errors)
        self.assertEqual(set(res.evidence), {
            "schema", "bundle_id", "nonce", "repo", "change_id",
            "contract_digest", "subject", "policy", "producer", "verifier",
            "execution", "ci_oidc", "gate_verdict", "admission",
            "test_set_digest", "tests", "verdict", "signatures", "created_at",
        })

    def test_success_bundle_scalar_fields(self) -> None:
        res = self._run()
        ev = res.evidence
        self.assertEqual(ev["schema"], "change-harness/evidence-bundle/v0.1")
        self.assertEqual(ev["repo"], REPO)
        self.assertEqual(ev["change_id"], CHANGE)
        self.assertEqual(ev["verdict"], "PASS")
        self.assertEqual(ev["signatures"], [])
        self.assertEqual(ev["gate_verdict"]["verdict"], "PASS")
        self.assertEqual(ev["subject"], {
            "base_sha": BASE, "head_sha": HEAD,
            "tree_sha": TREE, "patch_digest": PATCH,
        })
        self.assertEqual(ev["policy"]["risk_class"], "R0")
        self.assertEqual(ev["policy"]["engine_version"], "trusted-policy-v0.1")
        self.assertEqual(ev["verifier"]["id"], "trusted-evidence")
        self.assertEqual(ev["producer"]["seat"], "verifier")

    def test_success_ci_oidc_is_a_fixed_allowlist(self) -> None:
        res = self._run()
        self.assertEqual(set(res.evidence["ci_oidc"]), {
            "issuer", "subject", "repo_id", "run_id", "attempt",
            "workflow_ref", "ref", "sha", "repository", "event_name",
            "verified",
        })
        self.assertIs(res.evidence["ci_oidc"]["verified"], True)
        self.assertEqual(res.evidence["ci_oidc"]["repository"], REPO)
        self.assertIsNone(res.evidence["ci_oidc"]["issuer"])

    def test_success_execution_argv_is_shlex_split_and_exit_code_zero(self) -> None:
        res = self._run()
        command = res.evidence["execution"]["commands"][0]
        self.assertEqual(command["argv"], ["python", "-m", "unittest"])
        self.assertEqual(command["exit_code"], 0)

    def test_success_tests_payload_drops_unpinned_fields(self) -> None:
        res = self._run()
        payload = res.evidence["tests"]
        self.assertIs(payload["ran_on_head"], True)
        self.assertIs(payload["trusted_test_set"], True)
        self.assertIs(payload["test_files_changed"], False)
        self.assertEqual(payload["collected"], 1)
        self.assertNotIn("expected_ids", payload)
        self.assertNotIn("expected_digest", payload)
        self.assertEqual(res.evidence["test_set_digest"],
                         te.manifest_digest(_manifest_for([TEST_ID])))

    def test_success_admission_shadow_never_authorizes_merge(self) -> None:
        res = self._run()
        admission = res.evidence["admission"]
        self.assertEqual(admission["schema"], te.ADMISSION_SCHEMA)
        self.assertIs(admission["ok"], True)
        self.assertIs(admission["authorizes_merge"], False)
        self.assertEqual(admission["risk"], "R0")

    def test_success_writes_only_the_evidence_file(self) -> None:
        res = self._run()
        self.assertTrue(res.evidence_written)
        self.assertFalse(res.report_written)

    def test_failure_writes_only_the_report_file(self) -> None:
        res = self._run(raw=_raw_doc(verdict="FAIL"))
        self.assertFalse(res.evidence_written)
        self.assertTrue(res.report_written)

    def test_failure_report_structure(self) -> None:
        res = self._run(raw=_raw_doc(verdict="FAIL"))
        report = res.report
        self.assertEqual(report["schema"], "change-harness/verify-report/v0.1")
        self.assertEqual(report["verdict"], "FAIL")
        self.assertEqual(report["conclusion"], "failure")
        self.assertEqual(report["exit_code"], 1)
        self.assertIs(report["authorizes_merge"], False)
        self.assertIsNone(report["check_run"])
        self.assertEqual(report["inputs"], {
            "repo": REPO, "base_sha": BASE, "head_sha": HEAD,
        })
        verification = report["verification"]
        self.assertEqual(verification["scope"], "trusted-verifier")
        self.assertIs(verification["structural_ok"], False)
        self.assertIs(verification["signatures_verified"], False)
        self.assertEqual(verification["errors"], ["raw evidence verdict is not PASS"])
        self.assertEqual(report["consumption"], {
            "checked": False, "state": "NOT_CHECKED", "consumed": False,
        })
        self.assertTrue(report["external_id"].startswith("chf:"))
        self.assertIn("report_digest", report)

    def test_success_stdout_payload(self) -> None:
        res = self._run()
        self.assertIs(res.stdout["ok"], True)
        self.assertEqual(res.stdout["risk"], "R0")
        self.assertTrue(res.stdout["out"].endswith("out_evidence.json"))

    def test_failure_report_includes_configured_adjudicator_identity(self) -> None:
        report = te.failure_report(
            REPO, HEAD, BASE, ["probe"], app_id=12345, installation_id=67890
        )
        self.assertEqual(report["inputs"], {
            "repo": REPO,
            "base_sha": BASE,
            "head_sha": HEAD,
            "app_id": 12345,
            "installation_id": 67890,
        })

    def test_failure_stdout_payload(self) -> None:
        res = self._run(raw=_raw_doc(verdict="FAIL"))
        self.assertIs(res.stdout["ok"], False)
        self.assertEqual(res.stdout["errors"], ["raw evidence verdict is not PASS"])

    def test_optional_bundle_fields_are_absent_by_default(self) -> None:
        res = self._run()
        for key in ("verification", "hidden_tests", "admission_quorum"):
            self.assertNotIn(key, res.evidence)


# ---------------------------------------------------------------------------
# H. Pure helper edges reached through the same isolated module.
# ---------------------------------------------------------------------------


class HelperEdgeTests(unittest.TestCase):
    def test_subject_evidence_required_env_matrix(self) -> None:
        self.assertIs(te.subject_evidence_required({}), False)
        for value in ("1", "TRUE", "yes"):
            self.assertIs(
                te.subject_evidence_required({"CHANGE_HARNESS_REQUIRE_SUBJECT_EVIDENCE": value}),
                True,
            )
        self.assertIs(te.subject_evidence_required({"GITHUB_ACTIONS": "true"}), True)
        self.assertIs(te.subject_evidence_required({"CI": "1"}), True)
        self.assertIs(te.subject_evidence_required({"CI": "false"}), False)

    def test_hidden_tests_required_is_unconditional_for_r1(self) -> None:
        self.assertIs(te.hidden_tests_required({}, risk="R1"), True)
        self.assertIs(te.hidden_tests_required({}, risk="r1"), True)
        self.assertIs(te.hidden_tests_required({}, risk="R0"), False)
        self.assertIs(te.hidden_tests_required({"CI": "true"}, risk="R0"), True)

    def test_subject_paths_variants(self) -> None:
        self.assertEqual(te.subject_paths("not-a-list"), [])
        self.assertEqual(te.subject_paths([1, None, {}]), [])
        self.assertEqual(
            te.subject_paths([{"path": "a", "previous_filename": "b"}]),
            ["a", "b"],
        )
        self.assertEqual(
            te.subject_paths([{"filename": "c", "previous_filename": ""}]),
            ["c"],
        )

    def test_validate_raw_subject_edges(self) -> None:
        subject = {"tree_sha": TREE, "patch_digest": PATCH}
        self.assertEqual(te.validate_raw_subject(subject, subject), [])
        self.assertEqual(
            te.validate_raw_subject("nope", subject),
            ["raw evidence subject is missing"],
        )
        self.assertEqual(
            te.validate_raw_subject({"tree_sha": "x", "patch_digest": "y"}, subject),
            [
                "raw evidence tree does not match subject evidence",
                "raw evidence patch does not match subject evidence",
            ],
        )

    def test_parse_tests_edges(self) -> None:
        self.assertEqual(
            te.parse_tests("Ran 3 tests in 0.1s\n\nOK\n", 0),
            {"collected": 3, "passed": 3, "failed": 0, "skipped": 0, "summary_seen": True},
        )
        self.assertEqual(
            te.parse_tests("Ran 4 tests in 0.1s\n\nOK (skipped=1)\n", 0),
            {"collected": 4, "passed": 3, "failed": 0, "skipped": 1, "summary_seen": True},
        )
        self.assertEqual(
            te.parse_tests("Ran 2 tests in 0.1s\n\nFAILED (errors=1)\n", 1),
            {"collected": 2, "passed": None, "failed": 1, "skipped": None, "summary_seen": True},
        )

    def test_evidence_tests_payload_is_allowlisted(self) -> None:
        payload = te.evidence_tests_payload({
            "collected": 1, "passed": 1, "failed": 0, "skipped": 0,
            "expected_ids": ["x"], "junit_digest": "sha256:" + "2" * 64,
        })
        self.assertNotIn("expected_ids", payload)
        self.assertEqual(payload["junit_digest"], "sha256:" + "2" * 64)
        self.assertIs(payload["test_files_changed"], False)

    def test_failure_report_is_structurally_stable(self) -> None:
        report = te.failure_report(REPO, HEAD, BASE, ["probe error"])
        self.assertEqual(report["verification"]["errors"], ["probe error"])
        self.assertEqual(report["exit_code"], 1)
        self.assertIs(report["authorizes_merge"], False)
        self.assertTrue(report["external_id"].startswith("chf:"))

    def test_load_subject_evidence_missing_file_fails_closed(self) -> None:
        errors, artifact = te.load_subject_evidence(
            "/definitely/not/here.json", base=BASE, head=HEAD
        )
        self.assertIsNone(artifact)
        self.assertTrue(errors[0].startswith("subject evidence invalid:"))

    def test_load_hidden_tests_required_without_path_fails_closed(self) -> None:
        errors, hidden = te.load_hidden_tests(None, head=HEAD, required=True)
        self.assertIsNone(hidden)
        self.assertEqual(
            errors, ["hidden test evidence is required in CI but was not provided"]
        )

    def test_load_admission_inputs_required_without_path_fails_closed(self) -> None:
        errors, payload = te.load_admission_inputs(
            None, repo=REPO, change_id=CHANGE, base=BASE, head=HEAD, required=True
        )
        self.assertIsNone(payload)
        self.assertEqual(
            errors, ["admission quorum inputs are required for this risk class"]
        )


if __name__ == "__main__":
    unittest.main()
