from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = repo_root()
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

    def test_sign_bytes_uses_offline_signing_config_not_removed_flag(self) -> None:
        # cosign 3.x removed --tlog-upload=false; sign_bytes must instead build
        # a signing config with every transparency-log service disabled, the
        # same flow the CI signing steps use. Lock the argv so a future edit
        # cannot silently reintroduce the flag that broke the ceremony job.
        import json
        import subprocess

        original = subprocess.run
        calls: list[list[str]] = []

        def fake_run(argv, **kwargs):
            calls.append(list(argv))
            if "signing-config" in argv and "create" in argv:
                out = Path(argv[argv.index("--out") + 1])
                out.write_text("{}", encoding="utf-8")
            if "sign-blob" in argv:
                bundle = Path(argv[argv.index("--bundle") + 1])
                bundle.write_text(
                    json.dumps({"messageSignature": {"signature": "c2ln"}}),
                    encoding="utf-8",
                )
            return subprocess.CompletedProcess(argv, 0, "", "")

        subprocess.run = fake_run
        try:
            signature = self.module.sign_bytes(
                "cosign", Path("key"), b"payload", password="pw"
            )
        finally:
            subprocess.run = original

        self.assertEqual(signature, "c2ln")
        create_calls = [c for c in calls if "signing-config" in c and "create" in c]
        sign_calls = [c for c in calls if "sign-blob" in c]
        self.assertEqual(len(create_calls), 1)
        self.assertEqual(len(sign_calls), 1)
        for disabled in (
            "--no-default-fulcio",
            "--no-default-oidc",
            "--no-default-rekor",
            "--no-default-tsa",
        ):
            self.assertIn(disabled, create_calls[0])
        self.assertIn("--signing-config", sign_calls[0])
        self.assertNotIn("--tlog-upload=false", sign_calls[0])


if __name__ == "__main__":
    unittest.main()
