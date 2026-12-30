"""Cosign v3 bundle contract for reviewer attestation signing."""

from __future__ import annotations

import json
import stat
import tempfile
import unittest
from pathlib import Path

from change_harness.review import reviewers

SIGNATURE = "c2lnbmF0dXJl"


class ReviewerCosignSignerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.key = self.root / "reviewer.key"
        self.key.write_text("encrypted-key", encoding="utf-8")
        self.fake = self.root / "cosign"
        self.fake.write_text(
            "#!/usr/bin/env python3\n"
            "import json, pathlib, sys\n"
            "args = sys.argv[1:]\n"
            "if args[:2] == ['signing-config', 'create']:\n"
            "    pathlib.Path(args[args.index('--out') + 1]).write_text('{}', encoding='utf-8')\n"
            "    raise SystemExit(0)\n"
            "if args[:1] == ['sign-blob']:\n"
            "    if '--output-signature' in args:\n"
            "        raise SystemExit(9)\n"
            "    bundle = pathlib.Path(args[args.index('--bundle') + 1])\n"
            f"    bundle.write_text(json.dumps({{'messageSignature': {{'signature': {SIGNATURE!r}}}}}), encoding='utf-8')\n"
            "    raise SystemExit(0)\n"
            "raise SystemExit(2)\n",
            encoding="utf-8",
        )
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IXUSR)

    def test_signing_uses_cosign_v3_bundle_and_not_output_signature(self) -> None:
        signature = reviewers._runner_cosign_sign(
            str(self.fake),
            self.key,
            b"payload",
            password=None,
            env={},
            timeout=10,
        )
        self.assertEqual(signature, SIGNATURE)
        log = self.root / "calls"
        self.assertFalse(log.exists())

    def test_signing_missing_bundle_fails(self) -> None:
        self.fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IXUSR)
        with self.assertRaises(reviewers.RunnerAttestationError):
            reviewers._runner_cosign_sign(
                str(self.fake),
                self.key,
                b"payload",
                password=None,
                env={},
                timeout=10,
            )


if __name__ == "__main__":
    unittest.main()
