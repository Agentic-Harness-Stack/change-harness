"""ADR 0033: ``AUDITED_ESTABLISHMENT_REFS`` has exactly one source.

The set is a literal in ``src/change_harness/root/establishment_records.py`` because
the verifier has to import it; ``scripts/check_lightweight_trust.py`` imports
that same object instead of keeping a second copy. This module is the guard:
if the two ever became separate literals, a record could be reviewed for the
gate and unknown to the verifier (or the other way round) and nothing else
would notice.

It also pins the shape of every member, because the set is read as
``sha256:<64 lowercase hex>`` and a malformed member would silently match
nothing:

* it *is* the same object (not merely equal), so a future edit that copies the
  literal fails here;
* every member is the digest of a file under ``establishments/`` that parses
  under the record schema, which is the only thing a reviewed record can be.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import hashlib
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

from change_harness.root import establishment_records as records_mod  # noqa: E402
import check_lightweight_trust  # noqa: E402

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

#: Since ADR 0034 ``establishments/`` holds two kinds of reviewed value: a
#: record (``<slug>.json``) and a pin line (``<slug>.pin.json``). A bare
#: ``*.json`` glob mixes them, and the slug assertion below then compares a
#: record's slug against ``<slug>.pin`` - a failure about the wrong file.
_PIN_LINE_SUFFIX = ".pin.json"


def _record_files(directory: Path) -> list[Path]:
    """The establishment records under ``directory``, pin lines excluded."""

    return [
        path
        for path in directory.glob("*.json")
        if not path.name.endswith(_PIN_LINE_SUFFIX)
    ]


class ParityTests(unittest.TestCase):
    def test_the_script_reexports_the_same_object(self) -> None:
        self.assertIs(
            check_lightweight_trust.AUDITED_ESTABLISHMENT_REFS,
            records_mod.AUDITED_ESTABLISHMENT_REFS,
        )

    def test_the_sets_are_equal(self) -> None:
        self.assertEqual(
            sorted(check_lightweight_trust.AUDITED_ESTABLISHMENT_REFS),
            sorted(records_mod.AUDITED_ESTABLISHMENT_REFS),
        )

    def test_the_record_root_is_shared(self) -> None:
        self.assertEqual(
            check_lightweight_trust.ESTABLISHMENT_RECORD_ROOT,
            records_mod.RECORD_ROOT,
        )


class MemberShapeTests(unittest.TestCase):
    def test_every_member_is_a_sha256_digest(self) -> None:
        for member in records_mod.AUDITED_ESTABLISHMENT_REFS:
            with self.subTest(member=member):
                self.assertRegex(member, _SHA256_RE)

    def test_every_member_names_a_record_that_exists_and_parses(self) -> None:
        """Each digest must be the digest of a file under ``establishments/``.

        A digest that matches no file is a dead entry: it names a record
        nobody can supply, and R4 would refuse every change pointing at it with
        a reason that looks like the deployment's fault. This test fails at the
        commit that adds the entry, where the reviewer can see it.
        """

        directory = REPO_ROOT / records_mod.RECORD_ROOT
        by_digest: dict[str, Path] = {}
        if directory.is_dir():
            for path in sorted(_record_files(directory)):
                by_digest[records_mod.sha256_digest(path.read_bytes())] = path
        for member in records_mod.AUDITED_ESTABLISHMENT_REFS:
            with self.subTest(member=member):
                path = by_digest.get(member)
                self.assertIsNotNone(
                    path,
                    "%s names no file in %s/" % (member, records_mod.RECORD_ROOT))
                record = json.loads(path.read_text(encoding="utf-8-sig"))
                self.assertEqual(record.get("schema"), records_mod.RECORD_SCHEMA)

    def test_slug_is_the_file_stem(self) -> None:
        directory = REPO_ROOT / records_mod.RECORD_ROOT
        if not directory.is_dir():
            # ADR 0040 removed establishments/ and quarantined the audited set;
            # that empty state is a verified invariant, not a skip.
            self.assertEqual(sorted(records_mod.AUDITED_ESTABLISHMENT_REFS), [])
            return
        for path in sorted(_record_files(directory)):
            record = json.loads(path.read_text(encoding="utf-8-sig"))
            with self.subTest(path=path.name):
                self.assertEqual(records_mod.stable_slug(record.get("slug", "")),
                                 records_mod.stable_slug(path.stem))


if __name__ == "__main__":
    unittest.main()
