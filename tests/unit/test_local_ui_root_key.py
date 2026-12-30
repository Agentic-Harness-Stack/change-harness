"""Tests for the local UI root key custody and seat registry signing flow."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from change_harness.local_ui import reviewer_keys as root_key_setup

PASSPHRASE = "root-key-test-passphrase-123456"
COSIGN = shutil.which("cosign")


@unittest.skipUnless(COSIGN, "cosign is required for local root key tests")
class RootKeySetupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        self.state = Path(self.temp.name) / "state"
        (self.root / "root" / "reviewer-pubkeys").mkdir(parents=True)
        (self.root / "keys").mkdir()
        prefix = Path(self.temp.name) / "anchor"
        env = dict(os.environ)
        env["COSIGN_PASSWORD"] = PASSPHRASE
        subprocess.run(
            [COSIGN, "generate-key-pair", "--output-key-prefix", str(prefix)],
            check=True,
            capture_output=True,
            env=env,
        )
        self.anchor_key = Path(str(prefix) + ".key").read_bytes()
        public_pem = Path(str(prefix) + ".pub").read_text(encoding="utf-8")
        (self.root / "root" / "trustees.public.pem").write_text(public_pem, encoding="utf-8")
        fingerprint = root_key_setup._pem_fingerprint(public_pem)
        (self.root / "root" / "trustees.yaml").write_text(
            "schema: change-harness/root-trustees/v0.1\n"
            "mode: solo\n"
            "threshold: 1\n"
            "trustees:\n"
            "  - id: ralf003\n"
            "    key_id: root-2026-01\n"
            "    public_key_file: root/trustees.public.pem\n"
            f'    fingerprint: "{fingerprint}"\n',
            encoding="utf-8",
        )
        agent = "kilo-cloud-primary"
        key_bytes = public_pem.encode("utf-8")
        (self.root / "root" / "reviewer-pubkeys" / f"{agent}.pub").write_bytes(key_bytes)
        key_id = hashlib.sha256(key_bytes).hexdigest()
        (self.root / "root" / "seat-roster.json").write_text(
            json.dumps(
                {
                    agent: {
                        "seat": "primary_reviewer",
                        "principal": f"agent:{agent}",
                        "vendor": "vendor-a",
                        "model_family": "model-a",
                        "framework": "framework-a",
                        "context": "context-a",
                    }
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        (self.root / "root" / "seat-registry.json").write_text(
            json.dumps(
                {
                    "schema": "change-harness/seat-registry/v0.1",
                    "version": 1,
                    "epoch": 0,
                    "description": "candidate",
                    "bindings": [
                        {
                            "seat": "primary_reviewer",
                            "principal": f"agent:{agent}",
                            "vendor": "vendor-a",
                            "model_family": "model-a",
                            "framework": "framework-a",
                            "context": "context-a",
                            "key_id": key_id,
                        }
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    def test_generate_import_and_sign_registry_flow(self) -> None:
        generated = root_key_setup.generate_key(
            self.root,
            self.state,
            passphrase=PASSPHRASE,
        )
        self.assertTrue(generated["ok"])
        self.assertFalse(generated["local_key"]["matches_anchor"])
        self.assertTrue(generated["warning"])
        self.assertFalse(generated["can_sign"])

        with self.assertRaises(root_key_setup.RootKeyError) as exists:
            root_key_setup.generate_key(self.root, self.state, passphrase=PASSPHRASE)
        self.assertEqual(exists.exception.code, "root_key.local_key_exists")

        imported = root_key_setup.import_key(
            self.root,
            self.state,
            key_text=self.anchor_key.decode("utf-8"),
            passphrase=PASSPHRASE,
            replace=True,
        )
        self.assertTrue(imported["ok"])
        self.assertTrue(imported["local_key"]["matches_anchor"])
        self.assertTrue(imported["can_sign"])

        signed = root_key_setup.sign_registry(
            self.root,
            self.state,
            passphrase=PASSPHRASE,
            required_seats=2,
        )
        self.assertTrue(signed["ok"])
        self.assertTrue(signed["signed"]["verified"])
        self.assertTrue(signed["artifacts"]["seat_registry_signed"])
        self.assertTrue(signed["artifacts"]["bundle_present"])
        self.assertTrue(signed["artifacts"]["quorum_policy_present"])
        self.assertTrue((self.root / "root" / "seat-registry.json.bundle").is_file())
        policy = json.loads((self.root / "root" / "quorum-policy.json").read_text())
        self.assertEqual(policy["required_seats"], 2)
        self.assertEqual(len(signed["signed"]["keys"]), 1)

    def test_generate_can_explicitly_replace_anchor_and_resign_trust_policy(self) -> None:
        anchor = root_key_setup._read_anchor(self.root)
        self.assertIsNotNone(anchor)
        public_path = self.root / "root" / "trustees.public.pem"
        old_digest = "sha256:" + hashlib.sha256(public_path.read_bytes()).hexdigest()
        (self.root / "root" / "trust-policy.json").write_text(
            json.dumps(
                {
                    "schema": "change-harness/trust-policy/v0.1",
                    "root_fingerprint": anchor["fingerprint"],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        (self.root / "root" / "gates.lock").write_text(
            "schema: change-harness/gates-lock/v0.1\n"
            "root:\n"
            f'  fingerprint: "{anchor["fingerprint"]}"\n'
            f"  public_key_digest: {old_digest}\n"
            "schemas:\n"
            f"  public-key: {old_digest}\n",
            encoding="utf-8",
        )
        rotated = root_key_setup.generate_key(
            self.root,
            self.state,
            passphrase=PASSPHRASE,
            replace_anchor=True,
            sign_registry_after=True,
        )
        self.assertTrue(rotated["ok"])
        self.assertTrue(rotated["rotated_anchor"])
        self.assertTrue(rotated["signed"]["verified"])
        self.assertTrue(rotated["local_key"]["matches_anchor"])
        self.assertTrue(rotated["can_sign"])
        new_fingerprint = rotated["anchor"]["fingerprint"]
        self.assertNotEqual(new_fingerprint, anchor["fingerprint"])
        policy = json.loads((self.root / "root" / "trust-policy.json").read_text(encoding="utf-8"))
        self.assertEqual(policy["root_fingerprint"], new_fingerprint)
        self.assertTrue((self.root / "root" / "trust-policy.bundle").is_file())
        gates_text = (self.root / "root" / "gates.lock").read_text(encoding="utf-8")
        self.assertIn(new_fingerprint, gates_text)
        new_digest = "sha256:" + hashlib.sha256(public_path.read_bytes()).hexdigest()
        self.assertIn(new_digest, gates_text)
        from change_harness.verification.signature import CosignVerifier, public_key_digest

        verifier = CosignVerifier(public_path, COSIGN, public_key_digest(public_path))
        verification = verifier.verify(
            self.root / "root" / "trust-policy.json",
            self.root / "root" / "trust-policy.bundle",
        )
        self.assertTrue(verification.ok, verification.detail)

    def test_import_rejects_a_key_that_does_not_match_the_anchor(self) -> None:
        other_prefix = Path(self.temp.name) / "other"
        env = dict(os.environ)
        env["COSIGN_PASSWORD"] = PASSPHRASE
        subprocess.run(
            [COSIGN, "generate-key-pair", "--output-key-prefix", str(other_prefix)],
            check=True,
            capture_output=True,
            env=env,
        )
        other_key = Path(str(other_prefix) + ".key").read_text(encoding="utf-8")
        with self.assertRaises(root_key_setup.RootKeyError) as raised:
            root_key_setup.import_key(
                self.root,
                self.state,
                key_text=other_key,
                passphrase=PASSPHRASE,
            )
        self.assertEqual(raised.exception.code, "root_key.anchor_mismatch")


if __name__ == "__main__":
    unittest.main()
