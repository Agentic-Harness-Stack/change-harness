
try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

"""issue #587: a sigstore bundle must name the digest of the policy it seals.

A signature string is attacker-controlled JSON. If the bundle's
``messageDigest`` names a different document, the seal is not this policy's
seal even when a verifier is willing to accept the string. Wrong-key refusal
is already covered by ``test_seal_mutation_refused`` and
``test_root_establishment``; this module covers the digest binding itself and
keeps a genuine recovery admitted as the control.
"""

import base64
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = repo_root()
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(TESTS_ROOT))

from change_harness.root import root_establishment as re_est  # noqa: E402
from helpers import (  # noqa: E402
    FP_OLD,
    _KEYS,
    _OTHER_FP,
    _OTHER_PEM,
    _REAL_FP,
    Tree,
    recovery_envelope,
)

CHANGED = [
    "root/trustees.yaml",
    "root/trustees.public.pem",
    "root/lightweight-policy.json",
    "root/lightweight-policy.bundle",
    "root/recovery.json",
    "root/recovery.sig",
]

_POLICY = "root/lightweight-policy.json"


def _write_bundle(policy: Path, digest: bytes) -> None:
    message = {
        "messageDigest": {
            "algorithm": "SHA2_256",
            "digest": base64.b64encode(digest).decode("ascii"),
        },
        "signature": "MEUCIQreal",
    }
    policy.with_suffix(".bundle").write_text(json.dumps({
        "mediaType": "application/vnd.dev.sigstore.bundle.v0.3+json",
        "messageSignature": message,
    }), encoding="utf-8")


def _recovery_trees(*, correct_digest: bool):
    base = Tree(Path(tempfile.mkdtemp(prefix="issue587-base-")))
    head = Tree(Path(tempfile.mkdtemp(prefix="issue587-head-")))
    base.trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
    head.trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)

    policy = head.root / _POLICY
    actual = hashlib.sha256(policy.read_bytes()).digest()
    declared = actual if correct_digest else hashlib.sha256(b"another document").digest()
    _write_bundle(policy, declared)
    head.recovery(_REAL_FP, _OTHER_FP,
                  policy_digest=re_est._policy_digest(base.root / _POLICY))

    declaration_path = head.root / "root" / "recovery.json"
    declaration = json.loads(declaration_path.read_text(encoding="utf-8"))
    signed = re_est._recovery_signing_body(declaration)
    declaration["signature_digest"] = hashlib.sha256(signed).hexdigest()
    declaration_path.write_text(json.dumps(declaration, indent=2), encoding="utf-8")
    (head.root / "root" / "recovery.sig").write_text(
        json.dumps(recovery_envelope(signed)), encoding="utf-8")
    return base, head, signed, policy.read_bytes()


def _verifier(signed: bytes, policy: bytes):
    """The outgoing root signs both its retirement and the incoming policy."""

    def verify(payload: bytes, signature: str) -> bool:
        return bool(signature) and payload in (signed, policy)

    return verify


class SigstoreDigestBindsPolicy(unittest.TestCase):
    def test_bundle_naming_another_digest_refuses_recovery(self) -> None:
        base, head, signed, policy = _recovery_trees(correct_digest=False)
        present, why, proof = re_est._seal_status(head.root, head.root / _POLICY)
        self.assertFalse(present, why)
        self.assertIsNone(proof)
        self.assertIn("digest", why)

        verdict = re_est.classify(
            base.root, head.root, CHANGED,
            outgoing_key=re_est.outgoing_root_key(base.root),
            outgoing_verifier_for=lambda _path: _verifier(signed, policy),
            root_evidence=re_est.RootEvidence.absent())
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("digest", verdict.reason)

    def test_bundle_naming_the_policy_digest_still_admits_recovery(self) -> None:
        base, head, signed, policy = _recovery_trees(correct_digest=True)
        verdict = re_est.classify(
            base.root, head.root, CHANGED,
            outgoing_key=re_est.outgoing_root_key(base.root),
            outgoing_verifier_for=lambda _path: _verifier(signed, policy),
            root_evidence=re_est.RootEvidence.absent())
        self.assertEqual(verdict.kind, re_est.RECOVERY, verdict.reason)
        self.assertTrue(verdict.admitted, verdict.reason)


if __name__ == "__main__":
    unittest.main()
