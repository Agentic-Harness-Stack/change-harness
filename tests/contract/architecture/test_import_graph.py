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
SRC = REPO / "src" / "change_harness"
MODULES = {
    path.stem: path
    for path in SRC.glob("*.py")
    if path.name != "__init__.py"
}


def _dependencies(path: Path) -> set[str]:
    deps: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                if node.module:
                    dep = node.module.split(".")[0]
                    if dep in MODULES:
                        deps.add(dep)
                else:
                    for alias in node.names:
                        if alias.name in MODULES:
                            deps.add(alias.name)
            elif node.module and node.module.startswith("change_harness."):
                dep = node.module.split(".")[1]
                if dep in MODULES:
                    deps.add(dep)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("change_harness."):
                    dep = alias.name.split(".")[1]
                    if dep in MODULES:
                        deps.add(dep)
    return deps


def _canonical_imports(path: Path) -> set[str]:
    """Relative ``change_harness`` import targets, package-qualified."""

    targets: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level:
            base = path.parent
            for _ in range(max(0, node.level - 1)):
                base = base.parent
            relative = base.relative_to(SRC)
            prefix = ".".join(relative.parts)
            target = node.module or ""
            targets.add(f"{prefix}.{target}".strip("."))
    return targets


def _graph() -> dict[str, set[str]]:
    return {name: _dependencies(path) for name, path in MODULES.items()}


def _sccs(graph: dict[str, set[str]]) -> list[list[str]]:
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    result: list[list[str]] = []
    counter = 0

    def visit(node: str) -> None:
        nonlocal counter
        index[node] = low[node] = counter
        counter += 1
        stack.append(node)
        on_stack.add(node)
        for nxt in graph.get(node, ()):
            if nxt not in index:
                visit(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in on_stack:
                low[node] = min(low[node], index[nxt])
        if low[node] == index[node]:
            component: list[str] = []
            while True:
                item = stack.pop()
                on_stack.discard(item)
                component.append(item)
                if item == node:
                    break
            result.append(component)

    for node in graph:
        if node not in index:
            visit(node)
    return result


class ImportGraphTests(unittest.TestCase):
    def test_no_top_level_import_cycles(self) -> None:
        cycles = [sorted(c) for c in _sccs(_graph()) if len(c) > 1]
        self.assertEqual(cycles, [], f"import cycles: {cycles}")

    def test_canonical_breaks_the_verification_cycle(self) -> None:
        paths = (
            SRC / "policy" / "policy.py",
            SRC / "verification" / "ledger.py",
            SRC / "verification" / "root_approval.py",
        )
        for path in paths:
            deps = _dependencies(path)
            self.assertNotIn("verify", deps, str(path))
            self.assertIn("evidence.canonical", _canonical_imports(path), str(path))
        canonical = importlib.import_module("change_harness.evidence.canonical")
        self.assertEqual(Path(canonical.__file__).resolve(), SRC / "evidence" / "canonical.py")


if __name__ == "__main__":
    unittest.main()
