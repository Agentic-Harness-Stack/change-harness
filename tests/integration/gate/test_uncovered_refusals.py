"""r111: cover the branches the #586 review found untested (B-3).

The #586 review ran three mutations that all survived - deleting each of
these checks left the suite green:

* `_outgoing_key_error`: "the base tree ships no root/trustees.public.pem";
* `_declaration_signature_error`: "policy_digest != the base tree's policy";
* `_declaration_signature_error`: "signature_digest != sha256(commitment)".

Each test below asserts *which* refusal fired, not just that the verdict is
TAMPERING: the recovery fixture has several rejection points, so a test that
only says "not admitted" would stay green when the one under test is deleted.
The mutation check in the task report deletes each guard in turn and confirms
the matching test goes red.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

from change_harness.root import root_establishment as re_est  # noqa: E402
from change_harness.root.root_establishment import (  # noqa: E402
    _policy_digest,
    _recovery_signing_body,
)

from helpers import (  # noqa: E402
    FP_OLD,
    _KEYS,
    _OTHER_FP,
    _OTHER_PEM,
    _REAL_FP,
    recovery_envelope,
)
from helpers import Tree  # noqa: E402

RECOVERY_PATHS = [
    "root/trustees.yaml", "root/trustees.public.pem",
    "root/lightweight-policy.json", "root/lightweight-policy.bundle",
    "root/recovery.json", "root/recovery.sig",
]


class TheUncoveredRefusalsBite(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def _build(self, *, policy_digest="auto", signature_digest=None):
        """A genuine-looking retirement; the two digests are what varies."""

        base = Tree(self.tmp / "base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = Tree(self.tmp / "head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        digest = (_policy_digest(base.root / "root" / "lightweight-policy.json")
                  if policy_digest == "auto" else policy_digest)
        head.recovery(_REAL_FP, _OTHER_FP, policy_digest=digest)

        declaration = json.loads(
            (head.root / "root" / "recovery.json").read_text(encoding="utf-8"))
        declaration["signature_digest"] = (
            signature_digest
            if signature_digest is not None
            else hashlib.sha256(_recovery_signing_body(declaration)).hexdigest())
        signed = _recovery_signing_body(declaration)
        (head.root / "root" / "recovery.json").write_text(
            json.dumps(declaration, indent=2), encoding="utf-8")
        (head.root / "root" / "recovery.sig").write_text(
            json.dumps(recovery_envelope(signed)), encoding="utf-8")
        return base, head

    def _verdict(self, base, head):
        # A verifier that accepts both signatures a real deployment makes, so
        # that the refusal under test is the only thing that can stop admission.
        verifier_for = lambda _policy: (
            lambda payload, signature: str(signature) in ("RECOVERY-SIG", "MEUCIQreal"))
        return re_est.classify(
            base.root, head.root, RECOVERY_PATHS,
            outgoing_key=re_est.outgoing_root_key(base.root),
            outgoing_verifier_for=verifier_for,
            root_evidence=re_est.RootEvidence.absent())

    def test_the_fixture_is_admitted_as_a_control(self) -> None:
        """Without this, a refused variant proves nothing about *which* guard."""

        base, head = self._build()
        verdict = self._verdict(base, head)
        self.assertEqual(verdict.kind, re_est.RECOVERY, verdict.reason)
        self.assertTrue(verdict.admitted, verdict.reason)

    def test_a_base_tree_that_ships_no_key_is_refused(self) -> None:
        base, head = self._build()
        key = base.root / "root" / "trustees.public.pem"
        saved = key.read_bytes()
        key.unlink()
        self.addCleanup(lambda: key.write_bytes(saved))

        verdict = self._verdict(base, head)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("no key was supplied", verdict.reason)

    def test_a_policy_digest_that_is_not_the_base_policy_is_refused(self) -> None:
        base, head = self._build(policy_digest="0" * 64)

        verdict = self._verdict(base, head)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("names the policy digest", verdict.reason)
        self.assertIn("the base tree's policy is", verdict.reason)

    def test_a_signature_digest_that_is_not_the_commitment_is_refused(self) -> None:
        base, head = self._build(signature_digest="f" * 64)

        verdict = self._verdict(base, head)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("is not the digest of its own commitment", verdict.reason)


if __name__ == "__main__":
    unittest.main()
