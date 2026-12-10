"""The cosign invocation contract, checked without running cosign.

cosign v3 rejects --output-signature without a bundle, which is how the first
version of this tool silently failed to sign. These tests pin the argument shape
and the bundle parsing so a regression is caught in CI rather than during an
offline ceremony.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = repo_root()
sys.path.insert(0, str(REPO / "scripts"))

import root_sign_registry  # noqa: E402

SIGNATURE = "c2lnbmF0dXJl"


class CosignContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.key = Path("/offline/cosign-root.key")

    def bundle_runner(self, bundle: object, *, returncode: int = 0):
        calls: list[list[str]] = []

        def run(argv, **kwargs):
            calls.append(list(argv))
            destination = Path(argv[argv.index("--bundle") + 1])
            destination.write_text(
                json.dumps(bundle) if bundle is not None else "not a bundle",
                encoding="utf-8",
            )
            return SimpleNamespace(returncode=returncode, stderr="boom")

        return run, calls

    def test_signing_uses_a_bundle_and_not_output_signature(self) -> None:
        run, calls = self.bundle_runner({"messageSignature": {"signature": SIGNATURE}})
        signer = root_sign_registry.cosign_signer("cosign.exe", self.key, runner=run)
        self.assertEqual(signer(b"payload"), SIGNATURE)
        argv = calls[0]
        self.assertIn("--bundle", argv)
        self.assertNotIn("--output-signature", argv)
        self.assertEqual(argv[0], "cosign.exe")
        self.assertEqual(argv[1], "sign-blob")
        self.assertIn(str(self.key), argv)

    def test_missing_bundle_file_is_an_error(self) -> None:
        def run(argv, **kwargs):
            return SimpleNamespace(returncode=0, stderr="")

        signer = root_sign_registry.cosign_signer("cosign", self.key, runner=run)
        with self.assertRaises(root_sign_registry.SignError):
            signer(b"payload")

    def test_bundle_without_signature_is_an_error(self) -> None:
        run, _ = self.bundle_runner({"messageSignature": {}})
        signer = root_sign_registry.cosign_signer("cosign", self.key, runner=run)
        with self.assertRaises(root_sign_registry.SignError):
            signer(b"payload")

    def test_non_zero_exit_is_an_error(self) -> None:
        run, _ = self.bundle_runner(
            {"messageSignature": {"signature": SIGNATURE}}, returncode=1
        )
        signer = root_sign_registry.cosign_signer("cosign", self.key, runner=run)
        with self.assertRaises(root_sign_registry.SignError):
            signer(b"payload")


if __name__ == "__main__":
    unittest.main()
