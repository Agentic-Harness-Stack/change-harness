"""Guard the checked-in offline receipt and its producer.

Like ``tests/test_ceremony_dryrun.py`` this module never skips: the trusted
suite treats a skipped case as a failure. Every case asserts something on the
no-cosign path; the end-to-end case additionally runs the signing rehearsal
when a cosign binary is present, and asserts the producer's failure report
when it is not. The checked-in files themselves are verified without cosign:
digests, the frozen anchor, and the structural verdict inside and outside the
permit's ten-minute window.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import hashlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from change_harness.verification.signature import CosignVerifier, public_key_digest
from change_harness.verification.verify import digest, load_live_bindings_lightweight, verify_documents

REPO = repo_root()
DEMO = REPO / "examples" / "offline-receipt"
SCRIPT = DEMO / "make_demo.py"
COSIGN_TIMEOUT_SECONDS = 120


def load_module():
    spec = importlib.util.spec_from_file_location("offline_receipt_make_demo", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def _read(name: str) -> dict:
    return json.loads((DEMO / name).read_text(encoding="utf-8"))


class OfflineReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.module = load_module()

    def _produce(self, argv: list[str]) -> int:
        """Run the producer quietly; its printed hints are not what is under test."""
        with contextlib.redirect_stdout(io.StringIO()):
            return self.module.main(argv)

    def test_checked_in_files_match_their_recorded_digests(self) -> None:
        digests = _read("digests.json")
        self.assertIn("lightweight-policy.json", digests["files"])
        for name, expected in digests["files"].items():
            actual = "sha256:" + hashlib.sha256((DEMO / name).read_bytes()).hexdigest()
            self.assertEqual(actual, expected, name)

    def test_public_key_digests_are_recomputed_not_trusted_blindly(self) -> None:
        digests = _read("digests.json")
        for role in ("evidence", "permit"):
            entry = digests[role]
            self.assertEqual(public_key_digest(DEMO / entry["public_key"]), entry["public_key_digest"])

    def test_the_anchor_is_self_contained_and_the_permit_binds_to_it(self) -> None:
        policy = _read("lightweight-policy.json")
        permit = _read("permit.json")
        digests = _read("digests.json")
        bindings = load_live_bindings_lightweight(DEMO / "lightweight-policy.json")
        self.assertEqual(bindings["epoch"], policy["epoch"])
        self.assertEqual(bindings["gate_digest"], digests["files"]["lightweight-policy.json"])
        for field in ("epoch", "gate_digest", "revocation_digest"):
            self.assertEqual(permit[field], bindings[field], field)

    def test_checked_in_receipt_is_sound_inside_its_window_and_expired_after(self) -> None:
        bundle = _read("evidence.bundle.json")
        permit = _read("permit.json")
        bindings = load_live_bindings_lightweight(DEMO / "lightweight-policy.json")
        self.assertEqual(permit["evidence_bundle_digest"], digest(bundle))
        issued = datetime.fromisoformat(permit["issued_at"].replace("Z", "+00:00"))
        self.assertEqual(
            verify_documents(bundle, permit, now=issued + timedelta(seconds=1), live_bindings=bindings),
            [],
        )
        # The whole point of a short-lived permit: the same bytes, judged later,
        # are refused for exactly that reason and nothing else.
        self.assertEqual(
            verify_documents(bundle, permit, now=issued + timedelta(days=1), live_bindings=bindings),
            ["permit is expired"],
        )

    def test_checked_in_bundle_says_what_is_synthetic_about_it(self) -> None:
        bundle = _read("evidence.bundle.json")
        self.assertIs(bundle["demo"]["synthetic"], True)
        self.assertTrue(bundle["demo"]["ci_oidc"])
        self.assertTrue(bundle["demo"]["tests"])
        self.assertEqual(bundle["policy"]["risk_class"], "R0")

    def test_missing_cosign_is_a_failure_not_a_crash_and_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "receipt"
            code = self._produce(["--out", str(out), "--cosign", "cosign-not-installed"])
            self.assertEqual(code, 1)
            self.assertFalse(out.exists())

    def test_an_existing_receipt_is_never_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "receipt"
            out.mkdir()
            (out / "permit.json").write_text("keep", encoding="utf-8")
            # Refused before cosign is even consulted.
            code = self._produce(["--out", str(out), "--cosign", "cosign-not-installed"])
            self.assertEqual(code, 1)
            self.assertEqual((out / "permit.json").read_text(encoding="utf-8"), "keep")

    def test_every_cosign_call_has_a_deadline_and_a_missing_binary_is_an_error(self) -> None:
        original = subprocess.run
        seen: dict[str, object] = {}

        def hanging(argv, **kwargs):
            seen["timeout"] = kwargs.get("timeout")
            raise subprocess.TimeoutExpired(cmd=argv, timeout=kwargs.get("timeout"))

        subprocess.run = hanging
        try:
            with self.assertRaises(self.module.DemoError):
                self.module._run(["cosign", "verify-blob", "payload"])
        finally:
            subprocess.run = original
        self.assertIsInstance(seen["timeout"], int)
        self.assertGreater(seen["timeout"], 0)
        self.assertLessEqual(seen["timeout"], COSIGN_TIMEOUT_SECONDS)

        def missing(argv, **kwargs):
            raise OSError("no such file")

        subprocess.run = missing
        try:
            with self.assertRaises(self.module.DemoError) as caught:
                self.module._run(["cosign", "sign-blob", "payload"])
        finally:
            subprocess.run = original
        self.assertIn("not available", str(caught.exception))

    def test_generated_receipt_verifies_end_to_end_when_cosign_is_present(self) -> None:
        cosign = shutil.which("cosign")
        if cosign is None:
            # Not a skip: with no binary the producer must still fail closed,
            # which is the only honest outcome it can produce here.
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "receipt"
                self.assertEqual(self._produce(["--out", str(out), "--cosign", "cosign"]), 1)
                self.assertFalse(out.exists())
            return
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "receipt"
            self.assertEqual(self._produce(["--out", str(out), "--cosign", cosign]), 0)
            digests = json.loads((out / "digests.json").read_text(encoding="utf-8"))
            bundle = json.loads((out / "evidence.bundle.json").read_text(encoding="utf-8"))
            permit = json.loads((out / "permit.json").read_text(encoding="utf-8"))
            bindings = load_live_bindings_lightweight(out / "lightweight-policy.json")
            self.assertEqual(verify_documents(bundle, permit, live_bindings=bindings), [])
            for role, payload, bundle_name in (
                ("evidence", out / "evidence.bundle.json", out / "evidence.sig.json"),
                ("permit", out / "permit.json", out / "permit.sig.json"),
            ):
                verifier = CosignVerifier(
                    out / digests[role]["public_key"], cosign, digests[role]["public_key_digest"]
                )
                result = verifier.verify(payload, bundle_name)
                self.assertTrue(result.ok, (role, result.detail))
            self.assertFalse((out / "keys").exists())


if __name__ == "__main__":
    unittest.main()
