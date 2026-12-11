"""#663: every module imported by an admission entrypoint must be pinned.

The entrypoints below run inside the trusted admission environment. A new
import that is not in ``GATE_SCRIPT_FILES`` would execute unpinned code there,
so this test derives the closure from the AST instead of accepting a
hand-written list.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import unittest
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
ENTRYPOINTS = (
    Path("scripts/trusted_evidence.py"),
    Path("scripts/trusted_tests.py"),
    Path("scripts/check_trust_policy.py"),
    Path("scripts/build_root_approval.py"),
)


def _gate_module():
    spec = importlib.util.spec_from_file_location(
        "check_trust_policy_closure", REPO / "scripts" / "check_trust_policy.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _project_modules() -> tuple[dict[str, Path], dict[str, Path]]:
    package: dict[str, Path] = {}
    for path in (REPO / "src" / "change_harness").rglob("*.py"):
        relative = path.relative_to(REPO / "src").with_suffix("")
        name = ".".join(relative.parts)
        if name.endswith(".__init__"):
            name = name[: -len(".__init__")]
        package[name] = path
    scripts = {path.stem: path for path in (REPO / "scripts").glob("*.py")}
    return package, scripts


def _resolve_relative(path: Path, level: int, module: str | None) -> Path | None:
    base = path.parent
    for _ in range(max(0, level - 1)):
        base = base.parent
    candidate = base / (module or "").replace(".", "/")
    if candidate.with_suffix(".py").is_file():
        return candidate.with_suffix(".py")
    if (candidate / "__init__.py").is_file():
        return candidate / "__init__.py"
    return None


def _workflow_entrypoints() -> set[Path]:
    """Python scripts executed by the pinned gate workflows."""

    entrypoints: set[Path] = set()
    for workflow in _gate_module().GATE_WORKFLOW_FILES:
        text = "\n".join(
            line
            for line in (REPO / workflow).read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("#")
        )
        for match in re.finditer(r"python3?\s+([^\s\"'\\]+\.py)", text):
            raw = match.group(1)
            relative = raw
            for marker in ("/scripts/", "/tools/", "/gate/", "/upstream/"):
                if marker in raw:
                    relative = marker[1:] + raw.split(marker, 1)[1]
                    break
            candidate = REPO / relative
            if candidate.is_file():
                entrypoints.add(candidate)
        for match in re.finditer(r"python3?\s+-m\s+change_harness\.([A-Za-z0-9_.]+)", text):
            module = match.group(1).replace(".", "/")
            candidate = REPO / "src" / "change_harness" / f"{module}.py"
            if not candidate.is_file():
                candidate = REPO / "src" / "change_harness" / module / "__init__.py"
            if candidate.is_file():
                entrypoints.add(candidate)
    return entrypoints


def _closure() -> set[Path]:
    package, scripts = _project_modules()
    seen: set[Path] = set()
    stack = [REPO / entry for entry in ENTRYPOINTS]
    stack.extend(_workflow_entrypoints())
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.name
                    if name in package:
                        stack.append(package[name])
                    elif name.split(".")[0] in scripts:
                        stack.append(scripts[name.split(".")[0]])
            elif isinstance(node, ast.ImportFrom):
                resolved: Path | None = None
                if node.level:
                    resolved = _resolve_relative(path, node.level, node.module)
                    if resolved is not None:
                        stack.append(resolved)
                elif node.module:
                    if node.module in package:
                        resolved = package[node.module]
                        stack.append(resolved)
                    elif node.module.split(".")[0] in scripts:
                        resolved = scripts[node.module.split(".")[0]]
                        stack.append(resolved)
                if resolved is None:
                    continue
                # ``from package import submodule`` executes submodule.py too;
                # an alias that is an attribute (not a module) is ignored.
                for alias in node.names:
                    candidate = resolved.parent / f"{alias.name}.py"
                    if candidate.is_file():
                        stack.append(candidate)
    # Importing a submodule executes every parent package's __init__.py.
    for path in list(seen):
        parent = path.parent
        while parent != REPO and (parent / "__init__.py").is_file():
            seen.add(parent / "__init__.py")
            parent = parent.parent
    return seen


PRODUCT_CLI = (
    "src/change_harness/audit.py",
    "src/change_harness/cli/__init__.py",
    "src/change_harness/cli/__main__.py",
    "src/change_harness/cli/audit.py",
    "src/change_harness/cli/main.py",
    "src/change_harness/cli/repo_root.py",
    "src/change_harness/repo_root.py",
    "src/change_harness/review/self_review.py",
)


class GateImportClosureTests(unittest.TestCase):
    def test_entrypoints_exist(self) -> None:
        for entry in ENTRYPOINTS:
            self.assertTrue((REPO / entry).is_file(), entry)

    def test_closure_is_non_empty(self) -> None:
        closure = _closure()
        self.assertGreaterEqual(len(closure), len(ENTRYPOINTS))
        self.assertIn(REPO / "scripts" / "trusted_evidence.py", closure)

    def test_gate_workflows_contribute_entrypoints(self) -> None:
        self.assertTrue(_workflow_entrypoints())

    def test_product_cli_is_outside_the_admission_closure_and_unpinned(self) -> None:
        gate = _gate_module()
        pins = set(gate.GATE_SCRIPT_FILES)
        # The literals below are posix-relative; str(Path.relative_to()) yields
        # host separators, so normalise to keep this check platform-neutral.
        closure = {path.relative_to(REPO).as_posix() for path in _closure()}
        for path in PRODUCT_CLI:
            self.assertNotIn(path, closure)
            self.assertNotIn(path, pins)
        self.assertIn("src/change_harness/report.py", closure)
        self.assertIn("src/change_harness/report.py", pins)

    def test_gate_workflows_use_the_admission_cli(self) -> None:
        gate = _gate_module()
        for workflow in gate.GATE_WORKFLOW_FILES:
            text = (REPO / workflow).read_text(encoding="utf-8")
            self.assertNotIn("change_harness.cli verify", text)
            self.assertNotIn("change_harness.cli consume", text)
        self.assertIn(
            "change_harness.admission_cli",
            (REPO / ".github/workflows/verdict.yml").read_text(encoding="utf-8"),
        )

    def test_unpinned_dev_utilities_are_outside_the_closure(self) -> None:
        gate = _gate_module()
        closure = {path.relative_to(REPO).as_posix() for path in _closure()}
        for path in gate.GATE_UNPINNED_DEV:
            self.assertNotIn(path, closure)

    def test_every_closure_module_is_pinned(self) -> None:
        pins = set(_gate_module().GATE_SCRIPT_FILES)
        # GATE_SCRIPT_FILES is posix-relative; str(Path.relative_to()) uses the
        # host separator (\\ on Windows), so normalise before comparing. Without
        # this the check reports every pinned file as "unpinned" on Windows.
        missing = sorted(
            rel
            for rel in (path.relative_to(REPO).as_posix() for path in _closure())
            if rel not in pins
        )
        self.assertEqual(missing, [], f"unpinned admission imports: {missing}")

    def test_pin_list_has_no_duplicates(self) -> None:
        pins = list(_gate_module().GATE_SCRIPT_FILES)
        self.assertEqual(len(pins), len(set(pins)))


if __name__ == "__main__":
    unittest.main()
