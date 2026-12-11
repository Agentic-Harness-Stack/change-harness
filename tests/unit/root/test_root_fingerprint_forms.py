"""A fingerprint names a key, whichever way it is written.

``_normalise`` used to strip every non-hex character. That conflated the colon
separated form ``scripts/ceremony/root_keygen.mjs`` prints with bare hex -- which is the
behaviour the classifier needs -- but it corrupted the ``sha256:`` form this
repository uses for every other digest: the literal ``sha256`` contributed its
own hex characters, so ``sha256:<correct key>`` read as a *different* key.

The checks below pin both halves: the forms that must agree, and the
discrimination that must survive.
"""

import pathlib
import sys
import tempfile
import unittest
from pathlib import Path

try:
    from tests.paths import TESTS_ROOT, repo_root
except ImportError:
    from paths import TESTS_ROOT, repo_root

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

from helpers import FP_OLD, Tree, _KEYS, _fingerprint_of  # noqa: E402
from change_harness.root import root_establishment as re_est  # noqa: E402


def _colon(plain: str) -> str:
    return ":".join(plain[i:i + 2] for i in range(0, len(plain), 2))


class FingerprintForm(unittest.TestCase):
    def setUp(self) -> None:
        pem = _KEYS[FP_OLD]
        self.pem = pem
        self.plain = _fingerprint_of(pem).replace(":", "")
        self.colon = _colon(self.plain)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        Tree(pathlib.Path(tmp.name)).trustees(self.colon, pem).policy(self.colon)
        self.tree = pathlib.Path(tmp.name)

    def _other(self) -> str:
        return _fingerprint_of(self.pem.replace(
            "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE",
            "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAF")).replace(":", "")

    def _shape_only(self, fingerprint: str):
        # These cases are about how a fingerprint is *written*, not about a
        # signature; the seal is a shape check here, and verification by a real
        # key is covered in test_root_establishment. Without this, every case
        # would pass or fail on the seal rather than on the normalisation.
        return re_est._consistency_error(
            self.tree, re_est._normalise(fingerprint), verify_seal=False)

    def test_colon_form_matches_what_keygen_prints(self):
        self.assertIsNone(self._shape_only(self.colon))

    def test_sha256_prefixed_form_names_the_same_key(self):
        self.assertEqual(re_est._normalise("sha256:" + self.plain),
                         re_est._normalise(self.plain))

    def test_sha256_form_is_consistent(self):
        self.assertIsNone(self._shape_only("sha256:" + self.plain))

    def test_uppercase_form_is_accepted(self):
        self.assertIsNone(self._shape_only(self.colon.upper()))

    def test_a_different_key_is_still_rejected(self):
        self.assertIsNotNone(self._shape_only(self._other()))

    def test_a_different_key_in_sha256_form_is_still_rejected(self):
        """The fix must not turn the prefix handling into a wildcard."""
        self.assertIsNotNone(self._shape_only("sha256:" + self._other()))

    def test_prefix_variants_are_all_the_same_key(self):
        """`sha-256:`, `SHA256:` and `sha256 :` must not each mean something else."""
        canonical = re_est._normalise(self.plain)
        for written in (self.colon, "sha256:" + self.plain,
                        "sha-256:" + self.plain, "SHA256:" + self.plain,
                        "sha256:" + self.colon):
            self.assertEqual(re_est._normalise(written), canonical, written)

    def test_a_bare_prefix_digests_nothing(self):
        """`sha256:` with no digest behind it is not a name for any key."""
        self.assertIsNone(re_est._normalise("sha256:"))

    def test_a_short_fingerprint_keeps_its_old_meaning(self):
        """Narrow inputs are not canonically sized; the fix must not touch them.

        These shapes appear as fixtures in ``test_root_establishment.py``, so a
        change here would rewrite the meaning of tests that were written for a
        different purpose. The old implementation stripped non-hex characters
        and lowercased; that is exactly what still happens.
        """
        self.assertEqual(re_est._normalise("11:c9:af:83"), "11c9af83")
        self.assertEqual(re_est._normalise("  abcd  "), "abcd")

    def test_unusable_input_is_still_none(self):
        for value in ("", "   ", "-----", None, 123):
            self.assertIsNone(re_est._normalise(value), repr(value))


if __name__ == "__main__":
    unittest.main()
