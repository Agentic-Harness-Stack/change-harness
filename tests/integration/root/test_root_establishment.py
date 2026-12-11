"""Tests for the root establishment classifier.

The cases here are the design. Two of them exist because an earlier draft
admitted something it should have refused:

    deletion     a classifier reading only the base tree answers RECOVERY for a
                 pull request whose purpose is to delete the root it retires
    undeclared   a genuine recovery and a silent root swap produce the same two
                 trees, differing only by a file an earlier draft ignored

Both are kept as regression tests, because a design that cannot fail these is
not the design in the header of the module.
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
from change_harness.root.root_establishment import _policy_digest, _recovery_signing_body  # noqa: E402

from helpers import (  # noqa: E402
    FP_OLD,
    Tree,
    _KEYS,
    _OTHER_FP,
    _OTHER_PEM,
    _REAL_FP,
    recovery_commitment,
    recovery_envelope,
    token_verifier,
)


class EstablishmentTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def tree(self, name: str) -> Tree:
        return Tree(self.tmp / name)

    # -- genesis ------------------------------------------------------------

    def test_first_root_commit_is_genesis(self) -> None:
        """A brand-new adopter installing a root for the first time."""
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.GENESIS, verdict.reason)
        self.assertTrue(verdict.admitted)

    def test_scaffolded_but_unsealed_is_still_genesis(self) -> None:
        """A half-finished ceremony is the first root, not a broken one."""
        base = self.tree("base").policy("", sealed=False)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.GENESIS, verdict.reason)

    # -- recovery -----------------------------------------------------------

    def test_declared_recovery_is_admitted(self) -> None:
        """A real retirement: a different key, a declaration saying so, and the
        outgoing root's signature over the policy it is retiring from."""

        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head_tree = head
        base_policy_bytes = (base.root / "root" / "lightweight-policy.json").read_bytes()

        def recovery(*args, **kwargs):
            kwargs["policy_digest"] = _policy_digest(base.root / "root" / "lightweight-policy.json")
            made = Tree.recovery(head_tree, *args, **kwargs)
            declaration = json.loads(
                (made.root / "root" / "recovery.json").read_text(encoding="utf-8"))
            declaration["signature_digest"] = hashlib.sha256(
                _recovery_signing_body(declaration)).hexdigest()
            signed_document = _recovery_signing_body(declaration)
            (made.root / "root" / "recovery.json").write_text(
                json.dumps(declaration, indent=2), encoding="utf-8")
            (made.root / "root" / "recovery.sig").write_text(
                json.dumps(recovery_envelope(signed_document)), encoding="utf-8")
            return made, signed_document

        head, signed_document = recovery(_REAL_FP, _OTHER_FP)
        policy_bytes = (head.root / "root" / "lightweight-policy.json").read_bytes()

        def verifier_for(path):
            # The outgoing root signs this recovery's commitment; the incoming
            # key signs the new policy. A token verifier that accepts only
            # those bytes models a real deployment that held the old key.
            return lambda payload, signature: bool(signature) and (
                payload == signed_document or payload == policy_bytes)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle",
            "root/recovery.json", "root/recovery.sig"],
            outgoing_key=re_est.outgoing_root_key(base.root),
            outgoing_verifier_for=verifier_for,
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.RECOVERY, verdict.reason)
        self.assertTrue(verdict.admitted)
        self.assertNotEqual(policy_bytes, base_policy_bytes)

    def _compromised_recovery(self, base_epoch: int, head_epoch: int):
        """A recovery declaring kind=compromised, with the given policy epochs."""

        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)

        for tree, epoch in ((base, base_epoch), (head, head_epoch)):
            policy_path = tree.root / "root" / "lightweight-policy.json"
            document = json.loads(policy_path.read_text(encoding="utf-8"))
            document["epoch"] = epoch
            policy_path.write_text(json.dumps(document, indent=2), encoding="utf-8")

        def recovery(*args, **kwargs):
            kwargs["policy_digest"] = _policy_digest(
                base.root / "root" / "lightweight-policy.json")
            made = Tree.recovery(head, *args, **kwargs)
            declaration = json.loads(
                (made.root / "root" / "recovery.json").read_text(encoding="utf-8"))
            declaration["kind"] = "compromised"
            body = _recovery_signing_body(declaration)
            declaration["signature_digest"] = hashlib.sha256(body).hexdigest()
            (made.root / "root" / "recovery.json").write_text(
                json.dumps(declaration, indent=2), encoding="utf-8")
            (made.root / "root" / "recovery.sig").write_text(
                json.dumps(recovery_envelope(body)), encoding="utf-8")
            return made, body

        made, body = recovery(_REAL_FP, _OTHER_FP)
        policy_bytes = (made.root / "root" / "lightweight-policy.json").read_bytes()

        def verifier_for(path):
            return lambda payload, signature: bool(signature) and (
                payload == body or payload == policy_bytes)

        verdict = re_est.classify(base.root, made.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle",
            "root/recovery.json", "root/recovery.sig"],
            outgoing_key=re_est.outgoing_root_key(base.root),
            outgoing_verifier_for=verifier_for,
            root_evidence=re_est.RootEvidence.absent())
        return verdict

    def test_compromised_recovery_without_an_epoch_advance_is_refused(self) -> None:
        """ADR 0028 promises a compromised recovery revokes outstanding permits.

        verify.live_binding_errors enforces that by refusing permits with a stale
        epoch, so the promise only holds if the epoch actually moves. Accepting the
        label without the effect would leave every outstanding permit valid while
        the declaration says the old root is compromised.
        """

        verdict = self._compromised_recovery(base_epoch=1, head_epoch=1)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("epoch", verdict.reason)

    def test_compromised_recovery_with_an_epoch_advance_is_admitted(self) -> None:
        """The same trees, one number different: the effect makes it legitimate."""

        verdict = self._compromised_recovery(base_epoch=1, head_epoch=2)
        self.assertEqual(verdict.kind, re_est.RECOVERY, verdict.reason)
        self.assertTrue(verdict.admitted)

    def _keyless_recovery(self, *, kind="lost-key"):
        """Trees for retiring a key the deployment does not hold (ADR 0028's case)."""

        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)

        def recovery(*args, **kwargs):
            kwargs["policy_digest"] = _policy_digest(
                base.root / "root" / "lightweight-policy.json")
            made = Tree.recovery(head, *args, **kwargs)
            declaration = json.loads(
                (made.root / "root" / "recovery.json").read_text(encoding="utf-8"))
            declaration["kind"] = kind
            body = _recovery_signing_body(declaration)
            declaration["signature_digest"] = hashlib.sha256(body).hexdigest()
            (made.root / "root" / "recovery.json").write_text(
                json.dumps(declaration, indent=2), encoding="utf-8")
            return made, body

        made, _body = recovery(_REAL_FP, _OTHER_FP)
        changed = ["root/trustees.yaml", "root/trustees.public.pem",
                   "root/lightweight-policy.json", "root/lightweight-policy.bundle",
                   "root/recovery.json"]
        return base, made, changed

    def test_an_unknowable_ledger_does_not_admit(self) -> None:
        """The three-state distinction must survive the wiring.

        The first version of RootEvidence had boolean fields, and the caller mapped
        ledger's unknowable verdict onto authorized=False. proves_unused then read as
        True and an unknowable ledger was accepted as proof of non-use - the exact
        collapse #593 exists to prevent, reintroduced one layer up.
        """

        base, head, changed = self._keyless_recovery()
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed,
            owner="the-owner", authority=lambda who: True,
            root_evidence=re_est.RootEvidence(
                verdict="unknowable", detail="every event predates root_key_id"))
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_an_unrecognised_verdict_does_not_admit(self) -> None:
        """proves_unused matches one exact value; nothing else is trusted."""

        base, head, changed = self._keyless_recovery()
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed,
            owner="the-owner", authority=lambda who: True,
            root_evidence=re_est.RootEvidence(verdict="probably-fine"))
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_classify_never_admits_a_keyless_retirement(self) -> None:
        """classify() has neither actor nor evidence; it can only name the case."""

        base, head, changed = self._keyless_recovery()
        verdict = re_est.classify(base.root, head.root, changed,
                                  root_evidence=re_est.RootEvidence.absent())
        self.assertEqual(verdict.kind, re_est.RETIREMENT_WITHOUT_KEY, verdict.reason)
        self.assertFalse(verdict.admitted)
        self.assertNotIn(verdict.kind, re_est.ADMITTED)

    def test_classify_refuses_to_be_called_without_evidence(self) -> None:
        """The keyword is required, so "forgot to wire it" cannot compile.

        #599's whole defect was a caller that never passed evidence and got a
        default of None, which the classifier read as "not proven unused" and
        therefore as tampering. Removing the default turns that silent bug into
        a TypeError at the call site.
        """

        base, head, changed = self._keyless_recovery()
        with self.assertRaises(TypeError):
            re_est.classify(base.root, head.root, changed)  # type: ignore[call-arg]
        with self.assertRaises(TypeError):
            re_est.classify_for_actor(  # type: ignore[call-arg]
                base.root, head.root, changed, "owner", lambda _who: True)

    def test_absent_evidence_is_not_not_involved(self) -> None:
        """Absence and "the ledger says unused" must be different values."""

        self.assertNotEqual(re_est.RootEvidence.absent().verdict, "not-involved")
        self.assertFalse(re_est.RootEvidence.absent().proves_unused)
        self.assertFalse(re_est.RootEvidence(None).proves_unused)  # type: ignore[arg-type]

    def test_owner_plus_proof_of_non_use_admits(self) -> None:
        """ADR 0028: the key never existed, the owner says so, the ledger agrees."""

        base, head, changed = self._keyless_recovery()
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed,
            owner="the-owner", authority=lambda who: True,
            root_evidence=re_est.RootEvidence(
                verdict="not-involved", detail="no event names this key"))
        self.assertEqual(verdict.kind, re_est.RETIREMENT_WITHOUT_KEY, verdict.reason)
        self.assertTrue(verdict.admitted)
        self.assertTrue(verdict.owner_verified)

    def test_ownership_alone_does_not_admit(self) -> None:
        """The hole: write access plus a fresh key would swap any root."""

        base, head, changed = self._keyless_recovery()
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed,
            owner="the-owner", authority=lambda who: True,
            root_evidence=re_est.RootEvidence.absent())
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_an_unreadable_ledger_proves_nothing(self) -> None:
        base, head, changed = self._keyless_recovery()
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed,
            owner="the-owner", authority=lambda who: True,
            root_evidence=re_est.RootEvidence(
                verdict="unknowable", detail="ledger branch missing or unreadable"))
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_evidence_that_the_key_was_used_blocks(self) -> None:
        base, head, changed = self._keyless_recovery()
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed,
            owner="the-owner", authority=lambda who: True,
            root_evidence=re_est.RootEvidence(
                verdict="authorized", detail="consumed at seq 7"))
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_a_stranger_with_proof_is_refused(self) -> None:
        """Evidence does not substitute for ownership."""

        base, head, changed = self._keyless_recovery()
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed,
            owner="a-stranger", authority=lambda who: False,
            root_evidence=re_est.RootEvidence(verdict="not-involved"))
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_an_unanswerable_authority_refuses(self) -> None:
        """None means 'could not establish'. Absence is not admission."""

        base, head, changed = self._keyless_recovery()
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed,
            owner="the-owner", authority=lambda who: None,
            root_evidence=re_est.RootEvidence(verdict="not-involved"))
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_a_compromised_key_cannot_use_the_keyless_path(self) -> None:
        """A leaked key signs, so its recovery must be signed and bump the epoch."""

        base, head, changed = self._keyless_recovery(kind="compromised")
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed,
            owner="the-owner", authority=lambda who: True,
            root_evidence=re_est.RootEvidence(verdict="not-involved"))
        self.assertNotEqual(verdict.kind, re_est.RETIREMENT_WITHOUT_KEY)
        self.assertFalse(verdict.admitted)

    def test_a_missing_owner_is_refused_even_when_authority_says_yes(self) -> None:
        """The owner gate must stand on its own.

        Without this case, deleting the 'not owner' check leaves every other test
        green, because they all either pass an owner or fail the authority call.
        """

        base, head, changed = self._keyless_recovery()
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed,
            owner=None, authority=lambda who: True,
            root_evidence=re_est.RootEvidence(verdict="not-involved"))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.OWNER_NOT_ESTABLISHED, verdict.reason)

    def test_compromised_is_refused_on_the_keyless_path_even_with_epoch_advanced(self) -> None:
        """A leak must not be handled as a loss.

        The compromised test above fails the epoch check first, so it would stay green
        even if compromised were allowed onto the keyless path. This one advances the
        epoch - so the epoch gate passes - leaving kind as the only thing that refuses.
        """

        base, head, changed = self._keyless_recovery(kind="compromised")

        for tree, epoch in ((base, 1), (head, 2)):
            policy_path = tree.root / "root" / "lightweight-policy.json"
            document = json.loads(policy_path.read_text(encoding="utf-8"))
            document["epoch"] = epoch
            policy_path.write_text(json.dumps(document, indent=2), encoding="utf-8")

        verdict = re_est.classify_for_actor(
            base.root, head.root, changed,
            owner="the-owner", authority=lambda who: True,
            root_evidence=re_est.RootEvidence(verdict="not-involved"))
        self.assertNotEqual(verdict.kind, re_est.RETIREMENT_WITHOUT_KEY, verdict.reason)
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_declared_recovery_is_admitted_through_classify_for_actor(self) -> None:
        """The same genuine retirement, but through the entry point CI uses.

        `verify.enforce` calls `classify_for_actor`, never `classify`. An earlier
        draft of this change computed the verdict with the outgoing key and then
        recomputed it *without* one and returned the second answer, so every
        recovery - genuine or not - was refused as `tampering` because "no
        verifier was supplied". Calling `classify` alone passed; the production
        path never did. This test exercises the production path so the two
        cannot diverge again.
        """

        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head_tree = head

        def recovery(*args, **kwargs):
            kwargs["policy_digest"] = _policy_digest(base.root / "root" / "lightweight-policy.json")
            made = Tree.recovery(head_tree, *args, **kwargs)
            declaration = json.loads(
                (made.root / "root" / "recovery.json").read_text(encoding="utf-8"))
            declaration["signature_digest"] = hashlib.sha256(
                _recovery_signing_body(declaration)).hexdigest()
            signed_document = _recovery_signing_body(declaration)
            (made.root / "root" / "recovery.json").write_text(
                json.dumps(declaration, indent=2), encoding="utf-8")
            (made.root / "root" / "recovery.sig").write_text(
                json.dumps(recovery_envelope(signed_document)), encoding="utf-8")
            return made, signed_document

        head, signed_document = recovery(_REAL_FP, _OTHER_FP)
        policy_bytes = (head.root / "root" / "lightweight-policy.json").read_bytes()

        def verifier_for(path):
            return lambda payload, signature: bool(signature) and (
                payload == signed_document or payload == policy_bytes)

        verdict = re_est.classify_for_actor(
            base.root, head.root, [
                "root/trustees.yaml", "root/trustees.public.pem",
                "root/lightweight-policy.json", "root/lightweight-policy.bundle",
                "root/recovery.json", "root/recovery.sig"],
            "owner", lambda _actor: True,
            outgoing_key=re_est.outgoing_root_key(base.root),
            outgoing_verifier_for=verifier_for,
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.RECOVERY, verdict.reason)
        self.assertTrue(verdict.admitted)

    def test_recovery_signed_only_by_the_incoming_key_is_refused(self) -> None:
        """The whole hole: a fresh key repoints the root and signs everything.

        New Ed25519-style key in trustees.public.pem, trustees.yaml and policy
        repointed, old bundle untouched, a valid-looking recovery.json. Every
        check except "was this signed by the key being retired" passes. An
        authority that always refuses is supplied to prove the answer does not
        come from a login.
        """

        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head.recovery(_REAL_FP, _OTHER_FP)

        called = []

        def authority(_actor):
            called.append(_actor)
            return False

        verdict = re_est.classify_for_actor(
            base.root, head.root,
            ["root/trustees.yaml", "root/trustees.public.pem",
             "root/lightweight-policy.json", "root/lightweight-policy.bundle",
             "root/recovery.json"],
            "outsider", authority,
            root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted, verdict.reason)
        # Refused. A keyless retirement consults the actor before the evidence,
        # so an outsider is stopped at ownership rather than at the seal. Which
        # gate fired first is not the point; what matters is that it is never
        # admitted on the keyless path without evidence.
        self.assertNotEqual(verdict.kind, re_est.RETIREMENT_WITHOUT_KEY, verdict.reason)
        self.assertTrue(
            called,
            "a retirement without a signature must consult the actor: "
            "ownership is the credential that replaces the missing key",
        )

        # And a verifier that only accepts bytes nobody signed cannot rescue it.
        verdict = re_est.classify(
            base.root, head.root,
            ["root/trustees.yaml", "root/trustees.public.pem",
             "root/lightweight-policy.json", "root/lightweight-policy.bundle",
             "root/recovery.json"],
            outgoing_verifier_for=lambda path: token_verifier(b"someone else's policy"),
            root_evidence=re_est.RootEvidence.absent())
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_recovery_that_reinstalls_the_same_key_is_not_a_recovery(self) -> None:
        """Declaring a retirement of the key you are installing means nothing."""
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        base_policy_bytes = (base.root / "root" / "lightweight-policy.json").read_bytes()
        head_tree = head
        head.recovery(_REAL_FP, _REAL_FP,
                      policy_digest=_policy_digest(base.root / "root" / "lightweight-policy.json"),
                      signature_digest="0" * 64)
        declaration = json.loads(
            (head.root / "root" / "recovery.json").read_text(encoding="utf-8"))
        # A same-key change is a no-op, not a retirement: a signature that
        # proves nothing gets refused (recovery.sig on the allowlist is checked
        # harder than an ordinary file), so leave it out.

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle",
            "root/recovery.json"],
            outgoing_verifier_for=lambda path: (
                lambda payload, signature: bool(signature) and payload in (
                    base_policy_bytes, (head.root / "root" / "lightweight-policy.json").read_bytes(),
                    recovery_commitment(declaration))),
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.NO_OP, verdict.reason)

    def test_a_root_swap_signed_by_nobody_is_refused_end_to_end(self) -> None:
        """The probe that reopened #579, as a test.

        Attacker: a fresh key in trustees.public.pem, trustees.yaml and the
        policy repointed at it, the old bundle untouched, and a well-formed
        recovery.json. An authority that always refuses is supplied, to prove
        the answer does not come from a login. Before the seal was verified,
        this was `recovery`, admitted. It must be `tampering`.
        """

        from change_harness.verification import verify as verify_mod

        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head.recovery(_REAL_FP, _OTHER_FP)

        called: list = []

        def authority(_actor):
            called.append(_actor)
            return False

        verdict = verify_mod._establishment_verdict(
            base_tree=base.root, head_tree=head.root, owner="outsider",
            changed=["root/trustees.yaml", "root/trustees.public.pem",
                     "root/lightweight-policy.json",
                     "root/lightweight-policy.bundle", "root/recovery.json"],
            authority=authority,
            root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted, verdict.reason)
        # Refused, and not via the keyless path: no evidence of non-use was
        # supplied, which is exactly what an attacker cannot produce.
        self.assertNotEqual(verdict.kind, re_est.RETIREMENT_WITHOUT_KEY, verdict.reason)
        self.assertTrue(
            called,
            "a retirement without a signature must consult the actor: "
            "ownership is the credential that replaces the missing key",
        )

    def test_a_seal_that_verifies_but_is_not_bound_to_the_recovery_is_refused(self) -> None:
        """A valid old-key signature over *something else* is not a recovery.

        The seal proves the key exists. The commitment is what binds it to this
        retirement; without a signature_digest naming the commitment, an
        attacker who copies an old signature over an unrelated document gets
        nothing.
        """

        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head.recovery(_REAL_FP, _OTHER_FP,
                      policy_digest=_policy_digest(base.root / "root" / "lightweight-policy.json"))
        (head.root / "root" / "recovery.sig").write_text(json.dumps({
            "schema": "change-harness/root-signature/v0.1",
            "document": "recovery.json",
            "key_id": "adopted-root",
            "fingerprint": "sha256:" + "0" * 64,
            "signature": "STOLEN-SIG",
        }), encoding="utf-8")

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle",
            "root/recovery.json", "root/recovery.sig"],
            outgoing_verifier_for=lambda path: lambda payload, signature: True,
            root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted, verdict.reason)

    def test_recovery_signature_outside_the_declaration_is_refused(self) -> None:
        """A recovery.sig with nothing being retired is evidence of a dodge."""

        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        (head.root / "root" / "recovery.sig").write_text(
            json.dumps(recovery_envelope(b"whatever")), encoding="utf-8")

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle", "root/recovery.sig"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("recovery.sig", verdict.reason)

    def test_an_unreadable_bundle_is_refused_not_guessed(self) -> None:
        """A bundle in neither known layout refuses; it does not fail open."""

        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        (head.root / "root" / "lightweight-policy.bundle").write_text(
            json.dumps({"something": "else"}), encoding="utf-8")
        head.recovery(_REAL_FP, _OTHER_FP,
                      policy_digest=_policy_digest(base.root / "root" / "lightweight-policy.json"),
                      signature_digest="0" * 64)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle",
            "root/recovery.json"],
            outgoing_verifier_for=lambda path: lambda payload, signature: True,
            root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted, verdict.reason)

    # -- the two regressions ------------------------------------------------

    def test_deleting_the_root_cannot_pose_as_a_first_ceremony(self) -> None:
        """Reading only the base tree admits this. The classifier must not."""
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertFalse(verdict.admitted)
        self.assertIn("no root/trustees.yaml", verdict.reason)

    def test_swapping_the_root_without_a_declaration_is_refused(self) -> None:
        """Same two trees as a real recovery; only recovery.json differs."""
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.NOT_DECLARED, verdict.reason)
        self.assertFalse(verdict.admitted)

    # -- scope --------------------------------------------------------------

    def test_establishment_cannot_smuggle_a_source_change(self) -> None:
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "src/change_harness/verify.py"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.NOT_ESTABLISHMENT, verdict.reason)
        self.assertFalse(verdict.admitted)

    # -- the declaration has to mean something ------------------------------

    def test_declaration_retiring_the_wrong_root_is_tampering(self) -> None:
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head.recovery(_OTHER_FP, _OTHER_FP)   # retires the key it installs

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle", "root/recovery.json"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_declaration_without_last_seen_ref_is_refused(self) -> None:
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head.recovery(_REAL_FP, _OTHER_FP, last_seen=None)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle", "root/recovery.json"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("last_seen_ref", verdict.reason)

    def test_claiming_a_retirement_with_nothing_pinned_is_refused(self) -> None:
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head.recovery(FP_OLD, _REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle", "root/recovery.json"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    # -- internal consistency and the seal ----------------------------------

    def test_genesis_may_install_a_policy_that_cannot_yet_be_sealed(
            self) -> None:
        """The first ceremony has no key to sign with, and that is the point.

        This case used to demand TAMPERING for an unsealed incoming policy on
        an empty base - the same demand a recovery makes. For genesis that
        demand cannot be met: the key that would seal the policy is the key
        being installed. Verified on this repository's own tree, the old
        rule refused a real first ceremony with "no signature bundle beside
        trust-policy.json" while the tree was otherwise consistent.
        """

        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(
            _REAL_FP, sealed=False)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.GENESIS, verdict.reason)
        self.assertTrue(verdict.admitted)

    def test_genesis_still_needs_the_identity_to_agree(self) -> None:
        """Relaxing the seal must not relax consistency.

        Same unsealed genesis as above, but the policy names a different root
        than trustees.yaml. The bundle requirement is gone; the check that
        makes the ceremony a ceremony is not.
        """

        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(
            _OTHER_FP, sealed=False)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_recovery_still_requires_a_sealed_policy(self) -> None:
        """A deployment that had a root can still sign.

        An unsealed recovery claims a retirement it cannot confirm with the
        key it is retiring.
        """

        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(
            _OTHER_FP, sealed=False)
        head.recovery(_REAL_FP, _OTHER_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/recovery.json"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("not sealed", verdict.reason)

    def test_a_dot_slash_prefix_is_the_same_path(self) -> None:
        """`git diff --name-only ./root` prints `./root/...`.

        The allowlist is written without it; comparing the two literally turns
        a legitimate ceremony into NOT_ESTABLISHMENT on an argument format.
        """

        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "./root/trustees.yaml", "./root/trustees.public.pem",
            "./root/lightweight-policy.json",
            "./root/lightweight-policy.bundle"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.GENESIS, verdict.reason)

    def test_literal_unsigned_seal_is_refused(self) -> None:
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(
            _REAL_FP, signature="UNSIGNED")

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("UNSIGNED", verdict.reason)

    def test_pinned_fingerprint_must_match_the_shipped_public_key(self) -> None:
        """The check that no gate performs today."""
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(FP_OLD, _KEYS[FP_OLD]).policy(FP_OLD)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("root/trustees.public.pem", verdict.reason)


if __name__ == "__main__":
    unittest.main()
