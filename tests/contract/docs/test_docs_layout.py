"""Enforce the documentation directory contract (issue #318).

`docs/operations` vs `docs/ops` and `docs/reviews` vs `docs/review` used to
coexist, with CONTRIBUTING.md and several other documents disagreeing about
which one held the findings registry. Eleven relative Markdown links were
already dead. These tests turn the layout into a machine-checked invariant so
neither problem can silently return.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import os
import re
import unittest
from pathlib import Path

REPO = repo_root()
DOCS = REPO / "docs"

_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+?)(#[^)]*)?\)")
_IMG_SRC = re.compile(r"<img\b[^>]*\bsrc=\"([^\"]+)\"", re.IGNORECASE)
_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv"}
_TEMPLATE_CHARS = ("*", "{", "}")
_EXTERNAL_PREFIXES = ("http://", "https://", "//", "data:", "/")


def _iter_markdown():
    for dirpath, dirnames, filenames in os.walk(REPO):
        dirnames[:] = [name for name in dirnames if name not in _SKIP_DIRS]
        for name in filenames:
            if name.endswith(".md"):
                yield Path(dirpath) / name


def _broken_links() -> list[tuple[str, str]]:
    broken: list[tuple[str, str]] = []
    for path in _iter_markdown():
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in _LINK.finditer(text):
            target = match.group(1)
            if target.startswith(("http", "mailto:", "/", "#")):
                continue
            # Placeholder/templated links are not resolvable paths.
            if any(char in target for char in _TEMPLATE_CHARS):
                continue
            resolved = (path.parent / target).resolve()
            if not resolved.exists():
                broken.append((path.relative_to(REPO).as_posix(), target))
    return broken


def _broken_images() -> list[tuple[str, str]]:
    broken: list[tuple[str, str]] = []
    for path in _iter_markdown():
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in _IMG_SRC.finditer(text):
            target = match.group(1)
            if target.startswith(_EXTERNAL_PREFIXES):
                continue
            if any(char in target for char in _TEMPLATE_CHARS):
                continue
            resolved = (path.parent / target).resolve()
            if not resolved.exists():
                broken.append((path.relative_to(REPO).as_posix(), target))
    return broken


_WORKFLOW_DOC_REF = re.compile(r"\bdocs/[A-Za-z0-9_./-]+\.md\b")


class DocsLayoutTests(unittest.TestCase):
    def test_workflow_doc_references_resolve(self) -> None:
        """A pinned workflow's operator message must point at a real doc."""

        broken: list[tuple[str, str]] = []
        for path in sorted((REPO / ".github" / "workflows").glob("*.yml")):
            text = path.read_text(encoding="utf-8", errors="replace")
            for match in _WORKFLOW_DOC_REF.finditer(text):
                target = match.group(0)
                if not (REPO / target).is_file():
                    broken.append((path.name, target))
        self.assertEqual(broken, [], "workflow references to missing docs: %s" % broken)

    def test_no_duplicate_ops_or_review_directories(self) -> None:
        for name in ("ops", "review"):
            with self.subTest(name=name):
                self.assertFalse(
                    (DOCS / name).exists(),
                    "docs/%s was retired; use docs/operations/ or docs/reviews/" % name,
                )

    def test_canonical_directories_exist(self) -> None:
        for name in ("operations", "reviews", "reports"):
            with self.subTest(name=name):
                self.assertTrue((DOCS / name).is_dir())

    def test_all_relative_markdown_links_resolve(self) -> None:
        broken = _broken_links()
        self.assertEqual(broken, [], "broken relative Markdown links: %s" % broken)

    def test_all_relative_image_sources_resolve(self) -> None:
        broken = _broken_images()
        self.assertEqual(broken, [], "broken relative image sources: %s" % broken)

    def test_policy_has_no_stale_review_path_rule(self) -> None:
        policy = (REPO / "policies" / "change-harness.policy.json").read_text(
            encoding="utf-8"
        )
        self.assertNotIn('"docs/review/**"', policy)

    def test_historical_findings_live_in_reviews(self) -> None:
        # The historical RFC 0001 review and the active registry must share one
        # directory, with README.md remaining the only active registry.
        self.assertTrue((DOCS / "reviews" / "archive" / "0001-findings.md").is_file())
        self.assertTrue((DOCS / "reviews" / "README.md").is_file())

    def test_canary_and_smoke_notes_live_under_reports(self) -> None:
        loose = sorted(
            path.name
            for path in DOCS.iterdir()
            if path.is_file() and ("canary" in path.name or "smoke" in path.name)
        )
        self.assertEqual(loose, [], "canary/smoke notes belong in docs/reports/smoke/")
        self.assertTrue((DOCS / "reports" / "smoke" / "README.md").is_file())
        for name in (
            "r0-actions-canary.md",
            "r0-env-secrets-canary.md",
            "r0-environment-canary.md",
            "r0-keyless-smoke.md",
            "r0-smoke-2.md",
            "r0-smoke-oidc-main.md",
            "r0-subject-evidence-canary.md",
        ):
            with self.subTest(name=name):
                self.assertTrue((DOCS / "reports" / "smoke" / name).is_file())


if __name__ == "__main__":
    unittest.main()
