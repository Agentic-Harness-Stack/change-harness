"""Unit tests for the local UI server's Content-Length parsing.

Content-Length is an ASCII decimal field (RFC 9110 ``1*DIGIT``). Bare ``int()``
silently normalises non-ASCII decimal digits, underscores and signs to a byte
count; the server must refuse those fail-closed so a peer cannot state a length
that a different HTTP parser reads differently (request-smuggling precondition).
"""

from __future__ import annotations

import unittest

from change_harness.local_ui.server import _parse_content_length


class ContentLengthParsingTests(unittest.TestCase):
    def test_plain_ascii_digits_are_accepted(self) -> None:
        for raw, expected in (
            ("0", 0),
            ("1", 1),
            ("10", 10),
            ("65536", 65536),
            (" 10 ", 10),  # OWS around the field value is legal
        ):
            with self.subTest(raw=raw):
                self.assertEqual(_parse_content_length(raw), expected)

    def test_non_ascii_decimal_digits_are_rejected(self) -> None:
        # These are all int()-parseable to a different byte count, which is the
        # exact silent-normalisation hazard the guard exists to prevent.
        for raw in (
            "１",  # fullwidth 1 -> int() == 1
            "１0",  # fullwidth 1 + ascii 0 -> int() == 10
            "١٠",  # Arabic-Indic 10 -> int() == 10
            "１２",  # fullwidth 12 -> int() == 12
            "²",  # superscript 2 -> int() raises, still invalid
        ):
            with self.subTest(raw=raw):
                self.assertIsNone(_parse_content_length(raw))

    def test_underscores_and_plus_sign_are_rejected(self) -> None:
        for raw in ("1_0", "+10", "1_2_3", "+0"):
            with self.subTest(raw=raw):
                self.assertIsNone(_parse_content_length(raw))

    def test_ascii_minus_is_preserved_for_existing_negative_length_path(self) -> None:
        # A negative length is still invalid, but keeps its established answer:
        # the caller's ``length <= 0`` branch reports ``ui.body.required``.
        self.assertEqual(_parse_content_length("-1"), -1)
        # A non-ASCII minus or non-ASCII digits after a minus are refused.
        for raw in ("－1", "-１", "−1"):
            with self.subTest(raw=raw):
                self.assertIsNone(_parse_content_length(raw))

    def test_non_numeric_and_missing_values_are_rejected(self) -> None:
        for raw in (None, "", "   ", "not-a-number", "1.5", "0x10", "1e3"):
            with self.subTest(raw=raw):
                self.assertIsNone(_parse_content_length(raw))

    def test_overlong_ascii_digit_run_is_rejected(self) -> None:
        # CPython 3.11+ caps decimal string conversion at 4300 digits.
        self.assertIsNone(_parse_content_length("1" * 5000))


if __name__ == "__main__":
    unittest.main()
