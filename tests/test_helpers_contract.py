"""Keep test-to-test imports from creeping back (issue #322).

Fixture builders now live in ``helpers.py`` (a non-test module) instead of at
the top of ``test_verify.py``. These tests lock that in and keep the one
remaining cross-import as an explicit, shrink-only exception.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TESTS = REPO / "tests"

# Phase 2 still pending: test_verification_report_gate.py pulls five symbols
# out of test_trusted_evidence.py. That file also receives a BOM cleanup in
# PR #327, so the two changes are deliberately separated to avoid a cross-PR
# conflict. Remove this entry once phase 2 lands.
KNOWN_CROSS_IMPORTS: dict[str, frozenset[str]] = {
    "test_verification_report_gate.py": frozenset({"test_trusted_evidence"}),
}

_CROSS_IMPORT = re.compile(
    r"^\s*(?:from|import)\s+(test_[A-Za-z0-9_]+)", re.MULTILINE
)

_EXPECTED_FIXTURES = (
    "make_bundle",
    "make_admission",
    "make_verification",
    "make_quorum",
    "add_complete_admission",
    "make_permit",
)


class HelpersContractTests(unittest.TestCase):
    def test_helpers_module_exports_all_fixtures(self) -> None:
        path = TESTS / "helpers.py"
        self.assertTrue(path.is_file(), "tests/helpers.py must exist")
        text = path.read_text(encoding="utf-8")
        for name in _EXPECTED_FIXTURES:
            with self.subTest(name=name):
                self.assertIn("def %s(" % name, text)

    def test_no_unapproved_test_to_test_imports(self) -> None:
        violations: list[tuple[str, str]] = []
        for path in sorted(TESTS.glob("*.py")):
            text = path.read_text(encoding="utf-8", errors="replace")
            allowed = KNOWN_CROSS_IMPORTS.get(path.name, frozenset())
            for module in set(_CROSS_IMPORT.findall(text)) - set(allowed):
                violations.append((path.name, module))
        self.assertEqual(
            violations, [], "unapproved test-to-test imports: %s" % violations
        )

    def test_no_sys_path_bootstrap_in_former_importers(self) -> None:
        # The three redundant sys.path.insert calls existed only to make
        # `from test_verify import ...` resolvable.
        for name in (
            "test_cli_why_observe.py",
            "test_permit_issue_audit.py",
            "test_runtime.py",
        ):
            with self.subTest(name=name):
                text = (TESTS / name).read_text(encoding="utf-8")
                self.assertNotIn("sys.path.insert", text)

    def test_known_exception_is_still_real(self) -> None:
        # Ratchet: if phase 2 removes the last cross-import, this fails on
        # purpose so the exception entry above gets deleted too.
        text = (TESTS / "test_verification_report_gate.py").read_text(
            encoding="utf-8-sig"
        )
        self.assertIn("test_trusted_evidence", text)


if __name__ == "__main__":
    unittest.main()
