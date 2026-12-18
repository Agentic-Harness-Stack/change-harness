from __future__ import annotations

import unittest
from pathlib import Path

from tests.paths import repo_root
from tests import run_release_matrix as matrix

REPO = repo_root()


class V02AcceptanceProfileContractTests(unittest.TestCase):
    def test_acceptance_workflow_uses_named_profile(self) -> None:
        workflow = (REPO / ".github/workflows/v02-acceptance.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("--skip-profile acceptance", workflow)
        self.assertNotIn("--expected-skips root=14,service=2", workflow)

    def test_acceptance_profile_is_defined(self) -> None:
        self.assertEqual(
            matrix.SKIP_PROFILES["acceptance"], {"root": 14, "service": 2}
        )


if __name__ == "__main__":
    unittest.main()
