"""Deterministic expected-test-ID manifests.

The manifest is built by parsing test sources with :mod:`ast`; test modules are
never imported or executed.  IDs use the dotted form produced by ``unittest``
discovery relative to the scanned tests directory::

    test_module.TestCaseClass.test_method
    test_module.test_function

A manifest is sorted, unique, and carries a canonical SHA-256 digest so later
hidden-test enforcement can compare an expected ID set against the IDs a test
run actually reported.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

MANIFEST_SCHEMA = "change-harness/test-manifest/v0.1"

_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_TESTCASE_BASES = frozenset(
    {
        "TestCase",
        "unittest.TestCase",
        "unittest.case.TestCase",
        "IsolatedAsyncioTestCase",
        "unittest.IsolatedAsyncioTestCase",
        "unittest.case.IsolatedAsyncioTestCase",
    }
)


class ManifestError(ValueError):
    """Raised when a tests tree cannot produce a valid manifest."""

    def __init__(
        self,
        message: str,
        *,
        duplicates: Iterable[str] = (),
        malformed: Iterable[str] = (),
    ) -> None:
        super().__init__(message)
        self.duplicates = tuple(sorted(duplicates))
        self.malformed = tuple(sorted(malformed))


@dataclass(frozen=True)
class TestManifest:
    """Sorted expected test IDs plus the canonical digest of those IDs."""

    ids: tuple[str, ...]
    digest: str
    file_count: int
    files: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.ids:
            raise ManifestError("test manifest is empty")
        if self.ids != tuple(sorted(self.ids)):
            raise ManifestError("test manifest ids must be sorted")
        if len(set(self.ids)) != len(self.ids):
            raise ManifestError("test manifest ids must be unique")
        if self.files != tuple(sorted(self.files)):
            raise ManifestError("test manifest files must be sorted")
        if self.file_count != len(self.files):
            raise ManifestError("test manifest file_count must match files")
        if not _DIGEST_RE.match(self.digest):
            raise ManifestError("test manifest digest must be sha256:<hex>")

    @property
    def id_count(self) -> int:
        return len(self.ids)


def _dotted_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _dotted_name(node.value)
        if prefix is None:
            return None
        return f"{prefix}.{node.attr}"
    return None


def _is_test_class(
    node: ast.ClassDef,
    classes: dict[str, ast.ClassDef],
    stack: tuple[str, ...] = (),
) -> bool:
    if node.name in stack:
        return False
    for base in node.bases:
        name = _dotted_name(base)
        if name in _TESTCASE_BASES:
            return True
        if name is not None and name in classes:
            if _is_test_class(classes[name], classes, stack + (node.name,)):
                return True
    return False


def _module_name(relative: Path, tests_dir: Path) -> str:
    parts = list(relative.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    if not parts:
        parts = [tests_dir.name]
    for part in parts:
        if not part.isidentifier():
            raise ManifestError(
                f"malformed test module path: {relative.as_posix()}",
                malformed=(relative.as_posix(),),
            )
    return ".".join(parts)


def _class_test_methods(
    node: ast.ClassDef,
    classes: dict[str, ast.ClassDef],
    stack: tuple[str, ...] = (),
) -> list[str]:
    """Return test methods a class can run, including inherited ones.

    Mirrors unittest inheritance: methods defined on in-module base classes are
    inherited, later bases and the class itself override earlier names, and
    external bases (e.g. ``unittest.TestCase``) contribute no user tests.
    """

    methods: dict[str, None] = {}
    if node.name not in stack:
        for base in node.bases:
            name = _dotted_name(base)
            if name is not None and name in classes:
                for inherited in _class_test_methods(
                    classes[name], classes, stack + (node.name,)
                ):
                    methods[inherited] = None
        for child in node.body:
            if isinstance(
                child, (ast.FunctionDef, ast.AsyncFunctionDef)
            ) and child.name.startswith("test"):
                methods[child.name] = None
    return sorted(methods)


def _collect_ids(module: str, tree: ast.Module) -> list[str]:
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    ids: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and _is_test_class(node, classes):
            for method in _class_test_methods(node, classes):
                ids.append(f"{module}.{node.name}.{method}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            ids.append(f"{module}.{node.name}")
    return ids


def _digest_ids(ids: Iterable[str]) -> str:
    payload = json.dumps(
        {"ids": sorted(set(ids)), "schema": MANIFEST_SCHEMA},
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def manifest_digest(manifest: TestManifest) -> str:
    """Return the canonical digest of a manifest's sorted test IDs."""

    if not isinstance(manifest, TestManifest):
        raise TypeError("manifest must be a TestManifest")
    return _digest_ids(manifest.ids)


