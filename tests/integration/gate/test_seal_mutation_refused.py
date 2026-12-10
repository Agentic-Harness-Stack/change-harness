
try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

"""COO r109: does the recovery seal come *only* from the outgoing-root verifier?

Mutations that survived the r109 run:
  * make `_seal_check` accept any signature  -> 22 passed (no red)
Reason: the helpers ship a *sigstore* bundle, whose `_seal_status` carries the
policy's exact bytes as proof.payload, so `_seal_check` compares against
`payload` and never consults the verifier. Binding to the *incoming* key is
therefore untestable with that layout.

These tests use the change-harness envelope layout instead: the proof payload is
a signature over a *detached digest*, so the only thing that can tell the
outgoing root's signature from the incoming root's signature is the verifier.
That is the credential a recovery claims to rest on; if it is also satisfiable
by the incoming key, the recovery gate is a formality.

Each test names the mutation it kills.
"""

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
    recovery_commitment,
    recovery_envelope,
    token_verifier,
)

ENVELOPE_BUNDLE = {
    "schema": "change-harness/root-signature/v0.1",
    "document": "lightweight-policy.json",
    "key_id": "adopter-root-2026-12",
    "fingerprint": "sha256:" + "0" * 64,
    "signature": "INCOMING-SIG",
}


def _envelope_tree(name: str, fingerprint: str) -> Tree:
    """A tree whose policy bundle is a change-harness envelope, not sigstore."""

    tree = Tree(Path(tempfile.mkdtemp(prefix="coo-" + name + "-")))
    tree.trustees(fingerprint, _KEYS[FP_OLD] if fingerprint == _REAL_FP else _OTHER_PEM)
    tree.policy(fingerprint, sealed=False)
    (tree.root / "root" / "lightweight-policy.bundle").write_text(
        json.dumps(ENVELOPE_BUNDLE, indent=2), encoding="utf-8")
    return tree


def _sign_recovery(tree: Tree, outcome_verifier):
    """Give the head tree a recovery.json plus a signature the caller accepts."""

    path = tree.root / "root" / "recovery.json"
    declaration = json.loads(path.read_text(encoding="utf-8"))
    document = recovery_commitment(declaration)
    (tree.root / "root" / "recovery.sig").write_text(
        json.dumps(recovery_envelope(document, signature="OUTGOING-SIG")),
        encoding="utf-8")
    tree._signed_document = document  # noqa: SLF001 - test helper
    return document


def _bind_signature_digest(tree, document):
    """After the outgoing root signs the commitment, record what it signed."""

    from change_harness.root import root_sign

    path = tree.root / "root" / "recovery.json"
    declaration = json.loads(path.read_text(encoding="utf-8"))
    declaration["signature_digest"] = root_sign.document_fingerprint(document)
    path.write_text(json.dumps(declaration, indent=2), encoding="utf-8")
    return declaration


class SealMustComeFromTheOutgoingKey(unittest.TestCase):
    """Kills `_seal_check -> accepted = True`."""

    def test_a_recovery_whose_policy_seal_does_not_verify_is_refused(self) -> None:
        base = _envelope_tree("base", _REAL_FP)
        head = _envelope_tree("head", _OTHER_FP)
        head.recovery(_REAL_FP, _OTHER_FP,
                      policy_digest=re_est._policy_digest(
                          base.root / "root" / "lightweight-policy.json"))
        document = _sign_recovery(head, None)

        # The outgoing root signs its retirement commitment, and nothing else.
        verdict = re_est.classify(
            base.root, head.root,
            ["root/trustees.yaml", "root/trustees.public.pem",
             "root/lightweight-policy.json", "root/lightweight-policy.bundle",
             "root/recovery.json", "root/recovery.sig"],
            outgoing_key=re_est.outgoing_root_key(base.root),
            outgoing_verifier_for=lambda _path: token_verifier(document),
            root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("not signed by the key expected here", verdict.reason)

    def test_a_recovery_whose_policy_seal_verifies_is_admitted(self) -> None:
        """The control: the same tree, with the seal actually signed."""

        base = _envelope_tree("base", _REAL_FP)
        head = _envelope_tree("head", _OTHER_FP)
        head.recovery(_REAL_FP, _OTHER_FP,
                      policy_digest=re_est._policy_digest(
                          base.root / "root" / "lightweight-policy.json"))
        document = _sign_recovery(head, None)
        _bind_signature_digest(head, document)
        policy_bytes = (head.root / "root" / "lightweight-policy.json").read_bytes()

        verdict = re_est.classify(
            base.root, head.root,
            ["root/trustees.yaml", "root/trustees.public.pem",
             "root/lightweight-policy.json", "root/lightweight-policy.bundle",
             "root/recovery.json", "root/recovery.sig"],
            outgoing_key=re_est.outgoing_root_key(base.root),
            outgoing_verifier_for=lambda _path: lambda payload, signature: (
                bool(signature) and payload in (policy_bytes, document)),
            root_evidence=re_est.RootEvidence.absent())

        self.assertTrue(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.RECOVERY, verdict.reason)


class SealMustNotBeSatisfiableByTheIncomingKey(unittest.TestCase):
    """Kills `_seal_check -> trusted_key = incoming key` (or dropping trusted_key).

    Reviewed on r109: this class used to end by asserting that the swap *was*
    admitted, documenting the hole rather than closing it. `classify` now
    derives the outgoing key from `base` (tests/test_pin_uses_outgoing_key.py),
    so the assertion is flipped: naming the head's key is refused.
    """

    def test_naming_the_incoming_key_as_outgoing_is_refused(self) -> None:
        """The dangerous reading: "it is sealed, and the head's key says so"."""

        base = _envelope_tree("base", _REAL_FP)
        head = _envelope_tree("head", _OTHER_FP)
        head.recovery(_REAL_FP, _OTHER_FP,
                      policy_digest=re_est._policy_digest(
                          base.root / "root" / "lightweight-policy.json"))
        document = _sign_recovery(head, None)
        _bind_signature_digest(head, document)
        policy_bytes = (head.root / "root" / "lightweight-policy.json").read_bytes()

        # An attacker-controlled verifier: it accepts the policy seal *and* the
        # recovery commitment. That is exactly what a recovery signed by the
        # incoming key looks like to a check that does not pin the signer.
        verdict = re_est.classify(
            base.root, head.root,
            ["root/trustees.yaml", "root/trustees.public.pem",
             "root/lightweight-policy.json", "root/lightweight-policy.bundle",
             "root/recovery.json", "root/recovery.sig"],
            outgoing_verifier_for=lambda _path: lambda payload, signature: (
                bool(signature) and payload in (policy_bytes, document)),
            outgoing_key=head.root / "root" / "trustees.public.pem",
            root_evidence=re_est.RootEvidence.absent())

        # Every signature checks out against the head's key, which is exactly
        # why the key may not be the caller's to choose: the pin refuses before
        # any signature is consulted.
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertFalse(verdict.admitted, verdict.reason)


if __name__ == "__main__":
    unittest.main()
