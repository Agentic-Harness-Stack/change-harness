from __future__ import annotations

import hashlib
import unittest

from change_harness import verify
from change_harness.canonical import canonical_bytes, digest


class CanonicalTests(unittest.TestCase):
    def test_canonical_bytes_are_sorted_compact_utf8(self) -> None:
        self.assertEqual(
            canonical_bytes({"b": 2, "a": "é"}),
            b'{"a":"\xc3\xa9","b":2}',
        )

    def test_digest_matches_sha256(self) -> None:
        value = {"b": 2, "a": 1}
        expected = "sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()
        self.assertEqual(digest(value), expected)

    def test_verify_reexports_the_same_helpers(self) -> None:
        self.assertIs(verify.canonical_bytes, canonical_bytes)
        self.assertIs(verify.digest, digest)


if __name__ == "__main__":
    unittest.main()
