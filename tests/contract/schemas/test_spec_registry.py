"""Registry and schema coverage tests for ``spec/admission/schemas``.

The registry is the human-readable table in ``spec/README.md``. These tests keep
it honest without adding a JSON Schema validation dependency.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import re
import unittest
from collections import Counter
from pathlib import Path

REPO_ROOT = repo_root()
SPEC_DIR = REPO_ROOT / "spec" / "admission" / "schemas"
REGISTRY_PATH = REPO_ROOT / "spec" / "README.md"

EXPECTED_COLUMNS = (
    "schema file",
    "purpose",
    "producer",
    "consumer",
    "required fields",
    "status",
    "owner",
    "validation test",
)
ALLOWED_STATUSES = frozenset({"implemented", "input contract", "planned"})
SEPARATOR = re.compile(r"^:?-{3,}:?$")
SCHEMA_REFERENCE = re.compile(
    r"`(spec/admission/schemas/[A-Za-z0-9._-]+\.schema\.json)`"
)
SCHEMA_GLOB = "*.schema.json"


def split_row(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped.startswith("|"):
        raise AssertionError(f"not a table row: {line!r}")
    return [cell.strip() for cell in stripped.strip("|").split("|")]


def is_separator(cells: list[str]) -> bool:
    return bool(cells) and all(
        SEPARATOR.fullmatch(cell.replace(" ", "")) for cell in cells
    )


def read_registry() -> tuple[list[str], list[list[str]]]:
    """Return the schema registry header and data rows from ``spec/README.md``."""
    lines = REGISTRY_PATH.read_text(encoding="utf-8").splitlines()
    header: list[str] = []
    header_index: int | None = None
    for index, line in enumerate(lines):
        if not line.lstrip().startswith("|"):
            continue
        cells = split_row(line)
        if cells[0].lower() == "schema file":
            header = cells
            header_index = index
            break
    if header_index is None:
        raise AssertionError("spec/README.md has no 'Schema file' registry table")

    rows: list[list[str]] = []
    for line in lines[header_index + 1 :]:
        if not line.lstrip().startswith("|"):
            break
        cells = split_row(line)
        if is_separator(cells):
            continue
        rows.append(cells)
    if not rows:
        raise AssertionError("spec/README.md registry table has no data rows")
    return header, rows


def registered_paths(rows: list[list[str]]) -> list[str]:
    """Extract and structurally check the schema path in each registry row."""
    paths: list[str] = []
    for row in rows:
        if len(row) != len(EXPECTED_COLUMNS):
            raise AssertionError(
                f"registry row must have {len(EXPECTED_COLUMNS)} columns, got {len(row)}: {row!r}"
            )
        match = SCHEMA_REFERENCE.fullmatch(row[0])
        if match is None:
            raise AssertionError(
                "first column must be one backticked spec/admission/schemas schema path, "
                f"got {row[0]!r}"
            )
        paths.append(match.group(1))
    return paths


class SpecRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.header, self.rows = read_registry()

    def test_table_has_required_columns(self) -> None:
        self.assertEqual(
            [column.lower() for column in self.header],
            list(EXPECTED_COLUMNS),
        )

    def test_every_row_is_complete(self) -> None:
        for row_number, row in enumerate(self.rows, start=1):
            with self.subTest(row=row_number):
                self.assertEqual(len(row), len(EXPECTED_COLUMNS))
                for column, value in zip(EXPECTED_COLUMNS, row, strict=True):
                    self.assertTrue(
                        value,
                        f"row {row_number} has an empty {column!r} value",
                    )
                self.assertIsNotNone(
                    SCHEMA_REFERENCE.fullmatch(row[0]),
                    f"row {row_number} first column is not a schema path",
                )

    def test_status_is_known(self) -> None:
        status_column = EXPECTED_COLUMNS.index("status")
        for row_number, row in enumerate(self.rows, start=1):
            with self.subTest(row=row_number):
                status = row[status_column].lower()
                self.assertTrue(
                    any(status.startswith(allowed) for allowed in ALLOWED_STATUSES),
                    f"row {row_number} has an unknown status: {row[status_column]!r}",
                )

    def test_every_schema_file_is_registered_exactly_once(self) -> None:
        actual = sorted(
            path.name for path in SPEC_DIR.glob(SCHEMA_GLOB) if path.is_file()
        )
        self.assertTrue(actual, f"no {SCHEMA_GLOB} files under {SPEC_DIR}")

        registered = [Path(source).name for source in registered_paths(self.rows)]
        duplicates = sorted(
            name for name, count in Counter(registered).items() if count > 1
        )
        self.assertEqual(
            duplicates,
            [],
            f"schema files registered more than once: {duplicates}",
        )
        self.assertEqual(
            sorted(registered),
            actual,
            "registry entries and spec/admission/schemas schema files differ",
        )

    def test_no_registry_entry_points_to_a_missing_schema(self) -> None:
        for source in registered_paths(self.rows):
            path = REPO_ROOT / source
            with self.subTest(schema=source):
                self.assertTrue(
                    path.is_file(),
                    f"registry entry points to a missing schema: {source}",
                )
                self.assertEqual(path.parent.resolve(), SPEC_DIR.resolve())

    def test_schema_files_parse_and_have_required_keys(self) -> None:
        files = sorted(SPEC_DIR.glob(SCHEMA_GLOB))
        self.assertTrue(files, f"no {SCHEMA_GLOB} files under {SPEC_DIR}")

        for path in files:
            with self.subTest(schema=path.name):
                try:
                    document = json.loads(path.read_text(encoding="utf-8"))
                except json.JSONDecodeError as error:
                    self.fail(f"{path.name} is not valid JSON: {error}")
                self.assertIsInstance(document, dict)
                for key in ("$schema", "title", "type"):
                    self.assertIn(key, document, f"{path.name} is missing {key}")
                    self.assertIsInstance(document[key], str)
                    self.assertTrue(
                        document[key].strip(),
                        f"{path.name} has an empty {key}",
                    )


if __name__ == "__main__":
    unittest.main()
