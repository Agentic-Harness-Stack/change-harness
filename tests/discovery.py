"""Read-only helpers for auditing what ``unittest`` discovery actually finds.

The suite is run with::

    python -m unittest discover -s tests

which walks ``tests/`` and, for every ``test*.py`` it reaches, imports the
module. Two failure modes are silent:

* a subdirectory without an ``__init__.py`` is skipped entirely, so tests that
  move into a tier directory shrink the suite with no error;
* a module that fails at import time becomes one synthetic
  ``_FailedTest('tests.test_foo', ...)`` entry, which reads as a single test
  instead of a lost module.

``discover()`` returns the loader together with the suite so a caller can tell
those apart from a real pass/fail signal. It never writes; it only reports what
the loader saw in *this* tree.
"""

from __future__ import annotations

import importlib.util
import re
import unittest

PATTERN = "test*.py"

# ``unittest.loader`` prefixes a placeholder id for every module it could not
# import: ``unittest.loader._FailedTest.<module>``.
_FAILED_TEST_ID = "unittest.loader._FailedTest."

# ``loader.errors`` starts each entry with the line unittest writes when the
# import fails: ``Failed to import test module: <name>``. The name is the module
# the loader tried to import (``test_foo`` for a flat tree).
_ERROR_MODULE_RE = re.compile(r"^Failed to import test module: (\S+)", re.MULTILINE)

# A genuine "dependency is not installed" failure is what ``unittest`` writes
# when the import statement cannot find the module. The text alone can be
# forged (a module may raise its own ``ImportError`` naming a package), so the
# name it reports is only a hint; ``failed_imports`` keeps it and the guard
# requires the dependency to be genuinely absent as well.
_MISSING_MODULE_RE = re.compile(
    r"(?:ModuleNotFoundError|ImportError): No module named '([\w.]+)'"
)


def discover(
    start_dir: str = "tests", pattern: str = PATTERN
) -> tuple[unittest.TestLoader, unittest.TestSuite]:
    """Return ``(loader, suite)`` for ``start_dir`` without running any test."""

    loader = unittest.TestLoader()
    suite = loader.discover(start_dir, pattern=pattern)
    return loader, suite


def iter_tests(suite: unittest.TestSuite) -> list[unittest.TestCase]:
    """Flatten nested suites into the concrete test cases they hold."""

    tests: list[unittest.TestCase] = []
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            tests.extend(iter_tests(item))
        else:
            tests.append(item)
    return tests


def test_ids(suite: unittest.TestSuite) -> list[str]:
    """Every test id the loader produced, including ``_FailedTest`` entries."""

    return [test.id() for test in iter_tests(suite)]


def is_placeholder_id(test_id: str) -> bool:
    """True for the synthetic id ``unittest`` uses for an unimportable module."""

    return test_id.startswith(_FAILED_TEST_ID)


def failed_test_ids(ids: list[str]) -> set[str]:
    """Modules that only appear in the ids because their import failed."""

    return {
        test_id[len(_FAILED_TEST_ID) :]
        for test_id in ids
        if test_id.startswith(_FAILED_TEST_ID)
    }


def failed_imports(loader: unittest.TestLoader) -> dict[str, set[str]]:
    """Map each module that failed to import to the modules it could not find.

    The set is empty when the failure is not a missing module (a syntax error or
    a bad name inside a package that *is* installed), so a caller can tell
    "the optional dependency is absent" from "the code is broken".
    """

    failures: dict[str, set[str]] = {}
    for error in loader.errors:
        modules = _ERROR_MODULE_RE.findall(error)
        if not modules:
            continue
        missing = set(_MISSING_MODULE_RE.findall(error))
        for module in modules:
            failures.setdefault(module, set()).update(missing)
    return failures


def dep_is_absent(name: str) -> bool:
    """True when ``name`` (or its top-level package) is not importable here.

    The import error text can be written by the module itself, so a declaration
    is only allowed to excuse a failure when the named package is really gone.
    """

    try:
        return importlib.util.find_spec(name.split(".")[0]) is None
    except (ImportError, ValueError, AttributeError):
        return True
