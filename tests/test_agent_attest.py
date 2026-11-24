from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from dataclasses import fields as dataclass_fields
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from change_harness.attestation import APPROVE, REJECT, Attestation  # noqa: E402
from agent_attest import (  # noqa: E402
    PAYLOAD_FIELDS,
    AttestationError,
    CosignSigner,
    Signature,
    build_attestation,
    canonical_payload,
    main,
)

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
ISSUED = "2026-11-23T06:00:00Z"
EXPIRES = "2026-11-23T18:00:00Z"
POLICY_DIGEST = "sha256:" + "1" * 64
EVIDENCE_DIGEST = "sha256:" + "2" * 64
SECRET = "PRIVATE-KEY-MATERIAL-DO-NOT-LEAK"


def input_fields() -> dict[str, object]:
    return {
        "attestation_id": "att-1",
        "change_id": "42",
        "repo": "github:example/change-harness",
        "base_sha": BASE,
        "head_sha": HEAD,
        "seat": "reviewer-1",
        "principal": "agent-alpha",
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "ctx-a",
        "verdict": APPROVE,
        "issued_at": ISSUED,
        "expires_at": EXPIRES,
        "tree_sha": TREE,
        "policy_digest": POLICY_DIGEST,
        "evidence_bundle_digest": EVIDENCE_DIGEST,
        "grant_id": "grant-1",
    }


def without_key(document: dict[str, object]) -> dict[str, object]:
    return {name: value for name, value in document.items() if name != "key_id"}


class RecordingSigner:
    def __init__(self, signature: str = "sig:test", key_id: str = "key-1") -> None:
        self.signature = signature
        self.key_id = key_id
        self.payloads: list[bytes] = []

    def __call__(self, payload: bytes) -> Signature:
        self.payloads.append(payload)
        return Signature(signature=self.signature, key_id=self.key_id)


def build_document(
    signer: object | None = None,
    *,
    omit: tuple[str, ...] = (),
    **overrides: object,
) -> tuple[object, dict[str, object]]:
    values = input_fields()
    for name in omit:
        values.pop(name)
    values.update(overrides)
    active = signer if signer is not None else RecordingSigner()
    return active, build_attestation(signer=active, **values)  # type: ignore[arg-type]


def cli_argv(out: Path, key: Path, **overrides: object) -> list[str]:
    values: dict[str, object] = {
        "--key": key,
        "--seat": "reviewer-1",
        "--principal": "agent-alpha",
        "--vendor": "vendor-a",
        "--model-family": "model-a",
        "--framework": "framework-a",
        "--context": "ctx-a",
        "--change-id": "42",
        "--repo": "github:example/change-harness",
        "--base": BASE,
        "--head": HEAD,
        "--tree": TREE,
        "--policy-digest": POLICY_DIGEST,
        "--evidence-digest": EVIDENCE_DIGEST,
        "--grant-id": "grant-1",
        "--verdict": APPROVE,
        "--expires": EXPIRES,
        "--issued-at": ISSUED,
        "--attestation-id": "att-1",
        "--out": out,
    }
    values.update(overrides)
    argv: list[str] = []
    for name, value in values.items():
        argv.extend([name, str(value)])
    return argv


