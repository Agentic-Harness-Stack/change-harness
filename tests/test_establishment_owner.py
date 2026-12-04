"""Who may install a root, checked rather than assumed.

The bug these cases cover: `classify()` took a base tree, a head tree and a path
list, and no actor at all. `_establishment_verdict()` accepted an `owner`
argument and then dropped it before the call, so every non-empty name -
including one the repository had never named - received the same genesis
admission. The check below is only worth having if it can say *no*; the attack
case is the one that proves it can.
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

from change_harness import root_establishment as re_est  # noqa: E402
from tests.test_root_establishment import (  # noqa: E402
    _KEYS,
    _OTHER_FP,
    _OTHER_PEM,
    _REAL_FP,
    FP_OLD,
    Tree,
)

GENESIS_PATHS = [
    "root/trustees.yaml", "root/trustees.public.pem",
    "root/lightweight-policy.json", "root/lightweight-policy.bundle",
]
RECOVERY_PATHS = GENESIS_PATHS + ["root/recovery.json"]


class OwnerTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def tree(self, name: str) -> Tree:
        return Tree(self.tmp / name)

    def pinned_base(self) -> Tree:
        return (self.tree("base")
                .trustees(_REAL_FP, _KEYS[FP_OLD], ids=("ralf003", "co-owner"))
                .policy(_REAL_FP))

    # -- recovery: the actor must be a trustee of the root that exists ------

    def test_a_trustee_of_the_base_may_recover(self) -> None:
        base = self.pinned_base()
        # (fingerprint, pem, policy) - the recovery helper writes the
        # declaration; the head tree still has to ship a sealed policy.
        head = (self.tree("head")
                .trustees(_OTHER_FP, _OTHER_PEM)
                .policy(_OTHER_FP))
        head.recovery(_REAL_FP, _OTHER_FP)

        verdict = re_est.classify(base.root, head.root, RECOVERY_PATHS,
                                  owner="ralf003")

        self.assertEqual(verdict.kind, re_est.RECOVERY, verdict.reason)
        self.assertTrue(verdict.admitted)
        self.assertTrue(verdict.owner_verified,
                        "a recovery's actor is checked against the base trustees")

    def test_a_stranger_cannot_recover_the_root(self) -> None:
        """The attack the old signature allowed: any non-empty name sufficed."""
        base = self.pinned_base()
        head = (self.tree("head")
                .trustees(_OTHER_FP, _OTHER_PEM)
                .policy(_OTHER_FP))
        head.recovery(_REAL_FP, _OTHER_FP)

        verdict = re_est.classify(base.root, head.root, RECOVERY_PATHS,
                                  owner="attacker")

        self.assertEqual(verdict.kind, re_est.NOT_OWNER, verdict.reason)
        self.assertFalse(verdict.admitted)
        self.assertIn("attacker", verdict.reason)

    def test_the_incoming_tree_does_not_vouch_for_its_own_installer(self) -> None:
        """A PR that lists its author as trustee must not become admissible.

        Otherwise the check reads the attacker's own file and always passes.
        """
        base = self.pinned_base()
        head = (self.tree("head")
                .trustees(_OTHER_FP, _OTHER_PEM, ids=("attacker",))
                .policy(_OTHER_FP))
        head.recovery(_REAL_FP, _OTHER_FP)

        verdict = re_est.classify(base.root, head.root, RECOVERY_PATHS,
                                  owner="attacker")

        self.assertEqual(verdict.kind, re_est.NOT_OWNER, verdict.reason)
        self.assertFalse(verdict.admitted)

    def test_an_unreadable_base_trustees_cannot_vouch_for_anyone(self) -> None:
        """An unreadable list is "cannot check", not "nobody is listed"."""
        base = self.pinned_base()
        base.trustees(_REAL_FP, _KEYS[FP_OLD], ids=("ralf003",))
        missing = (self.tree("head")
                   .trustees(_OTHER_FP, _OTHER_PEM)
                   .policy(_OTHER_FP))
        missing.recovery(_REAL_FP, _OTHER_FP)
        # The policy in the base tree still pins a root, so this takes the
        # pinned branch - but the base's trustees list is gone, so there is
        # nothing to check an actor against.
        (base.root / "root" / "trustees.yaml").unlink()

        verdict = re_est.classify(base.root, missing.root, RECOVERY_PATHS,
                                  owner="ralf003")

        self.assertEqual(verdict.kind, re_est.NOT_OWNER, verdict.reason)
        self.assertFalse(verdict.admitted)
        self.assertIn("no readable root/trustees.yaml", verdict.reason)

    # -- genesis: no base trustees exist, and the verdict says so -----------

    def test_genesis_records_an_unverified_actor(self) -> None:
        base = self.tree("base")
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, GENESIS_PATHS,
                                  owner="new-adopter")

        self.assertEqual(verdict.kind, re_est.GENESIS, verdict.reason)
        self.assertEqual(verdict.owner, "new-adopter")
        self.assertFalse(verdict.owner_verified,
                         "nothing in a first ceremony can corroborate the actor")

    def test_genesis_still_requires_an_actor(self) -> None:
        base = self.tree("base")
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, GENESIS_PATHS)

        self.assertEqual(verdict.kind, re_est.NOT_ESTABLISHMENT, verdict.reason)
        self.assertFalse(verdict.admitted)

    def test_no_op_by_a_trustee_is_admitted(self) -> None:
        base = self.pinned_base()
        head = (self.tree("head")
                .trustees(_REAL_FP, _KEYS[FP_OLD], ids=("ralf003", "co-owner"))
                .policy(_REAL_FP))

        verdict = re_est.classify(base.root, head.root, GENESIS_PATHS,
                                  owner="co-owner")

        self.assertEqual(verdict.kind, re_est.NO_OP, verdict.reason)
        self.assertTrue(verdict.admitted)


if __name__ == "__main__":
    unittest.main()
