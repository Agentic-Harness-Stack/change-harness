"""Make a missing test dependency fail instead of silently skipping.

Adding PyYAML to the `test` extra fixes today. The structural problem is that a
suite which cannot run its own workflow-shape checks reports "OK (skipped=4)":
the shape is unverified, and the output looks the same as a clean run to anything
that counts failures rather than reading skip ids. The verdict already refuses
skips, which is why it was caught - but only after the PR was refused.

This test asserts the invariant that makes the class of bug impossible: every
third-party import the tests need to check shape is declared in the `test` extra.
It reads the marker instead of the dependency list, so adding a new yaml-gated
test without declaring the dependency fails here rather than in a PR verdict.
"""

from __future__ import annotations

import re
import unittest

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import REPO_ROOT, TESTS_ROOT
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import REPO_ROOT, TESTS_ROOT

PYPROJECT = REPO_ROOT / "pyproject.toml"
TESTS = TESTS_ROOT


def _test_extra() -> str:
    text = PYPROJECT.read_text(encoding="utf-8")
    head, _, tail = text.partition("[project.optional-dependencies]")
    if not tail:
        raise AssertionError("pyproject has no optional-dependencies section")
    block, _, _ = tail.partition("\n[")
    match = re.search(r"^test\s*=\s*\[(.*?)\]", block, re.S | re.M)
    if not match:
        raise AssertionError("no `test` extra in pyproject")
    return match.group(1)


class TestDependencyCoverageTests(unittest.TestCase):
    def test_yaml_is_declared_because_tests_skip_without_it(self) -> None:
        gated = []
        for path in TESTS.rglob("test_*.py"):
            source = path.read_text(encoding="utf-8")
            if re.search(r"^\s*if yaml is None:", source, re.M):
                gated.append(path.name)
        self.assertTrue(
            gated,
            "no yaml-gated tests found; if they were removed, delete this check",
        )
        extra = _test_extra()
        self.assertIn(
            "PyYAML",
            extra,
            "these files skip their workflow-shape checks without PyYAML, so the "
            "test extra must install it: " + ", ".join(sorted(gated)),
        )

    def test_every_skipped_dependency_is_declared(self) -> None:
        """Each `skipTest` naming an import must have that import in the extra."""
        mapping = {"PyYAML is not installed": "PyYAML", "PyNaCl": "PyNaCl"}
        extra = _test_extra()
        for path in TESTS.rglob("test_*.py"):
            source = path.read_text(encoding="utf-8")
            for marker, package in mapping.items():
                if marker in source and package not in extra:
                    self.fail(
                        f"{path.name} skips on '{marker}' but {package} is not in "
                        "the test extra"
                    )


if __name__ == "__main__":
    unittest.main()