class CanonicalPayloadTests(unittest.TestCase):
    def test_payload_is_compact_sorted_json_without_signature_or_key_id(self) -> None:
        signer, document = build_document()
        payload = signer.payloads[0]
        expected = json.dumps(
            {name: document[name] for name in PAYLOAD_FIELDS},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        self.assertEqual(payload, expected)
        self.assertNotIn(b'"signature"', payload)
        self.assertNotIn(b'"key_id"', payload)
        self.assertNotIn(b", ", payload)
        self.assertNotIn(b": ", payload)
        self.assertEqual(set(json.loads(payload)), set(PAYLOAD_FIELDS))

    def test_mapping_order_does_not_change_bytes(self) -> None:
        _, document = build_document()
        forward = {name: document[name] for name in PAYLOAD_FIELDS}
        reverse = dict(reversed(list(forward.items())))
        self.assertEqual(canonical_payload(forward), canonical_payload(reverse))

    def test_attestation_and_mapping_produce_the_same_bytes(self) -> None:
        signer, document = build_document()
        attestation = Attestation(**without_key(document))
        self.assertEqual(canonical_payload(attestation), signer.payloads[0])
        self.assertEqual(canonical_payload(document), signer.payloads[0])

    def test_every_payload_field_is_bound(self) -> None:
        signer, _ = build_document()
        _, changed = build_document(change_id="43")
        self.assertNotEqual(signer.payloads[0], canonical_payload(changed))
        self.assertEqual(len(PAYLOAD_FIELDS), len(set(PAYLOAD_FIELDS)))

    def test_missing_field_is_rejected(self) -> None:
        with self.assertRaises(AttestationError):
            canonical_payload({"attestation_id": "att-1"})

    def test_non_mapping_is_rejected(self) -> None:
        with self.assertRaises(TypeError):
            canonical_payload(["not", "a", "mapping"])  # type: ignore[arg-type]


class BuildAttestationTests(unittest.TestCase):
    def test_output_shape_and_attestation_compatibility(self) -> None:
        signer = RecordingSigner(signature="sig:abc", key_id="kid-1")
        _, document = build_document(signer=signer)
        expected = {field.name for field in dataclass_fields(Attestation)} | {"key_id"}
        self.assertEqual(set(document), expected)
        self.assertEqual(document["signature"], "sig:abc")
        self.assertEqual(document["key_id"], "kid-1")
        attestation = Attestation(**without_key(document))
        self.assertEqual(attestation.signature, "sig:abc")
        self.assertEqual(attestation.base_sha, BASE)
        self.assertEqual(attestation.head_sha, HEAD)
        self.assertEqual(attestation.tree_sha, TREE)
        json.dumps(document)

    def test_signer_receives_exactly_one_canonical_payload(self) -> None:
        signer = RecordingSigner()
        _, document = build_document(signer=signer)
        self.assertEqual(len(signer.payloads), 1)
        self.assertEqual(signer.payloads[0], canonical_payload(document))

    def test_optional_bindings_default_to_null(self) -> None:
        signer, document = build_document(
            omit=("tree_sha", "policy_digest", "evidence_bundle_digest", "grant_id")
        )
        for name in ("tree_sha", "policy_digest", "evidence_bundle_digest", "grant_id"):
            self.assertIsNone(document[name])
        self.assertIn(b'"grant_id":null', signer.payloads[0])

    def test_rejects_empty_required_text(self) -> None:
        fields = (
            "attestation_id",
            "change_id",
            "repo",
            "seat",
            "principal",
            "vendor",
            "model_family",
            "framework",
            "context",
        )
        for name in fields:
            for value in ("", "   "):
                with self.subTest(field=name, value=value):
                    with self.assertRaises(AttestationError):
                        build_document(**{name: value})

    def test_rejects_invalid_shas(self) -> None:
        for name in ("base_sha", "head_sha", "tree_sha"):
            for value in ("abc", "g" * 40, "a" * 39, "a" * 41):
                with self.subTest(field=name, value=value):
                    with self.assertRaises(AttestationError):
                        build_document(**{name: value})

    def test_rejects_unparseable_naive_or_empty_timestamps(self) -> None:
        for name in ("issued_at", "expires_at"):
            for value in ("", "not-a-time", "2026-11-23T06:00:00"):
                with self.subTest(field=name, value=value):
                    with self.assertRaises(AttestationError):
                        build_document(**{name: value})

    def test_rejects_expiry_not_after_issue(self) -> None:
        for expires in ("2026-11-23T06:00:00Z", "2026-11-23T05:59:59Z"):
            with self.subTest(expires=expires):
                with self.assertRaises(AttestationError):
                    build_document(expires_at=expires)

    def test_accepts_offset_timestamps_and_orders_by_instant(self) -> None:
        _, document = build_document(
            issued_at="2026-11-23T14:00:00+08:00",
            expires_at="2026-11-24T02:00:00+08:00",
        )
        self.assertEqual(document["issued_at"], "2026-11-23T14:00:00+08:00")

    def test_rejects_unknown_verdict(self) -> None:
        with self.assertRaises(AttestationError):
            build_document(verdict="MAYBE")
        _, document = build_document(verdict=REJECT)
        self.assertEqual(document["verdict"], REJECT)

    def test_rejects_invalid_digests(self) -> None:
        for name in ("policy_digest", "evidence_bundle_digest"):
            for value in ("deadbeef", "sha256:", "sha256:" + "A" * 64, "sha256:" + "a" * 63):
                with self.subTest(field=name, value=value):
                    with self.assertRaises(AttestationError):
                        build_document(**{name: value})

    def test_rejects_non_callable_signer(self) -> None:
        with self.assertRaises(AttestationError):
            build_attestation(signer="not-callable", **input_fields())  # type: ignore[arg-type]

    def test_rejects_invalid_signer_result(self) -> None:
        def bad_signer(_: bytes) -> object:
            return "sig:not-a-result"

        with self.assertRaises(AttestationError):
            build_document(signer=bad_signer)

    def test_wraps_unexpected_signer_failure_without_leaking_its_message(self) -> None:
        def broken(_: bytes) -> Signature:
            raise RuntimeError(SECRET)

        with self.assertRaises(AttestationError) as caught:
            build_document(signer=broken)
        self.assertNotIn(SECRET, str(caught.exception))
        self.assertIsInstance(caught.exception.__cause__, RuntimeError)


class CliTests(unittest.TestCase):
    def test_main_writes_attestation_with_injected_signer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "attestation.json"
            key = Path(tmp) / "cosign.key"
            key.write_text(SECRET, encoding="utf-8")
            signer = RecordingSigner(signature="sig:cli", key_id="kid-cli")
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main(cli_argv(out, key), signer=signer)
            self.assertEqual(code, 0, stderr.getvalue())
            text = out.read_text(encoding="utf-8")
            document = json.loads(text)
            self.assertEqual(document["signature"], "sig:cli")
            self.assertEqual(document["key_id"], "kid-cli")
            self.assertEqual(document["attestation_id"], "att-1")
            self.assertEqual(document["issued_at"], ISSUED)
            Attestation(**without_key(document))
            self.assertNotIn(SECRET, text)
            self.assertNotIn(SECRET, stdout.getvalue())
            self.assertNotIn(SECRET, stderr.getvalue())
            self.assertTrue(json.loads(stdout.getvalue())["ok"])

    def test_main_refuses_to_write_over_the_private_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            key = Path(tmp) / "cosign.key"
            key.write_text(SECRET, encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(cli_argv(key, key), signer=RecordingSigner())
            self.assertEqual(code, 1)
            self.assertEqual(key.read_text(encoding="utf-8"), SECRET)
            self.assertIn("private key path", stderr.getvalue())

    def test_main_writes_nothing_when_signing_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "attestation.json"
            key = Path(tmp) / "cosign.key"
            key.write_text(SECRET, encoding="utf-8")

            def broken(_: bytes) -> Signature:
                raise RuntimeError(SECRET)

            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(cli_argv(out, key), signer=broken)
            self.assertEqual(code, 1)
            self.assertFalse(out.exists())
            self.assertIn("signing failed", stderr.getvalue())
            self.assertNotIn(SECRET, stderr.getvalue())

    def test_main_writes_nothing_on_field_validation_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "attestation.json"
            key = Path(tmp) / "cosign.key"
            key.write_text(SECRET, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                code = main(cli_argv(out, key, **{"--base": "not-a-sha"}), signer=RecordingSigner())
            self.assertEqual(code, 1)
            self.assertFalse(out.exists())

    def test_main_never_leaks_private_key_material(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "attestation.json"
            key = Path(tmp) / "cosign.key"
            public_key = Path(tmp) / "cosign.pub"
            key.write_text(SECRET, encoding="utf-8")
            public_key.write_text("PUBLIC KEY BYTES", encoding="utf-8")
            commands: list[list[str]] = []
            payloads: list[bytes] = []

            def runner(command: list[str], **_: object) -> SimpleNamespace:
                commands.append(list(command))
                payload_path = Path(command[-1])
                payloads.append(payload_path.read_bytes())
                index = command.index("--output-signature")
                Path(command[index + 1]).write_text("sig:cosign\n", encoding="utf-8")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            signer = CosignSigner(key, public_key=public_key, runner=runner)
            stdout = io.StringIO()
            stderr = io.StringIO()
            with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": "not-a-real-password"}):
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    code = main(cli_argv(out, key), signer=signer)
            self.assertEqual(code, 0, stderr.getvalue())
            text = out.read_text(encoding="utf-8")
            document = json.loads(text)
            self.assertEqual(document["signature"], "sig:cosign")
            self.assertEqual(
                document["key_id"], hashlib.sha256(b"PUBLIC KEY BYTES").hexdigest()
            )
            self.assertEqual(payloads[0], canonical_payload(document))
            self.assertNotIn(SECRET, text)
            self.assertNotIn(SECRET, stdout.getvalue())
            self.assertNotIn(SECRET, stderr.getvalue())
            self.assertNotIn(SECRET, " ".join(commands[0]))
            self.assertEqual(commands[0][:2], ["cosign", "sign-blob"])
            self.assertIn("--key", commands[0])


class CosignSignerTests(unittest.TestCase):
    def _signer(self, tmp: str, *, key_id: str | None = None, public_key: Path | None = None):
        key = Path(tmp) / "cosign.key"
        key.write_text(SECRET, encoding="utf-8")
        return key, CosignSigner(key, key_id=key_id, public_key=public_key)

    def test_returns_signature_and_public_key_digest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            key = Path(tmp) / "cosign.key"
            public_key = Path(tmp) / "cosign.pub"
            key.write_text(SECRET, encoding="utf-8")
            public_key.write_text("PUBLIC KEY BYTES", encoding="utf-8")
            seen: list[bytes] = []

            def runner(command: list[str], **_: object) -> SimpleNamespace:
                seen.append(Path(command[-1]).read_bytes())
                index = command.index("--output-signature")
                Path(command[index + 1]).write_text("sig:cosign\n", encoding="utf-8")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            signer = CosignSigner(key, public_key=public_key, runner=runner)
            with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": "not-a-real-password"}):
                result = signer(b"exact payload")
            self.assertEqual(result.signature, "sig:cosign")
            self.assertEqual(
                result.key_id, hashlib.sha256(b"PUBLIC KEY BYTES").hexdigest()
            )
            self.assertEqual(seen, [b"exact payload"])
            self.assertNotIn(SECRET, result.signature)
            self.assertNotIn(SECRET, result.key_id)

    def test_signature_failure_is_reported_without_key_material(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            key, signer = self._signer(tmp, key_id="kid-1")
            signer.runner = lambda command, **_: SimpleNamespace(
                returncode=1, stdout="", stderr="cosign failed"
            )
            with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": "not-a-real-password"}):
                with self.assertRaises(AttestationError) as caught:
                    signer(b"payload")
            self.assertIn("cosign sign-blob failed", str(caught.exception))
            self.assertNotIn(SECRET, str(caught.exception))
            self.assertTrue(key.exists())

    def test_requires_cosign_password(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, signer = self._signer(tmp, key_id="kid-1")
            with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": ""}):
                with self.assertRaises(AttestationError):
                    signer(b"payload")

    def test_requires_key_id_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, signer = self._signer(tmp)
            with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": "not-a-real-password"}):
                with self.assertRaises(AttestationError):
                    signer(b"payload")

    def test_rejects_missing_private_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            signer = CosignSigner(Path(tmp) / "missing.key", key_id="kid-1")
            with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": "not-a-real-password"}):
                with self.assertRaises(AttestationError):
                    signer(b"payload")

    def test_rejects_empty_signature_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            key, signer = self._signer(tmp, key_id="kid-1")

            def runner(command: list[str], **_: object) -> SimpleNamespace:
                index = command.index("--output-signature")
                Path(command[index + 1]).write_text("   \n", encoding="utf-8")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            signer.runner = runner
            with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": "not-a-real-password"}):
                with self.assertRaises(AttestationError):
                    signer(b"payload")
            self.assertTrue(key.exists())


if __name__ == "__main__":
    unittest.main()
