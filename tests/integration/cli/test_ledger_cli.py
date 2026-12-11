"""CLI coverage for signed ledger checkpoints.

These tests exercise the operator path, not just the ledger class: a
passphrase-encrypted key is loaded from the environment, a checkpoint is
written, and a separate verification process reads only public trust anchors.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from change_harness import admission_cli
from change_harness.cli.main import main
from change_harness.evidence.canonical import canonical_bytes
from change_harness.root.root_custody import (
    HAVE_NACL,
    EncryptedFileStore,
    generate_root_key,
    sign_payload,
)
from change_harness.verification.ledger import LocalLedger

NOW = datetime(2026, 11, 22, tzinfo=UTC)
PASSPHRASE_ENV = "CHANGE_HARNESS_LEDGER_PASSPHRASE"
PASSPHRASE = "correct horse battery staple"


def make_permit() -> dict:
    return {
        "schema": "change-harness/merge-permit/v0.1",
        "permit_id": "permit-1",
        "phase": "consumption",
        "nonce": "n" * 16,
        "repo": "Agentic-Harness-Stack/change-harness",
        "change_id": "1",
        "contract_digest": "sha256:" + "1" * 64,
        "base_sha": "a" * 40,
        "head_sha": "b" * 40,
        "head_tree_sha": "c" * 40,
        "result_tree_sha": "d" * 40,
        "merge_group_ref": "refs/heads/gh-readonly-queue/main/pr-1",
        "policy_digest": "sha256:" + "2" * 64,
        "gate_digest": "sha256:" + "3" * 64,
        "evidence_bundle_digest": "sha256:" + "4" * 64,
        "authority_set_hash": "sha256:" + "5" * 64,
        "risk_class": "R1",
        "epoch": 1,
        "revocation_digest": "sha256:" + "6" * 64,
        "ledger_seq": 1,
        "issued_at": "2026-11-22T00:00:00Z",
        "expires_at": (NOW + timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
        "consumption_slot": "slot-1",
        "app_id": 5871655,
        "installation_id": 184585264,
        "check_run_id": 1,
        "ci_oidc": {
            "issuer": "https://token.actions.githubusercontent.com",
            "subject": "repo:test",
            "repo_id": "1",
            "run_id": "1",
            "attempt": 1,
            "workflow_ref": "test.yml",
            "ref": "refs/heads/main",
            "sha": "b" * 40,
        },
        "signatures": [],
    }


@unittest.skipUnless(HAVE_NACL, "PyNaCl is required for signed ledger tests")
class LedgerCheckpointCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ledger_dir = self.root / "ledger"
        self.key = generate_root_key()
        self.key_file = self.root / "ledger-key.json"
        EncryptedFileStore(self.key_file, PASSPHRASE).save(self.key)
        self.trusted = f"{self.key.key_id}={self.key.public_key_b64}"
        self.checkpoint = self.root / "checkpoint.json"

    def run_cli(self, argv: list[str]) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.dict(
            os.environ, {PASSPHRASE_ENV: PASSPHRASE}
        ):
            code = main(argv)
        return code, out.getvalue()

    def seed(self, *, signed: bool = True) -> None:
        ledger = (
            LocalLedger(
                self.ledger_dir,
                signing_key=self.key,
                trusted_keys={self.key.key_id: self.key.public_key_b64},
            )
            if signed
            else LocalLedger(self.ledger_dir)
        )
        self.assertTrue(ledger.consume(make_permit(), "request-1", now=NOW).ok)

    def checkpoint_argv(self) -> list[str]:
        return [
            "ledger",
            "checkpoint",
            "--ledger-dir",
            str(self.ledger_dir),
            "--key-file",
            str(self.key_file),
            "--out",
            str(self.checkpoint),
        ]

    def verify_argv(self) -> list[str]:
        return [
            "ledger",
            "verify",
            "--ledger-dir",
            str(self.ledger_dir),
            "--checkpoint",
            str(self.checkpoint),
            "--trusted-key",
            self.trusted,
        ]

    def test_checkpoint_writes_a_verifiable_signed_object(self) -> None:
        self.seed()
        code, output = self.run_cli(self.checkpoint_argv())
        self.assertEqual(code, 0, output)
        payload = json.loads(output)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["seq"], 1)

        code, output = self.run_cli(self.verify_argv())
        self.assertEqual(code, 0, output)
        self.assertTrue(json.loads(output)["ok"])

    def test_tampered_checkpoint_is_refused(self) -> None:
        self.seed()
        self.assertEqual(self.run_cli(self.checkpoint_argv())[0], 0)
        checkpoint = json.loads(self.checkpoint.read_text(encoding="utf-8"))
        checkpoint["seq"] = 2
        self.checkpoint.write_text(json.dumps(checkpoint), encoding="utf-8")
        code, output = self.run_cli(self.verify_argv())
        self.assertEqual(code, 1)
        self.assertIn("signature", output)

    def test_unsigned_legacy_record_cannot_be_checkpointed(self) -> None:
        self.seed(signed=False)
        code, output = self.run_cli(self.checkpoint_argv())
        self.assertEqual(code, 1)
        self.assertIn("unsigned", output)

    def test_verify_events_accepts_a_signed_event(self) -> None:
        events = self.root / "events.jsonl"
        event = {
            "schema": "change-harness/ledger-event/v0.1",
            "seq": 1,
            "prev": "sha256:" + hashlib.sha256(b"").hexdigest(),
            "type": "CONSUMED",
            "permit_id": "permit-1",
            "at": "2026-12-11T00:00:00Z",
        }
        signed = dict(event)
        signed["signature"] = {
            "key_id": self.key.key_id,
            "alg": "ed25519",
            "sig": sign_payload(self.key, canonical_bytes(event)),
        }
        events.write_text(json.dumps(signed) + "\n", encoding="utf-8")
        argv = [
            "ledger",
            "verify-events",
            "--events",
            str(events),
            "--trusted-key",
            self.trusted,
        ]
        code, output = self.run_cli(argv)
        self.assertEqual(code, 0, output)
        self.assertTrue(json.loads(output)["ok"])

        signed["permit_id"] = "permit-2"
        events.write_text(json.dumps(signed) + "\n", encoding="utf-8")
        code, output = self.run_cli(argv)
        self.assertEqual(code, 1)
        self.assertIn("signature is invalid", output)

    def test_admission_cli_loads_the_same_signing_key(self) -> None:
        args = SimpleNamespace(
            ledger_key_file=self.key_file,
            ledger_passphrase_env=PASSPHRASE_ENV,
            ledger_trusted_key=[],
        )
        with patch.dict(os.environ, {PASSPHRASE_ENV: PASSPHRASE}):
            ledger, trusted = admission_cli._open_ledger(
                args, self.ledger_dir
            )
        self.assertIsNotNone(ledger.signing_key)
        self.assertEqual(ledger.signing_key.key_id, self.key.key_id)
        self.assertEqual(
            trusted, {self.key.key_id: self.key.public_key_b64}
        )

    def test_verify_requires_a_trust_anchor(self) -> None:
        self.seed()
        self.assertEqual(self.run_cli(self.checkpoint_argv())[0], 0)
        argv = self.verify_argv()[:-2]
        code, output = self.run_cli(argv)
        self.assertEqual(code, 1)
        self.assertIn("--trusted-key", output)


if __name__ == "__main__":
    unittest.main()
