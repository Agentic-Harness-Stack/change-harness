"""Direct unit test of _outgoing_key_error's "base ships no key" branch.

Going through classify() cannot reach it: when base ships no
root/trustees.public.pem, outgoing_root_key(base) is None, so classify hits the
earlier "no key was supplied" refusal first. That is why the #586 review saw
this branch untested - it needs a direct call with a *different, existing* key
supplied, and a base tree that has no copy to compare against.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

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
from helpers import FP_OLD, _KEYS, _OTHER_FP, _OTHER_PEM, _REAL_FP  # noqa: E402
from helpers import Tree  # noqa: E402


class BaseWithoutAKeyHasNothingToCheckAgainst(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_a_base_tree_with_no_key_refuses_a_supplied_key(self) -> None:
        # base pins a fingerprint but ships no trustees.public.pem
        base = Tree(self.tmp / "base").trustees(_REAL_FP, None).policy(_REAL_FP)
        elsewhere = self.tmp / "elsewhere.pem"
        elsewhere.write_text(_OTHER_PEM, encoding="utf-8")
        self.assertFalse((base.root / "root" / "trustees.public.pem").exists())

        reason = re_est._outgoing_key_error(
            base.root, _REAL_FP, elsewhere, verifier_supplied=True)

        self.assertIsNotNone(reason, "a base with no key must refuse a supplied key")
        self.assertIn("ships no root/trustees.public.pem", reason)

    def test_a_base_with_the_right_key_accepts_a_matching_copy(self) -> None:
        """Control: with the key shipped, the same path is accepted."""

        base = Tree(self.tmp / "base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        copy = self.tmp / "copy.pem"
        copy.write_text(_KEYS[FP_OLD], encoding="utf-8")

        reason = re_est._outgoing_key_error(
            base.root, _REAL_FP, copy, verifier_supplied=True)

        self.assertIsNone(reason)


if __name__ == "__main__":
    unittest.main()
