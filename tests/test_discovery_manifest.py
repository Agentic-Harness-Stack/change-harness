"""Guard unittest discovery before tests move into tier subdirectories.

The suite is discovered with ``python -m unittest discover -s tests``. Adding a
layer directory changes that discovery: a subdirectory without an ``__init__.py``
is skipped silently, and a move that misses one shrinks the suite without an
error. This test derives the expected IDs from the source tree with the same AST
manifest ``ch`` uses, then compares them with the IDs ``unittest`` actually
discovers.

Adding a test needs no manifest edit. A move, rename, or delete does: the source
manifest and discovery must agree, and the floors in ``discovery-manifest.json``
stop a bulk deletion from passing as a move.
"""

from __future__ import annotations

import fnmatch
import json
import unittest
from pathlib import Path

from change_harness.test_manifest import build_manifest

from discovery import (
    PATTERN,
    discover,
    failed_imports,
    failed_test_ids,
    is_placeholder_id,
    test_ids,
)
TESTS_ROOT = Path(__file__).resolve().parent
REPO_ROOT = TESTS_ROOT.parent
MANIFEST = TESTS_ROOT / "discovery-manifest.json"
SCHEMA = "change-harness/test-discovery-manifest/v0.1"


def _module_name(relative: str) -> str:
    return Path(relative).with_suffix("").as_posix().replace("/", ".")


def _module_for_id(test_id: str, modules: set[str]) -> str | None:
    matches = [module for module in modules if test_id.startswith(module + ".")]
    return max(matches, key=len) if matches else None


def _is_discoverable_id(test_id: str, modules: set[str]) -> bool:
    """Mirror unittest discovery: TestCase methods, not module-level functions."""

    module = _module_for_id(test_id, modules)
    if module is None:
        return False
    suffix = test_id[len(module) + 1 :].split(".")
    return len(suffix) == 2


class DiscoveryManifestTests(unittest.TestCase):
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
        # A module may be declared as requiring an optional dependency. If that
        # dependency is absent the module may fail to import; only such a real
        # import failure removes its tests from discovery.
        cls.optional = dict(cls.manifest.get("optional_modules", {}))

    def test_manifest_floor_still_covers_the_source_tree(self) -> None:
        self.assertEqual(self.manifest["schema"], SCHEMA)
        self.assertEqual(self.manifest["pattern"], PATTERN)
        self.assertGreaterEqual(
            len(self.test_files),
            self.manifest["minimum_test_file_count"],
            "test files disappeared; update discovery-manifest.json only for an "
            "intentional removal",
        )
        self.assertGreaterEqual(
            len(self.expected_ids),
            self.manifest["minimum_test_count"],
            "source test IDs disappeared; update discovery-manifest.json only for "
            "an intentional removal",
        )

    def test_optional_modules_are_still_present(self) -> None:
        for module, requirement in self.optional.items():
            with self.subTest(module=module):
                self.assertIn(
                    module,
                    self.modules,
                    f"{module} is listed as requiring {requirement!r} but the "
                    "source module no longer exists",
                )

    def test_discovery_matches_source_manifest(self) -> None:
        loader, suite = discover(str(TESTS_ROOT), PATTERN)
        actual = test_ids(suite)
        failures = failed_imports(loader)
        failed_modules = set(failures)
        pseudo_modules = failed_test_ids(actual)

        # A dependency-gated module may fail to import; every other failure is a
        # discovery regression. Requiring the pseudo-test id and the loader error
        # to name the same module keeps a missing file from masquerading as a
        # missing dependency.
        self.assertEqual(
            pseudo_modules,
            failed_modules,
            "unittest discovery produced import failures that loader.errors "
            "does not name, or vice versa",
        )
        # Declaring a module optional only excuses *that* dependency being
        # absent. An import error inside an installed package (a renamed symbol,
        # a syntax error) is a real regression and must still fail.
        unexplained = {
            module
            for module, missing in failures.items()
            if module not in self.optional
            or self.optional[module] not in missing
        }
        self.assertEqual(
            unexplained,
            set(),
            "test modules failed to import during discovery; fix the import or "
            "declare the optional dependency in discovery-manifest.json",
        )

        discovered = [test_id for test_id in actual if not is_placeholder_id(test_id)]
        # Only a *real* import failure removes a module's tests. Declaring an
        # optional dependency is not itself a removal: a module that degrades
        # gracefully is still discovered (its tests import and skip).
        expected = {
            test_id
            for test_id in self.expected_ids
            if _module_for_id(test_id, self.modules) not in failed_modules
        }
        # A module declared as needing an optional dependency that really is
        # absent keeps its tests in the manifest but contributes only a
        # placeholder to discovery, so those ids are neither in `expected` nor
        # `discovered`.
        excused = {
            test_id
            for test_id in self.expected_ids
            if _module_for_id(test_id, self.modules) in failed_modules
            and _module_for_id(test_id, self.modules) not in unexplained
        }
        self.assertEqual(
            sorted(discovered),
            sorted(expected),
            "unittest discovery and the source manifest disagree; a tier "
            "directory may be missing __init__.py, or a moved test must be "
            "updated in discovery-manifest.json",
        )
        # The set comparison above uses one tree for both sides, so a test that
        # disappears from *both* the AST and discovery looks consistent. The
        # manifest floors are the only thing that sees an inside-file loss, and
        # they only exist to catch a bulk deletion; a single renamed method is
        # exactly the kind of loss an author makes by accident, so the lost id
        # must be named here.
        lost = self.expected_ids - set(discovered) - excused
        self.assertEqual(
            lost,
            set(),
            "test methods declared in the source tree are not collected by "
            "unittest; a method may have been renamed (or merged) so discovery "
            "no longer sees it",
        )
        self.assertGreaterEqual(
            len(discovered),
            self.manifest["minimum_test_count"],
            "discovered test count fell below the manifest floor",
        )


if __name__ == "__main__":
    unittest.main()
