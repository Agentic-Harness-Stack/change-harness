"""Reject workflow/config references to test files that no longer exist."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
CONFIG_GLOBS = (".github/workflows/*.yml", "profiles/*.json")
MODULE_RE = re.compile(r"\btests(?:\.[A-Za-z_][A-Za-z0-9_]*)+")
PATH_RE = re.compile(r"\btests/[A-Za-z0-9_./-]+\.py\b")


def _module_path(module: str) -> Path:
    return REPO.joinpath(*module.split(".")).with_suffix(".py")


def _module_exists(module: str) -> bool:
    path = _module_path(module)
    return path.is_file() or path.with_name("__init__.py").is_file()


def _config_texts() -> list[tuple[Path, str]]:
    paths: set[Path] = set()
    for pattern in CONFIG_GLOBS:
        paths.update(REPO.glob(pattern))
    return [
        (path, path.read_text(encoding="utf-8"))
        for path in sorted(paths)
        if path.is_file()
    ]


class WorkflowTestPathTests(unittest.TestCase):
    def test_referenced_test_modules_exist(self) -> None:
        missing: list[str] = []
        for path, text in _config_texts():
            for line_number, line in enumerate(text.splitlines(), 1):
                if line.lstrip().startswith("#"):
                    continue
                for module in MODULE_RE.findall(line):
                    if not _module_exists(module):
                        missing.append(
                            f"{path.relative_to(REPO)}:{line_number}: {module}"
                        )
        self.assertEqual(missing, [], "stale test module references")

    def test_referenced_test_files_exist(self) -> None:
        missing: list[str] = []
        for path, text in _config_texts():
            for line_number, line in enumerate(text.splitlines(), 1):
                if line.lstrip().startswith("#"):
                    continue
                for reference in PATH_RE.findall(line):
                    if not (REPO / reference).is_file():
                        missing.append(
                            f"{path.relative_to(REPO)}:{line_number}: {reference}"
                        )
        self.assertEqual(missing, [], "stale test file references")
