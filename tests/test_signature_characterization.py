"""Read-only characterization of ``src/change_harness/signature.py`` (#321).

Part of #321 (one complexity hotspot per PR).  ``signature.py`` is the
lowest-covered module in the fail-closed core (35%, 33 of 51 statements
uncovered) and is listed in ``check_trust_policy.py``'s pinned gate scripts.
It is also the last line of defence before a cosign \"verified\" result is
trusted by the evidence/permit chain, so a silent change to its short-circuit
order or to its error text would be security-relevant.

Measured at selection time, every other low-coverage file was already owned by
an open PR (``check_trust_policy.py``, ``cli.py``, ``trusted_evidence.py``,
``trusted_tests.py``, ``ci_evidence.py``, ``verify.py``, ``gates.lock`` ...).
This module had no open PR touching it.

This file adds **zero production changes**: no gate script is modified, no
public key is read from the repository, and no cosign binary is required.
Every external port (``shutil.which``, ``subprocess.run``, filesystem bytes)
is injected in-file; all writes go to ``tempfile.TemporaryDirectory``.  No
test-to-test imports, no ``helpers.py`` dependency, no reserved fixture names,
no bare ``assert``, no network, no ``sys.path`` bootstrap.
"""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import change_harness.verification.signature as sig


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.key = self.base / "public.pem"
        self.key.write_bytes(b"key-bytes")
        self.payload = self.base / "payload.json"
        self.payload.write_bytes(b'{"hello": "world"}')
        self.bundle = self.base / "bundle.sig"
        self.bundle.write_bytes(b"bundle-bytes")
        self.digest = "sha256:" + hashlib.sha256(b"key-bytes").hexdigest()
        self.cosign_path = self.base / "no-such-cosign"

    def _verifier(self, **overrides: object) -> sig.CosignVerifier:
        options: dict = {
            "public_key": self.key,
            "cosign": str(self.cosign_path),
            "expected_public_key_digest": self.digest,
        }
        options.update(overrides)
        return sig.CosignVerifier(**options)

    @staticmethod
    def _run(returncode: int = 0, stdout: str = "", stderr: str = ""):
        return mock.Mock(
            return_value=SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)
        )


# ---------------------------------------------------------------------------
# SignatureResult / public_key_digest
# ---------------------------------------------------------------------------
class SignatureResultTests(_Base):
    def test_result_carries_ok_and_detail(self) -> None:
        result = sig.SignatureResult(True, "cosign verified")
        self.assertTrue(result.ok)
        self.assertEqual(result.detail, "cosign verified")

    def test_result_is_frozen(self) -> None:
        result = sig.SignatureResult(True, "detail")
        with self.assertRaises(FrozenInstanceError):
            result.ok = False

    def test_results_compare_by_value(self) -> None:
        self.assertEqual(
            sig.SignatureResult(False, "same"),
            sig.SignatureResult(False, "same"),
        )

    def test_ok_and_detail_are_independent(self) -> None:
        self.assertNotEqual(
            sig.SignatureResult(False, "ok"),
            sig.SignatureResult(True, "ok"),
        )


class PublicKeyDigestTests(_Base):
    def test_digest_is_sha256_prefixed_hex(self) -> None:
        self.assertEqual(sig.public_key_digest(self.key), self.digest)

    def test_digest_of_empty_file(self) -> None:
        empty = self.base / "empty.pem"
        empty.write_bytes(b"")
        self.assertEqual(
            sig.public_key_digest(empty),
            "sha256:" + hashlib.sha256(b"").hexdigest(),
        )

    def test_digest_reads_raw_bytes_not_text(self) -> None:
        binary = self.base / "binary.pem"
        binary.write_bytes(b"\x00\xff\x80")
        self.assertEqual(
            sig.public_key_digest(binary),
            "sha256:" + hashlib.sha256(b"\x00\xff\x80").hexdigest(),
        )

    def test_missing_key_propagates_oserror(self) -> None:
        with self.assertRaises(FileNotFoundError):
            sig.public_key_digest(self.base / "missing.pem")

    def test_digest_is_stable_across_calls(self) -> None:
        self.assertEqual(sig.public_key_digest(self.key), sig.public_key_digest(self.key))


# ---------------------------------------------------------------------------
# Constructor / available()
# ---------------------------------------------------------------------------
class ConstructorTests(_Base):
    def test_fields_are_stored_verbatim(self) -> None:
        verifier = self._verifier()
        self.assertEqual(verifier.public_key, self.key)
        self.assertEqual(verifier.cosign, str(self.cosign_path))
        self.assertEqual(verifier.expected_public_key_digest, self.digest)

    def test_cosign_defaults_to_bare_name(self) -> None:
        verifier = sig.CosignVerifier(self.key, expected_public_key_digest=self.digest)
        self.assertEqual(verifier.cosign, "cosign")

    def test_expected_digest_defaults_to_none(self) -> None:
        verifier = sig.CosignVerifier(self.key)
        self.assertIsNone(verifier.expected_public_key_digest)


