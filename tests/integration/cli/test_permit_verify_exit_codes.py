"""Exit-code contract for ``permit_verify.py``: unusable input is exit 2.

``permit_verify.py`` used to let an error escape while printing the key
digest. A missing public-key file produced a traceback and exit 1 with no
JSON; a cosign whose stderr was not valid UTF-8 did the same from deep inside
``subprocess.run``. Exit 1 already means "the signature, payload, or digest is
wrong" (``docs/operations/r1/r1-root-agent.md``), so an operator could not tell
a broken environment from a forged permit.

These tests execute the real ``CosignVerifier`` against real temporary files.
A fake ``cosign`` executable makes ``available()`` true without ever running
it in the key-binding cases; the decoding case runs it deliberately and never
reaches cosign's verdict.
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


permit_verify = _load_private(
    "_ch_permit_verify_exit_codes", _REPO / "scripts" / "permit_verify.py"
)

_WRONG_DIGEST = "sha256:" + "0" * 64


class PermitVerifyExitCodeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.permit = self.root / "permit.json"
        self.public_key = self.root / "cosign.pub"
        self.bundle = self.root / "permit.sig"
        self.fake_cosign = self.root / "cosign"
        self.permit.write_text("{}", encoding="utf-8")
        self.bundle.write_text("not a bundle", encoding="utf-8")
        self.fake_cosign.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        self.fake_cosign.chmod(0o755)

    def _argv(self, *, cosign: str | None = None, digest: str = _WRONG_DIGEST):
        argv = [
            "--permit",
            str(self.permit),
            "--public-key",
            str(self.public_key),
            "--public-key-digest",
            digest,
            "--bundle",
            str(self.bundle),
        ]
        if cosign is not None:
            argv.extend(["--cosign", cosign])
        return argv

    def _matching_digest(self) -> str:
        return permit_verify.public_key_digest(self.public_key)

    def _invoke(self, argv: list[str]):
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["permit-verify", *argv]):
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = permit_verify.main()
        return rc, out_buf.getvalue(), err_buf.getvalue()

    def test_unavailable_cosign_is_exit_two_with_json(self) -> None:
        # The key and its digest are valid, so the only failing precondition
        # is the missing binary. This isolates the availability branch from
        # the missing-key branch below.
        self.public_key.write_bytes(b"fake public key\n")
        rc, out, err = self._invoke(
            self._argv(cosign=str(self.root / "absent-cosign"), digest=self._matching_digest())
        )
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        payload = json.loads(err)
        self.assertFalse(payload["ok"])
        self.assertIn("cosign is not available", payload["error"])

    def test_missing_public_key_is_exit_two_not_a_traceback(self) -> None:
        # public_key was never created. The verifier reports a negative result,
        # then the digest read raises; that must be classified as an input
        # error, not escape as a traceback with exit 1.
        rc, out, err = self._invoke(self._argv(cosign=str(self.fake_cosign)))
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        payload = json.loads(err)
        self.assertFalse(payload["ok"])
        self.assertIn("verification could not run", payload["error"])
        self.assertNotIn("Traceback", err)

    def test_undecodable_cosign_output_is_exit_two(self) -> None:
        # subprocess.run decodes stderr as UTF-8. A cosign that emits a raw
        # 0xff raises UnicodeDecodeError, which is not an OSError; it used to
        # escape as a traceback with exit 1.
        self.public_key.write_bytes(b"fake public key\n")
        noisy = self.root / "noisy-cosign"
        noisy.write_bytes(b"#!/bin/sh\nprintf '\\377' >&2\nexit 1\n")
        noisy.chmod(0o755)
        rc, out, err = self._invoke(self._argv(cosign=str(noisy), digest=self._matching_digest()))
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        payload = json.loads(err)
        self.assertFalse(payload["ok"])
        self.assertIn("verification could not run", payload["error"])
        self.assertNotIn("Traceback", err)

    def test_wrong_digest_stays_exit_one(self) -> None:
        # A present key with the wrong trusted digest is a verdict ("digest is
        # wrong"), not a tooling failure, so it keeps exit 1 and stdout JSON.
        self.public_key.write_bytes(b"fake public key\n")
        rc, out, err = self._invoke(self._argv(cosign=str(self.fake_cosign)))
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertIn("does not match the trusted digest", payload["detail"])

    def test_fake_cosign_is_executable_so_available_is_true(self) -> None:
        # Guards the premise of the tests above: they stop at the key check or
        # the decoder, not because cosign is considered unavailable.
        self.assertTrue(os.access(self.fake_cosign, os.X_OK))
        verifier = permit_verify.CosignVerifier(self.public_key, str(self.fake_cosign), _WRONG_DIGEST)
        self.assertTrue(verifier.available())


if __name__ == "__main__":
    unittest.main()
