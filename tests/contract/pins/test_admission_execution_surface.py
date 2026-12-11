"""Reject unreviewed execution surfaces and mutable workflow refs."""

from __future__ import annotations

import unittest
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
FORBIDDEN = {
    "setup.py",
    "sitecustomize.py",
    "conftest.py",
    "pytest.ini",
    "tox.ini",
    "Pipfile.lock",
    "poetry.lock",
    "uv.lock",
}
SCAN_DIRS = (REPO, REPO / "src", REPO / "scripts", REPO / "tools")
VERIFY = REPO / ".github" / "workflows" / "change-harness-verify.yml"
BASE_REF = REPO / ".github" / "workflows" / "base-ref.yml"


class AdmissionExecutionSurfaceTests(unittest.TestCase):
    def test_no_unreviewed_root_or_import_surface(self) -> None:
        found = []
        for directory in SCAN_DIRS:
            if not directory.is_dir():
                continue
            for name in FORBIDDEN:
                path = directory / name
                if path.exists():
                    found.append(path.relative_to(REPO).as_posix())
            found.extend(
                path.relative_to(REPO).as_posix()
                for path in directory.glob("*.pth")
            )
        self.assertEqual(found, [], "unreviewed executable/import surface")

    def test_verify_workflow_has_no_mutable_harness_default(self) -> None:
        text = VERIFY.read_text(encoding="utf-8")
        self.assertNotIn("default: main", text)
        self.assertIn("required: true", text)

    def test_base_ref_requires_full_commit_shas(self) -> None:
        text = BASE_REF.read_text(encoding="utf-8")
        self.assertIn("^[0-9a-f]{40}$", text)
        self.assertIn("base-ref and head-sha must be full lowercase commit SHAs", text)
