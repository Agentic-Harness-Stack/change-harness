from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from change_harness.root.c0_manifest import canonical_payload, verify_c0_manifest


class C0ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "root").mkdir()
        (self.repo / "gate").mkdir()
        self.files = {"root/trust-policy.json": b"policy", "gate/check_run.mjs": b"gate"}
        for rel, data in self.files.items():
            (self.repo / rel).write_bytes(data)
        self.manifest = {
            "schema": "change-harness/c0-critical-manifest/v0.1",
            "repo": "Agentic-Harness-Stack/change-harness",
            "epoch": 1,
            "created_at": "2026-12-17T00:00:00Z",
            "root_fingerprint": "sha256:root",
            "policy_digest": "sha256:policy-envelope",
            "root_threshold": {"threshold": 2, "key_ids": ["root-a", "root-b"]},
            "kernel": {"id": "verifier", "entrypoint": "gate/check_run.mjs", "paths": [{"path": "gate/check_run.mjs"}]},
            "merge_actuator": {"kind": "github-app-check", "app_id": 1, "check_name": "change-harness/verdict", "required": True},
            "hidden_oracle": {"runner": "runner", "image_digest": "sha256:image", "tests_digest": "sha256:tests"},
            "c0_paths": [
                {"path": "gate/check_run.mjs", "kind": "kernel", "sha256": "sha256:" + hashlib.sha256(b"gate").hexdigest()},
                {"path": "root/trust-policy.json", "kind": "root", "sha256": "sha256:" + hashlib.sha256(b"policy").hexdigest()},
            ],
            "signature": {"bundle": "root/c0.lock.bundle", "payload_digest": "sha256:payload"},
        }

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_valid_manifest(self) -> None:
        self.assertEqual(
            verify_c0_manifest(
                self.manifest,
                self.repo,
                lambda payload, sig: payload == canonical_payload(self.manifest),
                expected_repo="Agentic-Harness-Stack/change-harness",
                expected_epoch=1,
            ),
            [],
        )

    def test_hash_missing_threshold_and_signature_fail(self) -> None:
        bad = dict(self.manifest)
        bad["c0_paths"] = [dict(item) for item in self.manifest["c0_paths"]]
        bad["c0_paths"][0]["sha256"] = "sha256:bad"
        errors = verify_c0_manifest(bad, self.repo, lambda p, s: True)
        self.assertTrue(any("digest mismatch" in e for e in errors))

        bad = dict(self.manifest)
        bad["c0_paths"] = [dict(item) for item in self.manifest["c0_paths"]]
        bad["c0_paths"].append({"path": "root/missing.json", "kind": "root", "sha256": "sha256:x"})
        bad["c0_paths"].sort(key=lambda item: item["path"])
        errors = verify_c0_manifest(bad, self.repo, lambda p, s: True)
        self.assertTrue(any("missing" in e for e in errors))

        bad = dict(self.manifest)
        bad["root_threshold"] = {"threshold": 1, "key_ids": ["root-a"]}
        errors = verify_c0_manifest(bad, self.repo, lambda p, s: True)
        self.assertTrue(any("threshold" in e for e in errors))

        errors = verify_c0_manifest(self.manifest, self.repo, lambda p, s: False)
        self.assertTrue(any("signature" in e for e in errors))

    def test_manifest_file_loader_and_invalid_json(self) -> None:
        from change_harness.root.c0_manifest import verify_c0_manifest_file

        path = self.repo / "root" / "c0.lock"
        path.write_text(__import__("json").dumps(self.manifest), encoding="utf-8")
        self.assertEqual(
            verify_c0_manifest_file(path, self.repo, lambda payload, sig: True),
            [],
        )
        path.write_text("{not-json", encoding="utf-8")
        errors = verify_c0_manifest_file(path, self.repo, lambda payload, sig: True)
        self.assertTrue(any("unreadable" in error for error in errors))

    def test_kernel_path_must_be_listed(self) -> None:
        bad = dict(self.manifest)
        bad["c0_paths"] = [self.manifest["c0_paths"][1]]
        errors = verify_c0_manifest(bad, self.repo, lambda p, s: True)
        self.assertTrue(any("kernel path not in c0_paths" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
