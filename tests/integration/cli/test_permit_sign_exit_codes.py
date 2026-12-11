"""Exit-code contract for ``permit_sign.py``: unusable tooling is exit 2.

``permit_sign.py`` used to let tool/input errors escape as tracebacks or as a
bare ``SystemExit(str)`` with exit 1. Exit 1 already means "the signature,
payload, or digest is wrong" (``docs/operations/r1/r1-root-agent.md``), so a
missing ``COSIGN_PASSWORD`` or an unavailable cosign binary looked like a
signing verdict. The full permit CLI now classifies input/tooling failures as
exit 2 with structured JSON on stderr, matching ``permit_verify.py``.

These tests call ``main()`` with real fake ``cosign`` executables and a
temporary directory; no real cosign, key material, repository write or network
is used.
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
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_REPO = repo_root()


def _load_private(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


permit_sign = _load_private("_ch_permit_sign_exit_codes", _REPO / "scripts" / "permit_sign.py")


class PermitSignExitCodeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.permit = self.root / "permit.json"
        self.key = self.root / "cosign.key"
        self.bundle = self.root / "permit.sig"
        self.signing_config = self.root / "signing-config.json"
        self.cosign = self.root / "cosign"
        for path in (self.permit, self.key, self.signing_config):
            path.write_text("{}", encoding="utf-8")
        self.cosign.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        self.cosign.chmod(0o755)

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

    def _invoke(self, argv: list[str], *, password: str | None = "pw"):
        """Run main() with a controlled COSIGN_PASSWORD; capture both streams."""
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("COSIGN_PASSWORD", None)
            if password is not None:
                os.environ["COSIGN_PASSWORD"] = password
            out_buf, err_buf = io.StringIO(), io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["permit-sign", *argv]),
                contextlib.redirect_stdout(out_buf),
                contextlib.redirect_stderr(err_buf),
            ):
                rc = permit_sign.main()
        return rc, out_buf.getvalue(), err_buf.getvalue()

    def test_missing_password_is_exit_two_not_exit_one(self) -> None:
        # A missing password is an input error, not a signing verdict.
        rc, out, err = self._invoke(self._argv(), password=None)
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        payload = json.loads(err)
        self.assertFalse(payload["ok"])
        self.assertIn("COSIGN_PASSWORD", payload["error"])
        self.assertNotIn("Traceback", err)

    def test_empty_password_is_exit_two(self) -> None:
        rc, out, err = self._invoke(self._argv(), password="")
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        payload = json.loads(err)
        self.assertIn("COSIGN_PASSWORD", payload["error"])

    def test_absent_cosign_is_exit_two_not_a_traceback(self) -> None:
        # The password is present; the only failing precondition is the
        # missing binary. subprocess.run raises FileNotFoundError (OSError),
        # which used to escape as a traceback with exit 1.
        rc, out, err = self._invoke(self._argv(cosign=str(self.root / "absent-cosign")))
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        payload = json.loads(err)
        self.assertFalse(payload["ok"])
        self.assertIn("signing could not run", payload["error"])
        self.assertNotIn("Traceback", err)

    def test_undecodable_cosign_output_is_exit_two(self) -> None:
        # subprocess.run decodes stdout/stderr as UTF-8. A cosign that emits a
        # raw 0xff raises UnicodeDecodeError (not OSError), which used to
        # escape as a traceback with exit 1.
        noisy = self.root / "noisy-cosign"
        noisy.write_bytes(b"#!/bin/sh\nprintf '\\377' >&2\nexit 1\n")
        noisy.chmod(0o755)
        rc, out, err = self._invoke(self._argv(cosign=str(noisy)))
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        payload = json.loads(err)
        self.assertFalse(payload["ok"])
        self.assertIn("signing could not run", payload["error"])
        self.assertNotIn("Traceback", err)

    def test_genuine_signing_failure_stays_exit_one(self) -> None:
        # cosign ran and returned nonzero: that is a real signing verdict,
        # not a tooling failure, so it keeps the existing exit-1 behaviour.
        failing = self.root / "failing-cosign"
        failing.write_text("#!/bin/sh\necho 'signing refused' >&2\nexit 1\n", encoding="utf-8")
        failing.chmod(0o755)
        with self.assertRaises(SystemExit) as caught:
            self._invoke_raising(self._argv(cosign=str(failing)))
        self.assertNotEqual(caught.exception.code, 0)
        self.assertNotEqual(caught.exception.code, 2)

    def _invoke_raising(self, argv: list[str]):
        with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": "pw"}):
            with mock.patch.object(sys, "argv", ["permit-sign", *argv]):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    permit_sign.main()

    def test_success_returns_zero_and_json(self) -> None:
        rc, out, err = self._invoke(self._argv(cosign=str(self.cosign)))
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["permit"], str(self.permit))

    def test_unexpected_exception_still_propagates(self) -> None:
        # Only the input/tooling boundary is translated to exit 2. A
        # programming error (RuntimeError) is neither OSError nor
        # UnicodeError and must not be swallowed by a future over-broad
        # `except Exception`. Mirrors the verify-side propagation guard.
        with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": "pw"}):
            with mock.patch.object(sys, "argv", ["permit-sign", *self._argv()]):
                with mock.patch.object(
                    permit_sign.subprocess, "run", side_effect=RuntimeError("boom")
                ):
                    with self.assertRaises(RuntimeError):
                        permit_sign.main()


if __name__ == "__main__":
    unittest.main()
