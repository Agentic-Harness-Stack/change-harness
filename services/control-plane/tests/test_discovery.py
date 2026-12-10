"""Guard discovery and counts for the control-plane service test tree.

The root ``unittest discover -s tests`` run cannot see this tree, so the
service CI job runs discovery here explicitly. This test compares the IDs
unittest discovers with the IDs derived from the sources, and enforces the
floors in ``discovery-manifest.json`` so a deleted or silently skipped service
test fails the job instead of shrinking the suite.
"""

from __future__ import annotations

import fnmatch
import json
import unittest
from collections.abc import Iterator
from pathlib import Path

from service_support import REPO_ROOT, TESTS_ROOT

from change_harness.evidence.test_manifest import build_manifest

MANIFEST = TESTS_ROOT / "discovery-manifest.json"
SCHEMA = "change-harness/test-discovery-manifest/v0.1"
PATTERN = "test*.py"


def _module_name(relative: str) -> str:
    return Path(relative).with_suffix("").as_posix().replace("/", ".")


def _module_for_id(test_id: str, modules: set[str]) -> str | None:
    matches = [module for module in modules if test_id.startswith(module + ".")]
    return max(matches, key=len) if matches else None


def _is_discoverable_id(test_id: str, modules: set[str]) -> bool:
    module = _module_for_id(test_id, modules)
    if module is None:
        return False
    suffix = test_id[len(module) + 1 :].split(".")
    return len(suffix) == 2


def _iter_test_cases(suite: unittest.TestSuite) -> Iterator[unittest.TestCase]:
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from _iter_test_cases(test)
        else:
            yield test


class ServiceDiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.source = build_manifest(TESTS_ROOT, root=REPO_ROOT)
        cls.test_files = [
            relative
            for relative in cls.source.files
            if fnmatch.fnmatch(Path(relative).name, PATTERN)
        ]
        cls.modules = {_module_name(relative) for relative in cls.test_files}
        cls.expected_ids = {
            test_id
            for test_id in cls.source.ids
            if _is_discoverable_id(test_id, cls.modules)
        }

    def test_service_tests_are_a_package(self) -> None:
        self.assertTrue((TESTS_ROOT / "__init__.py").is_file())
        self.assertTrue((TESTS_ROOT / "service_support.py").is_file())

    def test_manifest_floor_still_covers_the_source_tree(self) -> None:
        self.assertEqual(self.manifest["schema"], SCHEMA)
        self.assertEqual(self.manifest["pattern"], PATTERN)
        self.assertGreaterEqual(
            len(self.test_files),
            self.manifest["minimum_test_file_count"],
            "service test files disappeared; update discovery-manifest.json "
            "only for an intentional removal",
        )
        self.assertGreaterEqual(
            len(self.expected_ids),
            self.manifest["minimum_test_count"],
            "service test IDs disappeared; update discovery-manifest.json only "
            "for an intentional removal",
        )

    def test_discovery_matches_source_manifest(self) -> None:
        loader = unittest.TestLoader()
        suite = loader.discover(
            str(TESTS_ROOT), pattern=PATTERN, top_level_dir=str(TESTS_ROOT)
        )
        self.assertEqual(loader.errors, [])
        actual = sorted(test.id() for test in _iter_test_cases(suite))
        self.assertEqual(
            actual,
            sorted(self.expected_ids),
            "unittest discovery and the service source manifest disagree; a "
            "moved test must stay under services/control-plane/tests with an "
            "__init__.py",
        )
        self.assertGreaterEqual(
            len(actual),
            self.manifest["minimum_test_count"],
            "discovered service test count fell below the manifest floor",
        )


if __name__ == "__main__":
    unittest.main()
