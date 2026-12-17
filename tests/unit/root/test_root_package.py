"""Contract for the ``root`` domain package.

The root-signing, establishment, grant, and pin-line modules moved from the
flat ``change_harness`` package into ``change_harness.root``. This test keeps
the properties that made the move safe:

* the canonical modules live in the package and do not grow an edge into
  verification, custody, admission, CLI, or policy code;
* the historical flat import paths keep returning the canonical objects;
* the grant barrier protects both the canonical module and the compatibility
  shim, so deleting one path does not remove the other.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import ast
import importlib
import unittest
from pathlib import Path

REPO = repo_root()
PACKAGE = REPO / "src" / "change_harness"
ROOT = PACKAGE / "root"

PUBLIC = {
    "establishment_records": (
        "AUDITED_ESTABLISHMENT_REFS",
        "RECORD_ROOT",
        "RECORD_SCHEMA",
        "audited_refs_error",
        "load_record",
        "record_errors",
        "record_path_for",
        "slug_for",
    ),
    "grants": (
        "GrantError",
        "PROTECTED_PATH_PATTERNS",
        "authorize_r3_grant",
        "hard_protected_reason",
        "load_grants",
        "verify_grant",
    ),
    "pin": (
        "ApplyResult",
        "MARKER_POLICY",
        "PINNED_WORKFLOWS",
        "apply_record",
    ),
    "pin_lines": (
        "AUDITED_PIN_LINES",
        "PIN_LINE_REASONS",
        "PIN_LINE_ROOT",
        "PIN_LINE_SCHEMA",
        "digest_errors",
        "pin_line_path_for",
        "record_errors",
    ),
    "root_establishment": (
        "EstablishmentVerdict",
        "GENESIS",
        "NOT_ESTABLISHMENT",
        "ROOT_ESTABLISHMENT_ATTESTED",
        "ROOT_NEVER_HELD",
        "RootEvidence",
        "TAMPERING",
        "Verdict",
        "_policy_digest",
        "_recovery_signing_body",
        "anchor_of",
        "classify_for_actor",
        "never_held_verdict",
    ),
    "root_custody": (
        "CustodyError",
        "EncryptedFileStore",
        "HAVE_NACL",
        "KeychainStore",
        "MemoryStore",
        "RootKeyMaterial",
        "STORE_VERSION",
        "generate_root_key",
        "key_id_for_public_key",
        "sign_payload",
        "verify_payload",
    ),
    "root_sign": (
        "ROOT_SIGNATURE_SCHEMA",
        "RootSignError",
        "RootSignRefused",
        "VerifyResult",
        "build_bundle",
        "cosign_verifier",
        "default_bundle_path",
        "parse_bundle",
        "sign_document",
        "verify_root_document",
    ),
}

FORBIDDEN = (
    "change_harness.admission",
    "change_harness.cli",
    "change_harness.policy",
    "change_harness.root_approval",
    "change_harness.root_approval_upload",
    "change_harness.root_custody",
    "change_harness.root_policy",
    "change_harness.verification",
    "change_harness.custody",
    "change_harness.verify",
    "change_harness.verify_profile",
)

FLAT_ROOT_MODULES = tuple(PUBLIC)


def _module_name(path: Path) -> str:
    relative = path.resolve().relative_to(PACKAGE.parent)
    return ".".join(relative.with_suffix("").parts)


def _resolve(path: Path, level: int, module: str | None) -> str:
    base = path.parent
    for _ in range(max(0, level - 1)):
        base = base.parent
    package = _module_name(base / "__init__.py")
    return package if module is None else f"{package}.{module}"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                target = _resolve(path, node.level, node.module)
            else:
                target = node.module or ""
            if node.module is None:
                names.update(f"{target}.{alias.name}" for alias in node.names)
            else:
                names.add(target)
                names.update(f"{target}.{alias.name}" for alias in node.names)
    return names


def _matches(name: str, prefixes: tuple[str, ...]) -> bool:
    return any(name == prefix or name.startswith(prefix + ".") for prefix in prefixes)


class RootPackageTests(unittest.TestCase):
    def test_canonical_modules_live_in_the_root_package(self) -> None:
        for name in PUBLIC:
            module = importlib.import_module(f"change_harness.root.{name}")
            with self.subTest(module=name):
                self.assertEqual(Path(module.__file__).resolve().parent, ROOT)

    def test_legacy_import_paths_reuse_the_canonical_objects(self) -> None:
        for name, symbols in PUBLIC.items():
            canonical = importlib.import_module(f"change_harness.root.{name}")
            legacy = importlib.import_module(f"change_harness.{name}")
            for symbol in symbols:
                with self.subTest(module=name, symbol=symbol):
                    self.assertIs(getattr(legacy, symbol), getattr(canonical, symbol))

    def test_root_modules_do_not_import_verification_custody_cli_or_policy(self) -> None:
        for path in sorted(ROOT.glob("*.py")):
            for imported in sorted(_imports(path)):
                with self.subTest(path=path.relative_to(REPO).as_posix(), import_=imported):
                    self.assertFalse(
                        _matches(imported, FORBIDDEN),
                        f"{path.name} imports {imported}",
                    )

    def test_root_modules_do_not_import_their_flat_shims(self) -> None:
        flat = tuple(f"change_harness.{name}" for name in FLAT_ROOT_MODULES)
        for path in sorted(ROOT.glob("*.py")):
            for imported in sorted(_imports(path)):
                with self.subTest(path=path.relative_to(REPO).as_posix(), import_=imported):
                    self.assertFalse(_matches(imported, flat), f"{path.name} imports {imported}")

    def test_grant_barrier_protects_canonical_and_shim_paths(self) -> None:
        grants = importlib.import_module("change_harness.root.grants")
        for path in (
            "src/change_harness/root/grants.py",
            "src/change_harness/grants.py",
        ):
            with self.subTest(path=path):
                self.assertIsNotNone(grants.hard_protected_reason(path), path)


if __name__ == "__main__":
    unittest.main()
