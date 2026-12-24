from __future__ import annotations

import unittest

from change_harness.review.reviewers import _runner_contains_secret


class ReviewerRunnerSecretTests(unittest.TestCase):
    def test_prose_private_key_phrase_is_not_secret_material(self) -> None:
        text = '{"findings":[{"message":"Store the private key outside the repo; PKCS#8 private key is documented."}]}'
        self.assertFalse(_runner_contains_secret(text, []))
        self.assertFalse(_runner_contains_secret(text, ["PRIVATE KEY"]))

    def test_real_pem_block_and_configured_secret_are_still_rejected(self) -> None:
        pem = "-----BEGIN PRIVATE KEY-----\nSECRET-DATA\n-----END PRIVATE KEY-----\n"
        self.assertTrue(_runner_contains_secret(pem, []))
        self.assertTrue(_runner_contains_secret('{"v":"abcSECRET123xyz"}', ["abcSECRET123xyz"]))

    def test_known_token_patterns_are_still_rejected(self) -> None:
        self.assertTrue(_runner_contains_secret('{"token":"ghp_' + "a" * 30 + '"}', []))


if __name__ == "__main__":
    unittest.main()
