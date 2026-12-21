"""Real-key end-to-end check for the ADR 0013 C0 approval path.

Every other C0 test injects a mock verifier that compares strings, which is why
the original self-referential signature defect survived the suite. This module
uses the real offline flow:

* decrypt the real RSA-4096 root key with its passphrase (``cryptography``);
* sign the exact ``approval_signing_bytes`` payload with PKCS#1 v1.5 / SHA-256;
* verify the whole ``verify_documents`` path with the real cosign binary and the
  real public key.

The key material lives outside the repository, so this module is skipped unless
it is present (or the locations are overridden through environment variables).
It therefore runs in the local pilot environment and stays inert in CI.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import base64
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from change_harness.root import root_sign
from change_harness.verification import root_approval
from change_harness.verification.verify import C0_APPROVAL_ERROR, verify_documents

sys.path.insert(0, str(TESTS_ROOT))

REPO_ROOT = repo_root()
PROJECT_DIR = REPO_ROOT.parent

KEY_DIR = Path(
    os.environ.get("CHANGE_HARNESS_REAL_KEY_DIR", PROJECT_DIR / "zeren-root")
)
PRIVATE_KEY = KEY_DIR / "trustees.private.pem"
PASSPHRASE = KEY_DIR / "root.passphrase"
PUBLIC_KEY = Path(
    os.environ.get(
        "CHANGE_HARNESS_REAL_PUBLIC_KEY",
        PROJECT_DIR / "LegacyPilot" / "root" / "trustees.public.pem",
    )
)
COSIGN = Path(os.environ.get("CHANGE_HARNESS_COSIGN", PROJECT_DIR / "bin" / "cosign"))

#: Same fixed clock the rest of the C0 fixtures use, so the approval window is
#: valid without rebuilding the bundle/permit timestamps.
NOW = datetime(2026, 11, 22, 0, 5, tzinfo=__import__("datetime").timezone.utc)


def _materials_present() -> bool:
    return (
        PRIVATE_KEY.is_file()
        and PASSPHRASE.is_file()
        and PUBLIC_KEY.is_file()
        and COSIGN.is_file()
    )


class RealKeyC0ApprovalTests(unittest.TestCase):
    _ephemeral_dir: tempfile.TemporaryDirectory[str] | None = None

    @classmethod
    def setUpClass(cls) -> None:
        global COSIGN, PASSPHRASE, PRIVATE_KEY, PUBLIC_KEY
        if _materials_present():
            return
        try:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
        except ModuleNotFoundError as exc:
            raise unittest.SkipTest("cryptography is required for the real-key test") from exc
        cosign = shutil.which("cosign")
        if not cosign:
            raise unittest.SkipTest("cosign is not available")
        cls._ephemeral_dir = tempfile.TemporaryDirectory()
        root = Path(cls._ephemeral_dir.name)
        passphrase = b"ephemeral-test-passphrase"
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        PRIVATE_KEY = root / "trustees.private.pem"
        PRIVATE_KEY.write_bytes(
            private_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.BestAvailableEncryption(passphrase),
            )
        )
        PASSPHRASE = root / "root.passphrase"
        PASSPHRASE.write_bytes(passphrase)
        PUBLIC_KEY = root / "trustees.public.pem"
        PUBLIC_KEY.write_bytes(
            private_key.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
        COSIGN = Path(cosign)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._ephemeral_dir is not None:
            cls._ephemeral_dir.cleanup()
            cls._ephemeral_dir = None

    def _real_signed_pair(self):
        """Build the C0 fixture, then replace the mock signature with a real one."""

        from change_harness.policy import load_policy
        from helpers import make_c0_case

        policy = load_policy(REPO_ROOT / "policies" / "change-harness.policy.json")
        policy["c0_profile"] = "threshold"
        policy.pop("c0_approval", None)
        bundle, permit, document, envelope = make_c0_case(policy)
        # The fixture carries the changed paths out-of-band; remove them before
        # the bundle digest is computed, and re-pin the permit to that digest.
        changed = bundle.pop("_c0_paths")
        from change_harness.verification.verify import digest

        permit["evidence_bundle_digest"] = digest(bundle)

        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        password = PASSPHRASE.read_bytes().rstrip(b"\r\n")
        private_key = serialization.load_pem_private_key(
            PRIVATE_KEY.read_bytes(), password=password
        )
        payload = root_approval.approval_signing_bytes(document)
        raw_signature = private_key.sign(
            payload, padding.PKCS1v15(), hashes.SHA256()
        )
        signature_b64 = base64.b64encode(raw_signature).decode("ascii")

        real_envelope = root_sign.build_bundle(
            json.dumps(document, sort_keys=True).encode(),
            document_name=root_approval.DOCUMENT_NAME,
            key_id=envelope["key_id"],
            signer=lambda _payload: signature_b64,
            payload_binder=root_approval.bind_approval_payload,
        )
        schema = root_approval.load_schema(
            REPO_ROOT / root_approval.SCHEMA_RELATIVE_PATH
        )
        return bundle, permit, document, real_envelope, changed, schema, policy

    def test_real_signature_verifies_end_to_end(self) -> None:
        """A real PKCS#1 signature over the stripped payload passes the full gate."""

        bundle, permit, document, envelope, changed, schema, policy = (
            self._real_signed_pair()
        )
        verifier = root_sign.cosign_verifier(str(COSIGN), PUBLIC_KEY)
        errors = verify_documents(
            bundle,
            permit,
            now=NOW,
            root_approval=document,
            root_approval_bundle=envelope,
            root_cosign_verifier=verifier,
            root_key_id=envelope["key_id"],
            root_approval_paths=changed,
            root_approval_schema=schema,
            root_approval_policy=policy,
            root_approval_epoch=1,
        )
        self.assertEqual(errors, [])

    def test_tampered_document_fails_closed(self) -> None:
        """Changing one target field after signing must fail, not re-verify."""

        bundle, permit, document, envelope, changed, schema, policy = (
            self._real_signed_pair()
        )
        verifier = root_sign.cosign_verifier(str(COSIGN), PUBLIC_KEY)
        tampered = dict(document)
        tampered["head_sha"] = (
            "f" if document["head_sha"][0] != "f" else "e"
        ) + document["head_sha"][1:]
        errors = verify_documents(
            bundle,
            permit,
            now=NOW,
            root_approval=tampered,
            root_approval_bundle=envelope,
            root_cosign_verifier=verifier,
            root_key_id=envelope["key_id"],
            root_approval_paths=changed,
            root_approval_schema=schema,
            root_approval_policy=policy,
            root_approval_epoch=1,
        )
        self.assertIn(C0_APPROVAL_ERROR, errors)

    def test_corrupted_signature_does_not_verify(self) -> None:
        """The real verifier rejects a signature that does not match the payload."""

        bundle, permit, document, envelope, changed, schema, policy = (
            self._real_signed_pair()
        )
        # Flip one byte of the real signature while keeping it valid base64.
        raw = bytearray(base64.b64decode(envelope["signature"]))
        raw[0] ^= 0x01
        broken = dict(envelope, signature=base64.b64encode(bytes(raw)).decode())
        verifier = root_sign.cosign_verifier(str(COSIGN), PUBLIC_KEY)
        errors = verify_documents(
            bundle,
            permit,
            now=NOW,
            root_approval=document,
            root_approval_bundle=broken,
            root_cosign_verifier=verifier,
            root_key_id=envelope["key_id"],
            root_approval_paths=changed,
            root_approval_schema=schema,
            root_approval_policy=policy,
            root_approval_epoch=1,
        )
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(
            any("signature did not verify" in item for item in errors), errors
        )


if __name__ == "__main__":
    unittest.main()
