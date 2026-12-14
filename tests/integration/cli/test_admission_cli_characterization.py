"""Characterization tests for the gate-only verify/consume entrypoint.

``admission_cli`` was extracted from ``cli.py`` as the admission-only
entrypoint. Its only coverage was the parser/``--help`` surface, which leaves
the gate's actual decisions (signature composition, live-anchor failures, the
ledger epoch floor, and consumption) unpinned.

Everything here is deterministic and hermetic:

* no cosign, no network, no keys, and no repository writes;
* the module-level collaborators (``verify_documents``, ``_verify_signature``,
  ``_live_trust_bindings``, ``_ledger_epoch_floor``, ``build_report``,
  ``write_report``, ``LocalLedger``, ``_read``) are replaced at the
  ``admission_cli`` boundary, so each test pins what this module does with
  their results rather than re-testing their implementations;
* permits are non-C0, so ``_root_approval_inputs`` takes its documented
  empty-dict path and never reaches for trust anchors.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from change_harness import admission_cli
from change_harness.verification.ledger import LedgerResult
from change_harness.verification.signature import SignatureResult

BUNDLE = {"schema": "change-harness/evidence-bundle/v0.1", "risk_class": "R1"}
PERMIT = {
    "schema": "change-harness/merge-permit/v0.1",
    "risk_class": "R1",
    "permit_id": "permit-1",
    "phase": "verification",
}
CONSUMPTION_PERMIT = dict(PERMIT, phase="consumption")
CONSUMED_RECORD = {"permit_id": "permit-1", "state": "CONSUMED"}
CONSUMED_RESULT = LedgerResult(
    True, "CONSUMED", "permit consumed", CONSUMED_RECORD
)

CONSUME_REQUIRED = {
    "--bundle": "bundle.json",
    "--permit": "permit.json",
    "--request-id": "request-1",
    "--ledger-dir": "ledger",
    "--signature-bundle": "bundle.sig",
    "--public-key": "bundle.pem",
    "--public-key-digest": "sha256:evidence",
    "--permit-signature-bundle": "permit.sig",
    "--permit-public-key": "permit.pem",
    "--permit-public-key-digest": "sha256:permit",
}


def consume_argv(omit: str | None = None) -> list[str]:
    argv = ["consume"]
    for option, value in CONSUME_REQUIRED.items():
        if option != omit:
            argv.extend([option, value])
    return argv


class AdmissionCliParserCharacterizationTests(unittest.TestCase):
    """The parser surface the gate invocation depends on."""

    def setUp(self) -> None:
        self.parser = admission_cli.build_parser()

    def test_subcommands_are_exactly_verify_then_consume(self) -> None:
        choices = next(
            action.choices
            for action in self.parser._actions
            if hasattr(action, "choices") and action.choices
        )
        self.assertEqual(list(choices), ["verify", "consume"])

    def test_verify_requires_bundle_and_permit_only(self) -> None:
        for argv in (
            ["verify"],
            ["verify", "--bundle", "bundle.json"],
            ["verify", "--permit", "permit.json"],
        ):
            with self.subTest(argv=argv):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as raised:
                        self.parser.parse_args(argv)
                self.assertEqual(raised.exception.code, 2)

        args = self.parser.parse_args(
            ["verify", "--bundle", "bundle.json", "--permit", "permit.json"]
        )
        self.assertEqual(args.command, "verify")

    def test_consume_requires_every_document_and_signature_option(self) -> None:
        self.assertEqual(self.parser.parse_args(consume_argv()).command, "consume")
        for option in CONSUME_REQUIRED:
            with self.subTest(missing=option):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as raised:
                        self.parser.parse_args(consume_argv(omit=option))
                self.assertEqual(raised.exception.code, 2)

    def test_verify_defaults(self) -> None:
        args = self.parser.parse_args(
            ["verify", "--bundle", "bundle.json", "--permit", "permit.json"]
        )
        self.assertEqual(args.cosign, "cosign")
        self.assertEqual(args.gates, Path("root/gates.lock"))
        self.assertEqual(args.revocations, Path("root/revocations.json"))
        self.assertEqual(
            args.expected_workflow_path, ".github/workflows/verdict.yml"
        )
        self.assertEqual(
            args.root_public_key, Path("root/trustees.public.pem")
        )
        self.assertEqual(args.root_approval_paths, [])
        self.assertIsNone(args.report_out)
        self.assertIsNone(args.ledger_dir)
        self.assertIsNone(args.request_id)
        self.assertIsNone(args.signature_bundle)
        self.assertIsNone(args.public_key)
        self.assertIsNone(args.public_key_digest)
        self.assertIsNone(args.permit_signature_bundle)
        self.assertIsNone(args.permit_public_key)
        self.assertIsNone(args.permit_public_key_digest)
        self.assertIsNone(args.lightweight_policy)

    def test_consume_defaults(self) -> None:
        args = self.parser.parse_args(consume_argv())
        self.assertEqual(args.cosign, "cosign")
        self.assertEqual(args.gates, Path("root/gates.lock"))
        self.assertEqual(args.revocations, Path("root/revocations.json"))
        self.assertEqual(
            args.expected_workflow_path, ".github/workflows/verdict.yml"
        )
        self.assertEqual(
            args.root_public_key, Path("root/trustees.public.pem")
        )
        self.assertEqual(args.root_approval_paths, [])
        self.assertIsNone(args.lightweight_policy)

    def test_root_approval_paths_are_repeatable(self) -> None:
        args = self.parser.parse_args(
            [
                "verify",
                "--bundle",
                "bundle.json",
                "--permit",
                "permit.json",
                "--root-approval-paths",
                "src/a.py",
                "--root-approval-paths",
                "src/b.py",
            ]
        )
        self.assertEqual(args.root_approval_paths, ["src/a.py", "src/b.py"])


class VerifySignatureHelperCharacterizationTests(unittest.TestCase):
    """``_verify_signature`` composes a missing bundle/key/digest into a refusal."""

    PAYLOAD = b'{"subject": "fixture"}'
    PUBLIC_KEY = Path("root/trustees.public.pem")
    SIGNATURE_BUNDLE = Path("bundle.sig")
    DIGEST = "sha256:" + "a" * 64

    def test_no_bundle_is_unverified_without_an_error(self) -> None:
        with patch.object(admission_cli, "CosignVerifier") as verifier:
            result = admission_cli._verify_signature(
                self.PAYLOAD, None, self.PUBLIC_KEY, self.DIGEST, "cosign", "evidence"
            )
        self.assertEqual(result, (False, []))
        verifier.assert_not_called()

    def test_bundle_without_a_public_key_reports_the_missing_key(self) -> None:
        result = admission_cli._verify_signature(
            self.PAYLOAD, self.SIGNATURE_BUNDLE, None, self.DIGEST, "cosign", "permit"
        )
        self.assertEqual(
            result, (False, ["permit signature bundle requires a public key"])
        )

    def test_bundle_without_a_digest_reports_the_missing_digest(self) -> None:
        result = admission_cli._verify_signature(
            self.PAYLOAD,
            self.SIGNATURE_BUNDLE,
            self.PUBLIC_KEY,
            None,
            "cosign",
            "evidence",
        )
        self.assertEqual(
            result,
            (False, ["evidence signature bundle requires a trusted public key digest"]),
        )

    def test_success_passes_the_pinned_digest_and_raw_payload_to_cosign(self) -> None:
        with patch.object(admission_cli, "CosignVerifier") as verifier:
            verifier.return_value.verify_bytes.return_value = SignatureResult(
                True, "verified"
            )
            result = admission_cli._verify_signature(
                self.PAYLOAD,
                self.SIGNATURE_BUNDLE,
                self.PUBLIC_KEY,
                self.DIGEST,
                "cosign",
                "evidence",
            )
        self.assertEqual(result, (True, []))
        verifier.assert_called_once_with(self.PUBLIC_KEY, "cosign", self.DIGEST)
        verifier.return_value.verify_bytes.assert_called_once_with(
            self.PAYLOAD, self.SIGNATURE_BUNDLE
        )

    def test_failure_carries_the_label_and_cosign_detail(self) -> None:
        with patch.object(admission_cli, "CosignVerifier") as verifier:
            verifier.return_value.verify_bytes.return_value = SignatureResult(
                False, "signature does not match"
            )
            result = admission_cli._verify_signature(
                self.PAYLOAD,
                self.SIGNATURE_BUNDLE,
                self.PUBLIC_KEY,
                self.DIGEST,
                "cosign",
                "permit",
            )
        self.assertEqual(
            result,
            (
                False,
                [
                    "permit signature verification failed: "
                    "signature does not match"
                ],
            ),
        )


class LiveTrustBindingsHelperCharacterizationTests(unittest.TestCase):
    """Live anchors fail closed as a verification error, never as a silent skip."""

    def namespace(self, **overrides: object) -> SimpleNamespace:
        values = {
            "lightweight_policy": None,
            "gates": Path("root/gates.lock"),
            "revocations": Path("root/revocations.json"),
        }
        values.update(overrides)
        return SimpleNamespace(**values)

    def test_full_layout_reads_gates_and_revocations(self) -> None:
        args = self.namespace()
        with patch.object(
            admission_cli, "load_live_bindings", return_value={"anchor": "full"}
        ) as loader:
            result = admission_cli._live_trust_bindings(args)
        self.assertEqual(result, ({"anchor": "full"}, []))
        loader.assert_called_once_with(
            Path("root/gates.lock"), Path("root/revocations.json")
        )

    def test_lightweight_layout_reads_only_the_policy(self) -> None:
        policy = Path("policy/lightweight.json")
        args = self.namespace(lightweight_policy=policy)
        with patch.object(
            admission_cli,
            "load_live_bindings_lightweight",
            return_value={"anchor": "lightweight"},
        ) as loader:
            result = admission_cli._live_trust_bindings(args)
        self.assertEqual(result, ({"anchor": "lightweight"}, []))
        loader.assert_called_once_with(policy)

    def test_value_and_os_errors_become_verification_errors(self) -> None:
        args = self.namespace()
        for error in (ValueError("gates.lock is missing"), OSError("unreadable")):
            with self.subTest(error=type(error).__name__):
                with patch.object(
                    admission_cli, "load_live_bindings", side_effect=error
                ):
                    result = admission_cli._live_trust_bindings(args)
                self.assertEqual(
                    result,
                    (None, [f"live trust anchors unavailable: {error}"]),
                )


class LedgerEpochFloorHelperCharacterizationTests(unittest.TestCase):
    def test_without_a_ledger_returns_none_without_constructing_one(self) -> None:
        with patch.object(admission_cli, "LocalLedger") as ledger:
            result = admission_cli._ledger_epoch_floor(None)
        self.assertIsNone(result)
        ledger.assert_not_called()

    def test_with_a_ledger_returns_the_highest_recorded_epoch(self) -> None:
        directory = Path("ledger")
        with patch.object(admission_cli, "LocalLedger") as ledger:
            ledger.return_value.max_epoch.return_value = 7
            result = admission_cli._ledger_epoch_floor(directory)
        self.assertEqual(result, 7)
        ledger.assert_called_once_with(directory)

    def test_corrupt_ledger_value_error_propagates(self) -> None:
        with patch.object(admission_cli, "LocalLedger") as ledger:
            ledger.return_value.max_epoch.side_effect = ValueError(
                "ledger record is unreadable"
            )
            with self.assertRaisesRegex(ValueError, "ledger record is unreadable"):
                admission_cli._ledger_epoch_floor(Path("ledger"))


class AdmissionRunTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.bundle_path = self.directory / "bundle.json"
        self.permit_path = self.directory / "permit.json"
        self.parser = admission_cli.build_parser()

    def verify_args(self, *extra: str) -> argparse.Namespace:
        return self.parser.parse_args(
            [
                "verify",
                "--bundle",
                str(self.bundle_path),
                "--permit",
                str(self.permit_path),
                *extra,
            ]
        )


class VerifyRunCharacterizationTests(AdmissionRunTestCase):
    """``_run_verify`` turns collaborator results into one report and exit code."""

    def run_verify(
        self,
        args: argparse.Namespace,
        *,
        bundle: dict = BUNDLE,
        permit: dict = PERMIT,
        bindings: tuple[dict | None, list[str]] = ({}, []),
        documents: tuple[str, ...] = (),
        signatures: tuple[tuple[bool, list[str]], ...] = ((True, []), (True, [])),
        epoch_floor: int | None = 0,
        floor_error: Exception | None = None,
        report: dict | None = None,
        lookup: LedgerResult | None = None,
        parser: argparse.ArgumentParser | None = None,
    ) -> SimpleNamespace:
        if report is None:
            report = {"exit_code": 0}
        with (
            patch.object(
                admission_cli,
                "_read",
                side_effect=[(b"bundle-bytes", bundle), (b"permit-bytes", permit)],
            ) as read,
            patch.object(
                admission_cli, "verify_documents", return_value=list(documents)
            ) as verify_documents,
            patch.object(
                admission_cli, "_live_trust_bindings", return_value=bindings
            ) as live_bindings,
            patch.object(
                admission_cli,
                "_ledger_epoch_floor",
                return_value=epoch_floor,
                side_effect=floor_error,
            ) as floor,
            patch.object(
                admission_cli, "_verify_signature", side_effect=list(signatures)
            ) as signature,
            patch.object(
                admission_cli, "build_report", return_value=report
            ) as build_report,
            patch.object(admission_cli, "write_report") as write_report,
            patch.object(admission_cli, "LocalLedger") as ledger,
            contextlib.redirect_stdout(io.StringIO()) as stdout,
        ):
            if lookup is not None:
                ledger.return_value.lookup.return_value = lookup
            code = admission_cli._run_verify(args, parser or self.parser)
        return SimpleNamespace(
            code=code,
            output=stdout.getvalue(),
            read=read,
            verify_documents=verify_documents,
            live_bindings=live_bindings,
            floor=floor,
            signature=signature,
            build_report=build_report,
            write_report=write_report,
            ledger=ledger,
        )

    def test_successful_verify_builds_a_signed_clean_report(self) -> None:
        result = self.run_verify(self.verify_args())

        self.assertEqual(result.code, 0)
        self.assertEqual(json.loads(result.output), {"exit_code": 0})
        self.assertEqual(
            [item.args[0] for item in result.read.call_args_list],
            [self.bundle_path, self.permit_path],
        )
        self.assertEqual(
            result.verify_documents.call_args.args, (BUNDLE, PERMIT)
        )
        self.assertEqual(
            result.verify_documents.call_args.kwargs,
            {
                "live_bindings": {},
                "expected_workflow_path": ".github/workflows/verdict.yml",
                "epoch_floor": 0,
                "expected_app_id": None,
                "expected_installation_id": None,
            },
        )
        self.assertEqual(
            [item.args[0] for item in result.signature.call_args_list],
            [b"bundle-bytes", b"permit-bytes"],
        )
        self.assertEqual(
            [item.args[-1] for item in result.signature.call_args_list],
            ["evidence", "permit"],
        )
        result.build_report.assert_called_once_with(
            BUNDLE,
            PERMIT,
            [],
            consumption=None,
            signatures_verified=True,
        )
        result.write_report.assert_not_called()
        result.ledger.assert_not_called()

    def test_failed_evidence_or_permit_signature_is_reported_as_unverified(self) -> None:
        cases = (
            (
                "evidence",
                ((False, ["evidence signature verification failed: bad"]), (True, [])),
                ["evidence signature verification failed: bad"],
            ),
            (
                "permit",
                ((True, []), (False, ["permit signature verification failed: bad"])),
                ["permit signature verification failed: bad"],
            ),
        )
        for label, signatures, expected_errors in cases:
            with self.subTest(signature=label):
                result = self.run_verify(
                    self.verify_args(),
                    signatures=signatures,
                    report={"exit_code": 1},
                )
                self.assertEqual(result.code, 1)
                result.build_report.assert_called_once_with(
                    BUNDLE,
                    PERMIT,
                    expected_errors,
                    consumption=None,
                    signatures_verified=False,
                )

    def test_structural_errors_reach_the_report_even_when_signatures_pass(self) -> None:
        result = self.run_verify(
            self.verify_args(),
            documents=("bundle repo does not match permit",),
            report={"exit_code": 1},
        )

        self.assertEqual(result.code, 1)
        result.build_report.assert_called_once_with(
            BUNDLE,
            PERMIT,
            ["bundle repo does not match permit"],
            consumption=None,
            signatures_verified=True,
        )

    def test_live_binding_errors_are_appended_to_the_report(self) -> None:
        binding_error = "live trust anchors unavailable: gates.lock is missing"
        result = self.run_verify(
            self.verify_args(),
            bindings=(None, [binding_error]),
            report={"exit_code": 1},
        )

        self.assertEqual(result.code, 1)
        self.assertIsNone(
            result.verify_documents.call_args.kwargs["live_bindings"]
        )
        result.build_report.assert_called_once_with(
            BUNDLE,
            PERMIT,
            [binding_error],
            consumption=None,
            signatures_verified=True,
        )

    def test_ledger_epoch_floor_value_error_refuses_before_verification(self) -> None:
        result = self.run_verify(
            self.verify_args(),
            floor_error=ValueError("ledger record is unreadable: broken.json"),
        )

        self.assertEqual(result.code, 1)
        self.assertEqual(
            json.loads(result.output),
            {"ok": False, "errors": ["ledger record is unreadable: broken.json"]},
        )
        result.verify_documents.assert_not_called()
        result.signature.assert_not_called()
        result.build_report.assert_not_called()

    def test_ledger_lookup_states_become_the_reported_consumption(self) -> None:
        ledger_dir = self.directory / "ledger"
        args = self.verify_args(
            "--ledger-dir", str(ledger_dir), "--request-id", "request-1"
        )
        cases = (
            (
                LedgerResult(True, "CONSUMED", "permit already consumed", CONSUMED_RECORD),
                True,
            ),
            (LedgerResult(False, "NOT_FOUND", "permit has not been consumed"), False),
            (LedgerResult(False, "CORRUPT", "ledger record is unreadable"), False),
            (
                LedgerResult(
                    False, "BINDING_MISMATCH", "ledger record permit digest mismatch"
                ),
                False,
            ),
            (LedgerResult(False, "REQUEST_MISMATCH", "request id mismatch"), False),
        )
        for ledger_result, expected_consumed in cases:
            with self.subTest(state=ledger_result.state):
                result = self.run_verify(args, lookup=ledger_result)
                result.ledger.assert_called_once_with(ledger_dir)
                result.ledger.return_value.lookup.assert_called_once_with(
                    PERMIT, "request-1"
                )
                self.assertEqual(
                    result.build_report.call_args.kwargs["consumption"],
                    {
                        "checked": True,
                        "state": ledger_result.state,
                        "consumed": expected_consumed,
                    },
                )

    def test_ledger_dir_without_request_id_is_a_usage_error(self) -> None:
        args = self.verify_args(
            "--ledger-dir", str(self.directory / "ledger")
        )
        parser = Mock()
        parser.error.side_effect = SystemExit(2)

        with self.assertRaises(SystemExit) as raised:
            self.run_verify(args, parser=parser)

        self.assertEqual(raised.exception.code, 2)
        parser.error.assert_called_once_with(
            "--request-id is required with --ledger-dir"
        )

    def test_report_out_is_written_and_the_report_exit_code_is_returned(self) -> None:
        report_out = self.directory / "report.json"
        report = {"exit_code": 4, "verdict": "PASS", "conclusion": "action_required"}
        result = self.run_verify(
            self.verify_args("--report-out", str(report_out)),
            report=report,
        )

        self.assertEqual(result.code, 4)
        result.write_report.assert_called_once_with(report_out, report)
        self.assertEqual(json.loads(result.output), report)


class ConsumeRunCharacterizationTests(AdmissionRunTestCase):
    """``_run_consume`` refuses before the ledger unless every gate passes."""

    def consume_args(
        self, *, request_id: str = "request-1", ledger_dir: Path | None = None
    ) -> argparse.Namespace:
        if ledger_dir is None:
            ledger_dir = self.directory / "ledger"
        return self.parser.parse_args(
            [
                "consume",
                "--bundle",
                str(self.bundle_path),
                "--permit",
                str(self.permit_path),
                "--request-id",
                request_id,
                "--ledger-dir",
                str(ledger_dir),
                "--signature-bundle",
                str(self.directory / "bundle.sig"),
                "--public-key",
                str(self.directory / "bundle.pem"),
                "--public-key-digest",
                "sha256:evidence",
                "--permit-signature-bundle",
                str(self.directory / "permit.sig"),
                "--permit-public-key",
                str(self.directory / "permit.pem"),
                "--permit-public-key-digest",
                "sha256:permit",
            ]
        )

    def run_consume(
        self,
        args: argparse.Namespace,
        *,
        bundle: dict = BUNDLE,
        permit: dict = CONSUMPTION_PERMIT,
        bindings: tuple[dict | None, list[str]] = ({}, []),
        documents: tuple[str, ...] = (),
        signatures: tuple[tuple[bool, list[str]], ...] = ((True, []), (True, [])),
        epoch_floor: int | None = 0,
        floor_error: Exception | None = None,
        ledger_result: LedgerResult = CONSUMED_RESULT,
    ) -> SimpleNamespace:
        with (
            patch.object(
                admission_cli,
                "_read",
                side_effect=[(b"bundle-bytes", bundle), (b"permit-bytes", permit)],
            ) as read,
            patch.object(
                admission_cli, "verify_documents", return_value=list(documents)
            ) as verify_documents,
            patch.object(
                admission_cli, "_live_trust_bindings", return_value=bindings
            ) as live_bindings,
            patch.object(
                admission_cli,
                "_ledger_epoch_floor",
                return_value=epoch_floor,
                side_effect=floor_error,
            ) as floor,
            patch.object(
                admission_cli, "_verify_signature", side_effect=list(signatures)
            ) as signature,
            patch.object(admission_cli, "LocalLedger") as ledger,
            contextlib.redirect_stdout(io.StringIO()) as stdout,
        ):
            ledger.return_value.consume.return_value = ledger_result
            code = admission_cli._run_consume(args)
        return SimpleNamespace(
            code=code,
            output=stdout.getvalue(),
            read=read,
            verify_documents=verify_documents,
            live_bindings=live_bindings,
            floor=floor,
            signature=signature,
            ledger=ledger,
        )

    def test_successful_consume_returns_the_ledger_result(self) -> None:
        result = self.run_consume(self.consume_args())

        self.assertEqual(result.code, 0)
        self.assertEqual(
            json.loads(result.output),
            {
                "ok": True,
                "state": "CONSUMED",
                "reason": "permit consumed",
                "record": CONSUMED_RECORD,
            },
        )
        result.ledger.assert_called_once_with(self.directory / "ledger")
        result.ledger.return_value.consume.assert_called_once_with(
            CONSUMPTION_PERMIT, "request-1"
        )
        self.assertEqual(
            result.verify_documents.call_args.args, (BUNDLE, CONSUMPTION_PERMIT)
        )
        self.assertEqual(
            result.verify_documents.call_args.kwargs,
            {
                "live_bindings": {},
                "expected_workflow_path": ".github/workflows/verdict.yml",
                "epoch_floor": 0,
                "expected_app_id": None,
                "expected_installation_id": None,
            },
        )

    def test_permit_phase_other_than_consumption_is_refused(self) -> None:
        result = self.run_consume(self.consume_args(), permit=PERMIT)

        self.assertEqual(result.code, 1)
        self.assertEqual(
            json.loads(result.output),
            {
                "ok": False,
                "state": "REFUSED",
                "errors": ["permit phase is not consumption"],
            },
        )
        result.ledger.return_value.consume.assert_not_called()

    def test_failed_evidence_or_permit_signature_is_refused(self) -> None:
        cases = (
            (
                "evidence",
                ((False, ["evidence signature verification failed: bad"]), (True, [])),
                ["evidence signature verification failed: bad"],
            ),
            (
                "permit",
                ((True, []), (False, ["permit signature verification failed: bad"])),
                ["permit signature verification failed: bad"],
            ),
        )
        for label, signatures, expected_errors in cases:
            with self.subTest(signature=label):
                result = self.run_consume(
                    self.consume_args(), signatures=signatures
                )
                self.assertEqual(result.code, 1)
                self.assertEqual(
                    json.loads(result.output),
                    {
                        "ok": False,
                        "state": "REFUSED",
                        "errors": expected_errors,
                    },
                )
                result.ledger.return_value.consume.assert_not_called()

    def test_structural_errors_are_refused_before_the_ledger(self) -> None:
        result = self.run_consume(
            self.consume_args(), documents=("bundle verdict is not PASS",)
        )

        self.assertEqual(result.code, 1)
        self.assertEqual(
            json.loads(result.output),
            {
                "ok": False,
                "state": "REFUSED",
                "errors": ["bundle verdict is not PASS"],
            },
        )
        result.ledger.return_value.consume.assert_not_called()

    def test_live_binding_errors_are_refused_before_the_ledger(self) -> None:
        binding_error = "live trust anchors unavailable: unreadable"
        result = self.run_consume(
            self.consume_args(), bindings=(None, [binding_error])
        )

        self.assertEqual(result.code, 1)
        self.assertEqual(
            json.loads(result.output),
            {"ok": False, "state": "REFUSED", "errors": [binding_error]},
        )
        result.ledger.return_value.consume.assert_not_called()

    def test_ledger_epoch_floor_value_error_refuses_before_verification(self) -> None:
        result = self.run_consume(
            self.consume_args(),
            floor_error=ValueError("ledger record has no valid epoch: broken.json"),
        )

        self.assertEqual(result.code, 1)
        self.assertEqual(
            json.loads(result.output),
            {
                "ok": False,
                "state": "REFUSED",
                "errors": ["ledger record has no valid epoch: broken.json"],
            },
        )
        result.verify_documents.assert_not_called()
        result.signature.assert_not_called()
        result.ledger.return_value.consume.assert_not_called()

    def test_ledger_consume_failure_returns_one_with_the_state(self) -> None:
        ledger_result = LedgerResult(
            False, "REPLAY", "permit was already consumed", CONSUMED_RECORD
        )
        result = self.run_consume(
            self.consume_args(), ledger_result=ledger_result
        )

        self.assertEqual(result.code, 1)
        self.assertEqual(
            json.loads(result.output),
            {
                "ok": False,
                "state": "REPLAY",
                "reason": "permit was already consumed",
                "record": CONSUMED_RECORD,
            },
        )
        result.ledger.return_value.consume.assert_called_once_with(
            CONSUMPTION_PERMIT, "request-1"
        )

    def test_the_request_id_is_forwarded_to_the_ledger(self) -> None:
        result = self.run_consume(self.consume_args(request_id="request-42"))

        self.assertEqual(result.code, 0)
        result.ledger.return_value.consume.assert_called_once_with(
            CONSUMPTION_PERMIT, "request-42"
        )


class MainDispatchCharacterizationTests(unittest.TestCase):
    def test_verify_dispatches_to_run_verify(self) -> None:
        with patch.object(admission_cli, "_run_verify", return_value=17) as runner:
            code = admission_cli.main(
                ["verify", "--bundle", "bundle.json", "--permit", "permit.json"]
            )

        self.assertEqual(code, 17)
        args, parser = runner.call_args.args
        self.assertEqual(args.command, "verify")
        self.assertIsInstance(parser, argparse.ArgumentParser)

    def test_consume_dispatches_to_run_consume(self) -> None:
        with patch.object(admission_cli, "_run_consume", return_value=18) as runner:
            code = admission_cli.main(consume_argv())

        self.assertEqual(code, 18)
        args = runner.call_args.args[0]
        self.assertEqual(args.command, "consume")
        self.assertEqual(args.request_id, "request-1")

    def test_unknown_command_is_a_parser_error(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                admission_cli.main(["unknown"])

        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
