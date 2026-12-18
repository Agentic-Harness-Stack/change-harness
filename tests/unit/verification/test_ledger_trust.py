from __future__ import annotations

import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from change_harness.verification.ledger_trust import (
    LedgerTrustError,
    ledger_trust_anchor_from_document,
    ledger_trust_anchor_from_policy,
    resolve_ledger_trusted_keys,
)

KEY_BYTES = bytes(range(32))
PUBLIC_KEY = base64.b64encode(KEY_BYTES).decode("ascii")
KEY_ID = hashlib.sha256(KEY_BYTES).hexdigest()
OTHER_KEY = base64.b64encode(bytes(range(32, 64))).decode("ascii")
OTHER_KEY_ID = hashlib.sha256(bytes(range(32, 64))).hexdigest()


class LedgerTrustAnchorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "root").mkdir()
        self.key_file = self.root / "root" / "trusted-ledger.pub"
        self.key_file.write_text(PUBLIC_KEY + "\n", encoding="utf-8")
        self.digest = "sha256:" + hashlib.sha256(self.key_file.read_bytes()).hexdigest()
        self.document = {
            "schema": "change-harness/trust-policy/v0.1",
            "epoch": 1,
            "root_fingerprint": "c6:00",
            "evidence": {"public_key": "root/trusted-evidence.pub", "digest": "sha256:" + "1" * 64},
            "permit": {"public_key": "root/trusted-permit.pub", "digest": "sha256:" + "2" * 64},
            "ledger": {
                "public_key": "root/trusted-ledger.pub",
                "digest": self.digest,
                "role": "ledger",
                "key_id": KEY_ID,
            },
        }

    def test_valid_anchor_loads_from_document(self) -> None:
        self.assertEqual(
            ledger_trust_anchor_from_document(self.document, root_dir=self.root),
            {KEY_ID: PUBLIC_KEY},
        )

    def test_absent_section_is_empty_unless_required(self) -> None:
        document = dict(self.document)
        document.pop("ledger")
        self.assertEqual(
            ledger_trust_anchor_from_document(document, root_dir=self.root), {}
        )
        with self.assertRaises(LedgerTrustError) as ctx:
            ledger_trust_anchor_from_document(
                document, root_dir=self.root, require=True
            )
        self.assertIn("no root-pinned ledger key", str(ctx.exception))

    def test_partial_anchor_is_rejected(self) -> None:
        for field in ("public_key", "digest", "role"):
            document = json.loads(json.dumps(self.document))
            del document["ledger"][field]
            with self.subTest(field=field), self.assertRaises(LedgerTrustError) as ctx:
                ledger_trust_anchor_from_document(document, root_dir=self.root)
            self.assertIn("partial", str(ctx.exception))

    def test_unknown_field_and_bad_role_are_rejected(self) -> None:
        document = json.loads(json.dumps(self.document))
        document["ledger"]["extra"] = True
        with self.assertRaises(LedgerTrustError):
            ledger_trust_anchor_from_document(document, root_dir=self.root)
        document = json.loads(json.dumps(self.document))
        document["ledger"]["role"] = "evidence"
        with self.assertRaises(LedgerTrustError):
            ledger_trust_anchor_from_document(document, root_dir=self.root)

    def test_digest_mismatch_and_shared_key_are_rejected(self) -> None:
        document = json.loads(json.dumps(self.document))
        document["ledger"]["digest"] = "sha256:" + "f" * 64
        with self.assertRaises(LedgerTrustError):
            ledger_trust_anchor_from_document(document, root_dir=self.root)
        document = json.loads(json.dumps(self.document))
        document["evidence"]["digest"] = self.digest
        with self.assertRaises(LedgerTrustError):
            ledger_trust_anchor_from_document(document, root_dir=self.root)

    def test_key_id_mismatch_is_rejected(self) -> None:
        document = json.loads(json.dumps(self.document))
        document["ledger"]["key_id"] = "0" * 64
        with self.assertRaises(LedgerTrustError):
            ledger_trust_anchor_from_document(document, root_dir=self.root)

    def test_key_path_must_stay_inside_root(self) -> None:
        for bad in ("../outside.pub", "/etc/passwd", "root/../../outside.pub"):
            document = json.loads(json.dumps(self.document))
            document["ledger"]["public_key"] = bad
            with self.subTest(bad=bad), self.assertRaises(LedgerTrustError):
                ledger_trust_anchor_from_document(document, root_dir=self.root)

    def test_private_material_or_malformed_key_is_rejected(self) -> None:
        for text in (
            "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n",
            base64.b64encode(b"short").decode("ascii"),
        ):
            self.key_file.write_text(text, encoding="utf-8")
            document = json.loads(json.dumps(self.document))
            document["ledger"]["digest"] = "sha256:" + hashlib.sha256(
                self.key_file.read_bytes()
            ).hexdigest()
            with self.subTest(text=text[:20]), self.assertRaises(LedgerTrustError):
                ledger_trust_anchor_from_document(document, root_dir=self.root)

    def test_policy_file_loader_and_key_resolution(self) -> None:
        policy_path = self.root / "root" / "trust-policy.json"
        policy_path.write_text(json.dumps(self.document), encoding="utf-8")
        anchor = ledger_trust_anchor_from_policy(policy_path, root_dir=self.root)
        self.assertEqual(anchor, {KEY_ID: PUBLIC_KEY})
        explicit = [f"{OTHER_KEY_ID}={OTHER_KEY}"]
        merged = resolve_ledger_trusted_keys(
            explicit, policy_path=policy_path, root_dir=self.root
        )
        self.assertEqual(set(merged), {KEY_ID, OTHER_KEY_ID})
        with self.assertRaises(ValueError):
            resolve_ledger_trusted_keys(
                [f"{KEY_ID}={OTHER_KEY}"], policy_path=policy_path, root_dir=self.root
            )
        with self.assertRaises(LedgerTrustError):
            resolve_ledger_trusted_keys(require_policy_anchor=True)
        with self.assertRaises(LedgerTrustError):
            resolve_ledger_trusted_keys(policy_path=policy_path)


if __name__ == "__main__":
    unittest.main()
