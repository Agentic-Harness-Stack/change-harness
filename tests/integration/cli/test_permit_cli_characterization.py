"""Read-only characterization of ``scripts/permit_sign.py`` and ``scripts/permit_verify.py``.

Both scripts are thin CLI wrappers around cosign, but their argument wiring and
failure reporting are part of the gate surface: ``permit_sign.py`` shells out to
``cosign sign-blob`` with a signing config, and ``permit_verify.py`` reports the
``CosignVerifier`` result as JSON plus the computed key digest.  Until now they
were pinned by ``GATE_SCRIPT_FILES`` but had no direct behavior tests, so a
refactor could silently change the argv, the JSON shape, or the exit status.

This file adds **zero production changes**.  Each script is loaded in memory
under a private module name via ``importlib.util.spec_from_file_location`` so
its ``__main__`` guard never fires and no other test sees the module.  Every
external port is injected in-file: ``subprocess.run`` is mocked for signing, and
``CosignVerifier`` plus ``public_key_digest`` are patched on the verify module.
No real cosign binary, key material, repository writes, or network are used;
the only filesystem activity is a per-test ``TemporaryDirectory`` for paths.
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
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from change_harness.verification.signature import SignatureResult

_REPO = repo_root()


def _load_private(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


permit_sign = _load_private(
    "_ch_permit_sign_characterization", _REPO / "scripts" / "permit_sign.py"
)
permit_verify = _load_private(
    "_ch_permit_verify_characterization", _REPO / "scripts" / "permit_verify.py"
)

_TRUSTED_DIGEST = "sha256:" + "t" * 64
_COMPUTED_DIGEST = "sha256:" + "d" * 64


def _result(stdout: str = "", stderr: str = "", returncode: int = 0) -> SimpleNamespace:
    return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


class _TempPaths(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.permit = root / "permit.json"
        self.key = root / "cosign.key"
        self.bundle = root / "permit.sig"
        self.signing_config = root / "signing-config.json"
        self.public_key = root / "cosign.pub"

    @contextlib.contextmanager
    def _patched_argv(self, argv: list[str]):
        with mock.patch.object(sys, "argv", ["permit-cli", *argv]):
            yield


# ---------------------------------------------------------------------------
# permit_sign.main
# ---------------------------------------------------------------------------
class PermitSignCliTests(_TempPaths):
    def _argv(self, *, cosign: str | None = None) -> list[str]:
        argv = [
            "--permit",
            str(self.permit),
            "--key",
            str(self.key),
            "--bundle",
            str(self.bundle),
            "--signing-config",
            str(self.signing_config),
        ]
        if cosign is not None:
            argv.extend(["--cosign", cosign])
        return argv

    @contextlib.contextmanager
    def _password(self, value: str | None = "test-password"):
        with mock.patch.dict(permit_sign.os.environ, {}, clear=False):
            permit_sign.os.environ.pop("COSIGN_PASSWORD", None)
            if value is not None:
                permit_sign.os.environ["COSIGN_PASSWORD"] = value
            yield

    def _run(self, run, argv: list[str] | None = None):
        out_buf, err_buf = io.StringIO(), io.StringIO()
        argv = self._argv() if argv is None else argv
        with (
            self._password(),
            self._patched_argv(argv),
            mock.patch.object(permit_sign.subprocess, "run", run),
        ):
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = permit_sign.main()
        return SimpleNamespace(rc=rc, out=out_buf.getvalue(), err=err_buf.getvalue())

    def test_missing_password_exits_two_before_cosign(self) -> None:
        # A missing COSIGN_PASSWORD is an input/tooling error, not a signing
        # verdict: the documented contract (docs/operations/r1/r1-root-agent.md)
        # reserves exit 1 for a wrong signature/payload/digest and uses exit 2
        # for an unreadable input. The refusal is structured JSON on stderr.
        run = mock.Mock(return_value=_result())
        with (
            self._password(None),
            self._patched_argv(self._argv()),
            mock.patch.object(permit_sign.subprocess, "run", run),
        ):
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf), contextlib.redirect_stdout(io.StringIO()):
                rc = permit_sign.main()
        self.assertEqual(rc, 2)
        self.assertEqual(json.loads(err_buf.getvalue())["error"], "COSIGN_PASSWORD is required")
        run.assert_not_called()

    def test_empty_password_is_treated_as_missing(self) -> None:
        run = mock.Mock(return_value=_result())
        with (
            self._password(""),
            self._patched_argv(self._argv()),
            mock.patch.object(permit_sign.subprocess, "run", run),
        ):
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf), contextlib.redirect_stdout(io.StringIO()):
                rc = permit_sign.main()
        self.assertEqual(rc, 2)
        self.assertEqual(json.loads(err_buf.getvalue())["error"], "COSIGN_PASSWORD is required")
        run.assert_not_called()

    def test_exact_cosign_argv(self) -> None:
        run = mock.Mock(return_value=_result())
        result = self._run(run, self._argv(cosign="/opt/cosign"))
        self.assertEqual(result.rc, 0)
        run.assert_called_once_with(
            [
                "/opt/cosign",
                "sign-blob",
                "--key",
                str(self.key),
                "--bundle",
                str(self.bundle),
                "--signing-config",
                str(self.signing_config),
                str(self.permit),
            ],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def test_default_cosign_binary_is_plain_cosign(self) -> None:
        run = mock.Mock(return_value=_result())
        self._run(run)
        self.assertEqual(run.call_args.args[0][0], "cosign")

    def test_success_returns_zero_and_exact_json(self) -> None:
        result = self._run(mock.Mock(return_value=_result()))
        expected = json.dumps(
            {"ok": True, "permit": str(self.permit), "bundle": str(self.bundle)},
            indent=2,
        )
        self.assertEqual(result.rc, 0)
        self.assertEqual(result.out, expected + "\n")
        self.assertEqual(
            list(json.loads(result.out)),
            ["ok", "permit", "bundle"],
        )
        self.assertEqual(result.err, "")

    def test_failure_surfaces_stderr_and_prints_no_json(self) -> None:
        run = mock.Mock(
            return_value=_result(stdout="ignored", stderr="error: signing failed\n", returncode=1)
        )
        with (
            self._password(),
            self._patched_argv(self._argv()),
            mock.patch.object(permit_sign.subprocess, "run", run),
        ):
            out_buf = io.StringIO()
            with contextlib.redirect_stdout(out_buf), self.assertRaises(SystemExit) as caught:
                permit_sign.main()
        self.assertEqual(caught.exception.code, "error: signing failed")
        self.assertNotEqual(caught.exception.code, 0)
        self.assertEqual(out_buf.getvalue(), "")

    def test_failure_falls_back_to_stdout_when_stderr_is_empty(self) -> None:
        run = mock.Mock(
            return_value=_result(stdout="  stdout failure  \n", stderr="", returncode=1)
        )
        with (
            self._password(),
            self._patched_argv(self._argv()),
            mock.patch.object(permit_sign.subprocess, "run", run),
        ):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                permit_sign.main()
        self.assertEqual(caught.exception.code, "stdout failure")

    def test_failure_message_is_stripped_and_truncated_to_1000(self) -> None:
        run = mock.Mock(return_value=_result(stderr="x" * 1500, returncode=1))
        with (
            self._password(),
            self._patched_argv(self._argv()),
            mock.patch.object(permit_sign.subprocess, "run", run),
        ):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                permit_sign.main()
        self.assertEqual(caught.exception.code, "x" * 1000)

    def test_missing_required_argument_exits_two(self) -> None:
        required = ("--permit", "--key", "--bundle", "--signing-config")
        for flag in required:
            argv = self._argv()
            index = argv.index(flag)
            del argv[index : index + 2]
            err_buf = io.StringIO()
            with (
                self._patched_argv(argv),
                contextlib.redirect_stderr(err_buf),
                self.assertRaises(SystemExit) as caught,
            ):
                permit_sign.main()
            self.assertEqual(caught.exception.code, 2)
            self.assertIn(flag, err_buf.getvalue())

    def test_help_exits_zero_and_lists_flags(self) -> None:
        out_buf = io.StringIO()
        with (
            self._patched_argv(["--help"]),
            contextlib.redirect_stdout(out_buf),
            self.assertRaises(SystemExit) as caught,
        ):
            permit_sign.main()
        self.assertEqual(caught.exception.code, 0)
        help_text = out_buf.getvalue()
        self.assertIn("usage: permit-sign", help_text)
        for flag in ("--permit", "--key", "--bundle", "--signing-config", "--cosign"):
            self.assertIn(flag, help_text)


# ---------------------------------------------------------------------------
# permit_verify.main
# ---------------------------------------------------------------------------
class PermitVerifyCliTests(_TempPaths):
    def _argv(self, *, cosign: str | None = None) -> list[str]:
        argv = [
            "--permit",
            str(self.permit),
            "--public-key",
            str(self.public_key),
            "--public-key-digest",
            _TRUSTED_DIGEST,
            "--bundle",
            str(self.bundle),
        ]
        if cosign is not None:
            argv.extend(["--cosign", cosign])
        return argv

    @contextlib.contextmanager
    def _patched(self, result: SignatureResult | None = None, *, raises: Exception | None = None):
        verifier = mock.Mock()
        if raises is not None:
            verifier.verify.side_effect = raises
        else:
            verifier.verify.return_value = result or SignatureResult(True, "cosign verified")
        constructor = mock.Mock(return_value=verifier)
        digest = mock.Mock(return_value=_COMPUTED_DIGEST)
        with mock.patch.object(permit_verify, "CosignVerifier", constructor):
            with mock.patch.object(permit_verify, "public_key_digest", digest):
                yield SimpleNamespace(constructor=constructor, verifier=verifier, digest=digest)

    def _invoke(self, argv: list[str] | None = None, **kwargs: object):
        out_buf = io.StringIO()
        argv = self._argv() if argv is None else argv
        with self._patched(**kwargs) as mocks, self._patched_argv(argv):
            with contextlib.redirect_stdout(out_buf):
                rc = permit_verify.main()
        return SimpleNamespace(rc=rc, out=out_buf.getvalue(), mocks=mocks)

    def test_success_returns_zero_and_exact_json(self) -> None:
        result = self._invoke()
        expected = json.dumps(
            {
                "ok": True,
                "detail": "cosign verified",
                "key_digest": _COMPUTED_DIGEST,
            },
            indent=2,
        )
        self.assertEqual(result.rc, 0)
        self.assertEqual(result.out, expected + "\n")
        self.assertEqual(list(json.loads(result.out)), ["ok", "detail", "key_digest"])

    def test_success_binds_constructor_verify_and_digest(self) -> None:
        result = self._invoke()
        result.mocks.constructor.assert_called_once_with(self.public_key, "cosign", _TRUSTED_DIGEST)
        result.mocks.verifier.verify.assert_called_once_with(self.permit, self.bundle)
        result.mocks.digest.assert_called_once_with(self.public_key)

    def test_custom_cosign_is_passed_to_verifier(self) -> None:
        result = self._invoke(self._argv(cosign="/opt/cosign"))
        self.assertEqual(result.rc, 0)
        self.assertEqual(result.mocks.constructor.call_args.args[1], "/opt/cosign")

    def test_failed_result_returns_one_and_exact_payload(self) -> None:
        result = self._invoke(result=SignatureResult(False, "signature bundle is missing"))
        expected = json.dumps(
            {
                "ok": False,
                "detail": "signature bundle is missing",
                "key_digest": _COMPUTED_DIGEST,
            },
            indent=2,
        )
        self.assertEqual(result.rc, 1)
        self.assertEqual(result.out, expected + "\n")

    def test_verifier_exception_propagates_without_json(self) -> None:
        out_buf = io.StringIO()
        with (
            self._patched(raises=RuntimeError("cosign exploded")) as mocks,
            self._patched_argv(self._argv()),
        ):
            with contextlib.redirect_stdout(out_buf), self.assertRaises(RuntimeError) as caught:
                permit_verify.main()
        self.assertEqual(str(caught.exception), "cosign exploded")
        self.assertEqual(out_buf.getvalue(), "")
        mocks.digest.assert_not_called()

    def test_missing_required_argument_exits_two(self) -> None:
        required = ("--permit", "--public-key", "--public-key-digest", "--bundle")
        for flag in required:
            argv = self._argv()
            index = argv.index(flag)
            del argv[index : index + 2]
            err_buf = io.StringIO()
            with (
                self._patched_argv(argv),
                contextlib.redirect_stderr(err_buf),
                self.assertRaises(SystemExit) as caught,
            ):
                permit_verify.main()
            self.assertEqual(caught.exception.code, 2)
            self.assertIn(flag, err_buf.getvalue())

    def test_help_exits_zero_and_lists_flags(self) -> None:
        out_buf = io.StringIO()
        with (
            self._patched_argv(["--help"]),
            contextlib.redirect_stdout(out_buf),
            self.assertRaises(SystemExit) as caught,
        ):
            permit_verify.main()
        self.assertEqual(caught.exception.code, 0)
        help_text = out_buf.getvalue()
        self.assertIn("usage: permit-verify", help_text)
        for flag in ("--permit", "--public-key", "--public-key-digest", "--bundle", "--cosign"):
            self.assertIn(flag, help_text)


if __name__ == "__main__":
    unittest.main()