class AvailableTests(_Base):
    def test_which_hit_short_circuits_to_true(self) -> None:
        which = mock.Mock(return_value="/usr/bin/cosign")
        exists = mock.Mock()
        shutil_stub = SimpleNamespace(which=which)
        with mock.patch.object(sig, "shutil", shutil_stub):
            with mock.patch.object(sig.Path, "exists", exists):
                self.assertTrue(self._verifier().available())
        which.assert_called_once_with(str(self.cosign_path))
        exists.assert_not_called()

    def test_existing_cosign_path_is_available_without_which_hit(self) -> None:
        binary = self.base / "cosign"
        binary.write_bytes(b"binary")
        which = mock.Mock(return_value=None)
        with mock.patch.object(sig, "shutil", SimpleNamespace(which=which)):
            self.assertTrue(self._verifier(cosign=str(binary)).available())

    def test_neither_which_nor_path_means_unavailable(self) -> None:
        with mock.patch.object(sig, "shutil", SimpleNamespace(which=mock.Mock(return_value=None))):
            self.assertFalse(self._verifier().available())

    def test_available_does_not_check_the_public_key(self) -> None:
        missing = self.base / "missing.pem"
        which = mock.Mock(return_value="/usr/bin/cosign")
        with mock.patch.object(sig, "shutil", SimpleNamespace(which=which)):
            self.assertTrue(self._verifier(public_key=missing).available())


# ---------------------------------------------------------------------------
# _check_key(): three fail-closed gates, in order
# ---------------------------------------------------------------------------
class CheckKeyTests(_Base):
    def test_missing_key_is_rejected_first(self) -> None:
        verifier = self._verifier(
            public_key=self.base / "missing.pem",
            expected_public_key_digest=None,
        )
        result = verifier._check_key()
        self.assertEqual(result, sig.SignatureResult(False, "public key is missing"))

    def test_missing_trusted_digest_is_rejected(self) -> None:
        result = self._verifier(expected_public_key_digest=None)._check_key()
        self.assertEqual(
            result,
            sig.SignatureResult(False, "no trusted public key digest supplied"),
        )

    def test_empty_trusted_digest_is_also_rejected(self) -> None:
        result = self._verifier(expected_public_key_digest="")._check_key()
        self.assertEqual(
            result,
            sig.SignatureResult(False, "no trusted public key digest supplied"),
        )

    def test_digest_mismatch_is_rejected(self) -> None:
        result = self._verifier(expected_public_key_digest="sha256:deadbeef")._check_key()
        self.assertEqual(
            result,
            sig.SignatureResult(False, "public key does not match the trusted digest"),
        )

    def test_matching_key_and_digest_pass(self) -> None:
        self.assertIsNone(self._verifier()._check_key())

    def test_check_key_does_not_require_cosign(self) -> None:
        # Key trust is decided before tool availability; pin the separation.
        self.assertIsNone(self._verifier(cosign="definitely-not-installed")._check_key())

    def test_digest_comparison_is_exact_not_prefix(self) -> None:
        result = self._verifier(expected_public_key_digest=self.digest[:-1])._check_key()
        self.assertFalse(result.ok)


# ---------------------------------------------------------------------------
# verify(): read the payload, then delegate
# ---------------------------------------------------------------------------
class VerifyTests(_Base):
    def test_missing_payload_returns_false_with_oserror_text(self) -> None:
        verifier = self._verifier()
        delegate = mock.Mock()
        with mock.patch.object(verifier, "verify_bytes", delegate):
            result = verifier.verify(self.base / "missing.json", self.bundle)
        self.assertFalse(result.ok)
        self.assertIn("missing.json", result.detail)
        delegate.assert_not_called()

    def test_existing_payload_is_passed_as_bytes(self) -> None:
        verifier = self._verifier()
        expected = sig.SignatureResult(True, "sentinel")
        delegate = mock.Mock(return_value=expected)
        with mock.patch.object(verifier, "verify_bytes", delegate):
            result = verifier.verify(self.payload, self.bundle)
        self.assertIs(result, expected)
        delegate.assert_called_once_with(b'{"hello": "world"}', self.bundle)

    def test_directory_payload_is_a_failure_not_a_crash(self) -> None:
        result = self._verifier().verify(self.base, self.bundle)
        self.assertFalse(result.ok)
        self.assertTrue(result.detail)

    def test_verify_never_calls_cosign_directly(self) -> None:
        run = self._run()
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            # Key check fails first, so even a fully present payload cannot
            # reach a subprocess from verify() alone.
            verifier = self._verifier(expected_public_key_digest="sha256:bad")
            result = verifier.verify(self.payload, self.bundle)
        self.assertFalse(result.ok)
        run.assert_not_called()


