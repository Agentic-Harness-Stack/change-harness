"""#1305: C0 root approval digest/key are bound into the signed permit."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from tests.paths import TESTS_ROOT, repo_root
from change_harness.policy import load_policy
from change_harness.verification import root_approval

sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_bundle  # noqa: E402

REPO = repo_root()
sys.path.insert(0, str(REPO / "scripts"))
import permit_issue  # noqa: E402

KEY_ID = "root-2026-01"
CHANGED = "scripts/build_root_approval.py"


def _good_signer(payload: bytes, signature: str) -> bool:
    return signature == "test-signature"


class PermitIssueC0BindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.policy_path = REPO / "policies" / "universal.policy.json"
        self.schema_path = REPO / "spec" / "admission" / "schemas" / "root-approval.schema.json"
        self.policy = load_policy(self.policy_path)
        self.bundle = make_bundle()
        self.bundle["policy"]["risk_class"] = "C0"
        self.bundle_path = self.root / "evidence.json"
        self.bundle_path.write_text(json.dumps(self.bundle), encoding="utf-8")
        self.trust_policy = self.root / "trust-policy.json"
        self.trust_policy.write_text(
            json.dumps({"constraints": {"max_permit_ttl_seconds": 600}}),
            encoding="utf-8",
        )
        self.root_pub = self.root / "root.pem"
        self.root_pub.write_text("dummy", encoding="utf-8")
        now = datetime.now(UTC)
        self.document = {
            "schema": "change-harness/root-approval/v0.1",
            "repo": self.bundle["repo"],
            "base_sha": self.bundle["subject"]["base_sha"],
            "head_sha": self.bundle["subject"]["head_sha"],
            "result_tree_sha": self.bundle["subject"]["tree_sha"],
            "c0_paths_digest": root_approval.c0_paths_digest(
                self.policy,
                root_approval.default_classifier(self.policy),
                [CHANGED],
            ),
            "policy_digest": root_approval.policy_digest(self.policy),
            "epoch": 1,
            "nonce": "0123456789abcdef0123456789abcdef",
            "approved_at": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
            "expires_at": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "root_key_id": KEY_ID,
            "signature": {"alg": "cosign-ecdsa-sha2-384", "sig": "test-signature"},
        }
        payload = root_approval.approval_signing_bytes(self.document)
        self.envelope = {
            "schema": "change-harness/root-signature/v0.1",
            "document": "root-approval.json",
            "key_id": KEY_ID,
            "fingerprint": "sha256:" + hashlib.sha256(payload).hexdigest(),
            "signature": "test-signature",
        }
        self.approval_dir = self.root / "root-approval"
        self.approval_dir.mkdir()
        self.approval_path = self.approval_dir / "root-approval.json"
        self.bundle_sidecar = self.approval_dir / "root-approval.json.bundle"
        self.approval_path.write_text(json.dumps(self.document), encoding="utf-8")
        self.bundle_sidecar.write_text(json.dumps(self.envelope), encoding="utf-8")
        self.out = self.root / "permit.json"

    def _run(self, *extra: str) -> tuple[int, str]:
        argv = [
            "--bundle", str(self.bundle_path),
            "--out", str(self.out),
            "--trust-policy", str(self.trust_policy),
            "--epoch", "1",
            "--app-id", "1",
            "--installation-id", "1",
            "--revocation-digest", "sha256:" + "0" * 64,
            "--root-approval", str(self.approval_path),
            "--root-approval-bundle", str(self.bundle_sidecar),
            "--root-key-id", KEY_ID,
            "--root-public-key", str(self.root_pub),
            "--cosign", "/bin/true",
            "--root-approval-policy", str(self.policy_path),
            "--root-approval-schema", str(self.schema_path),
            "--root-approval-paths", CHANGED,
            *extra,
        ]
        import contextlib
        import io

        out = io.StringIO()
        with mock.patch.object(permit_issue, "cosign_verifier", return_value=_good_signer):
            with mock.patch.object(sys, "argv", ["permit-issue", *argv]):
                with contextlib.redirect_stdout(out):
                    rc = permit_issue.main()
        return rc, out.getvalue()

    def test_valid_root_approval_is_bound_into_permit(self) -> None:
        rc, stdout = self._run()
        self.assertEqual(rc, 0, stdout)
        permit = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(permit["risk_class"], "C0")
        self.assertEqual(permit["root_key_id"], KEY_ID)
        self.assertEqual(
            permit["c0_approval_digest"],
            root_approval.approval_payload_digest(self.document),
        )

    def test_cosign_outside_PATH_is_accepted_when_explicit_path_is_passed(self) -> None:
        fake_cosign = self.root / "tools" / "cosign"
        fake_cosign.parent.mkdir(parents=True)
        fake_cosign.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_cosign.chmod(0o755)
        # This directory is not on PATH; passing the explicit --cosign path must
        # satisfy the root-approval verifier exactly as /tmp/cosign does in CI.
        rc, stdout = self._run("--cosign", str(fake_cosign))
        self.assertEqual(rc, 0, stdout)
        permit = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(permit["risk_class"], "C0")
        self.assertEqual(permit["root_key_id"], KEY_ID)

    def test_tampered_approval_is_rejected_before_permit_is_written(self) -> None:
        tampered = dict(self.document, nonce="f" * 32)
        self.approval_path.write_text(json.dumps(tampered), encoding="utf-8")
        rc, stdout = self._run()
        self.assertEqual(rc, 1)
        self.assertIn("root-approval signature bundle does not bind", stdout)
        self.assertFalse(self.out.exists())

    def test_pr_mismatch_is_rejected_before_permit_is_written(self) -> None:
        (self.approval_dir / "pr.json").write_text(
            json.dumps({"pr": 7}), encoding="utf-8"
        )
        rc, stdout = self._run("--root-approval-pr", "8")
        self.assertEqual(rc, 1)
        self.assertIn("bound to PR #7", stdout)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
