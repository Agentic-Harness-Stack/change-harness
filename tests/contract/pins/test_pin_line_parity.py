"""ADR 0034: ``AUDITED_PIN_LINES`` has exactly one source, and it is safe.

Mirrors ``tests/test_establishment_record_parity.py``. The set is a literal in
``src/change_harness/root/pin_lines.py`` because both the CLI (``ch pin apply``) and
the gate (``scripts/check_lightweight_trust.py``) read it;
``check_lightweight_trust`` re-exports the same object rather than copying it. If
the two ever became separate literals, a record could be reviewed for the tool
and unknown to the gate (or the other way round) and nothing else would notice.

It also pins the shape of every member (``sha256:<64 lowercase hex>``) and that
each one is the digest of a file under ``establishments/`` that parses as a
pin-line record - the only thing a reviewed entry can be.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SRC = REPO_ROOT / "src"
SCRIPTS = REPO_ROOT / "scripts"
for extra in (str(SRC), str(SCRIPTS)):
    if extra not in sys.path:
        sys.path.insert(0, extra)

from change_harness.root import pin_lines  # noqa: E402
import check_lightweight_trust  # noqa: E402

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


class ParityTests(unittest.TestCase):
    def test_the_script_reexports_the_same_object(self) -> None:
        self.assertIs(
            check_lightweight_trust.AUDITED_PIN_LINES,
            pin_lines.AUDITED_PIN_LINES,
        )

    def test_the_record_root_is_shared(self) -> None:
        self.assertEqual(
            check_lightweight_trust.PIN_LINE_RECORD_ROOT,
            pin_lines.PIN_LINE_ROOT,
        )


class MemberShapeTests(unittest.TestCase):
    def test_every_member_is_a_sha256_digest(self) -> None:
        for member in pin_lines.AUDITED_PIN_LINES:
            with self.subTest(member=member):
                self.assertRegex(member, _SHA256_RE)

    def test_every_member_names_a_record_that_exists_and_parses(self) -> None:
        directory = REPO_ROOT / pin_lines.PIN_LINE_ROOT
        by_digest: dict[str, Path] = {}
        if directory.is_dir():
            for path in sorted(directory.glob("*" + pin_lines.PIN_LINE_SUFFIX)):
                by_digest[pin_lines.sha256_digest(path.read_bytes())] = path
        for member in pin_lines.AUDITED_PIN_LINES:
            with self.subTest(member=member):
                path = by_digest.get(member)
                self.assertIsNotNone(
                    path, "%s names no file in %s/" % (member, pin_lines.PIN_LINE_ROOT))
                record = json.loads(path.read_text(encoding="utf-8-sig"))
                self.assertEqual(record.get("schema"), pin_lines.PIN_LINE_SCHEMA)


if __name__ == "__main__":
    unittest.main()