# ---------------------------------------------------------------------------
# verify_bytes(): short-circuit order and the cosign contract
# ---------------------------------------------------------------------------
class VerifyBytesShortCircuitTests(_Base):
    def test_key_failure_short_circuits_before_available(self) -> None:
        verifier = self._verifier(expected_public_key_digest="sha256:bad")
        available = mock.Mock()
        with mock.patch.object(verifier, "available", available):
            with mock.patch.object(sig, "subprocess", SimpleNamespace(run=self._run())):
                result = verifier.verify_bytes(b"data", self.bundle)
        self.assertEqual(result.detail, "public key does not match the trusted digest")
        available.assert_not_called()

    def test_unavailable_cosign_short_circuits_before_bundle_check(self) -> None:
        verifier = self._verifier()
        run = self._run()
        with mock.patch.object(verifier, "available", mock.Mock(return_value=False)):
            with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
                result = verifier.verify_bytes(b"data", self.base / "missing.sig")
        self.assertEqual(result, sig.SignatureResult(False, "cosign is not available"))
        run.assert_not_called()

    def test_missing_bundle_is_rejected_after_tool_check(self) -> None:
        run = self._run()
        verifier = self._verifier()
        with mock.patch.object(verifier, "available", mock.Mock(return_value=True)):
            with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
                result = verifier.verify_bytes(b"data", self.base / "missing.sig")
        self.assertEqual(result, sig.SignatureResult(False, "signature bundle is missing"))
        run.assert_not_called()

    def test_all_gates_open_reaches_subprocess(self) -> None:
        run = self._run()
        verifier = self._verifier()
        with mock.patch.object(verifier, "available", mock.Mock(return_value=True)):
            with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
                result = verifier.verify_bytes(b"data", self.bundle)
        self.assertTrue(result.ok)
        run.assert_called_once()


