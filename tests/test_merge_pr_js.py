from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

NODE = shutil.which("node")


class MergePrNodeTests(unittest.TestCase):
    """Run the Node unit tests for scripts/merge_pr.mjs under make test."""

    @unittest.skipUnless(NODE, "node is not installed")
    def test_node_unit_tests_pass(self) -> None:
        root = Path(__file__).resolve().parents[1]
        process = subprocess.run(
            [NODE, "--test", "tests/js/merge_pr.test.mjs"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        self.assertEqual(
            process.returncode,
            0,
            process.stdout + process.stderr,
        )


if __name__ == "__main__":
    unittest.main()

