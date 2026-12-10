from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = repo_root()

PROBE = """
import sys

import change_harness
import change_harness.verification.admission
import change_harness.policy
import change_harness.verification.verify

forbidden = (
    "control_plane",
    "fastapi",
    "starlette",
    "uvicorn",
    "githubkit",
    "gitlab",
    "jwt",
    "requests",
)
loaded = sorted(
    name
    for name in sys.modules
    if any(name == item or name.startswith(item + ".") for item in forbidden)
)
if loaded:
    print("forbidden modules imported:", ",".join(loaded))
    raise SystemExit(1)
print("gate import closure is hermetic")
"""


class ControlPlaneImportBoundaryTests(unittest.TestCase):
    def test_core_import_does_not_pull_the_control_plane_or_server_deps(self) -> None:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(REPO / "src")
        result = subprocess.run(
            [sys.executable, "-c", PROBE],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(
            result.returncode,
            0,
            f"stdout={result.stdout!r} stderr={result.stderr!r}",
        )


if __name__ == "__main__":
    unittest.main()
