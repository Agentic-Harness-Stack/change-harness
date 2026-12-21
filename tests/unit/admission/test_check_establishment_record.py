"""``scripts/check_establishment_record.py`` actually refuses.

The adoption-side tool measured a digest and printed it without comparing:
handed ``docs/adr/README.md`` as `--known-use-policy` it reported
``RESULT: pass`` and exited 0, on a record whose `policy_sha` names a different
file. A checker that cannot fail is the shape ADR 0033 A9 exists to avoid, so
the behaviour is pinned here.

The fixture is a real-shaped deployment: one bundle that attests a digest, a
policy file at that digest, and a second policy file at a different digest.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))

import check_establishment_record as checker  # noqa: E402

SEALED_BYTES = b'{"sealed": true}\n'
DRIFTED_BYTES = b'{"sealed": true, "drifted": true}\n'
SEALED_DIGEST = "sha256:" + hashlib.sha256(SEALED_BYTES).hexdigest()
DRIFTED_DIGEST = "sha256:" + hashlib.sha256(DRIFTED_BYTES).hexdigest()

OUTGOING = "11:" + ":".join(["c9", "af", "83", "da", "22", "29", "54"])
INCOMING = "63:" + ":".join(["8e", "10", "80", "84", "a8", "f5", "ce"])


def make_deployment(
    root: Path, *, policy_bytes: bytes = SEALED_BYTES, sealed: bytes = SEALED_BYTES
) -> Path:
    """A checkout carrying a policy and a bundle that attests ``sealed``."""

    root_dir = root / "root"
    root_dir.mkdir(parents=True, exist_ok=True)
    (root_dir / "lightweight-policy.json").write_bytes(policy_bytes)
    (root_dir / "trustees.public.pem").write_text("pub\n", encoding="utf-8")
    envelope = {
        "mediaType": "application/vnd.dev.sigstore.bundle.v0.3+json",
        "verificationMaterial": {"publicKey": {"hint": "x"}},
        "messageSignature": {
            "messageDigest": {
                "algorithm": "SHA2_256",
                "digest": base64.b64encode(
                    bytes.fromhex(hashlib.sha256(sealed).hexdigest())).decode(),
            },
            "signature": "sig",
        },
    }
    (root_dir / "lightweight-policy.bundle").write_text(
        json.dumps(envelope), encoding="utf-8")
    return root


def make_record(path: Path, *, policy_sha: str) -> Path:
    record = {
        "schema": "change-harness/root-establishment/v0.1",
        "slug": "Agentic-Harness-Stack__LegacyPilot",
        "deployment": "zeren",
        "repository": "LegacyPilot",
        "claim": {
            "outgoing": {
                "fingerprint": OUTGOING,
                "key_id": "zeren-root-2026-11",
                "known_use": [{
                    "kind": "policy-seal",
                    "artifact": "root/lightweight-policy.bundle",
                    "policy_sha": policy_sha,
                    "verified_at_adoption": "2026-12-07T00:00:00Z",
                }],
            },
            "incoming": {"fingerprint": INCOMING, "key_id": "zeren-root-2026-12"},
            "state": "believed-unused-since-last-signature",
            "reason": "probe",
        },
        "ledger": {
            "facts": [],
            "facts_digest": "sha256:" + "0" * 64,
            "root_key_id_field": "absent-at-adoption",
            "sequences": 0,
        },
        "attested_by": {
            "operator": "ralf003",
            "token": "repository-owner",
            "date": "2026-12-07T00:00:00Z",
        },
    }
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


class SealedPolicyComparisonTests(unittest.TestCase):
    def test_a_policy_that_is_not_the_sealed_one_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            deployment = make_deployment(root / "dep")
            record = make_record(root / "Agentic-Harness-Stack__LegacyPilot.json", policy_sha="daabecbc")
            wrong = root / "wrong.json"
            wrong.write_bytes(DRIFTED_BYTES)

            code = checker.main([
                "--record", str(record),
                "--deployment-checkout", str(deployment),
                "--known-use-policy", str(wrong),
            ])
            self.assertEqual(code, 1, "a wrong policy must refuse")

    def test_the_sealed_policy_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            deployment = make_deployment(root / "dep")
            record = make_record(root / "Agentic-Harness-Stack__LegacyPilot.json", policy_sha="daabecbc")
            right = root / "right.json"
            right.write_bytes(SEALED_BYTES)

            code = checker.main([
                "--record", str(record),
                "--deployment-checkout", str(deployment),
                "--known-use-policy", str(right),
            ])
            self.assertEqual(code, 0, "the sealed policy must pass")

    def test_a_drifted_working_file_is_judged_by_the_seal(self) -> None:
        """The bundle's own messageDigest is the baseline, not the file on disk.

        LegacyPilot's policy drifted after the seal: the bundle attests one digest and
        the working file hashes to another. Comparing the supplied policy to the
        *file* would refuse a record that is true about the seal it names.
        """

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            deployment = make_deployment(root / "dep", policy_bytes=DRIFTED_BYTES)
            self.assertNotEqual(
                hashlib.sha256(DRIFTED_BYTES).hexdigest(),
                hashlib.sha256(SEALED_BYTES).hexdigest(),
            )
            record = make_record(root / "Agentic-Harness-Stack__LegacyPilot.json", policy_sha="daabecbc")
            right = root / "right.json"
            right.write_bytes(SEALED_BYTES)

            code = checker.main([
                "--record", str(record),
                "--deployment-checkout", str(deployment),
                "--known-use-policy", str(right),
            ])
            self.assertEqual(code, 0, "the seal is the baseline, not the drifted file")

    def test_the_helper_reads_the_bundles_message_digest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            deployment = make_deployment(Path(tmp) / "dep",
                                         policy_bytes=DRIFTED_BYTES)
            self.assertEqual(checker._sealed_policy_digest(deployment), SEALED_DIGEST)

    def test_a_deployment_with_no_bundle_yields_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty"
            (empty / "root").mkdir(parents=True)
            self.assertIsNone(checker._sealed_policy_digest(empty))


if __name__ == "__main__":
    unittest.main()
