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

    def test_hung_cosign_call_is_a_failure_not_a_wait(self) -> None:
        # A CI run once sat in `cosign verify-blob` for over an hour while the
        # transparency log was unreachable, and the only runner stayed busy the
        # whole time. Every cosign call must have a deadline.
        import subprocess

        original = subprocess.run
        seen: dict[str, object] = {}

        def fake_run(argv, **kwargs):
            seen["timeout"] = kwargs.get("timeout")
            raise subprocess.TimeoutExpired(cmd=argv, timeout=kwargs.get("timeout"))

        subprocess.run = fake_run
        try:
            with self.assertRaises(self.module.DryRunError) as caught:
                self.module._run(["cosign", "verify-blob", "payload"])
        finally:
            subprocess.run = original
        self.assertIsInstance(seen["timeout"], int)
        self.assertGreater(seen["timeout"], 0)
        self.assertIn("did not finish within", str(caught.exception))

    def test_cosign_calls_get_the_deadline(self) -> None:
        import subprocess

        original = subprocess.run
        deadlines = []

        def fake_run(argv, **kwargs):
            deadlines.append(kwargs.get("timeout"))
            return subprocess.CompletedProcess(argv, 1, "", "boom")

        subprocess.run = fake_run
        try:
            with self.assertRaises(self.module.DryRunError):
                self.module.generate_key("cosign", Path("prefix"), "pw")
        finally:
            subprocess.run = original
        self.assertEqual(deadlines, [self.module.COSIGN_TIMEOUT_SECONDS])

if __name__ == "__main__":
    unittest.main()
