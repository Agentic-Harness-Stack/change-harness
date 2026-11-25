from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "ceremony_dryrun.py"


def load_module():
    spec = importlib.util.spec_from_file_location("ceremony_dryrun_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def cosign_binary() -> str | None:
    override = os.environ.get("COSIGN_BIN")
    if override and Path(override).is_file():
        return override
    return shutil.which("cosign")


class CeremonyDryRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_missing_cosign_is_reported_as_failure(self) -> None:
        code = self.module.main(["--cosign", "cosign-not-installed"])
        self.assertEqual(code, 1)

    @unittest.skipUnless(cosign_binary(), "cosign is not available")
    def test_rehearsal_passes_with_the_local_cosign(self) -> None:
        report = self.module.rehearse(cosign_binary())
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(report["accepted_principals"]), 2)
        self.assertTrue(report["authority_set_hash"].startswith("sha256:"))
        self.assertIsNone(report["workdir"])


if __name__ == "__main__":
    unittest.main()
