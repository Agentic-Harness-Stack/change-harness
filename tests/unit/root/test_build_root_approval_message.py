"""Pin the new message so it cannot silently regress to the bare path.

A message is behaviour here: the drill found this by running a real consumer, and
the next person should learn the same thing without redoing the drill.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import subprocess
import sys
import unittest
from pathlib import Path

REPO = repo_root()
SCRIPT = REPO / "scripts" / "build_root_approval.py"


class MissingPolicyMessageTests(unittest.TestCase):
    def test_message_names_the_remedy(self) -> None:
        """A tree without the policy must say what to do, not only what is absent."""
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("base-tree policy is missing", source)
        # Full-tree remedy and the lightweight-tree overlay remedy are both
        # named so the message is actionable for either layout.
        self.assertIn("--base-repo <path to the change-harness", source)
        self.assertIn("--policy <path to the consumer overlay>", source)
        self.assertIn("does not create this file", source)

    def test_help_names_the_policy_requirement(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--help"],
            capture_output=True,
            text=True,
            cwd=str(REPO),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("policies/change-harness.policy.json", result.stdout)

    def test_a_present_policy_still_reports_its_own_errors(self) -> None:
        """The friendly message must not swallow a real policy problem."""
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("if policy_path.is_file():", source)
        self.assertIn("            raise\n", source)


if __name__ == "__main__":
    unittest.main()
