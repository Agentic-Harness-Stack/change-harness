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

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from change_harness import root_establishment as re_est  # noqa: E402

from helpers import (  # noqa: E402
    FP_OLD,
    Tree,
    _KEYS,
    _OTHER_FP,
    _OTHER_PEM,
    _REAL_FP,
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
            "root/lightweight-policy.json", "root/lightweight-policy.bundle"])

        self.assertEqual(verdict.kind, re_est.GENESIS, verdict.reason)
        self.assertTrue(verdict.admitted)

    def test_scaffolded_but_unsealed_is_still_genesis(self) -> None:
        """A half-finished ceremony is the first root, not a broken one."""
        base = self.tree("base").policy("", sealed=False)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle"])

        self.assertEqual(verdict.kind, re_est.GENESIS, verdict.reason)

    # -- recovery -----------------------------------------------------------

    def test_declared_recovery_is_admitted(self) -> None:
        """A real retirement: a different key, and a declaration saying so."""
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head.recovery(_REAL_FP, _OTHER_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle",
            "root/recovery.json"])

        self.assertEqual(verdict.kind, re_est.RECOVERY, verdict.reason)
        self.assertTrue(verdict.admitted)

    def test_recovery_that_reinstalls_the_same_key_is_not_a_recovery(self) -> None:
        """Declaring a retirement of the key you are installing means nothing."""
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head.recovery(_REAL_FP, _REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle",
            "root/recovery.json"])

        self.assertEqual(verdict.kind, re_est.NO_OP, verdict.reason)

    # -- the two regressions ------------------------------------------------

    def test_deleting_the_root_cannot_pose_as_a_first_ceremony(self) -> None:
        """Reading only the base tree admits this. The classifier must not."""
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle"])

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertFalse(verdict.admitted)
        self.assertIn("no root/trustees.yaml", verdict.reason)

    def test_swapping_the_root_without_a_declaration_is_refused(self) -> None:
        """Same two trees as a real recovery; only recovery.json differs."""
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle"])

        self.assertEqual(verdict.kind, re_est.NOT_DECLARED, verdict.reason)
        self.assertFalse(verdict.admitted)

    # -- scope --------------------------------------------------------------

    def test_establishment_cannot_smuggle_a_source_change(self) -> None:
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "src/change_harness/verify.py"])

        self.assertEqual(verdict.kind, re_est.NOT_ESTABLISHMENT, verdict.reason)
        self.assertFalse(verdict.admitted)

    # -- the declaration has to mean something ------------------------------

    def test_declaration_retiring_the_wrong_root_is_tampering(self) -> None:
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head.recovery(_OTHER_FP, _OTHER_FP)   # retires the key it installs

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle", "root/recovery.json"])

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_declaration_without_last_seen_ref_is_refused(self) -> None:
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head.recovery(_REAL_FP, _OTHER_FP, last_seen=None)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle", "root/recovery.json"])

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("last_seen_ref", verdict.reason)

    def test_claiming_a_retirement_with_nothing_pinned_is_refused(self) -> None:
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head.recovery(FP_OLD, _REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle", "root/recovery.json"])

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
            "root/lightweight-policy.json"])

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
            "root/lightweight-policy.json"])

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
            "root/lightweight-policy.json", "root/recovery.json"])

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
            "./root/lightweight-policy.bundle"])

        self.assertEqual(verdict.kind, re_est.GENESIS, verdict.reason)

    def test_literal_unsigned_seal_is_refused(self) -> None:
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(
            _REAL_FP, signature="UNSIGNED")

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle"])

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("UNSIGNED", verdict.reason)

    def test_pinned_fingerprint_must_match_the_shipped_public_key(self) -> None:
        """The check that no gate performs today."""
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(FP_OLD, _KEYS[FP_OLD]).policy(FP_OLD)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle"])

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("root/trustees.public.pem", verdict.reason)


if __name__ == "__main__":
    unittest.main()
