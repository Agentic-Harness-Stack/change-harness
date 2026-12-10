"""Characterization of ``ch root policy``'s directory-name tier table (#483).

The command drafts a first risk policy from the directories on disk. The tier
table is a name list, and a name it does not know falls through to
``default_risk`` -- R1 in this repository, the shallowest review depth (one
reviewer, ``roles.py``). So a normal service repository whose code lives in
``backend/``, ``core/`` or ``engine/`` was silently drafted with its most
sensitive tree at the shallowest depth, while ``scripts/`` was promoted to R2.

This is part of #321 (*behaviour-preserving refactors behind characterization
tests*) and pins the fix for #483 at the level an adopter observes: which tier
a directory name lands in, whether an unrecognised name still falls through,
and whether every directory name this repository itself uses is classified.

Expected values below were captured from the implementation on a clean tree.
Nothing here writes outside ``TemporaryDirectory``, imports a sibling test
module, injects ``sys.path``, or uses a bare ``assert``.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import tempfile
import unittest
from pathlib import Path

from change_harness.custody import root_policy
from change_harness.policy import classify

ROOT = repo_root()

# Build and cache directories that are not repository content. Mirrors
# ``_TRANSIENT`` in ``tests/test_layout_contract.py`` so both scans of the tree
# ignore the same noise. ``*.egg-info`` is matched by suffix because an editable
# ``pip install -e .`` names it after the distribution.
_TRANSIENT = {
    "__pycache__", ".venv", "venv", "node_modules", ".mypy_cache",
    ".ruff_cache", ".pytest_cache", "htmlcov", "build", "dist",
    ".idea", ".vscode", ".codebuddy",
}

# Application-code layouts as sensitive as ``src/``. These are the names #483
# reported plus the same-shaped siblings a service repository uses.
SERVICE_CODE_NAMES = (
    "backend",
    "frontend",
    "core",
    "engine",
    "workers",
    "jobs",
    "handlers",
    "controllers",
    "models",
    "modules",
    "components",
    "domain",
    "tasks",
    "consumers",
    "usecases",
)

# Names the table classified before #483. A fix must not move any of them:
# an adopter who already ran ``ch root policy`` keeps the same draft for these.
PREEXISTING_TIERS = {
    "deploy": "r3",
    "infra": "r3",
    "migrations": "r3",
    "src": "r2",
    "scripts": "r2",
    "tools": "r2",
    "api": "r2",
    "services": "r2",
    "tests": "r1",
    "spec": "r1",
    "examples": "r1",
    "docs": "r0",
    "doc": "r0",
    "website": "r0",
}


def _draft_for(*names: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in names:
            (root / name).mkdir()
        return root_policy.draft_policy(root, identity=root).document


class PreexistingTierTableTests(unittest.TestCase):
    """The fix is additive: no name the table already knew may move."""

    def test_every_preexisting_name_keeps_its_tier(self) -> None:
        for name, expected in PREEXISTING_TIERS.items():
            with self.subTest(name=name):
                self.assertEqual(root_policy._tier_for_name(name), expected)

    def test_case_insensitive_lookup_is_preserved(self) -> None:
        self.assertEqual(root_policy._tier_for_name("SRC"), "r2")
        self.assertEqual(root_policy._tier_for_name("Backend"), "r2")

    def test_unknown_names_still_return_none(self) -> None:
        # The table stays a table: an unknown name is not silently promoted to
        # C0 here. It falls through to default_risk and the draft says so.
        self.assertIsNone(root_policy._tier_for_name("zz_unheard_of"))


class ServiceCodeDirectoryTests(unittest.TestCase):
    """#483: sensitive application trees must not land at default_risk."""

    def test_every_service_code_name_is_classified(self) -> None:
        for name in SERVICE_CODE_NAMES:
            with self.subTest(name=name):
                self.assertEqual(
                    root_policy._tier_for_name(name),
                    "r2",
                    f"{name}/ would still fall through to default_risk",
                )

    def test_service_directories_are_listed_in_r2_not_left_unmatched(self) -> None:
        document = _draft_for(*SERVICE_CODE_NAMES)
        for name in SERVICE_CODE_NAMES:
            with self.subTest(name=name):
                self.assertIn(f"{name}/**", document["r2"], name)

    def test_a_service_repo_does_not_review_its_core_at_default_risk(self) -> None:
        document = _draft_for("backend", "core", "engine", "docs")
        decision = classify(["backend/api/handler.py", "core/engine.py"], document)
        self.assertEqual(decision["risk"], "R2")
        self.assertTrue(decision["matched_paths"])
        self.assertNotEqual(decision["matched_paths"], [])

    def test_a_docs_only_change_still_classifies_r0(self) -> None:
        document = _draft_for("backend", "docs")
        self.assertEqual(classify(["docs/guide.md"], document)["risk"], "R0")


class CompletenessTests(unittest.TestCase):
    """#483 fix guidance: every directory name this repo uses has a tier.

    A name may be classified by the table or owned by ``RESERVED_C0`` (the
    scaffolding the harness itself gates). Silence for any other top-level
    directory is the bug: the tree the command reads must be classifiable.
    """

    def _top_level_names(self) -> list[str]:
        return sorted(
            entry.name
            for entry in ROOT.iterdir()
            if entry.is_dir()
            and not entry.name.startswith(".")
            and entry.name not in _TRANSIENT
            and not entry.name.endswith(".egg-info")
        )

    def test_every_repository_directory_is_classified(self) -> None:
        c0_roots = {
            pattern.rstrip("/*").split("/")[0]
            for pattern in root_policy.RESERVED_C0
        }
        unclassified = [
            name
            for name in self._top_level_names()
            if root_policy._tier_for_name(name) is None and name not in c0_roots
        ]
        self.assertEqual(
            unclassified,
            [],
            "top-level directories with no tier and no C0 reservation: "
            + ", ".join(unclassified),
        )

    def test_the_completeness_net_has_something_to_check(self) -> None:
        # Guard against a vacuous pass if the tree is ever emptied.
        self.assertGreaterEqual(len(self._top_level_names()), 5)
        self.assertIn("src", self._top_level_names())


if __name__ == "__main__":
    unittest.main()
