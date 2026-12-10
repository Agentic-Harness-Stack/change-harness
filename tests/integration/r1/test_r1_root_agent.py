"""Ephemeral R1 root/agent tooling: key generation and end-to-end proof.

These tests never use a production key and never write key material into the
repository. They need Node.js because the ephemeral key pair is a real
ECDSA P-256 pair and signing/verification use Node's crypto. Tests are skipped
when Node.js is not installed, matching the repository's other JS-backed tests.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = repo_root()
TOOLS = REPO / "scripts" / "ops" / "r1"
for entry in (str(REPO / "src"), str(REPO / "scripts"), str(TOOLS)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import agent_keygen  # noqa: E402
import node_keys  # noqa: E402
import r1_e2e  # noqa: E402
import sign_registry  # noqa: E402
from change_harness.custody import registry as registry_mod  # noqa: E402

NODE = shutil.which("node")
PASSWORD = "test-password-" + "x" * 24
requires_node = unittest.skipUnless(NODE, "node is required for ephemeral key tests")


def pem_der(text: str) -> bytes:
    body = "".join(line for line in text.splitlines() if not line.startswith("-----"))
    return base64.b64decode(body)


class AgentKeygenTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.out = self.tmp / "keys"

    @requires_node
    def test_generates_encrypted_cosign_compatible_keypairs(self) -> None:
        infos = agent_keygen.generate_keypairs(
            self.out,
            ["kilo", "workbuddy"],
            password=PASSWORD,
            backend="node",
            node=NODE,
        )

        self.assertEqual([info["agent"] for info in infos], ["kilo", "workbuddy"])
        for info in infos:
            key = Path(info["private_key"])
            pub = Path(info["public_key"])
            self.assertTrue(key.is_file())
            self.assertTrue(pub.is_file())
            key_text = key.read_text(encoding="utf-8")
            pub_text = pub.read_text(encoding="utf-8")
            self.assertIn("ENCRYPTED PRIVATE KEY", key_text)
            self.assertTrue(pub_text.startswith("-----BEGIN PUBLIC KEY-----"))
            self.assertEqual(pem_der(pub_text)[0], 0x30)
            self.assertEqual(
                info["key_id"],
                hashlib.sha256(pub.read_bytes()).hexdigest(),
            )
            self.assertNotIn(PASSWORD, json.dumps(info))
            if os.name != "nt":
                self.assertEqual(key.stat().st_mode & 0o777, 0o600)
                self.assertEqual(pub.stat().st_mode & 0o777, 0o644)

    def test_refuses_key_output_inside_repository(self) -> None:
        target = REPO / "ephemeral-keys-should-not-exist"
        with self.assertRaises(agent_keygen.KeygenError):
            agent_keygen.generate_keypairs(
                target,
                ["kilo"],
                password=PASSWORD,
                backend="node",
                node=NODE or "node",
            )
        self.assertFalse(target.exists())

    @requires_node
    def test_refuses_short_password_and_existing_keys(self) -> None:
        with self.assertRaises(node_keys.NodeKeyError):
            agent_keygen.generate_keypairs(
                self.out,
                ["kilo"],
                password="too-short",
                backend="node",
                node=NODE,
            )
        self.assertFalse(self.out.exists())

        agent_keygen.generate_keypairs(
            self.out,
            ["kilo"],
            password=PASSWORD,
            backend="node",
            node=NODE,
        )
        with self.assertRaises(agent_keygen.KeygenError):
            agent_keygen.generate_keypairs(
                self.out,
                ["kilo"],
                password=PASSWORD,
                backend="node",
                node=NODE,
            )

    @requires_node
    def test_cli_reads_password_from_env_and_never_prints_it(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.dict(
            os.environ, {agent_keygen.DEFAULT_PASSWORD_ENV: PASSWORD}, clear=False
        ):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = agent_keygen.main(
                    [
                        "--out-dir",
                        str(self.out),
                        "--agent",
                        "kilo",
                        "--backend",
                        "node",
                        "--node",
                        NODE,
                    ]
                )
        self.assertEqual(code, 0, stderr.getvalue())
        summary = json.loads(stdout.getvalue())
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["keys"][0]["agent"], "kilo")
        self.assertNotIn(PASSWORD, stdout.getvalue() + stderr.getvalue())

    @requires_node
    def test_cli_reads_password_from_file(self) -> None:
        password_file = self.tmp / "password.txt"
        password_file.write_text(PASSWORD + "\n", encoding="utf-8")
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = agent_keygen.main(
                [
                    "--out-dir",
                    str(self.out),
                    "--agent",
                    "kilo",
                    "--password-file",
                    str(password_file),
                    "--backend",
                    "node",
                    "--node",
                    NODE,
                ]
            )
        self.assertEqual(code, 0)
        self.assertNotIn(PASSWORD, stdout.getvalue())

    def test_cli_reports_a_missing_password_source(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = agent_keygen.main(
                    ["--out-dir", str(self.out), "--agent", "kilo"]
                )
        self.assertEqual(code, 2)
        self.assertIn(agent_keygen.DEFAULT_PASSWORD_ENV, stderr.getvalue())

    def test_cli_refuses_a_password_file_inside_the_repository(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = agent_keygen.main(
                [
                    "--out-dir",
                    str(self.out),
                    "--agent",
                    "kilo",
                    "--password-file",
                    str(REPO / "README.md"),
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("outside the repository", stderr.getvalue())
        self.assertFalse(self.out.exists())

    @requires_node
    def test_node_signer_roundtrips_and_rejects_tamper_or_wrong_key(self) -> None:
        infos = agent_keygen.generate_keypairs(
            self.out,
            ["kilo", "workbuddy"],
            password=PASSWORD,
            backend="node",
            node=NODE,
        )
        kilo, workbuddy = infos
        signer = node_keys.NodeSigner(
            Path(kilo["private_key"]),
            Path(kilo["public_key"]),
            PASSWORD,
            node=NODE,
        )
        payload = b"canonical-registry-or-dsse-pae-bytes"
        signature = signer.sign_bytes(payload)

        self.assertTrue(
            node_keys.verify_signature(
                Path(kilo["public_key"]), payload, signature, node=NODE
            )
        )
        self.assertFalse(
            node_keys.verify_signature(
                Path(kilo["public_key"]), payload + b"x", signature, node=NODE
            )
        )
        self.assertFalse(
            node_keys.verify_signature(
                Path(workbuddy["public_key"]), payload, signature, node=NODE
            )
        )
        self.assertEqual(signer.key_id, kilo["key_id"])
        self.assertNotIn(PASSWORD, repr(signer))


class SignRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    @requires_node
    def test_signs_and_verifies_a_candidate_registry(self) -> None:
        keys = self.tmp / "keys"
        info = agent_keygen.generate_keypairs(
            keys, ["root"], password=PASSWORD, backend="node", node=NODE
        )[0]
        signer = node_keys.NodeSigner(
            Path(info["private_key"]), Path(info["public_key"]), PASSWORD, node=NODE
        )
        document = {
            "schema": registry_mod.SEAT_REGISTRY_SCHEMA,
            "version": 1,
            "epoch": 1,
            "bindings": [
                {
                    "seat": "reviewer-1",
                    "principal": "agent:kilo",
                    "vendor": "vendor-a",
                    "model_family": "model-a",
                    "framework": "framework-a",
                    "context": "ctx-a",
                    "key_id": info["key_id"],
                }
            ],
        }

        signed = sign_registry.sign_document(
            document, signer=signer.sign_bytes, key_id=signer.key_id
        )
        loaded = sign_registry.verify_document(signed, signer.verifier())
        self.assertTrue(loaded.signature_verified)
        self.assertEqual(loaded.signature_key_id, signer.key_id)
        self.assertEqual(loaded.version, 1)
        self.assertEqual(loaded.epoch, 1)

        tampered = json.loads(json.dumps(signed))
        tampered["bindings"][0]["vendor"] = "vendor-evil"
        with self.assertRaises(registry_mod.SeatRegistryError):
            sign_registry.verify_document(tampered, signer.verifier())


class R1EndToEndTests(unittest.TestCase):
    @requires_node
    def test_ephemeral_run_accepts_a_valid_quorum_and_rejects_each_negative(self) -> None:
        report = r1_e2e.run_ephemeral(node=NODE)

        self.assertTrue(report["ok"], json.dumps(report, indent=2))
        positive = report["positive"]
        self.assertTrue(positive["ok"])
        self.assertEqual(
            sorted(positive["accepted_principals"]),
            ["agent:kilo", "agent:workbuddy"],
        )
        self.assertEqual(positive["required_seats"], 2)
        self.assertEqual(positive["missing_seats"], 0)
        self.assertTrue(positive["registry_signature_verified"])
        self.assertEqual(positive["attestation_keys"], "per-agent")
        self.assertEqual(positive["rejections"], [])
        self.assertTrue(positive["authority_set_hash"].startswith("sha256:"))

        expected = {
            "wrong_key_id": "INVALID_SIGNATURE",
            "same_seat": "DUPLICATE_SEAT",
            "stale_head": "SUBJECT_MISMATCH",
            "duplicate_principal": "DUPLICATE_PRINCIPAL",
        }
        cases = {case["name"]: case for case in report["negative"]}
        self.assertEqual(set(cases), set(expected) | {"unsigned_registry"})
        for name, code in expected.items():
            with self.subTest(case=name):
                self.assertTrue(cases[name]["rejected"], cases[name])
                self.assertIn(code, cases[name]["codes"], cases[name])
        self.assertTrue(cases["unsigned_registry"]["rejected"])
        self.assertIn("signature", cases["unsigned_registry"]["error"].lower())

        self.assertTrue(report["cleaned"])
        self.assertFalse(Path(report["workdir"]).exists())
        self.assertFalse(report["private_material_in_registry"])
        self.assertFalse(report["private_material_in_attestations"])

    @requires_node
    def test_explicit_workdir_keeps_artifacts_without_private_material(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            report = r1_e2e.run_e2e(workdir, node=NODE)

            self.assertTrue(report["ok"], json.dumps(report, indent=2))
            registry_text = (workdir / "seat-registry.json").read_text(encoding="utf-8")
            attestations_text = (workdir / "attestations.json").read_text(
                encoding="utf-8"
            )
            for text in (registry_text, attestations_text):
                self.assertNotIn("PRIVATE", text.upper())
                self.assertNotIn("-----BEGIN", text)

            root_public = workdir / "keys" / "root" / "root.pub"
            root_key_id = hashlib.sha256(root_public.read_bytes()).hexdigest()
            loaded = registry_mod.verify_registry(
                json.loads(registry_text),
                node_keys.verifier_for(root_public, node=NODE),
                known_key_ids={root_key_id},
            )
            self.assertTrue(loaded.signature_verified)
            self.assertEqual(loaded.signature_key_id, root_key_id)

            private_keys = sorted(workdir.rglob("*.key"))
            self.assertEqual(len(private_keys), 3)
            for path in private_keys:
                self.assertIn(
                    "ENCRYPTED PRIVATE KEY", path.read_text(encoding="utf-8")
                )


if __name__ == "__main__":
    unittest.main()