class VerifyBytesSubprocessTests(_Base):
    def _verifier_ready(self) -> sig.CosignVerifier:
        verifier = self._verifier()
        patcher = mock.patch.object(verifier, "available", mock.Mock(return_value=True))
        patcher.start()
        self.addCleanup(patcher.stop)
        return verifier

    def _capturing_run(self, captured: dict, **result: object):
        def run(argv: list[str], **_kwargs: object):
            captured["argv"] = argv
            captured["temp_path"] = Path(argv[-1])
            captured["exists_during"] = captured["temp_path"].exists()
            captured["content"] = captured["temp_path"].read_bytes()
            return SimpleNamespace(
                returncode=result.get("returncode", 0),
                stdout=result.get("stdout", ""),
                stderr=result.get("stderr", ""),
            )

        return mock.Mock(side_effect=run)

    def test_command_and_kwargs_are_exact(self) -> None:
        verifier = self._verifier_ready()
        captured: dict = {}
        run = self._capturing_run(captured)
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            verifier.verify_bytes(b"payload-bytes", self.bundle)
        self.assertEqual(
            captured["argv"][:7],
            [
                str(self.cosign_path),
                "verify-blob",
                "--key",
                str(self.key),
                "--bundle",
                str(self.bundle),
                "--insecure-ignore-tlog=true",
            ],
        )
        self.assertTrue(captured["argv"][-1].endswith(".payload"))
        self.assertEqual(
            run.call_args.kwargs,
            {
                "check": False,
                "capture_output": True,
                "text": True,
                "encoding": "utf-8",
            },
        )

    def test_payload_bytes_are_written_to_the_temp_file(self) -> None:
        verifier = self._verifier_ready()
        captured: dict = {}
        run = self._capturing_run(captured)
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            verifier.verify_bytes(b"\x00binary\xffpayload", self.bundle)
        self.assertTrue(captured["exists_during"])
        self.assertEqual(captured["content"], b"\x00binary\xffpayload")

    def test_empty_payload_is_written(self) -> None:
        verifier = self._verifier_ready()
        captured: dict = {}
        run = self._capturing_run(captured)
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            verifier.verify_bytes(b"", self.bundle)
        self.assertEqual(captured["content"], b"")

    def test_temp_file_is_removed_after_success(self) -> None:
        verifier = self._verifier_ready()
        captured: dict = {}
        run = self._capturing_run(captured)
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            verifier.verify_bytes(b"data", self.bundle)
        self.assertFalse(captured["temp_path"].exists())

    def test_temp_file_is_removed_even_when_subprocess_raises(self) -> None:
        verifier = self._verifier_ready()
        captured: dict = {}

        def raising(argv: list[str], **_kwargs: object):
            captured["temp_path"] = Path(argv[-1])
            raise RuntimeError("cosign crashed")

        run = mock.Mock(side_effect=raising)
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            with self.assertRaises(RuntimeError):
                verifier.verify_bytes(b"data", self.bundle)
        self.assertFalse(captured["temp_path"].exists())

    def test_success_ignores_stderr(self) -> None:
        verifier = self._verifier_ready()
        run = self._run(returncode=0, stdout="ok", stderr="a warning")
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            result = verifier.verify_bytes(b"data", self.bundle)
        self.assertEqual(result, sig.SignatureResult(True, "cosign verified"))

    def test_failure_prefers_stderr(self) -> None:
        verifier = self._verifier_ready()
        run = self._run(returncode=1, stdout="stdout text", stderr="stderr text")
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            result = verifier.verify_bytes(b"data", self.bundle)
        self.assertEqual(result, sig.SignatureResult(False, "stderr text"))

    def test_failure_falls_back_to_stdout_when_stderr_is_empty(self) -> None:
        verifier = self._verifier_ready()
        run = self._run(returncode=1, stdout="  stdout text  ", stderr="")
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            result = verifier.verify_bytes(b"data", self.bundle)
        self.assertEqual(result.detail, "stdout text")

    def test_failure_strips_surrounding_whitespace(self) -> None:
        verifier = self._verifier_ready()
        run = self._run(returncode=1, stderr="\n  bad signature  \n")
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            result = verifier.verify_bytes(b"data", self.bundle)
        self.assertEqual(result.detail, "bad signature")

    def test_failure_detail_is_capped_at_1000_characters(self) -> None:
        verifier = self._verifier_ready()
        long_error = "x" * 1500 + "  "
        run = self._run(returncode=1, stderr=long_error)
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            result = verifier.verify_bytes(b"data", self.bundle)
        self.assertEqual(len(result.detail), 1000)

    def test_failure_with_no_output_has_empty_detail(self) -> None:
        verifier = self._verifier_ready()
        run = self._run(returncode=2)
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            result = verifier.verify_bytes(b"data", self.bundle)
        self.assertEqual(result, sig.SignatureResult(False, ""))

    def test_whitespace_stderr_is_preferred_over_stdout_even_if_empty(self) -> None:
        verifier = self._verifier_ready()
        run = self._run(returncode=1, stdout="stdout wins?", stderr="   ")
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            result = verifier.verify_bytes(b"data", self.bundle)
        # `stderr or stdout` is truthiness, so whitespace stderr wins and is
        # stripped to an empty detail. Pin this, do "improve" it.
        self.assertEqual(result.detail, "")

    def test_custom_cosign_executable_is_used_verbatim(self) -> None:
        verifier = self._verifier_ready()
        captured: dict = {}
        run = self._capturing_run(captured)
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            verifier.verify_bytes(b"data", self.bundle)
        self.assertEqual(captured["argv"][0], str(self.cosign_path))


class EndToEndTests(_Base):
    def _ready(self) -> sig.CosignVerifier:
        verifier = self._verifier()
        patcher = mock.patch.object(verifier, "available", mock.Mock(return_value=True))
        patcher.start()
        self.addCleanup(patcher.stop)
        return verifier

    def test_full_verify_success_with_real_files(self) -> None:
        run = self._run(returncode=0, stderr="")
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            result = self._ready().verify(self.payload, self.bundle)
        self.assertEqual(result, sig.SignatureResult(True, "cosign verified"))

    def test_wrong_digest_never_invokes_cosign(self) -> None:
        run = self._run()
        verifier = self._verifier(expected_public_key_digest="sha256:wrong")
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            result = verifier.verify(self.payload, self.bundle)
        self.assertFalse(result.ok)
        run.assert_not_called()

    def test_missing_bundle_never_invokes_cosign(self) -> None:
        run = self._run()
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            result = self._ready().verify(self.payload, self.base / "missing.sig")
        self.assertFalse(result.ok)
        run.assert_not_called()

    def test_failing_cosign_propagates_its_message(self) -> None:
        run = self._run(returncode=1, stderr="no matching signatures")
        with mock.patch.object(sig, "subprocess", SimpleNamespace(run=run)):
            result = self._ready().verify(self.payload, self.bundle)
        self.assertEqual(result, sig.SignatureResult(False, "no matching signatures"))


if __name__ == "__main__":
    unittest.main()
