"""Contract for the pure ``evidence`` domain package.

The evidence modules moved from the flat ``change_harness`` package into
``change_harness.evidence``. This test keeps the two properties that made the
move safe:

* the canonical modules stay pure (standard library only), so evidence never
  grows an edge into verification, custody, CLI, hosts, or gate authority;
* the historical flat import paths keep returning the canonical objects.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import ast
import importlib
import sys
import unittest
from pathlib import Path

REPO = repo_root()
PACKAGE = REPO / "src" / "change_harness"
EVIDENCE = PACKAGE / "evidence"

PUBLIC = {
    "canonical": (
        "canonical_bytes",
        "digest",
    ),
    "artifact": (
        "Artifact",
        "ArtifactManifest",
        "SCHEMA",
        "collect_artifacts",
        "write_manifest",
    ),
    "dsse": (
        "PAYLOAD_TYPE",
        "create_envelope",
        "envelope_digest",
        "envelope_statement",
        "pae",
        "verify_envelope",
    ),
    "intoto": (
        "BUNDLE_SCHEMA",
        "PREDICATE_TYPE",
        "STATEMENT_TYPE",
        "canonical_statement",
        "statement_digest",
        "to_statement",
    ),
    "junit": (
        "ERROR",
        "FAILED",
        "JunitError",
        "JunitParseError",
        "JunitReport",
        "JunitValidationError",
        "PASSED",
        "SKIPPED",
        "build_junit",
        "build_junit_bytes",
        "parse_junit",
    ),
    "test_manifest": (
        "MANIFEST_SCHEMA",
        "ManifestError",
        "TestManifest",
        "build_manifest",
        "manifest_digest",
        "missing_expected",
        "unexpected_ids",
    ),
}


class EvidencePackageTests(unittest.TestCase):
    def test_canonical_modules_live_in_the_evidence_package(self) -> None:
        for name in PUBLIC:
            module = importlib.import_module(f"change_harness.evidence.{name}")
            with self.subTest(module=name):
                self.assertEqual(Path(module.__file__).resolve().parent, EVIDENCE)

    def test_legacy_import_paths_reuse_the_canonical_objects(self) -> None:
        for name, symbols in PUBLIC.items():
            canonical = importlib.import_module(f"change_harness.evidence.{name}")
            legacy = importlib.import_module(f"change_harness.{name}")
            for symbol in symbols:
                with self.subTest(module=name, symbol=symbol):
                    self.assertIs(getattr(legacy, symbol), getattr(canonical, symbol))

    def test_evidence_modules_import_only_the_standard_library(self) -> None:
        for path in sorted(EVIDENCE.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            for node in ast.walk(tree):
                imported: tuple[str, ...] = ()
                if isinstance(node, ast.Import):
                    imported = tuple(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    imported = (node.module,)
                for name in imported:
                    with self.subTest(path=path.relative_to(REPO).as_posix(), import_=name):
                        self.assertIn(name.split(".")[0], sys.stdlib_module_names)


if __name__ == "__main__":
    unittest.main()
