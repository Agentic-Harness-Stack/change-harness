"""End-to-end shape of the R1 ceremony, with injected signers instead of keys.

Builds a registry from real public-key files, signs it through the same envelope
the ceremony uses, verifies it, then feeds the verdict tool a matching pair of
attestations. This catches format drift between the builder, the signer, the
verifier, and the quorum consumer before an operator runs the offline ceremony.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import hashlib
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

REPO = repo_root()
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))

import check_admission_inputs as inputs  # noqa: E402
import root_registry  # noqa: E402
import root_sign_registry  # noqa: E402
from change_harness.custody import registry as registry_mod  # noqa: E402
from change_harness.verification.attestation import Attestation  # noqa: E402

BASE = "a" * 40
HEAD = "b" * 40
NOW = datetime(2026, 11, 25, 0, 0, tzinfo=UTC)
SIGNATURE = base64.b64encode(b"agent-signature").decode("ascii")


def identity_signer(payload: bytes) -> str:
    return base64.b64encode(payload).decode("ascii")


def identity_verifier(payload: bytes, signature: str) -> bool:
    return signature == base64.b64encode(payload).decode("ascii")


class R1CeremonyEndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.keys = self.root / "agent-keys"
        self.keys.mkdir()
        (self.keys / "kilo.pub").write_bytes((REPO / "root/trusted-evidence.pub").read_bytes())
        (self.keys / "workbuddy.pub").write_bytes((REPO / "root/trusted-permit.pub").read_bytes())
        self.roster = self.root / "roster.json"
        self.roster.write_text(
            json.dumps(
                {
                    "kilo": {
                        "seat": "primary_reviewer",
                        "principal": "agent:kilo",
                        "vendor": "vendor-a",
                        "model_family": "model-a",
                        "framework": "framework-a",
                        "context": "ctx-a",
                    },
                    "workbuddy": {
                        "seat": "adversarial_reviewer",
                        "principal": "agent:workbuddy",
                        "vendor": "vendor-b",
                        "model_family": "model-b",
                        "framework": "framework-b",
                        "context": "ctx-b",
                    },
                }
            ),
            encoding="utf-8",
        )
        self.registry_path = self.root / "seat-registry.json"

    def key_id(self, name: str) -> str:
        return hashlib.sha256((self.keys / f"{name}.pub").read_bytes()).hexdigest()

    def attestation(self, name: str, seat: str, principal: str, **extra: object) -> Attestation:
        values = {
            "attestation_id": f"att-{name}",
            "change_id": "7",
            "repo": "owner/repo",
            "base_sha": BASE,
            "head_sha": HEAD,
            "seat": seat,
            "principal": principal,
            "vendor": extra.get("vendor", "vendor-a"),
            "model_family": extra.get("model_family", "model-a"),
            "framework": extra.get("framework", "framework-a"),
            "context": extra.get("context", "ctx-a"),
            "verdict": "APPROVE",
            "issued_at": "2026-11-25T00:00:00Z",
            "expires_at": "2026-11-25T02:00:00Z",
            "signature": SIGNATURE,
            "key_id": self.key_id(name),
        }
        return Attestation(**values)

    def test_ceremony_produces_a_verdict_the_gate_accepts(self) -> None:
        document = root_registry.build_registry(self.keys, self.roster, version=1, epoch=1)
        signed = registry_mod.sign_registry(
            document, key_id="root-key", signer=identity_signer
        )
        loaded = registry_mod.verify_registry(signed, identity_verifier)
        self.assertEqual(loaded.signature_key_id, "root-key")
        self.registry_path.write_text(json.dumps(signed), encoding="utf-8")

        attestations = (
            self.attestation("kilo", "primary_reviewer", "agent:kilo"),
            self.attestation(
                "workbuddy",
                "adversarial_reviewer",
                "agent:workbuddy",
                vendor="vendor-b",
                model_family="model-b",
                framework="framework-b",
                context="ctx-b",
            ),
        )
        attestations_path = self.root / "attestations.json"
        attestations_path.write_text(
            json.dumps([item.__dict__ for item in attestations]), encoding="utf-8"
        )

        keyring = {
            self.key_id("kilo"): self.keys / "kilo.pub",
            self.key_id("workbuddy"): self.keys / "workbuddy.pub",
        }
        verdict = inputs.evaluate(
            registry_path=self.registry_path,
            attestations_path=attestations_path,
            repo="owner/repo",
            change_id="7",
            base_sha=BASE,
            head_sha=HEAD,
            required_seats=2,
            registry_verifier=identity_verifier,
            keyring=keyring,
            verifier_for_key=lambda path: (lambda payload, signature: True),
            now=NOW,
        )

        self.assertTrue(verdict["ok"], verdict)
        self.assertEqual(verdict["attestation_keys"], "per-agent")
        self.assertEqual(sorted(verdict["accepted_principals"]), ["agent:kilo", "agent:workbuddy"])
        self.assertEqual(verdict["registry"]["signature_key_id"], "root-key")
        self.assertTrue(verdict["authority_set_hash"].startswith("sha256:"))


if __name__ == "__main__":
    unittest.main()
