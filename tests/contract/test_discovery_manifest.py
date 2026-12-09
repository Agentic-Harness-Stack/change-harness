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

if __package__ and __package__.split(".")[0] == "tests":
    from tests.discovery import (
        PATTERN,
        dep_is_absent,
        discover,
        failed_imports,
        failed_test_ids,
        is_placeholder_id,
        test_ids,
    )
    from tests.paths import REPO_ROOT, TESTS_ROOT, repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from discovery import (
        PATTERN,
        dep_is_absent,
        discover,
        failed_imports,
        failed_test_ids,
        is_placeholder_id,
        test_ids,
    )
    from paths import REPO_ROOT, TESTS_ROOT, repo_root

from change_harness.evidence.test_manifest import build_manifest

MANIFEST = TESTS_ROOT / "discovery-manifest.json"
SCHEMA = "change-harness/test-discovery-manifest/v0.1"
SERVICE_TESTS = REPO_ROOT / "services" / "control-plane" / "tests"
SERVICE_MANIFEST = SERVICE_TESTS / "discovery-manifest.json"
# These protect the core distribution or the one-image build, so they stay in
# the root R1 tree. Every other test_control_plane_* file is a service test.
ROOT_SERVICE_FILES = {
    "test_control_plane_hosts.py",
    "test_control_plane_import_boundary.py",
    "test_control_plane_packaging.py",
}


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

    def test_repo_root_is_independent_of_caller_depth(self) -> None:
        for start in (TESTS_ROOT, TESTS_ROOT / "__init__.py", REPO_ROOT / "src"):
            with self.subTest(start=start):
                self.assertEqual(repo_root(start), REPO_ROOT)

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
        # a syntax error) is a real regression and must still fail, and a module
        # can write its own ImportError naming any package, so the named package
        # must also be genuinely gone before the declaration is believed.
        unexplained = {
            module
            for module, missing in failures.items()
            if module not in self.optional
            or self.optional[module] not in missing
            or not dep_is_absent(self.optional[module])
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
        self.assertEqual(
            sorted(discovered),
            sorted(expected),
            "unittest discovery and the source manifest disagree; a tier "
            "directory may be missing __init__.py, or a moved test must be "
            "updated in discovery-manifest.json",
        )
        self.assertGreaterEqual(
            len(discovered),
            self.manifest["minimum_test_count"],
            "discovered test count fell below the manifest floor",
        )


class ServiceTestPlacementTests(unittest.TestCase):
    """Keep service tests under the service package without losing them.

    The root suite does not discover ``services/control-plane/tests``, so this
    static check is the required ``ci / test`` guard that a moved service test
    still exists. The service CI job runs the dynamic discovery/count test that
    also compares discovered IDs with the service source manifest.
    """

    def test_service_tests_are_not_left_in_the_root_tree(self) -> None:
        remaining = {
            path.name for path in TESTS_ROOT.glob("test_control_plane_*.py")
        }
        self.assertEqual(
            remaining,
            ROOT_SERVICE_FILES,
            "service tests belong under services/control-plane/tests; only the "
            "packaging, import-boundary, and core host-adapter guards stay flat",
        )
        self.assertTrue((SERVICE_TESTS / "__init__.py").is_file())
        self.assertTrue((SERVICE_TESTS / "service_support.py").is_file())

    def test_service_manifest_floor_covers_the_service_tree(self) -> None:
        manifest = json.loads(SERVICE_MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema"], SCHEMA)
        self.assertEqual(manifest["pattern"], PATTERN)
        source = build_manifest(SERVICE_TESTS, root=REPO_ROOT)
        test_files = [
            relative
            for relative in source.files
            if fnmatch.fnmatch(Path(relative).name, PATTERN)
        ]
        self.assertGreaterEqual(
            len(test_files),
            manifest["minimum_test_file_count"],
            "service test files disappeared; update its discovery-manifest.json "
            "only for an intentional removal",
        )
        self.assertGreaterEqual(
            source.id_count,
            manifest["minimum_test_count"],
            "service test IDs disappeared; update its discovery-manifest.json "
            "only for an intentional removal",
        )


if __name__ == "__main__":
    unittest.main()
