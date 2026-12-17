"""Traversal must resolve before protected-path checks.

C0 standing grants are rejected outright; this file keeps the path-resolution
barrier covered directly so it remains safe if any R3/legacy grant matcher
reuses it.
"""

from __future__ import annotations

import unittest

from change_harness.root.grants import hard_protected_reason


class TraversalTests(unittest.TestCase):
    def test_escape_from_delegable_prefix_into_root_is_refused(self) -> None:
        self.assertIsNotNone(
            hard_protected_reason("templates/hosts/../../root/trustees.yaml")
        )

    def test_escape_from_a_scope_prefix_into_github_is_refused(self) -> None:
        self.assertIsNotNone(
            hard_protected_reason("docs/design/../../.github/workflows/ci.yml")
        )

    def test_wildcard_scope_does_not_admit_protected_paths_by_any_spelling(self) -> None:
        for path in (
            "./root/trustees.yaml",
            "/root/trustees.yaml",
            "root\\trustees.yaml",
            "docs/../root/trustees.yaml",
        ):
            with self.subTest(path=path):
                self.assertIsNotNone(hard_protected_reason(path))

    def test_double_dot_inside_an_allowed_path_resolves_inside(self) -> None:
        self.assertIsNone(
            hard_protected_reason("templates/hosts/../hosts/renderer.py")
        )


if __name__ == "__main__":
    unittest.main()
