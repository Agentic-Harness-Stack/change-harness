"""Read-only characterization of the policy report CLI scripts.

``scripts/policy_report.py`` classifies a pull request file list against a
policy and emits the shadow report consumed by ``policy-shadow.yml``.
``scripts/policy_verify_report.py`` wraps that report in the policy-only
verify-report envelope. Both are small, but their field names, digest
bindings, and failure modes are part of the gate contract.

This file adds zero production changes:

* each script is loaded through ``importlib.util.spec_from_file_location``
  under a private module name, so its ``__main__`` guard never fires,
* the real ``change_harness.policy`` / ``change_harness.verify`` modules are
  used for classification and digest expectations,
* every file is written to ``tempfile.TemporaryDirectory``; no network,
  repository, or pin writes happen,
* repeated runs assert only the fields that are deterministic. ``report_id``,
  ``generated_at``, and the digests that bind them are either parsed or
  patched, never guessed.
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
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from change_harness.policy import PolicyError, classify, load_policy
from change_harness.verification.verify import digest

_REPO = repo_root()
_FILES_SCRIPT = _REPO / "scripts" / "policy_report.py"
_VERIFY_SCRIPT = _REPO / "scripts" / "policy_verify_report.py"


def _load(name: str, path: Path) -> object:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


policy_report = _load("_characterized_policy_report", _FILES_SCRIPT)
policy_verify_report = _load(
    "_characterized_policy_verify_report", _VERIFY_SCRIPT
)

_REPO_NAME = "Agentic-Harness-Stack/change-harness"
_PR = "42"
_BASE = "a" * 40
_HEAD = "b" * 40
_POLICY_DIGEST = "sha256:" + "c" * 64
_REPORT_ID = "12345678-1234-4678-9234-567812345678"
_GENERATED_AT = "2026-01-02T03:04:05Z"
_FROZEN = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)

_POLICY = {
    "schema": "change-harness/policy/v0.1",
    "profile": "characterization",
    "autonomy": "L5",
    "risk_ceiling": "R3",
    "default_risk": "C0",
    "c0": ["root/**"],
    "r3": ["infra/**"],
    "r2": ["src/**"],
    "r1": ["tests/**"],
    "r0": ["docs/**"],
}

_POLICY_REPORT = {
    "schema": "change-harness/policy-shadow-report/v0.1",
    "report_id": "87654321-4321-4678-9234-876543210987",
    "generated_at": "2026-01-01T00:00:00Z",
    "repo": _REPO_NAME,
    "pr": _PR,
    "base": _BASE,
    "head": _HEAD,
    "risk": "R2",
    "c0": False,
    "decision": "ALLOW_POLICY_ONLY",
    "policy_digest": _POLICY_DIGEST,
    "paths": ["src/change_harness/policy/policy.py"],
    "verdict": "INCOMPLETE",
    "conclusion": "action_required",
    "authorizes_merge": False,
    "limitations": "policy-only; no evidence, permit, signature, or merge authority",
    "report_digest": "sha256:" + "0" * 64,
    "external_id": "chs:" + "0" * 32,
}

_DEFAULT_FILES = [
    {"filename": "docs/guide.md"},
    {"filename": "tests/test_probe.py"},
    {"filename": "src/change_harness/policy/policy.py"},
]

_ABSENT = object()
_DEFAULT = object()


class _FrozenDatetime:
    @staticmethod
    def now(tz: object = None) -> datetime:
        return _FROZEN


def _write_document(path: Path, value: object) -> None:
    if isinstance(value, str):
        path.write_text(value, encoding="utf-8")
    else:
        path.write_text(json.dumps(value), encoding="utf-8")


class _ReportCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.files_path = self.root / "files.json"
        self.policy_path = self.root / "policy.json"

    def _run(
        self,
        *,
        files: object = _DEFAULT,
        policy: object = _DEFAULT,
        drop: tuple[str, ...] = (),
        frozen: bool = True,
    ) -> SimpleNamespace:
        if files is not _ABSENT:
            _write_document(
                self.files_path, _DEFAULT_FILES if files is _DEFAULT else files
            )
        if policy is not _ABSENT:
            _write_document(
                self.policy_path, _POLICY if policy is _DEFAULT else policy
            )

        argv = [
            "policy-report",
            "--files", str(self.files_path),
            "--policy", str(self.policy_path),
            "--repo", _REPO_NAME,
            "--pr", _PR,
            "--base", _BASE,
            "--head", _HEAD,
        ]
        for flag in drop:
            index = argv.index(flag)
            del argv[index:index + 2]

        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(sys, "argv", argv))
            stack.enter_context(contextlib.redirect_stdout(stdout))
            stack.enter_context(contextlib.redirect_stderr(stderr))
            if frozen:
                stack.enter_context(
                    mock.patch.object(policy_report, "datetime", _FrozenDatetime)
                )
                stack.enter_context(
                    mock.patch.object(
                        policy_report.uuid,
                        "uuid4",
                        return_value=uuid.UUID(_REPORT_ID),
                    )
                )
            rc = policy_report.main()

        text = stdout.getvalue()
        return SimpleNamespace(
            rc=rc,
            report=json.loads(text) if text.strip() else None,
            stdout=text,
            stderr=stderr.getvalue(),
        )


class PolicyReportShapeTests(_ReportCase):
    def test_exact_report_shape_and_contract_fields(self) -> None:
        result = self._run()
        report = result.report

        self.assertEqual(result.rc, 0)
        self.assertEqual(
            set(report),
            {
                "schema",
                "report_id",
                "generated_at",
                "repo",
                "pr",
                "base",
                "head",
                "risk",
                "c0",
                "decision",
                "policy_digest",
                "paths",
                "verdict",
                "conclusion",
                "authorizes_merge",
                "limitations",
                "report_digest",
                "external_id",
            },
        )
        self.assertEqual(
            report["schema"], "change-harness/policy-shadow-report/v0.1"
        )
        self.assertEqual(report["report_id"], _REPORT_ID)
        self.assertEqual(report["generated_at"], _GENERATED_AT)
        self.assertEqual(report["repo"], _REPO_NAME)
        self.assertEqual(report["pr"], _PR)
        self.assertEqual(report["base"], _BASE)
        self.assertEqual(report["head"], _HEAD)
        self.assertEqual(report["risk"], "R2")
        self.assertIs(report["c0"], False)
        self.assertEqual(report["decision"], "ALLOW_POLICY_ONLY")
        self.assertEqual(
            report["paths"],
            [
                "docs/guide.md",
                "tests/test_probe.py",
                "src/change_harness/policy/policy.py",
            ],
        )
        self.assertEqual(report["verdict"], "INCOMPLETE")
        self.assertEqual(report["conclusion"], "action_required")
        self.assertIs(report["authorizes_merge"], False)
        self.assertEqual(
            report["limitations"],
            "policy-only; no evidence, permit, signature, or merge authority",
        )

    def test_generated_fields_are_a_uuid_and_utc_timestamp(self) -> None:
        result = self._run(frozen=False)
        report = result.report

        self.assertEqual(str(uuid.UUID(report["report_id"])), report["report_id"])
        self.assertTrue(report["generated_at"].endswith("Z"))
        parsed = datetime.fromisoformat(
            report["generated_at"].replace("Z", "+00:00")
        )
        self.assertEqual(parsed.tzinfo, UTC)

    def test_report_digest_binds_every_field_except_itself_and_external_id(
        self,
    ) -> None:
        report = self._run().report
        material = {
            key: value
            for key, value in report.items()
            if key not in {"report_digest", "external_id"}
        }
        self.assertEqual(report["report_digest"], digest(material))

    def test_external_id_is_the_stable_identity_digest(self) -> None:
        report = self._run().report
        expected = "chs:" + digest(
            {
                "repo": _REPO_NAME,
                "base": _BASE,
                "head": _HEAD,
                "policy": report["policy_digest"],
            }
        )[7:39]
        self.assertEqual(report["external_id"], expected)
        self.assertEqual(len(report["external_id"]), 36)

    def test_repeat_run_differs_only_in_generated_fields(self) -> None:
        first = self._run(frozen=False).report
        second = self._run(frozen=False).report
        volatile = {"report_id", "generated_at", "report_digest"}

        self.assertEqual(
            {key: value for key, value in first.items() if key not in volatile},
            {key: value for key, value in second.items() if key not in volatile},
        )


class PolicyReportClassificationTests(_ReportCase):
    def test_risk_c0_and_decision_pass_through_from_the_real_classifier(
        self,
    ) -> None:
        cases = {
            "docs/guide.md": ("R0", False, "ALLOW_POLICY_ONLY"),
            "tests/test_probe.py": ("R1", False, "ALLOW_POLICY_ONLY"),
            "src/change_harness/policy/policy.py": ("R2", False, "ALLOW_POLICY_ONLY"),
            "infra/main.tf": ("R3", False, "ALLOW_POLICY_ONLY"),
            "root/gates.lock": ("C0", True, "ESCALATE"),
            "unclassified.txt": ("C0", True, "ESCALATE"),
        }
        for path, (risk, c0, decision) in cases.items():
            with self.subTest(path=path):
                report = self._run(files=[{"filename": path}]).report
                self.assertEqual(report["paths"], [path])
                self.assertEqual(report["risk"], risk)
                self.assertIs(report["c0"], c0)
                self.assertEqual(report["decision"], decision)

    def test_policy_digest_is_the_real_loaded_policy_digest(self) -> None:
        report = self._run().report
        self.assertEqual(
            report["policy_digest"], digest(load_policy(self.policy_path))
        )

    def test_aggregate_matches_the_real_classifier(self) -> None:
        paths = [item["filename"] for item in _DEFAULT_FILES]
        report = self._run().report
        expected = classify(paths, load_policy(self.policy_path))

        for key in ("risk", "c0", "decision", "policy_digest"):
            with self.subTest(key=key):
                self.assertEqual(report[key], expected[key])


class PolicyReportFileInputTests(_ReportCase):
    def test_empty_and_missing_filename_entries_are_dropped(self) -> None:
        files = [
            {"filename": ""},
            {},
            {"filename": None},
            {"filename": "src/app.py"},
            {"name": "not-a-filename"},
        ]
        report = self._run(files=files).report
        self.assertEqual(report["paths"], ["src/app.py"])
        self.assertEqual(report["risk"], "R2")

    def test_all_entries_empty_yields_no_paths_and_the_default_risk(self) -> None:
        report = self._run(files=[{"filename": ""}, {}]).report
        self.assertEqual(report["paths"], [])
        self.assertEqual(report["risk"], "C0")
        self.assertIs(report["c0"], True)
        self.assertEqual(report["decision"], "ESCALATE")

    def test_missing_files_document_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self._run(files=_ABSENT)

    def test_invalid_files_json_raises(self) -> None:
        with self.assertRaises(json.JSONDecodeError):
            self._run(files="{not-json")

    def test_non_list_files_document_raises(self) -> None:
        with self.assertRaises(AttributeError):
            self._run(files={"filename": "src/app.py"})

    def test_missing_policy_document_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self._run(policy=_ABSENT)

    def test_invalid_policy_json_raises(self) -> None:
        with self.assertRaises(json.JSONDecodeError):
            self._run(policy="{not-json")

    def test_malformed_policy_documents_raise_policy_errors(self) -> None:
        cases = {
            "wrong schema": (
                dict(_POLICY, schema="change-harness/policy/v9"),
                "unexpected policy schema",
            ),
            "missing required field": (
                {key: value for key, value in _POLICY.items() if key != "default_risk"},
                "policy missing default_risk",
            ),
            "not an object": ([], "policy must be a JSON object"),
        }
        for label, (document, message) in cases.items():
            with self.subTest(case=label):
                with self.assertRaisesRegex(PolicyError, message):
                    self._run(policy=document)

    def test_every_required_argument_is_enforced(self) -> None:
        for flag in (
            "--files",
            "--policy",
            "--repo",
            "--pr",
            "--base",
            "--head",
        ):
            with self.subTest(flag=flag):
                with self.assertRaises(SystemExit) as raised:
                    self._run(drop=(flag,))
                self.assertEqual(raised.exception.code, 2)


class _VerifyCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.report_path = self.root / "policy-report.json"

    def _run(
        self,
        *,
        document: object = _DEFAULT,
        app_id: object = 123,
        installation_id: object = 456,
        drop: tuple[str, ...] = (),
        frozen: bool = True,
    ) -> SimpleNamespace:
        if document is not _ABSENT:
            _write_document(
                self.report_path,
                _POLICY_REPORT if document is _DEFAULT else document,
            )

        argv = [
            "policy-verify-report",
            "--policy-report", str(self.report_path),
            "--app-id", str(app_id),
            "--installation-id", str(installation_id),
        ]
        for flag in drop:
            index = argv.index(flag)
            del argv[index:index + 2]

        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(sys, "argv", argv))
            stack.enter_context(contextlib.redirect_stdout(stdout))
            stack.enter_context(contextlib.redirect_stderr(stderr))
            if frozen:
                stack.enter_context(
                    mock.patch.object(
                        policy_verify_report, "datetime", _FrozenDatetime
                    )
                )
                stack.enter_context(
                    mock.patch.object(
                        policy_verify_report.uuid,
                        "uuid4",
                        return_value=uuid.UUID(_REPORT_ID),
                    )
                )
            rc = policy_verify_report.main()

        text = stdout.getvalue()
        return SimpleNamespace(
            rc=rc,
            report=json.loads(text) if text.strip() else None,
            stdout=text,
            stderr=stderr.getvalue(),
        )


def _expected_inputs(app_id: int = 123, installation_id: int = 456) -> dict:
    return {
        "repo": _REPO_NAME,
        "change_id": _PR,
        "permit_id": None,
        "permit_digest": None,
        "bundle_digest": None,
        "base_sha": _BASE,
        "head_sha": _HEAD,
        "head_tree_sha": None,
        "result_tree_sha": None,
        "contract_digest": None,
        "policy_digest": _POLICY_DIGEST,
        "gate_digest": None,
        "evidence_bundle_digest": None,
        "authority_set_hash": None,
        "epoch": None,
        "revocation_digest": None,
        "nonce": None,
        "app_id": app_id,
        "installation_id": installation_id,
    }


class PolicyVerifyReportShapeTests(_VerifyCase):
    def test_exact_report_shape_and_contract_fields(self) -> None:
        result = self._run()
        report = result.report

        self.assertEqual(result.rc, 0)
        self.assertEqual(
            set(report),
            {
                "schema",
                "report_id",
                "generated_at",
                "tool",
                "inputs",
                "verification",
                "consumption",
                "verdict",
                "conclusion",
                "exit_code",
                "authorizes_merge",
                "check_run",
                "limitations",
                "external_id",
                "report_digest",
            },
        )
        self.assertEqual(report["schema"], "change-harness/verify-report/v0.1")
        self.assertEqual(report["report_id"], _REPORT_ID)
        self.assertEqual(report["generated_at"], _GENERATED_AT)
        self.assertEqual(
            report["tool"], {"name": "change-harness", "version": "0.1.0.dev0"}
        )
        self.assertEqual(report["verdict"], "INCOMPLETE")
        self.assertEqual(report["conclusion"], "action_required")
        self.assertEqual(report["exit_code"], 3)
        self.assertIs(report["authorizes_merge"], False)
        self.assertIsNone(report["check_run"])
        self.assertEqual(
            report["limitations"],
            "policy-only; no evidence, permit, signature, or merge authority",
        )

    def test_exact_inputs_verification_and_consumption_blocks(self) -> None:
        report = self._run().report

        self.assertEqual(set(report["inputs"]), set(_expected_inputs()))
        self.assertEqual(report["inputs"], _expected_inputs())
        self.assertEqual(
            report["verification"],
            {
                "scope": "policy-only",
                "structural_ok": True,
                "signatures_verified": False,
                "errors": [],
            },
        )
        self.assertEqual(
            report["consumption"],
            {"checked": False, "state": "NOT_CHECKED", "consumed": False},
        )

    def test_generated_fields_are_a_uuid_and_utc_timestamp(self) -> None:
        report = self._run(frozen=False).report

        self.assertEqual(str(uuid.UUID(report["report_id"])), report["report_id"])
        self.assertTrue(report["generated_at"].endswith("Z"))
        parsed = datetime.fromisoformat(
            report["generated_at"].replace("Z", "+00:00")
        )
        self.assertEqual(parsed.tzinfo, UTC)

    def test_external_id_and_report_digest_bind_the_report(self) -> None:
        report = self._run().report
        expected_external = "chp:" + digest(
            {
                "repo": _REPO_NAME,
                "base": _BASE,
                "head": _HEAD,
                "policy": _POLICY_DIGEST,
            }
        )[7:39]
        self.assertEqual(report["external_id"], expected_external)
        material = {
            key: value
            for key, value in report.items()
            if key != "report_digest"
        }
        self.assertEqual(report["report_digest"], digest(material))

    def test_repeat_run_differs_only_in_generated_fields(self) -> None:
        first = self._run(frozen=False).report
        second = self._run(frozen=False).report
        volatile = {"report_id", "generated_at", "report_digest"}

        self.assertEqual(
            {key: value for key, value in first.items() if key not in volatile},
            {key: value for key, value in second.items() if key not in volatile},
        )


class PolicyVerifyReportPropagationTests(_VerifyCase):
    def test_repo_base_head_and_policy_digest_are_copied_from_the_input(
        self,
    ) -> None:
        document = dict(
            _POLICY_REPORT,
            repo="other-org/other-repo",
            pr="99",
            base="c" * 40,
            head="d" * 40,
            policy_digest="sha256:" + "e" * 64,
        )
        inputs = self._run(document=document).report["inputs"]

        self.assertEqual(inputs["repo"], "other-org/other-repo")
        self.assertEqual(inputs["change_id"], "99")
        self.assertEqual(inputs["base_sha"], "c" * 40)
        self.assertEqual(inputs["head_sha"], "d" * 40)
        self.assertEqual(inputs["policy_digest"], "sha256:" + "e" * 64)

    def test_absent_optional_fields_propagate_as_none(self) -> None:
        inputs = self._run(document={"repo": _REPO_NAME}).report["inputs"]

        self.assertEqual(inputs["repo"], _REPO_NAME)
        self.assertIsNone(inputs["change_id"])
        self.assertIsNone(inputs["base_sha"])
        self.assertIsNone(inputs["head_sha"])
        self.assertIsNone(inputs["policy_digest"])

    def test_app_and_installation_ids_are_ints_from_argv(self) -> None:
        inputs = self._run(app_id=7, installation_id=8).report["inputs"]
        self.assertEqual(inputs["app_id"], 7)
        self.assertEqual(inputs["installation_id"], 8)
        self.assertIs(type(inputs["app_id"]), int)
        self.assertIs(type(inputs["installation_id"]), int)


class PolicyVerifyReportFailureTests(_VerifyCase):
    def test_missing_policy_report_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self._run(document=_ABSENT)

    def test_invalid_policy_report_json_raises(self) -> None:
        with self.assertRaises(json.JSONDecodeError):
            self._run(document="{not-json")

    def test_non_object_policy_report_raises(self) -> None:
        with self.assertRaises(TypeError):
            self._run(document=[])

    def test_policy_report_missing_repo_raises(self) -> None:
        with self.assertRaises(KeyError):
            self._run(document={"pr": _PR})

    def test_every_required_argument_is_enforced(self) -> None:
        for flag in ("--policy-report", "--app-id", "--installation-id"):
            with self.subTest(flag=flag):
                with self.assertRaises(SystemExit) as raised:
                    self._run(drop=(flag,))
                self.assertEqual(raised.exception.code, 2)

    def test_non_integer_ids_are_rejected_by_argparse(self) -> None:
        for kwargs in (
            {"app_id": "not-an-int"},
            {"installation_id": "not-an-int"},
        ):
            with self.subTest(**kwargs):
                with self.assertRaises(SystemExit) as raised:
                    self._run(**kwargs)
                self.assertEqual(raised.exception.code, 2)


class ProcessExitCodeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.files_path = self.root / "files.json"
        self.policy_path = self.root / "policy.json"
        self.report_path = self.root / "policy-report.json"
        _write_document(self.files_path, _DEFAULT_FILES)
        _write_document(self.policy_path, _POLICY)
        _write_document(self.report_path, _POLICY_REPORT)

    def _run(self, script: Path, *args: str) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(_REPO / "src")
        return subprocess.run(
            [sys.executable, str(script), *args],
            cwd=_REPO,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def _report_args(self) -> list[str]:
        return [
            "--files", str(self.files_path),
            "--policy", str(self.policy_path),
            "--repo", _REPO_NAME,
            "--pr", _PR,
            "--base", _BASE,
            "--head", _HEAD,
        ]

    def _verify_args(self) -> list[str]:
        return [
            "--policy-report", str(self.report_path),
            "--app-id", "1",
            "--installation-id", "2",
        ]

    def test_policy_report_success_exits_zero(self) -> None:
        result = self._run(_FILES_SCRIPT, *self._report_args())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout)["schema"],
            "change-harness/policy-shadow-report/v0.1",
        )

    def test_policy_report_missing_input_exits_one(self) -> None:
        argv = self._report_args()
        argv[argv.index("--files") + 1] = str(self.root / "missing.json")
        result = self._run(_FILES_SCRIPT, *argv)
        self.assertEqual(result.returncode, 1)
        self.assertIn("FileNotFoundError", result.stderr)

    def test_policy_report_missing_argument_exits_two(self) -> None:
        argv = self._report_args()
        index = argv.index("--head")
        del argv[index:index + 2]
        result = self._run(_FILES_SCRIPT, *argv)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--head", result.stderr)

    def test_policy_verify_report_success_exits_zero(self) -> None:
        result = self._run(_VERIFY_SCRIPT, *self._verify_args())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout)["schema"],
            "change-harness/verify-report/v0.1",
        )

    def test_policy_verify_report_missing_input_exits_one(self) -> None:
        argv = self._verify_args()
        argv[argv.index("--policy-report") + 1] = str(self.root / "missing.json")
        result = self._run(_VERIFY_SCRIPT, *argv)
        self.assertEqual(result.returncode, 1)
        self.assertIn("FileNotFoundError", result.stderr)

    def test_policy_verify_report_missing_argument_exits_two(self) -> None:
        argv = self._verify_args()
        index = argv.index("--installation-id")
        del argv[index:index + 2]
        result = self._run(_VERIFY_SCRIPT, *argv)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--installation-id", result.stderr)


if __name__ == "__main__":
    unittest.main()
