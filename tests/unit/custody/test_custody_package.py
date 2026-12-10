"""Contract for the ``custody`` domain package.

The root-approval upload, root policy drafting, and seat registry modules moved
from the flat ``change_harness`` package into ``change_harness.custody``. This
test keeps the properties that made the move safe:

* the canonical modules live in the package and may import ``verification`` and
  ``root``, never the CLI, the local UI, hosts/review, the control-plane
  service, FastAPI, or a forge SDK;
* the historical flat import paths keep returning the canonical objects;
* the packaged root-policy drafter still resolves the spec schema from the
  checkout after moving one directory deeper.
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
CUSTODY = PACKAGE / "custody"

PUBLIC = {
    "registry": (
        "SeatRegistryError",
        "load_seat_registry",
        "registry_digest",
        "verify_registry",
    ),
    "root_approval_upload": (
        "DispatchPlan",
        "UploadError",
        "dispatch_plan",
        "load_pair",
        "upload",
    ),
    "root_policy": (
        "RootPolicyError",
        "draft_policy",
        "find_schema",
        "validate_draft",
        "write_policy",
    ),
}

FORBIDDEN = (
    "change_harness.admission_cli",
    "change_harness.cli",
    "change_harness.hosts",
    "change_harness.local_ui",
    "change_harness.review",
    "control_plane",
    "fastapi",
    "starlette",
    "uvicorn",
    "githubkit",
    "gitlab",
    "jwt",
    "requests",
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


class CustodyPackageTests(unittest.TestCase):
    def test_canonical_modules_live_in_the_custody_package(self) -> None:
        for name in PUBLIC:
            module = importlib.import_module(f"change_harness.custody.{name}")
            with self.subTest(module=name):
                self.assertEqual(Path(module.__file__).resolve().parent, CUSTODY)

    def test_legacy_import_paths_reuse_the_canonical_objects(self) -> None:
        for name, symbols in PUBLIC.items():
            canonical = importlib.import_module(f"change_harness.custody.{name}")
            legacy = importlib.import_module(f"change_harness.{name}")
            for symbol in symbols:
                with self.subTest(module=name, symbol=symbol):
                    self.assertIs(getattr(legacy, symbol), getattr(canonical, symbol))

    def test_custody_modules_do_not_import_cli_or_the_service(self) -> None:
        for path in sorted(CUSTODY.glob("*.py")):
            for imported in sorted(_imports(path)):
                with self.subTest(path=path.relative_to(REPO).as_posix(), import_=imported):
                    self.assertFalse(
                        _matches(imported, FORBIDDEN),
                        f"{path.name} imports {imported}",
                    )

    def test_custody_modules_do_not_import_their_flat_shims(self) -> None:
        flat = tuple(f"change_harness.{name}" for name in PUBLIC)
        for path in sorted(CUSTODY.glob("*.py")):
            for imported in sorted(_imports(path)):
                with self.subTest(path=path.relative_to(REPO).as_posix(), import_=imported):
                    self.assertFalse(_matches(imported, flat), f"{path.name} imports {imported}")

    def test_packaged_root_policy_still_finds_the_spec_schema(self) -> None:
        root_policy = importlib.import_module("change_harness.custody.root_policy")
        schema = root_policy.find_schema()
        self.assertTrue(schema.is_file(), schema)
        self.assertEqual(
            schema.resolve(),
            (REPO / "spec/admission/schemas/policy-profile.schema.json").resolve(),
        )


if __name__ == "__main__":
    unittest.main()
