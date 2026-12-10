from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = repo_root()
sys.path.insert(0, str(REPO / "scripts"))

import agent_key_check  # noqa: E402

PUBLIC_KEY = b"-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n"
SIGNATURE = base64.b64encode(b"signature-bytes").decode("ascii")


class AgentKeyCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.public_key = self.root / "kilo.pub"
        self.public_key.write_bytes(PUBLIC_KEY)
        self.payload = self.root / "payload.txt"
        self.payload.write_text("change-harness-key-check-v1", encoding="utf-8")
        self.signature = self.root / "signature.b64"
        self.signature.write_text(SIGNATURE, encoding="utf-8")

    def test_key_id_is_sha256_of_key_bytes(self) -> None:
        self.assertEqual(agent_key_check.key_id(self.public_key), hashlib.sha256(PUBLIC_KEY).hexdigest())

    def test_key_id_rejects_private_material(self) -> None:
        leak = self.root / "leak.pub"
        leak.write_text("-----BEGIN PRIVATE KEY-----\nAAAA\n", encoding="utf-8")
        with self.assertRaises(agent_key_check.KeyCheckError):
            agent_key_check.key_id(leak)

    def test_signature_must_be_base64(self) -> None:
        bad = self.root / "bad.b64"
        bad.write_text("not base64!!", encoding="utf-8")
        with self.assertRaises(agent_key_check.KeyCheckError):
            agent_key_check.load_signature(bad)

    def test_verify_accepts_a_good_signature(self) -> None:
        calls: list[list[str]] = []

        def runner(argv, **kwargs):
            calls.append(argv)
            return SimpleNamespace(returncode=0)

        verified = agent_key_check.verify(
            public_key=self.public_key,
            payload=self.payload,
            signature=self.signature,
            cosign="cosign.exe",
            runner=runner,
        )
        self.assertTrue(verified)
        self.assertIn("verify-blob", calls[0])
        self.assertEqual(calls[0][0], "cosign.exe")

    def test_verify_rejects_a_bad_signature(self) -> None:
        verified = agent_key_check.verify(
            public_key=self.public_key,
            payload=self.payload,
            signature=self.signature,
            runner=lambda argv, **kwargs: SimpleNamespace(returncode=1),
        )
        self.assertFalse(verified)

    def test_cli_reports_missing_payload_as_exit_2(self) -> None:
        code = agent_key_check.main(
            [
                "--public-key",
                str(self.public_key),
                "--payload",
                str(self.root / "missing.txt"),
                "--signature",
                str(self.signature),
            ]
        )
        self.assertEqual(code, 2)

    def test_cli_prints_key_id_and_exit_1_when_unverified(self) -> None:
        original = agent_key_check.verify
        agent_key_check.verify = lambda **kwargs: False
        try:
            code = agent_key_check.main(
                [
                    "--public-key",
                    str(self.public_key),
                    "--payload",
                    str(self.payload),
                    "--signature",
                    str(self.signature),
                ]
            )
        finally:
            agent_key_check.verify = original
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