def _actual_ids(actual_ids: Iterable[str]) -> set[str]:
    if isinstance(actual_ids, (str, bytes)):
        raise TypeError("actual_ids must be an iterable of test IDs, not a string")
    actual = set(actual_ids)
    if not all(isinstance(item, str) for item in actual):
        raise TypeError("actual_ids must contain strings")
    return actual


def missing_expected(actual_ids: Iterable[str], manifest: TestManifest) -> tuple[str, ...]:
    """Expected IDs absent from the reported ``actual_ids``, sorted."""

    if not isinstance(manifest, TestManifest):
        raise TypeError("manifest must be a TestManifest")
    actual = _actual_ids(actual_ids)
    return tuple(sorted(set(manifest.ids) - actual))


def unexpected_ids(actual_ids: Iterable[str], manifest: TestManifest) -> tuple[str, ...]:
    """Reported IDs that the manifest does not expect, sorted."""

    if not isinstance(manifest, TestManifest):
        raise TypeError("manifest must be a TestManifest")
    actual = _actual_ids(actual_ids)
    return tuple(sorted(actual - set(manifest.ids)))


def _python_files(directory: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(directory, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name != "__pycache__")
        for name in sorted(filenames):
            if name.endswith(".py"):
                files.append(Path(dirpath) / name)
    files.sort(key=lambda path: path.as_posix())
    return files


def _ensure_within(path: Path, root: Path, label: str) -> None:
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ManifestError(f"{label} escapes root: {path}") from exc


def build_manifest(tests_dir: str | Path = "tests", *, root: str | Path | None = None) -> TestManifest:
    """Parse ``tests_dir`` and return a deterministic :class:`TestManifest`.

    ``root`` bounds every scanned path; it defaults to the parent of
    ``tests_dir``.  Paths outside ``root`` are rejected rather than followed.
    """

    tests_path = Path(tests_dir)
    root_path = Path(root) if root is not None else tests_path.parent
    root_resolved = root_path.resolve()
    tests_resolved = tests_path.resolve()
    _ensure_within(tests_resolved, root_resolved, "tests directory")
    if not tests_resolved.exists():
        raise ManifestError(f"tests directory does not exist: {tests_path}")
    if not tests_resolved.is_dir():
        raise ManifestError(f"tests path is not a directory: {tests_path}")

    file_paths = _python_files(tests_resolved)
    if not file_paths:
        raise ManifestError(f"no Python test files found under: {tests_path}")

    files: list[str] = []
    collected: list[str] = []
    for path in file_paths:
        _ensure_within(path.resolve(), root_resolved, f"test file {path.as_posix()}")
        relative = path.relative_to(tests_resolved)
        files.append(relative.as_posix())
        module = _module_name(relative, tests_resolved)
        try:
            source = path.read_bytes()
        except OSError as exc:
            raise ManifestError(f"cannot read test file: {relative.as_posix()}: {exc}") from exc
        try:
            tree = ast.parse(source, filename=relative.as_posix())
        except (SyntaxError, ValueError) as exc:
            raise ManifestError(
                f"malformed test file: {relative.as_posix()}: {exc}",
                malformed=(relative.as_posix(),),
            ) from exc
        collected.extend(_collect_ids(module, tree))

    counts: dict[str, int] = {}
    for test_id in collected:
        counts[test_id] = counts.get(test_id, 0) + 1
    duplicates = sorted(test_id for test_id, count in counts.items() if count > 1)
    if duplicates:
        raise ManifestError(
            "duplicate test ids: " + ", ".join(duplicates),
            duplicates=duplicates,
        )
    if not collected:
        raise ManifestError(f"test manifest is empty: {tests_path}")

    ids = tuple(sorted(collected))
    files_tuple = tuple(sorted(files))
    return TestManifest(
        ids=ids,
        digest=_digest_ids(ids),
        file_count=len(files_tuple),
        files=files_tuple,
    )
