"""r109: `classify` derives the outgoing key from `base`, not from the caller.

The hole this closes: `classify(..., outgoing_key=...)` took whatever path the
caller named as "the outgoing root's key" and built the recovery's verifier
against it. Nothing inside `classify` re-derived that key from the base tree,
so a caller that passed the **head's** key let a freshly generated root sign
its own swap: every signature checked out, and the change was admitted as a
recovery.

The production path (`verify.enforce`) happened to pass the base key, so this
was not exploitable there. It was still a contradiction between the code and
the sentence the design rests on - "a recovery is admitted on the old root's
signature" - and a trap for the next caller.

Each test below fails if the pin is removed and `outgoing_key` is believed
again. The mutation check in the task report runs exactly that edit.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import hashlib
import json
import sys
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

import tempfile  # noqa: E402

from helpers import Tree  # noqa: E402

RECOVERY_PATHS = [
    "root/trustees.yaml", "root/trustees.public.pem",
    "root/lightweight-policy.json", "root/lightweight-policy.bundle",
    "root/recovery.json", "root/recovery.sig",
]


class OutgoingKeyIsPinnedToTheBaseTree(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

        self.base = Tree(self.tmp / "base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        self.head = Tree(self.tmp / "head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        self.head.recovery(
            _REAL_FP, _OTHER_FP,
            policy_digest=_policy_digest(self.base.root / "root" / "lightweight-policy.json"))

        # A complete, genuine retirement: the outgoing root signs the
        # commitment, and recovery.sig carries that signature. Whether it is
        # *admitted* then turns on the key, which is what these tests measure.
        declaration = json.loads(
            (self.head.root / "root" / "recovery.json").read_text(encoding="utf-8"))
        declaration["signature_digest"] = hashlib.sha256(
            _recovery_signing_body(declaration)).hexdigest()
        self.signed_document = _recovery_signing_body(declaration)
        (self.head.root / "root" / "recovery.json").write_text(
            json.dumps(declaration, indent=2), encoding="utf-8")
        (self.head.root / "root" / "recovery.sig").write_text(
            json.dumps(recovery_envelope(self.signed_document)), encoding="utf-8")
        self.policy_bytes = (
            self.head.root / "root" / "lightweight-policy.json").read_bytes()

    def _everything_verifies(self, _path):
        """A verifier that accepts the two signatures a real deployment makes.

        It does not look at the key, because the key is exactly what these
        tests vary: with the caller's key believed, any signature it built
        would do, and the swap would be admitted.
        """

        return lambda payload, signature: bool(signature) and payload in (
            self.signed_document, self.policy_bytes)

    def _verdict(self, **kwargs):
        return re_est.classify(
            self.base.root, self.head.root, RECOVERY_PATHS,
            outgoing_verifier_for=self._everything_verifies, **kwargs,
            root_evidence=re_est.RootEvidence.absent())

    def test_the_head_key_as_outgoing_is_tampering(self) -> None:
        """The probe: "old root" is the head's own key, so it signs itself."""

        verdict = self._verdict(
            outgoing_key=self.head.root / "root" / "trustees.public.pem")

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("not the root the base tree pins", verdict.reason)

    def test_a_copy_of_the_head_key_outside_the_tree_is_tampering(self) -> None:
        """The mismatch is decided by the key's digest, not by its location."""

        copied = self.tmp / "elsewhere.pem"
        copied.write_text(_OTHER_PEM, encoding="utf-8")

        verdict = self._verdict(outgoing_key=copied)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_no_key_at_all_is_tampering(self) -> None:
        """A verifier with no key is ambiguous: which key is it bound to?"""

        verdict = self._verdict()

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("no key was supplied", verdict.reason)

    def test_no_key_and_no_verifier_keeps_the_original_refusal(self) -> None:
        """The established behaviour for a caller that supplies neither.

        `classify` refuses a recovery it cannot check; the reason names the
        missing verifier, because that is what the caller has to add. Adding
        the key alone still refuses (no verifier), so the pin never turns a
        refusal into an admission.
        """

        verdict = re_est.classify(self.base.root, self.head.root, RECOVERY_PATHS, root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("no verifier", verdict.reason)

    def test_an_unreadable_pem_is_tampering(self) -> None:
        not_a_key = self.tmp / "garbage.pem"
        not_a_key.write_text("not a pem", encoding="utf-8")

        verdict = self._verdict(outgoing_key=not_a_key)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_the_base_key_is_admitted(self) -> None:
        """The control: the pin admits the genuine retirement.

        The caller passes the base key *at its base location*. It is the same
        file `verify.enforce` passes, so this is the production call.
        """

        verdict = self._verdict(outgoing_key=re_est.outgoing_root_key(self.base.root))

        self.assertEqual(verdict.kind, re_est.RECOVERY, verdict.reason)
        self.assertTrue(verdict.admitted, verdict.reason)

    def test_an_identical_copy_of_the_base_key_is_admitted(self) -> None:
        """Same key, different path: allowed, because the key is what matters."""

        copy = self.tmp / "base-copy.pem"
        copy.write_text(_KEYS[FP_OLD], encoding="utf-8")

        verdict = self._verdict(outgoing_key=copy)

        self.assertEqual(verdict.kind, re_est.RECOVERY, verdict.reason)

    def test_the_head_key_through_classify_for_actor_is_tampering(self) -> None:
        """The entry point CI uses must refuse the same way."""

        verdict = re_est.classify_for_actor(
            self.base.root, self.head.root, RECOVERY_PATHS,
            "owner", lambda _actor: True,
            outgoing_key=self.head.root / "root" / "trustees.public.pem",
            outgoing_verifier_for=self._everything_verifies,
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertFalse(verdict.owner_verified, "a refusal must not carry authority")


if __name__ == "__main__":
    unittest.main()
