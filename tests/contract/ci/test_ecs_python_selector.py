"""Contract for the ECS Python 3.12+ selector composite action."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()


class EcsPythonSelectorContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.action = (REPO / ".github/actions/select-ecs-python/action.yml").read_text(
            encoding="utf-8"
        )

    def test_selector_accepts_current_generic_python3_and_3_14(self) -> None:
        self.assertIn("python3.14", self.action)
        self.assertIn(" python3; do", self.action)

    def test_selector_still_requires_python_3_12_or_newer(self) -> None:
        self.assertIn("sys.version_info >= (3, 12)", self.action)
        self.assertIn('echo "No Python 3.12+ interpreter found on this ECS runner" >&2', self.action)


if __name__ == "__main__":
    unittest.main()
