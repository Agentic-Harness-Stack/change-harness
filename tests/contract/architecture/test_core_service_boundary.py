"""G6: core must not import the service package or web framework."""

from __future__ import annotations

import ast
import tomllib
import unittest
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
SRC = REPO / "src" / "change_harness"
FORBIDDEN = {"control_plane", "fastapi", "uvicorn", "starlette"}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


class CoreServiceBoundaryTests(unittest.TestCase):
    def test_core_does_not_import_service_or_web_framework(self) -> None:
        offenders: list[str] = []
        for path in sorted(SRC.rglob("*.py")):
            for name in sorted(_imports(path) & FORBIDDEN):
                offenders.append(f"{path.relative_to(REPO)} imports {name}")
        self.assertEqual(offenders, [])

    def test_root_package_is_not_a_service_distribution(self) -> None:
        root = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(root["project"]["dependencies"], [])
        self.assertNotIn("server", root["project"]["optional-dependencies"])
        include = root["tool"]["setuptools"]["packages"]["find"]["include"]
        self.assertEqual(include, ["change_harness*"])
