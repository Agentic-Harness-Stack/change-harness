"""Read-only quorum configuration diagnostics."""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from change_harness.local_ui import quorum_config
import importlib
from change_harness.custody import registry as seat_registry

cli_main = importlib.import_module("change_harness.cli.main")

ROOT_PUBLIC_KEY = "-----BEGIN PUBLIC KEY-----\nZmFrZQ==\n-----END PUBLIC KEY-----\n"


def _binding(seat, key_id, vendor, model, framework, context):
    return {
        "seat": seat,
        "principal": f"agent:{seat}",
        "vendor": vendor,
        "model_family": model,
        "framework": framework,
        "context": context,
        "key_id": key_id,
    }


class QuorumConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        (self.root / "root").mkdir(parents=True)
        (self.root / "keys").mkdir()
        document = {
            "schema": "change-harness/seat-registry/v0.1",
            "version": 1,
            "epoch": 0,
            "bindings": [
                _binding("primary_reviewer", "primary-key", "kilo", "deepseek", "framework-a", "context-a"),
                _binding("adversarial_reviewer", "adversarial-key", "workbuddy", "codebuddy", "framework-b", "context-b"),
            ],
        }
        signed = seat_registry.sign_registry(
            document, key_id="root-key", signer=lambda _payload: "fake-signature"
        )
        (self.root / "root/seat-registry.json").write_text(json.dumps(signed), encoding="utf-8")
        (self.root / "root/seat-registry.json.bundle").write_text("{}", encoding="utf-8")
        (self.root / "root/trustees.public.pem").write_text(ROOT_PUBLIC_KEY, encoding="utf-8")
        (self.root / "root/quorum-policy.json").write_text(
            json.dumps({"required_seats": 2}), encoding="utf-8"
        )
        for key_id in ("primary-key", "adversarial-key"):
            (self.root / "keys" / f"{key_id}.pub").write_text(
                "-----BEGIN PUBLIC KEY-----\nfake\n-----END PUBLIC KEY-----\n",
                encoding="utf-8",
            )
        self.fake_cosign = Path(self.tmp.name) / "cosign"
        self.fake_cosign.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        self.fake_cosign.chmod(0o755)
        self.vars = {
            "CHANGE_HARNESS_SEAT_REGISTRY": "root/seat-registry.json",
            "CHANGE_HARNESS_SEAT_REGISTRY_BUNDLE": "root/seat-registry.json.bundle",
            "CHANGE_HARNESS_SEAT_REGISTRY_PUBLIC_KEY": "root/trustees.public.pem",
            "CHANGE_HARNESS_QUORUM_POLICY": "root/quorum-policy.json",
            "CHANGE_HARNESS_ATTESTATION_KEYS_DIR": "keys",
            "CHANGE_HARNESS_REQUIRED_SEATS": "2",
        }

    def inspect(self, variables=None, **kwargs):
        return quorum_config.inspect_quorum_config(
            self.root,
            self.vars if variables is None else variables,
            cosign=str(self.fake_cosign),
            **kwargs,
        )

    def test_complete_configuration_passes_without_static_attestations(self):
        document = self.inspect()
        self.assertTrue(document["ok"], document)
        checks = {item["name"]: item for item in document["checks"]}
        self.assertEqual(checks["registry-signature"]["status"], "pass")
        self.assertEqual(checks["seat-policy-match"]["status"], "pass")
        self.assertEqual(checks["path:CHANGE_HARNESS_ATTESTATIONS"]["status"], "pass")
        self.assertEqual(document["variables"]["CHANGE_HARNESS_ATTESTATIONS"]["status"], "derived")
        self.assertEqual(document["next_actions"], [])

    def test_missing_variables_and_files_report_actionable_next_steps(self):
        document = self.inspect({})
        self.assertFalse(document["ok"])
        self.assertIn("CHANGE_HARNESS_SEAT_REGISTRY", document["variables"])
        self.assertEqual(document["variables"]["CHANGE_HARNESS_SEAT_REGISTRY"]["status"], "missing")
        self.assertTrue(document["next_actions"])
        self.assertTrue(any("set repository variable CHANGE_HARNESS_SEAT_REGISTRY" in item for item in document["next_actions"]))
        shutil.rmtree(self.root / "keys")
        document = self.inspect()
        self.assertFalse(document["ok"])
        self.assertIn("attestation public keys directory is unavailable", json.dumps(document))

    def test_registry_signature_failure_and_key_mismatch_fail_closed(self):
        failing = Path(self.tmp.name) / "cosign-fail"
        failing.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        failing.chmod(0o755)
        document = quorum_config.inspect_quorum_config(
            self.root, self.vars, cosign=str(failing)
        )
        self.assertFalse(document["ok"])
        check = {item["name"]: item for item in document["checks"]}["registry-signature"]
        self.assertEqual(check["status"], "fail")
        (self.root / "keys" / "adversarial-key.pub").unlink()
        document = self.inspect()
        self.assertFalse(document["ok"])
        self.assertIn("missing public keys: adversarial-key.pub", json.dumps(document))

    def test_quorum_policy_mismatch_and_unknown_field_fail(self):
        (self.root / "root/quorum-policy.json").write_text(
            json.dumps({"required_seats": 3, "require_distinct_vendor": True}),
            encoding="utf-8",
        )
        document = self.inspect()
        self.assertFalse(document["ok"])
        self.assertIn("does not match policy required_seats=3", json.dumps(document))
        (self.root / "root/quorum-policy.json").write_text(
            json.dumps({"required_seats": 2, "bogus": True}), encoding="utf-8"
        )
        document = self.inspect()
        self.assertFalse(document["ok"])
        self.assertIn("unknown fields: bogus", json.dumps(document))

    def test_private_key_material_and_path_escape_fail(self):
        (self.root / "keys/private.pem").write_text("-----BEGIN PRIVATE KEY-----\n", encoding="utf-8")
        document = self.inspect()
        self.assertFalse(document["ok"])
        self.assertIn("unexpected/non-public files", json.dumps(document))
        (self.root / "keys/private.pem").unlink()
        bad = dict(self.vars, CHANGE_HARNESS_SEAT_REGISTRY="../outside.json")
        document = self.inspect(bad)
        self.assertFalse(document["ok"])
        self.assertIn("path escapes the repository root", json.dumps(document))

    def test_static_attestations_path_is_checked_when_configured(self):
        extra = dict(self.vars, CHANGE_HARNESS_ATTESTATIONS="root/attestations.json")
        document = self.inspect(extra)
        self.assertFalse(document["ok"])
        self.assertIn("configured static attestations file missing", json.dumps(document))
        (self.root / "root/attestations.json").write_text("[]", encoding="utf-8")
        document = self.inspect(extra)
        self.assertTrue(document["ok"], document)

    def test_cli_quorum_check_json_and_var_flags(self):
        argv = ["quorum", "check", "--root", str(self.root), "--json", "--skip-signature-check"]
        for name, value in self.vars.items():
            argv += ["--var", f"{name}={value}"]
        output = io.StringIO()
        with redirect_stdout(output):
            code = cli_main.main(argv)
        self.assertEqual(code, 0)
        document = json.loads(output.getvalue())
        self.assertTrue(document["ok"])
        self.assertEqual(document["schema"], quorum_config.SCHEMA)

    def test_human_rendering(self):
        text = quorum_config.render_human(self.inspect({}))
        self.assertIn("quorum config: BLOCKED", text)
        self.assertIn("next actions:", text)


if __name__ == "__main__":
    unittest.main()
