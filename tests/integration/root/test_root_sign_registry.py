from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
SCRIPT = REPO / "scripts" / "root_sign_registry.py"
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))

from change_harness.custody import registry as registry_mod  # noqa: E402


def load_module():
    spec = importlib.util.spec_from_file_location("root_sign_registry_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def unsigned_registry() -> dict:
    return {
        "schema": "change-harness/seat-registry/v0.1",
        "version": 1,
        "epoch": 1,
        "bindings": [
            {
                "seat": "primary_reviewer",
                "principal": "agent:alpha",
                "vendor": "vendor-a",
                "model_family": "model-a",
                "framework": "framework-a",
                "context": "ctx-a",
                "key_id": "a" * 64,
            }
        ],
    }


def identity_signer(payload: bytes) -> str:
    return base64.b64encode(payload).decode("ascii")


def identity_verifier(payload: bytes, signature: str) -> bool:
    return signature == base64.b64encode(payload).decode("ascii")


class RootSignRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_attached_signature_verifies(self) -> None:
        signed = registry_mod.sign_registry(
            unsigned_registry(), key_id="root-key", signer=identity_signer
        )
        loaded = registry_mod.verify_registry(signed, identity_verifier)
        self.assertEqual(loaded.signature_key_id, "root-key")
        self.assertEqual(loaded.version, 1)

    def test_unsigned_registry_fails_verification(self) -> None:
        with self.assertRaises(registry_mod.SeatRegistryError):
            registry_mod.verify_registry(unsigned_registry(), identity_verifier)

    def test_empty_signature_is_rejected(self) -> None:
        with self.assertRaises(Exception):
            registry_mod.sign_registry(
                unsigned_registry(), key_id="root-key", signer=lambda payload: ""
            )

    def test_signature_does_not_change_the_registry_digest(self) -> None:
        import root_registry

        before = root_registry.registry_digest(unsigned_registry())
        signed = registry_mod.sign_registry(
            unsigned_registry(), key_id="root-key", signer=identity_signer
        )
        self.assertEqual(root_registry.registry_digest(signed), before)

    def test_cli_verify_rejects_an_unsigned_registry(self) -> None:
        path = self.root / "seat-registry.json"
        path.write_text(json.dumps(unsigned_registry()), encoding="utf-8")
        public_key = self.root / "root.pem"
        public_key.write_text("-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n", encoding="utf-8")
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--registry",
                str(path),
                "--verify",
                "--public-key",
                str(public_key),
                "--cosign",
                "cosign-not-installed",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 1)
        self.assertIn("signature", completed.stdout.lower())

    def test_cli_requires_sign_arguments(self) -> None:
        path = self.root / "seat-registry.json"
        path.write_text(json.dumps(unsigned_registry()), encoding="utf-8")
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "--registry", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 2)


if __name__ == "__main__":
    unittest.main()
