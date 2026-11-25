from __future__ import annotations

import importlib.util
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


class CeremonyDryRunTests(unittest.TestCase):
    """Only the no-cosign path runs here.

    The trusted suite treats a skipped case as a failure, so this module must
    never skip. The real rehearsal runs in the `ceremony-dryrun` CI job, which
    installs the pinned cosign and exercises signing end to end.
    """

    def setUp(self) -> None:
        self.module = load_module()

    def test_missing_cosign_is_reported_as_failure(self) -> None:
        code = self.module.main(["--cosign", "cosign-not-installed"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
