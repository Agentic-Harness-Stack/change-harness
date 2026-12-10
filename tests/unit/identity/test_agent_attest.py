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
import sys
import tempfile
import unittest
from dataclasses import fields as dataclass_fields
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = repo_root()
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from change_harness.verification.attestation import APPROVE, REJECT, Attestation  # noqa: E402
from change_harness.evidence.dsse import (  # noqa: E402
    PAYLOAD_TYPE,
    envelope_digest,
    envelope_statement,
    pae,
    verify_envelope,
)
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
RAW_SIGNATURE = b"test-only-signature-bytes"
SIGNATURE_B64 = base64.b64encode(RAW_SIGNATURE).decode("ascii")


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


def statement_of(document: dict[str, object]) -> dict[str, object]:
    return envelope_statement(document["envelope"])  # type: ignore[arg-type]


def compatibility_of(document: dict[str, object]) -> dict[str, object]:
    return document["compatibility"]  # type: ignore[return-value]


def attestation_from(document: dict[str, object]) -> Attestation:
    statement = statement_of(document)
    compatibility = compatibility_of(document)
    return Attestation(
        **statement,
        signature=compatibility["signature"],
        key_id=compatibility["key_id"],
    )


class RecordingSigner:
    def __init__(self, signature: str = SIGNATURE_B64, key_id: str = "key-1") -> None:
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
    verifier: object | None = None,
    **overrides: object,
) -> tuple[object, dict[str, object]]:
    values = input_fields()
    for name in omit:
        values.pop(name)
    values.update(overrides)
    active = signer if signer is not None else RecordingSigner()
    if verifier is None:
        return active, build_attestation(signer=active, **values)  # type: ignore[arg-type]
    return active, build_attestation(  # type: ignore[arg-type]
        signer=active, verifier=verifier, **values
    )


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
        statement = statement_of(document)
        expected = json.dumps(
            {name: statement[name] for name in PAYLOAD_FIELDS},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        payload = canonical_payload(statement)

        self.assertEqual(payload, expected)
        self.assertNotIn(b'"signature"', payload)
        self.assertNotIn(b'"key_id"', payload)
        self.assertNotIn(b", ", payload)
        self.assertNotIn(b": ", payload)
        self.assertEqual(set(json.loads(payload)), set(PAYLOAD_FIELDS))
        self.assertEqual(base64.b64decode(document["envelope"]["payload"]), payload)  # type: ignore[index]

    def test_mapping_order_does_not_change_bytes(self) -> None:
        _, document = build_document()
        statement = statement_of(document)
        forward = {name: statement[name] for name in PAYLOAD_FIELDS}
        reverse = dict(reversed(list(forward.items())))

        self.assertEqual(canonical_payload(forward), canonical_payload(reverse))

    def test_attestation_and_mapping_produce_the_same_bytes(self) -> None:
        signer, document = build_document()
        attestation = attestation_from(document)
        statement = statement_of(document)

        self.assertEqual(canonical_payload(attestation), canonical_payload(statement))
        self.assertEqual(
            signer.payloads[0],
            pae(PAYLOAD_TYPE, canonical_payload(statement)),
        )

    def test_every_payload_field_is_bound(self) -> None:
        signer, _ = build_document()
        _, changed = build_document(change_id="43")

        self.assertNotEqual(
            signer.payloads[0],
            pae(PAYLOAD_TYPE, canonical_payload(statement_of(changed))),
        )
        self.assertEqual(len(PAYLOAD_FIELDS), len(set(PAYLOAD_FIELDS)))

    def test_missing_field_is_rejected(self) -> None:
        with self.assertRaises(AttestationError):
            canonical_payload({"attestation_id": "att-1"})

    def test_non_mapping_is_rejected(self) -> None:
        with self.assertRaises(TypeError):
            canonical_payload(["not", "a", "mapping"])  # type: ignore[arg-type]

    def test_canonical_payload_does_not_mutate_mapping(self) -> None:
        _, document = build_document()
        statement = statement_of(document)
        snapshot = json.loads(json.dumps(statement))

        canonical_payload(statement)

        self.assertEqual(statement, snapshot)


class BuildAttestationTests(unittest.TestCase):
    def test_output_has_envelope_and_compatibility_summary(self) -> None:
        signer = RecordingSigner(signature=SIGNATURE_B64, key_id="kid-1")
        _, document = build_document(signer=signer)
        envelope = document["envelope"]
        compatibility = compatibility_of(document)

        self.assertEqual(set(document), {"envelope", "compatibility"})
        self.assertEqual(set(envelope), {"payloadType", "payload", "signatures"})
        self.assertEqual(envelope["payloadType"], PAYLOAD_TYPE)
        self.assertEqual(len(envelope["signatures"]), 1)
        self.assertEqual(set(envelope["signatures"][0]), {"keyid", "sig"})
        self.assertEqual(set(compatibility), {"key_id", "signature", "payload_digest"})

    def test_compatibility_fields_bind_the_envelope(self) -> None:
        signer = RecordingSigner(signature=SIGNATURE_B64, key_id="kid-1")
        _, document = build_document(signer=signer)
        envelope = document["envelope"]
        compatibility = compatibility_of(document)
        payload = base64.b64decode(envelope["payload"], validate=True)

        self.assertEqual(compatibility["key_id"], "kid-1")
        self.assertEqual(compatibility["key_id"], envelope["signatures"][0]["keyid"])
        self.assertEqual(compatibility["signature"], SIGNATURE_B64)
        self.assertEqual(compatibility["signature"], envelope["signatures"][0]["sig"])
        self.assertEqual(
            base64.b64decode(compatibility["signature"], validate=True),
            RAW_SIGNATURE,
        )
        self.assertEqual(
            compatibility["payload_digest"],
            "sha256:" + hashlib.sha256(payload).hexdigest(),
        )

    def test_envelope_payload_is_the_canonical_payload(self) -> None:
        _, document = build_document()
        envelope = document["envelope"]
        payload = base64.b64decode(envelope["payload"], validate=True)

        self.assertEqual(payload, canonical_payload(statement_of(document)))

    def test_envelope_statement_matches_input_fields(self) -> None:
        _, document = build_document()
        statement = statement_of(document)

        self.assertEqual(set(statement), set(PAYLOAD_FIELDS))
        self.assertEqual(statement["attestation_id"], "att-1")
        self.assertEqual(statement["base_sha"], BASE)
        self.assertEqual(statement["head_sha"], HEAD)
        self.assertEqual(statement["tree_sha"], TREE)
        json.dumps(statement)

    def test_attestation_compatibility_reconstruction(self) -> None:
        _, document = build_document()
        attestation = attestation_from(document)

        self.assertEqual(attestation.signature, SIGNATURE_B64)
        self.assertEqual(attestation.key_id, "key-1")
        self.assertEqual(attestation.base_sha, BASE)
        self.assertEqual(attestation.head_sha, HEAD)
        self.assertEqual(attestation.tree_sha, TREE)
        self.assertEqual(
            {field.name for field in dataclass_fields(Attestation)},
            set(PAYLOAD_FIELDS)
            | {"signature", "key_id", "identity", "bundle"},
        )

    def test_signer_receives_exactly_one_pae_payload(self) -> None:
        signer = RecordingSigner()
        _, document = build_document(signer=signer)
        expected = pae(PAYLOAD_TYPE, canonical_payload(statement_of(document)))

        self.assertEqual(len(signer.payloads), 1)
        self.assertEqual(signer.payloads[0], expected)
        self.assertNotEqual(signer.payloads[0], canonical_payload(statement_of(document)))

    def test_envelope_round_trip_verifies(self) -> None:
        signer, document = build_document()
        envelope = document["envelope"]
        expected = signer.payloads[0]

        def verifier(authentication: bytes, keyid: str, sig: bytes) -> bool:
            return (
                authentication == expected
                and keyid == "key-1"
                and sig == RAW_SIGNATURE
            )

        self.assertTrue(verify_envelope(envelope, verifier))

    def test_optional_verifier_accepts_and_rejects(self) -> None:
        signer = RecordingSigner()
        expected = pae(PAYLOAD_TYPE, canonical_payload(input_fields()))

        def accepts(authentication: bytes, keyid: str, sig: bytes) -> bool:
            return authentication == expected and keyid == "key-1" and sig == RAW_SIGNATURE

        _, document = build_document(signer=signer, verifier=accepts)
        self.assertIn("envelope", document)

        with self.assertRaises(AttestationError):
            build_document(signer=RecordingSigner(), verifier=lambda *_: False)

    def test_optional_bindings_default_to_null(self) -> None:
        signer, document = build_document(
            omit=("tree_sha", "policy_digest", "evidence_bundle_digest", "grant_id")
        )
        statement = statement_of(document)
        for name in ("tree_sha", "policy_digest", "evidence_bundle_digest", "grant_id"):
            self.assertIsNone(statement[name])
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
        self.assertEqual(statement_of(document)["issued_at"], "2026-11-23T14:00:00+08:00")

    def test_rejects_unknown_verdict(self) -> None:
        with self.assertRaises(AttestationError):
            build_document(verdict="MAYBE")
        _, document = build_document(verdict=REJECT)
        self.assertEqual(statement_of(document)["verdict"], REJECT)

    def test_rejects_invalid_digests(self) -> None:
        for name in ("policy_digest", "evidence_bundle_digest"):
            for value in ("deadbeef", "sha256:", "sha256:" + "A" * 64, "sha256:" + "a" * 63):
                with self.subTest(field=name, value=value):
                    with self.assertRaises(AttestationError):
                        build_document(**{name: value})

    def test_rejects_non_callable_signer(self) -> None:
        with self.assertRaises(AttestationError):
            build_attestation(signer="not-callable", **input_fields())  # type: ignore[arg-type]

    def test_rejects_non_callable_verifier(self) -> None:
        with self.assertRaises(AttestationError):
            build_attestation(
                signer=RecordingSigner(),
                verifier="not-callable",  # type: ignore[arg-type]
                **input_fields(),
            )

    def test_rejects_invalid_signer_result(self) -> None:
        def bad_signer(_: bytes) -> object:
            return "sig:not-a-result"

        with self.assertRaises(AttestationError):
            build_document(signer=bad_signer)

    def test_rejects_non_base64_signature(self) -> None:
        signer = RecordingSigner(signature="not base64!")

        with self.assertRaises(AttestationError) as caught:
            build_document(signer=signer)
        self.assertIn("base64", str(caught.exception))

    def test_wraps_unexpected_signer_failure_without_leaking_its_message(self) -> None:
        def broken(_: bytes) -> Signature:
            raise RuntimeError(SECRET)

        with self.assertRaises(AttestationError) as caught:
            build_document(signer=broken)
        self.assertNotIn(SECRET, str(caught.exception))
        self.assertIsInstance(caught.exception.__cause__, RuntimeError)


class CliTests(unittest.TestCase):
    def test_main_writes_dsse_attestation_with_injected_signer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "attestation.json"
            key = Path(tmp) / "cosign.key"
            key.write_text(SECRET, encoding="utf-8")
            signer = RecordingSigner(signature=SIGNATURE_B64, key_id="kid-cli")
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main(cli_argv(out, key), signer=signer)
            self.assertEqual(code, 0, stderr.getvalue())
            text = out.read_text(encoding="utf-8")
            document = json.loads(text)
            compatibility = compatibility_of(document)

            self.assertEqual(set(document), {"envelope", "compatibility"})
            self.assertEqual(compatibility["signature"], SIGNATURE_B64)
            self.assertEqual(compatibility["key_id"], "kid-cli")
            self.assertEqual(statement_of(document)["attestation_id"], "att-1")
            self.assertEqual(statement_of(document)["issued_at"], ISSUED)
            self.assertEqual(attestation_from(document).signature, SIGNATURE_B64)
            self.assertNotIn(SECRET, text)
            self.assertNotIn(SECRET, stdout.getvalue())
            self.assertNotIn(SECRET, stderr.getvalue())

            summary = json.loads(stdout.getvalue())
            self.assertTrue(summary["ok"])
            self.assertEqual(summary["attestation_id"], "att-1")
            self.assertEqual(summary["key_id"], "kid-cli")
            self.assertEqual(summary["signature"], SIGNATURE_B64)
            self.assertEqual(
                summary["payload_digest"],
                compatibility["payload_digest"],
            )
            self.assertEqual(
                summary["envelope_digest"],
                envelope_digest(document["envelope"]),
            )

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
                Path(command[index + 1]).write_text(SIGNATURE_B64 + "\n", encoding="utf-8")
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
            compatibility = compatibility_of(document)
            statement = statement_of(document)

            self.assertEqual(compatibility["signature"], SIGNATURE_B64)
            self.assertEqual(
                compatibility["key_id"],
                hashlib.sha256(b"PUBLIC KEY BYTES").hexdigest(),
            )
            self.assertEqual(
                payloads[0],
                pae(PAYLOAD_TYPE, canonical_payload(statement)),
            )
            self.assertNotEqual(payloads[0], canonical_payload(statement))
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
                Path(command[index + 1]).write_text(SIGNATURE_B64 + "\n", encoding="utf-8")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            signer = CosignSigner(key, public_key=public_key, runner=runner)
            with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": "not-a-real-password"}):
                result = signer(b"exact payload")
            self.assertEqual(result.signature, SIGNATURE_B64)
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