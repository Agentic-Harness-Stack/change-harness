"""Verification-chain inputs must fail closed on ambiguous JSON.

The signature check covers the raw bytes of a bundle/permit while structural
verification judges the parsed object. ``json.loads`` silently resolves
duplicate keys (last wins) and accepts the non-standard ``NaN``/``Infinity``
constants, so the two boundaries can disagree about what a document says.
These tests pin that ``strict_json_loads`` refuses such documents and that both
CLI ``_read`` entry points propagate that refusal to the caller.

Read-only with respect to the repository: all documents are built in memory or
inside ``tempfile.TemporaryDirectory``. No test-to-test imports.
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from change_harness.admission_cli import _read as admission_read
from change_harness.cli.main import _read as cli_read
from change_harness.cli.main import main as cli_main
from change_harness.verification.verify import strict_json_loads


class StrictJsonLoadsTests(unittest.TestCase):
    """The shared parser refuses spellings with more than one meaning."""

    def test_accepts_unambiguous_document(self) -> None:
        parsed = strict_json_loads('{"schema": "v1", "n": 3}')
        self.assertEqual(parsed, {"schema": "v1", "n": 3})

    def test_refuses_duplicate_top_level_key(self) -> None:
        with self.assertRaises(ValueError) as caught:
            strict_json_loads('{"verdict": "FAIL", "verdict": "PASS"}')
        self.assertIn("duplicate JSON key", str(caught.exception))

    def test_refuses_duplicate_nested_key(self) -> None:
        with self.assertRaises(ValueError):
            strict_json_loads(
                '{"gate_verdict": {"verdict": "FAIL", "verdict": "PASS"}}'
            )

    def test_refuses_nan_constant(self) -> None:
        with self.assertRaises(ValueError) as caught:
            strict_json_loads('{"epoch": NaN}')
        self.assertIn("non-finite JSON constant", str(caught.exception))

    def test_refuses_infinity_constant(self) -> None:
        for spelling in ("Infinity", "-Infinity"):
            with self.subTest(spelling=spelling), self.assertRaises(ValueError):
                strict_json_loads(f'{{"epoch": {spelling}}}')

    def test_refuses_duplicate_inside_list_object(self) -> None:
        with self.assertRaises(ValueError):
            strict_json_loads('{"revoked": [{"key_id": "a", "key_id": "b"}]}')

    def test_refuses_overflowing_number_that_decodes_to_inf(self) -> None:
        # ``1e999`` decodes to inf via parse_float, never reaching
        # parse_constant; this is the bypass a constant-only guard misses.
        with self.assertRaises(ValueError) as caught:
            strict_json_loads('{"epoch": 1e999}')
        self.assertIn("non-finite JSON number", str(caught.exception))

    def test_accepts_large_but_finite_number(self) -> None:
        parsed = strict_json_loads('{"n": 1e100}')
        self.assertEqual(parsed, {"n": 1e100})


class CliReadFailClosedTests(unittest.TestCase):
    """Both CLI readers surface the refusal instead of last-wins resolution."""

    def _write(self, directory: str, text: str) -> Path:
        path = Path(directory) / "doc.json"
        path.write_text(text, encoding="utf-8")
        return path

    def test_both_readers_accept_clean_document(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, '{"a": 1}')
            for label, reader in (("cli", cli_read), ("admission", admission_read)):
                with self.subTest(reader=label):
                    raw, parsed = reader(path)
                    self.assertEqual(raw, b'{"a": 1}')
                    self.assertEqual(parsed, {"a": 1})

    def test_both_readers_refuse_duplicate_key(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, '{"verdict": "FAIL", "verdict": "PASS"}')
            for label, reader in (("cli", cli_read), ("admission", admission_read)):
                with self.subTest(reader=label), self.assertRaises(ValueError):
                    reader(path)

    def test_both_readers_refuse_non_finite_constant(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, '{"n": NaN}')
            for label, reader in (("cli", cli_read), ("admission", admission_read)):
                with self.subTest(reader=label), self.assertRaises(ValueError):
                    reader(path)

    def test_both_readers_refuse_bom_prefixed_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "doc.json"
            path.write_bytes(
                b'\xef\xbb\xbf{"a": 1, "a": 2}'
            )
            for label, reader in (("cli", cli_read), ("admission", admission_read)):
                with self.subTest(reader=label), self.assertRaises(ValueError):
                    reader(path)


class CommandRefusalTests(unittest.TestCase):
    """Commands refuse ambiguous input with structured JSON, no traceback."""

    def _doc(self, directory: str, text: str, name: str = "doc.json") -> Path:
        path = Path(directory) / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_cli_verify_refuses_duplicate_key_as_structured_error(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            evil = self._doc(d, '{"verdict": "FAIL", "verdict": "PASS"}', "evil.json")
            clean = self._doc(d, '{"schema": "change-harness/evidence-bundle/v0.1"}', "clean.json")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = cli_main(["verify", "--bundle", str(evil), "--permit", str(clean)])
            self.assertEqual(rc, 1)
            payload = json.loads(out.getvalue())
            self.assertFalse(payload["ok"])
            self.assertTrue(any("malformed input" in e for e in payload["errors"]))

    def test_cli_verify_refuses_overflowing_number(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            evil = self._doc(d, '{"epoch": 1e999}', "evil.json")
            clean = self._doc(d, '{"schema": "x"}', "clean.json")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = cli_main(["verify", "--bundle", str(evil), "--permit", str(clean)])
            self.assertEqual(rc, 1)
            payload = json.loads(out.getvalue())
            self.assertFalse(payload["ok"])


if __name__ == "__main__":
    unittest.main()
