"""Keep test-to-test imports from creeping back (issue #322).

Fixture builders now live in ``helpers.py`` (a non-test module) instead of at
the top of ``test_verify.py``. These tests lock that in and keep the one
remaining cross-import as an explicit, shrink-only exception.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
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

    def test_former_importers_no_longer_import_test_verify(self) -> None:
        # The actual debt #322 removes: importing another *test* module, which
        # silently loads its TestCase classes.
        for name in (
            "test_cli_why_observe.py",
            "test_permit_issue_audit.py",
            "test_permit.py",
            "test_report.py",
            "test_runtime.py",
            "test_verify.py",
        ):
            with self.subTest(name=name):
                text = (TESTS / name).read_text(encoding="utf-8")
                self.assertNotIn("from test_verify import", text)
                self.assertNotIn("import test_verify", text)

    def _helpers_importers(self) -> list[tuple[str, str]]:
        importers: list[tuple[str, str]] = []
        for path in sorted(TESTS.glob("test_*.py")):
            text = path.read_text(encoding="utf-8")
            if re.search(r"^\s*from helpers import", text, re.MULTILINE):
                importers.append((path.name, text))
        return importers

    def test_every_helpers_importer_has_one_bounded_bootstrap(self) -> None:
        # `python -m unittest tests.test_<name>` loads a module as part of the
        # `tests` package, where `tests/` is NOT on sys.path. Every module that
        # imports `helpers` therefore needs exactly one bootstrap, placed
        # *before* the import, pointing at the tests directory. Ratchet the
        # whole importer set instead of a hand-maintained allowlist: a new
        # importer that forgets the bootstrap fails here immediately, and the
        # workaround cannot spread or multiply. Removing it entirely is part
        # of the #317 layering work.
        importers = self._helpers_importers()
        self.assertTrue(importers, "no helpers importers found")
        for name, text in importers:
            with self.subTest(name=name):
                self.assertEqual(
                    text.count("sys.path.insert"), 1,
                    "%s must have exactly one bounded bootstrap" % name,
                )
                self.assertIn("resolve().parent", text)
                self.assertLess(
                    text.index("sys.path.insert"),
                    text.index("from helpers import"),
                    "%s bootstrap must precede the helpers import" % name,
                )

    def test_helpers_importers_are_importable_as_package_modules(self) -> None:
        # Static shape checks are not enough: prove the package-style import
        # that CI uses (`python -m unittest tests.test_runtime -v`) also works
        # for every other helpers consumer. A missing bootstrap surfaces here
        # as a real ModuleNotFoundError instead of a silent gap.
        env = dict(os.environ)
        env["PYTHONPATH"] = (
            str(REPO / "src") + os.pathsep + env.get("PYTHONPATH", "")
        )
        for name, _text in self._helpers_importers():
            module = "tests." + name[: -len(".py")]
            with self.subTest(module=module):
                result = subprocess.run(
                    [sys.executable, "-c",
                     "import importlib; importlib.import_module(%r)" % module],
                    cwd=REPO, env=env, capture_output=True, text=True,
                )
                self.assertEqual(
                    result.returncode, 0,
                    "%s failed package-style import:\n%s" % (
                        module, result.stderr),
                )

    def test_known_exception_is_still_real(self) -> None:
        # Ratchet: if phase 2 removes the last cross-import, this fails on
        # purpose so the exception entry above gets deleted too.
        text = (TESTS / "test_verification_report_gate.py").read_text(
            encoding="utf-8-sig"
        )
        self.assertIn("test_trusted_evidence", text)


if __name__ == "__main__":
    unittest.main()
