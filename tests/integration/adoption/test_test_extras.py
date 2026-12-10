"""Pin the ``test`` extra so a clean machine can run the whole suite without skips.

The evidence pipeline treats a skip as "asserts nothing" (issue #304): a run with
skips is reported as ``N skipped`` and cannot prove a green tree. Two visible
tests skip when a tool is absent:

* ``tests/test_gh_aw_attest.py`` - ``@unittest.skipUnless(HAVE_NACL, ...)``
* ``tests/test_tooling_baseline.py::ToolingBaselineTests::test_enforced_scope_is_lint_clean``
  - ``@unittest.skipUnless(shutil.which("ruff"), ...)``

``pyproject.toml`` used to declare ``test = []`` and left ruff undeclared, so
``pip install -e ".[test]"`` on a clean venv produced a skipped suite. These
tests are the anti-regression: the extra must *actually* carry both
distributions, parsed from ``pyproject.toml`` rather than matched as text.

Deliberately stdlib-only (``tomllib`` is 3.11+; ``requires-python`` is 3.12), and
no interpreter probing, so the result does not depend on which venv runs it.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import tomllib
import unittest
from pathlib import Path

REPO = repo_root()
PYPROJECT = REPO / "pyproject.toml"


def _pyproject() -> dict[str, object]:
    return tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))


def _optional_dependencies() -> dict[str, list[str]]:
    project = _pyproject()["project"]
    assert isinstance(project, dict)
    extras = project.get("optional-dependencies", {})
    assert isinstance(extras, dict)
    return extras


def _distribution_name(requirement: str) -> str:
    """Return the normalised distribution name of one PEP 508 requirement.

    Only the leading name matters for "is this package declared here?", so
    everything from the first specifier, marker, or whitespace is discarded,
    then PEP 503 normalisation (lowercase, runs of ``-``/``_``/``.`` to ``-``)
    keeps ``PyNaCl`` and ``pynacl`` comparable.
    """
    head = requirement
    for separator in (";", "=", "<", ">", "!", "~", "[", "(", " "):
        head = head.split(separator, 1)[0]
    return head.strip().lower().replace("_", "-").replace(".", "-")


def _names(extra: str) -> set[str]:
    declared = _optional_dependencies()
    if extra not in declared:
        raise AssertionError("pyproject.toml declares no %r extra" % extra)
    return {_distribution_name(requirement) for requirement in declared[extra]}


class TestExtraTests(unittest.TestCase):
    def test_pyproject_declares_a_test_extra(self) -> None:
        self.assertIn("test", _optional_dependencies())

    def test_test_extra_ships_pynacl(self) -> None:
        # 26 tests in tests/test_gh_aw_attest.py are skipUnless(HAVE_NACL).
        self.assertIn("pynacl", _names("test"))

    def test_test_extra_ships_ruff(self) -> None:
        # test_enforced_scope_is_lint_clean is skipUnless(which("ruff")).
        self.assertIn("ruff", _names("test"))

    def test_pynacl_and_ruff_do_not_leak_into_runtime_dependencies(self) -> None:
        # A consumer install must not pull in a signer or a linter.
        project = _pyproject()["project"]
        assert isinstance(project, dict)
        runtime = {
            _distribution_name(requirement)
            for requirement in project.get("dependencies", [])
        }
        self.assertNotIn("pynacl", runtime)
        self.assertNotIn("ruff", runtime)

    def test_test_extra_entries_carry_a_lower_bound(self) -> None:
        # A bare name is valid PEP 508 but pins nothing; the suite was proven
        # against a floor, so each entry must state one.
        for requirement in _optional_dependencies()["test"]:
            with self.subTest(requirement=requirement):
                self.assertRegex(requirement, r"^[A-Za-z0-9][A-Za-z0-9._-]*\s*>=")

    def test_test_extra_covers_both_skip_predicates(self) -> None:
        # The single assertion this file exists for: the two distributions that
        # gate a visible test must both live in the extra the evidence
        # pipelines install.
        missing = {"pynacl", "ruff"} - _names("test")
        self.assertEqual(missing, set(), "test extra is missing %s" % sorted(missing))


if __name__ == "__main__":
    unittest.main()
