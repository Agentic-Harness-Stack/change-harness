from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from change_harness.root.c0_lock import R2_LOCK_SCHEMA, verify_split_locks


class C0LockSplitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "root").mkdir()
        (self.repo / "gate").mkdir()
        (self.repo / "root/trust-policy.json").write_bytes(b"policy")
        (self.repo / "gate/adapter.py").write_bytes(b"adapter")
        self.manifest = {
            "schema": "change-harness/c0-critical-manifest/v0.1",
            "repo": "Agentic-Harness-Stack/change-harness",
            "epoch": 1,
            "created_at": "2026-12-18T00:00:00Z",
            "root_fingerprint": "sha256:root",
            "policy_digest": "sha256:policy",
            "root_threshold": {"threshold": 2, "key_ids": ["a", "b"]},
            "kernel": {"id": "v", "entrypoint": "gate/adapter.py", "paths": [{"path": "gate/adapter.py"}]},
            "merge_actuator": {"kind": "github-app-check", "app_id": 1, "check_name": "change-harness/verdict", "required": True},
            "hidden_oracle": {"runner": "r", "image_digest": "sha256:i", "tests_digest": "sha256:t"},
            "c0_paths": [
                {"path": "gate/adapter.py", "kind": "kernel", "sha256": "sha256:" + hashlib.sha256(b"adapter").hexdigest()},
                {"path": "root/trust-policy.json", "kind": "root", "sha256": "sha256:" + hashlib.sha256(b"policy").hexdigest()},
            ],
            "signature": {"bundle": "root/c0.lock.bundle"},
        }
        self.r2 = {"schema": R2_LOCK_SCHEMA, "paths": ["gate/r2.py", "tests/x.py"]}

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write(self) -> None:
        (self.repo / "root/c0.lock").write_text(json.dumps(self.manifest), encoding="utf-8")
        (self.repo / "gate/r2.lock").write_text(json.dumps(self.r2), encoding="utf-8")

    def test_missing_c0_lock_means_legacy_mode(self) -> None:
        report, errors = verify_split_locks(self.repo, lambda p, s: True)
        self.assertEqual(errors, [])
        self.assertEqual(report["mode"], "legacy")

    def test_split_mode_validates_manifest_and_disjoint_r2(self) -> None:
        self._write()
        report, errors = verify_split_locks(
            self.repo,
            lambda p, s: True,
            expected_repo="Agentic-Harness-Stack/change-harness",
            expected_epoch=1,
        )
        self.assertEqual(errors, [])
        self.assertEqual(report["mode"], "split")

    def test_overlap_and_missing_r2_fail(self) -> None:
        self._write()
        self.r2["paths"] = ["gate/adapter.py"]
        (self.repo / "gate/r2.lock").write_text(json.dumps(self.r2), encoding="utf-8")
        _, errors = verify_split_locks(self.repo, lambda p, s: True)
        self.assertTrue(any("present in R2 lock" in e for e in errors))
        (self.repo / "gate/r2.lock").unlink()
        _, errors = verify_split_locks(self.repo, lambda p, s: True)
        self.assertTrue(any("R2 lock not found" in e for e in errors))

    def test_bad_manifest_signature_fails(self) -> None:
        self._write()
        _, errors = verify_split_locks(self.repo, lambda p, s: False)
        self.assertTrue(any("signature" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
