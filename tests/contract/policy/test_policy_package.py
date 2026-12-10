"""Contract for the ``policy`` domain package.

The classifier, identity, and role-routing modules moved from the flat
``change_harness`` package into ``change_harness.policy``. This test keeps the
properties that made the move safe:

* the canonical modules live in the package and do not grow an edge into root,
  custody, admission, or CLI code;
* the historical import paths keep returning the canonical objects;
* the built-in policy directory still resolves from the deeper module (the
  resource anchor must preserve the old checkout/install/frozen behaviour).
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
POLICY = PACKAGE / "policy"

PUBLIC = {
    "identity": (
        "IdentityPort",
        "Principal",
        "StaticIdentityPort",
        "normalize_oidc_claims",
    ),
    "policy": (
        "BUILTIN_POLICY_DIR",
        "OVERLAY_SCHEMA",
        "POLICY_SCHEMA",
        "RISK_RANK",
        "PolicyError",
        "_matches",
        "classify",
        "evaluate_git",
        "load_policy",
        "normalize_paths",
    ),
    "roles": (
        "Reviewer",
        "RolePlan",
        "route_change",
    ),
}

FLAT_PATHS = {
    "identity": "change_harness.identity",
    "policy": "change_harness.policy",
    "roles": "change_harness.roles",
}

FORBIDDEN = (
    "change_harness.admission",
    "change_harness.cli",
    "change_harness.root",
    "change_harness.root_approval",
    "change_harness.root_approval_upload",
    "change_harness.root_custody",
    "change_harness.root_policy",
    "change_harness.custody",
)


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


class PolicyPackageTests(unittest.TestCase):
    def test_canonical_modules_live_in_the_policy_package(self) -> None:
        for name in PUBLIC:
            module = importlib.import_module(f"change_harness.policy.{name}")
            with self.subTest(module=name):
                self.assertEqual(Path(module.__file__).resolve().parent, POLICY)

    def test_legacy_import_paths_reuse_the_canonical_objects(self) -> None:
        for name, symbols in PUBLIC.items():
            canonical = importlib.import_module(f"change_harness.policy.{name}")
            legacy = importlib.import_module(FLAT_PATHS[name])
            for symbol in symbols:
                with self.subTest(module=name, symbol=symbol):
                    self.assertIs(getattr(legacy, symbol), getattr(canonical, symbol))

    def test_builtin_policy_directory_still_resolves(self) -> None:
        policy = importlib.import_module("change_harness.policy")
        default = policy.BUILTIN_POLICY_DIR / "default.policy.json"
        self.assertTrue(default.is_file(), default)
        self.assertEqual(policy.load_policy(default)["profile"], "default")

    def test_policy_modules_do_not_import_root_custody_admission_or_cli(self) -> None:
        for path in sorted(POLICY.glob("*.py")):
            for imported in sorted(_imports(path)):
                with self.subTest(path=path.relative_to(REPO).as_posix(), import_=imported):
                    self.assertFalse(
                        _matches(imported, FORBIDDEN),
                        f"{path.name} imports {imported}",
                    )


if __name__ == "__main__":
    unittest.main()
