"""Keep test-to-test imports out of the suite (issue #322).

All shared fixtures now live in ``helpers.py`` (a non-test module). Phase 2
moved the last five symbols out of ``test_trusted_evidence.py`` as well, so the
suite is free of test-to-test imports and no allowance list remains.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import REPO_ROOT, TESTS_ROOT
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import REPO_ROOT, TESTS_ROOT

REPO = REPO_ROOT
TESTS = TESTS_ROOT

_CROSS_IMPORT = re.compile(
    r"^\s*(?:from|import)\s+(?:tests\.)?(test_[A-Za-z0-9_]+)", re.MULTILINE
)

# `python -m unittest tests.test_<name>` loads a module as part of the
# `tests` package, where `tests/` is NOT on sys.path. While `scripts/` is not
# an importable package (#317), one bounded bootstrap per helpers importer is
# still required. Match the exact form so the ratchet cannot be satisfied by
# one of the unrelated `src/`/`scripts/` path tweaks those modules also carry.
_TESTS_BOOTSTRAP = re.compile(
    r"sys\.path\.insert\(0,\s*str\((?:Path\(__file__\)\.resolve\(\)\.parent|TESTS_ROOT)\)\)"
)

_EXPECTED_FIXTURES = (
    "make_bundle",
    "make_admission",
    "make_verification",
    "make_quorum",
    "add_complete_admission",
    "make_permit",
    "expected_manifest",
    "test_evidence",
    "subject_evidence",
)

# Anchored at line start so the assertion strings in this very module do not
# count as redefinitions.
_DUPLICATE_FIXTURE = re.compile(
    r"^def (_test_evidence|_subject_evidence|_expected_manifest)\(",
    re.MULTILINE,
)


class HelpersContractTests(unittest.TestCase):
    def test_helpers_module_exports_all_fixtures(self) -> None:
        path = TESTS / "helpers.py"
        self.assertTrue(path.is_file(), "tests/helpers.py must exist")
        text = path.read_text(encoding="utf-8")
        for name in _EXPECTED_FIXTURES:
            with self.subTest(name=name):
                self.assertIn("def %s(" % name, text)

    def test_suite_has_zero_test_to_test_imports(self) -> None:
        # Zero tolerance, no allowlist. Both `from test_X import ...` and
        # `from tests.test_X import ...` load another module's TestCase classes
        # and regress #322; the package spelling must not bypass the ratchet.
        violations: list[tuple[str, str]] = []
        for path in sorted(TESTS.rglob("*.py")):
            text = path.read_text(encoding="utf-8", errors="replace")
            for module in set(_CROSS_IMPORT.findall(text)):
                violations.append((path.relative_to(TESTS).as_posix(), module))
        self.assertEqual(
            violations, [], "test-to-test imports: %s" % violations
        )

    def test_evidence_fixtures_are_not_redefined_in_test_modules(self) -> None:
        # Phase 2 removed the private copies from test_trusted_evidence.py.
        # Ratchet against reintroducing duplicate builders in a test module.
        for path in sorted(TESTS.rglob("test_*.py")):
            name = path.relative_to(TESTS).as_posix()
            with self.subTest(name=name):
                text = path.read_text(encoding="utf-8", errors="replace")
                self.assertIsNone(
                    _DUPLICATE_FIXTURE.search(text),
                    "%s redefines a shared evidence fixture" % name,
                )

    def test_former_importers_no_longer_import_test_verify(self) -> None:
        # The phase 1 debt: importing another *test* module, which silently
        # loads its TestCase classes.
        for name in (
            "integration/cli/test_cli_why_observe.py",
            "integration/cli/test_permit_issue_audit.py",
            "unit/admission/test_permit.py",
            "unit/reporting/test_report.py",
            "e2e/test_runtime.py",
            "unit/admission/test_verify.py",
        ):
            with self.subTest(name=name):
                text = (TESTS / name).read_text(encoding="utf-8")
                self.assertNotIn("from test_verify import", text)
                self.assertNotIn("import test_verify", text)

    def _helpers_importers(self) -> list[tuple[str, str]]:
        importers: list[tuple[str, str]] = []
        for path in sorted(TESTS.rglob("test_*.py")):
            text = path.read_text(encoding="utf-8")
            if re.search(r"^\s*from helpers import", text, re.MULTILINE):
                importers.append((path.relative_to(TESTS).as_posix(), text))
        return importers

    def test_every_helpers_importer_has_one_bounded_bootstrap(self) -> None:
        # Ratchet the whole importer set instead of a hand-maintained list: a
        # new importer that forgets the bootstrap fails immediately, and the
        # workaround cannot spread or multiply. Removing it entirely is part of
        # the #317 layering work.
        importers = self._helpers_importers()
        self.assertTrue(importers, "no helpers importers found")
        for name, text in importers:
            with self.subTest(name=name):
                self.assertEqual(
                    len(_TESTS_BOOTSTRAP.findall(text)), 1,
                    "%s must have exactly one tests-directory bootstrap" % name,
                )
                self.assertLess(
                    _TESTS_BOOTSTRAP.search(text).start(),
                    text.index("from helpers import"),
                    "%s bootstrap must precede the helpers import" % name,
                )

    def test_helpers_importers_are_importable_as_package_modules(self) -> None:
        # Static shape checks are not enough: prove the package-style import
        # that CI uses (`python -m unittest tests.e2e.test_runtime -v`) also
        # works for every other helpers consumer. A missing bootstrap surfaces
        # here as a real ModuleNotFoundError instead of a silent gap.
        env = dict(os.environ)
        env["PYTHONPATH"] = (
            str(REPO / "src") + os.pathsep + env.get("PYTHONPATH", "")
        )
        for name, _text in self._helpers_importers():
            module = "tests." + name[: -len(".py")].replace("/", ".")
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


if __name__ == "__main__":
    unittest.main()
