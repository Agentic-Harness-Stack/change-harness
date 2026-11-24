from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "check_admission_inputs.py"
SRC = REPO / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from change_harness import registry as seat_registry  # noqa: E402
from change_harness.attestation import Attestation  # noqa: E402

BASE = "a" * 40
HEAD = "b" * 40
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
SIGNATURE = "c2lnbmF0dXJl"


def load_module():
    spec = importlib.util.spec_from_file_location("check_admission_inputs_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def binding(
    seat: str = "primary_reviewer",
    principal: str = "agent:alpha",
    vendor: str = "vendor-a",
    model_family: str = "model-a",
    framework: str = "framework-a",
    context: str = "ctx-a",
) -> dict:
    return {
        "seat": seat,
        "principal": principal,
        "vendor": vendor,
        "model_family": model_family,
        "framework": framework,
        "context": context,
        "key_id": f"key-{principal.split(':')[-1]}",
    }


def attestation(**overrides: object) -> Attestation:
    values = {
        "attestation_id": "att-alpha",
        "change_id": "7",
        "repo": "owner/repo",
        "base_sha": BASE,
        "head_sha": HEAD,
        "seat": "primary_reviewer",
        "principal": "agent:alpha",
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "ctx-a",
        "verdict": "APPROVE",
        "issued_at": "2026-11-24T11:00:00Z",
        "expires_at": "2026-11-24T13:00:00Z",
        "signature": SIGNATURE,
        "key_id": "key-alpha",
    }
    values.update(overrides)
    return Attestation(**values)


def accept(payload: bytes, signature: str) -> bool:
    return signature == SIGNATURE


def reject(payload: bytes, signature: str) -> bool:
    return False


class AdmissionInputsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.registry_path = self.root / "seat-registry.json"
        self.attestations_path = self.root / "attestations.json"

    def write_registry(self, *bindings: dict) -> None:
        document = {
            "schema": "change-harness/seat-registry/v0.1",
            "version": 1,
            "epoch": 1,
            "bindings": list(bindings),
        }
        signed = seat_registry.sign_registry(
            document,
            key_id="root-key",
            signer=lambda payload: SIGNATURE,
        )
        self.registry_path.write_text(json.dumps(signed), encoding="utf-8")

    def write_attestations(self, *items: Attestation) -> None:
        payload = [item.__dict__ for item in items]
        self.attestations_path.write_text(json.dumps(payload), encoding="utf-8")

    def evaluate(self, *, required_seats: int = 1, author: str = "agent:author", verifier=accept):
        return self.module.evaluate(
            registry_path=self.registry_path,
            attestations_path=self.attestations_path,
            repo="owner/repo",
            change_id="7",
            base_sha=BASE,
            head_sha=HEAD,
            required_seats=required_seats,
            author_principal=author,
            registry_verifier=verifier,
            attestation_signature_verifier=lambda item: accept(
                self.module.canonical_attestation_bytes(item), item.signature
            ),
            now=NOW,
        )

    def test_single_registered_seat_passes(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        result = self.evaluate()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["accepted_principals"], ["agent:alpha"])
        self.assertEqual(result["missing_seats"], 0)
        self.assertTrue(result["registry"]["signature_verified"])
        self.assertEqual(result["registry"]["signature_key_id"], "root-key")
        self.assertTrue(result["authority_set_hash"].startswith("sha256:"))
        self.assertTrue(result["attestation_set_digest"].startswith("sha256:"))

    def test_shortfall_reports_missing_seats(self) -> None:
        self.write_registry(
            binding(),
            binding(seat="adversarial_reviewer", principal="agent:beta", vendor="vendor-b"),
        )
        self.write_attestations(attestation())
        result = self.evaluate(required_seats=2)
        self.assertFalse(result["ok"])
        self.assertEqual(result["missing_seats"], 1)

    def test_unregistered_principal_is_rejected(self) -> None:
        self.write_registry(binding(principal="agent:someone-else"))
        self.write_attestations(attestation())
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertTrue(result["rejections"])

    def test_author_attestation_does_not_count(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        result = self.evaluate(author="agent:alpha")
        self.assertFalse(result["ok"])

    def test_registry_signature_must_verify(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        with self.assertRaises(seat_registry.SeatRegistryError):
            self.evaluate(verifier=reject)

    def test_expired_attestation_is_rejected(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        result = self.module.evaluate(
            registry_path=self.registry_path,
            attestations_path=self.attestations_path,
            repo="owner/repo",
            change_id="7",
            base_sha=BASE,
            head_sha=HEAD,
            required_seats=1,
            author_principal="agent:author",
            registry_verifier=accept,
            attestation_signature_verifier=lambda item: True,
            now=NOW + timedelta(days=30),
        )
        self.assertFalse(result["ok"])

    def test_load_attestations_requires_non_empty_array(self) -> None:
        self.attestations_path.write_text("[]", encoding="utf-8")
        with self.assertRaises(self.module.InputError):
            self.module.load_attestations(self.attestations_path)

    def test_load_attestations_rejects_unknown_fields(self) -> None:
        payload = attestation().__dict__ | {"unexpected": True}
        self.attestations_path.write_text(json.dumps([payload]), encoding="utf-8")
        with self.assertRaises(self.module.InputError):
            self.module.load_attestations(self.attestations_path)

    def test_attestation_set_digest_is_order_independent(self) -> None:
        alpha = attestation()
        beta = attestation(attestation_id="att-beta", seat="adversarial_reviewer", principal="agent:beta")
        first = self.module.attestation_set_digest([alpha, beta])
        second = self.module.attestation_set_digest([beta, alpha])
        self.assertEqual(first, second)
        self.assertNotEqual(first, self.module.attestation_set_digest([alpha]))

    def test_cli_reports_unreadable_registry_as_exit_2(self) -> None:
        self.write_attestations(attestation())
        exit_code = self.module.main(
            [
                "--seat-registry",
                str(self.root / "missing.json"),
                "--attestations",
                str(self.attestations_path),
                "--repo",
                "owner/repo",
                "--pr",
                "7",
                "--base",
                BASE,
                "--head",
                HEAD,
                "--required-seats",
                "1",
                "--author",
                "agent:author",
                "--public-key",
                str(self.root / "root.pem"),
            ]
        )
        self.assertEqual(exit_code, 2)


if __name__ == "__main__":
    unittest.main()
