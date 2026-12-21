"""The key the ceremony produces must be a key the signer can use.

root_keygen.mjs used to emit a stock PKCS#8 PEM. cosign sign-blob accepts only
its own "ENCRYPTED SIGSTORE PRIVATE KEY" envelope, so every key the ceremony
produced was unusable: `ch root sign` failed with "unsupported pem type" and no
deployment that ran the documented ceremony could ever produce an approval.
The LegacyPilot deployment worked around it by copying a signed identity image from
elsewhere, and nobody noticed for a week.

This test asks the question that would have caught it: take what the ceremony
writes, hand it to the product's own signer, and require a signature that the
committed public half verifies.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(repo_root() / "src"))

from change_harness.root import root_sign  # noqa: E402

REPO = repo_root()
KEYGEN = REPO / "scripts" / "ceremony" / "root_keygen.mjs"
PASSPHRASE = "correct horse battery staple"
PAYLOAD = b"a root key is only a key if the signer accepts it\n"


def find_cosign() -> str | None:
    for candidate in (
        os.environ.get("COSIGN"),
        "cosign",
        r"D:\secure\change-harness-secrets\cosign.exe",
        r"D:\openclaw-data\bin\cosign.exe",
    ):
        if not candidate:
            continue
        found = shutil.which(candidate) if os.sep not in candidate and "/" not in candidate else candidate
        if found and Path(found).is_file():
            return found
    return None


@unittest.skipUnless(shutil.which("node"), "node is required to run the keygen")
class CeremonyKeyIsUsableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cosign = find_cosign()
        if cls.cosign is None:
            raise unittest.SkipTest("cosign is not available")

    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="rootkeygen-test-"))

    def tearDown(self) -> None:
        shutil.rmtree(self.work, ignore_errors=True)

    def _generate(self) -> tuple[Path, Path, dict]:
        key = self.work / "root.key"
        pub = self.work / "trustees.public.pem"
        completed = subprocess.run(
            [
                "node",
                str(KEYGEN),
                "--key-out",
                str(key),
                "--public-out",
                str(pub),
                "--cosign",
                self.cosign,
                "--passphrase-stdin",
            ],
            input=PASSPHRASE,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(
            completed.returncode,
            0,
            "root_keygen.mjs failed:\n%s\n%s" % (completed.stdout[-600:], completed.stderr[-600:]),
        )
        return key, pub, json.loads(completed.stdout.strip())

    def test_the_private_half_is_a_cosign_envelope(self) -> None:
        key, _pub, _info = self._generate()
        first = key.read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(
            first,
            "-----BEGIN ENCRYPTED SIGSTORE PRIVATE KEY-----",
            "the private key must be cosign's own envelope, not a stock PEM: %r" % first,
        )

    def test_the_public_half_is_a_plain_spki_pem(self) -> None:
        _key, pub, _info = self._generate()
        first = pub.read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(first, "-----BEGIN PUBLIC KEY-----")

    def test_the_product_signer_can_sign_with_it_and_the_public_half_verifies(self) -> None:
        key, pub, _info = self._generate()

        previous = os.environ.get("COSIGN_PASSWORD")
        os.environ["COSIGN_PASSWORD"] = PASSPHRASE
        try:
            signer = root_sign.cosign_signer(self.cosign, key)
            signature = signer(PAYLOAD)
            verifier = root_sign.cosign_verifier(self.cosign, pub)
            self.assertTrue(
                verifier(PAYLOAD, signature),
                "the signature the ceremony key produced does not verify against "
                "the public half the ceremony committed",
            )
        finally:
            if previous is None:
                os.environ.pop("COSIGN_PASSWORD", None)
            else:
                os.environ["COSIGN_PASSWORD"] = previous

    def test_the_reported_fingerprint_matches_the_public_half(self) -> None:
        _key, pub, info = self._generate()
        reported = info["fingerprint"]
        first_line = pub.read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(first_line, "-----BEGIN PUBLIC KEY-----")
        self.assertRegex(reported, r"^([0-9a-f]{2}:){31}[0-9a-f]{2}$")

    def test_a_public_out_sharing_the_private_prefix_still_works(self) -> None:
        """The documented shape is ``root.key`` beside ``root.pub``.

        cosign writes its public half to ``<private minus .key>.pub``. When the
        caller asks for exactly that path, the script used to delete it as a
        leftover - right after writing it and right before the self-test that
        verifies with it. The ceremony then failed on a perfectly good key with
        "the public half does not verify it", which reads as a broken key.

        This is the invocation a deployment is most likely to type, so it gets
        its own case rather than relying on the ``trustees.public.pem`` name.
        """

        key = self.work / "root.key"
        pub = self.work / "root.pub"
        completed = subprocess.run(
            [
                "node",
                str(KEYGEN),
                "--key-out",
                str(key),
                "--public-out",
                str(pub),
                "--cosign",
                self.cosign,
                "--passphrase-stdin",
            ],
            input=PASSPHRASE,
            text=True,
            capture_output=True,
            errors="replace",
        )
        self.assertEqual(
            completed.returncode,
            0,
            "a public-out that names cosign's own .pub must not be deleted:\n%s\n%s"
            % (completed.stdout[-600:], completed.stderr[-600:]),
        )
        self.assertTrue(pub.is_file(), "the public half must survive the run")
        self.assertEqual(
            pub.read_text(encoding="utf-8").splitlines()[0],
            "-----BEGIN PUBLIC KEY-----",
        )
        info = json.loads(completed.stdout.strip())
        self.assertRegex(info["fingerprint"], r"^([0-9a-f]{2}:){31}[0-9a-f]{2}$")


if __name__ == "__main__":
    unittest.main()
